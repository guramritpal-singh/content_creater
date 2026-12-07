"""Publishing: the YouTube provider (against a fake network), the queue, the sign-in round trip."""

import os
import time
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text

from content_creater_backend.settings import credentials
from content_creater_backend.persistence import engine
from content_creater_backend.persistence.repositories import artifacts as artifact_repo, publications as publication_repo
from content_creater_backend.publish import defaults, oauth, registry
from content_creater_backend.publish import service as publishing
from content_creater_backend.publish import youtube
from content_creater_backend.publish.types import NotConnected, PublishError, PublishMeta, UploadResult
from content_creater_backend.publish.youtube import YouTubeProvider

META = PublishMeta("A title", "A description", ["one", "two"], "private", False)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("CREDENTIALS_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("JOBS_DIR", str(tmp_path / "jobs"))
    for name in (*credentials.ALL, "API_KEY", "PUBLIC_API_URL", "WEB_APP_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(credentials, "_from_env", {})
    monkeypatch.setattr(youtube, "sleep", lambda s: None)


class Response:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    @property
    def ok(self):
        return self.status_code < 400

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class Net:
    """Stands in for requests.request: answers by method and URL prefix, in order."""

    def __init__(self):
        self.rules, self.calls = [], []

    def on(self, method, url, *responses):
        self.rules.append((method, url, list(responses)))

    def __call__(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        for m, prefix, queue in self.rules:
            if m == method and url.startswith(prefix):
                item = queue.pop(0) if len(queue) > 1 else queue[0]
                if isinstance(item, Exception):
                    raise item
                return item
        raise AssertionError(f"unexpected request {method} {url}")

    def to(self, part):
        return [c for c in self.calls if part in c["url"]]


@pytest.fixture
def net(monkeypatch):
    fake = Net()
    monkeypatch.setattr(youtube.requests, "request", fake)
    return fake


@pytest.fixture
def client_set(monkeypatch):
    monkeypatch.setenv("YOUTUBE_CLIENT_ID", "client-id-123")
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRET", "client-secret-456")


def connect_youtube(expires_in=3600):
    credentials.save_json(youtube.TOKEN_KEY, {
        "access_token": "access-1", "refresh_token": "refresh-1",
        "expires_at": time.time() + expires_in, "account": "My Channel",
    })


# ---- title, description and tags from the packaging markdown --------------------------------

PACKAGE = """# YouTube package

## Title options
1. Why Is the Sky Blue? (Kids)
2. The Blue Sky Secret

## Best title
**Why Is the Sky Blue? (For Kids)** - short and clear

## Description
Light from the sun looks white, but it hides every colour.

0:00 Intro
0:30 Why blue

## Tags
sky, science for kids, why is the sky blue

## Thumbnail concept
A blue sky
"""


def test_defaults_are_read_from_the_package():
    d = defaults.from_package(PACKAGE, "sky")
    assert d["title"] == "Why Is the Sky Blue? (For Kids)"
    assert d["description"].startswith("Light from the sun") and "0:30 Why blue" in d["description"]
    assert "Thumbnail" not in d["description"]
    assert d["tags"] == ["sky", "science for kids", "why is the sky blue"]


def test_defaults_fall_back_to_the_topic():
    assert defaults.from_package("", "My topic") == {"title": "My topic", "description": "", "tags": []}
    assert defaults.from_package("just some text", "T")["title"] == "T"


# ---- YouTube: setup and sign-in -------------------------------------------------------------


def test_without_an_oauth_client_it_says_what_to_do():
    p = YouTubeProvider()
    assert p.setup_status()["configured"] is False and "Settings, Connectors" in p.setup_status()["problem"]
    assert p.connection()["connected"] is False
    with pytest.raises(NotConnected):
        p.auth_url("s", "http://x/cb")


def test_the_sign_in_url_asks_for_offline_upload_access(client_set):
    url = YouTubeProvider().auth_url("state-1", "http://localhost:8000/publish/callback/youtube")
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://accounts.google.com/") and q["client_id"] == ["client-id-123"]
    assert q["state"] == ["state-1"] and q["access_type"] == ["offline"] and q["prompt"] == ["consent"]
    assert "youtube.upload" in q["scope"][0]
    assert q["redirect_uri"] == ["http://localhost:8000/publish/callback/youtube"]
    assert "client-secret-456" not in url


def test_finishing_the_sign_in_stores_encrypted_tokens(net, client_set):
    net.on("POST", youtube.TOKEN_URL, Response(200, {"access_token": "acc", "refresh_token": "ref-token-xyz", "expires_in": 3600}))
    net.on("GET", youtube.CHANNELS_URL, Response(200, {"items": [{"snippet": {"title": "Sky Channel"}}]}))
    assert YouTubeProvider().finish_auth("code-9", "http://cb") == "Sky Channel"
    sent = net.to("oauth2.googleapis.com/token")[0]["data"]
    assert sent["code"] == "code-9" and sent["client_secret"] == "client-secret-456"
    assert sent["grant_type"] == "authorization_code"
    with engine.get_engine().connect() as conn:
        raw = conn.execute(text("SELECT value FROM app_settings WHERE key='credential:token:youtube'")).scalar()
    assert "ref-token-xyz" not in raw and "Sky Channel" not in raw  # ciphertext only
    assert YouTubeProvider().connection() == {"connected": True, "account": "Sky Channel", "problem": None}


def test_a_sign_in_without_a_refresh_token_is_explained(net, client_set):
    net.on("POST", youtube.TOKEN_URL, Response(200, {"access_token": "acc", "expires_in": 3600}))
    with pytest.raises(PublishError, match="long-term access"):
        YouTubeProvider().finish_auth("c", "http://cb")


def test_google_rejecting_the_code_is_reported(net, client_set):
    net.on("POST", youtube.TOKEN_URL, Response(400, {"error": {"message": "bad code"}}))
    with pytest.raises(PublishError, match="bad code"):
        YouTubeProvider().finish_auth("c", "http://cb")


def test_an_expired_access_token_is_refreshed(net, client_set):
    connect_youtube(expires_in=-10)
    net.on("POST", youtube.TOKEN_URL, Response(200, {"access_token": "access-2", "expires_in": 3600}))
    assert YouTubeProvider()._access_token() == "access-2"
    assert net.to("token")[0]["data"]["refresh_token"] == "refresh-1"
    assert credentials.load_json(youtube.TOKEN_KEY)["access_token"] == "access-2"


def test_a_revoked_refresh_token_asks_to_connect_again(net, client_set):
    connect_youtube(expires_in=-10)
    net.on("POST", youtube.TOKEN_URL, Response(400, {"error": "invalid_grant"}))
    with pytest.raises(NotConnected, match="Connect it again"):
        YouTubeProvider()._access_token()


def test_disconnecting_forgets_the_account_and_tells_google(net, client_set):
    connect_youtube()
    net.on("POST", youtube.REVOKE_URL, Response(200, {}))
    YouTubeProvider().disconnect()
    assert credentials.load_json(youtube.TOKEN_KEY) is None and net.to("revoke")


# ---- YouTube: resumable upload --------------------------------------------------------------

SESSION = "https://upload.example/session/abc"


@pytest.fixture
def video(tmp_path, monkeypatch):
    monkeypatch.setattr(youtube, "CHUNK", 4)
    path = tmp_path / "final.mp4"
    path.write_bytes(b"0123456789")  # 10 bytes: chunks of 4, 4 and 2
    return path


def upload(video, resume=None):
    progress, sessions = [], []
    result = YouTubeProvider().upload(video, META, progress.append, resume, sessions.append)
    return result, progress, sessions


def start_ok(net):
    net.on("POST", youtube.UPLOAD_URL, Response(200, {}, {"Location": SESSION}))


def test_a_video_is_uploaded_in_chunks_with_progress(net, client_set, video):
    connect_youtube()
    start_ok(net)
    net.on("PUT", SESSION, Response(308, headers={"Range": "bytes=0-3"}), Response(308, headers={"Range": "bytes=0-7"}),
           Response(200, {"id": "vid123"}))
    result, progress, sessions = upload(video)
    assert result == UploadResult("vid123", "https://www.youtube.com/watch?v=vid123")
    assert sessions == [SESSION] and progress == [40, 80, 100]
    start = net.to("upload/youtube/v3/videos")[0]
    assert start["headers"]["Authorization"] == "Bearer access-1" and start["headers"]["X-Upload-Content-Length"] == "10"
    assert start["json"]["snippet"]["title"] == "A title" and start["json"]["status"]["privacyStatus"] == "private"
    assert start["json"]["status"]["selfDeclaredMadeForKids"] is False
    ranges = [c["headers"]["Content-Range"] for c in net.to("upload.example")]
    assert ranges == ["bytes 0-3/10", "bytes 4-7/10", "bytes 8-9/10"]


def test_an_interrupted_upload_resumes_where_youtube_stopped(net, client_set, video):
    connect_youtube()
    net.on("PUT", SESSION, Response(308, headers={"Range": "bytes=0-4"}), Response(308, headers={"Range": "bytes=0-8"}),
           Response(200, {"id": "v9"}))
    result, _, sessions = upload(video, resume=SESSION)
    assert result.external_id == "v9" and sessions == []  # no new session
    ranges = [c["headers"]["Content-Range"] for c in net.to("upload.example")]
    assert ranges == ["bytes */10", "bytes 5-8/10", "bytes 9-9/10"]


def test_an_expired_session_starts_a_new_upload(net, client_set, video):
    connect_youtube()
    start_ok(net)
    net.on("PUT", "https://upload.example/old", Response(404, {"error": {"message": "gone"}}))
    net.on("PUT", SESSION, Response(308, headers={"Range": "bytes=0-3"}), Response(308, headers={"Range": "bytes=0-7"}),
           Response(200, {"id": "v1"}))
    _, _, sessions = upload(video, resume="https://upload.example/old")
    assert sessions == [SESSION]


def test_server_errors_are_retried_by_asking_where_it_stopped(net, client_set, video):
    connect_youtube()
    start_ok(net)
    net.on("PUT", SESSION,
           Response(503),                                       # the first chunk fails
           Response(308, headers={"Range": "bytes=0-3"}),       # status check: 4 bytes arrived
           Response(308, headers={"Range": "bytes=0-7"}), Response(200, {"id": "ok"}))
    assert upload(video)[0].external_id == "ok"


def test_a_dead_connection_gives_up_with_a_retryable_message(net, client_set, video):
    connect_youtube()
    start_ok(net)
    net.on("PUT", SESSION, Response(500))
    with pytest.raises(PublishError, match="Retry to continue"):
        upload(video)


def test_quota_errors_are_explained(net, client_set, video):
    connect_youtube()
    net.on("POST", youtube.UPLOAD_URL, Response(403, {"error": {"errors": [{"reason": "quotaExceeded"}], "message": "x"}}))
    with pytest.raises(PublishError, match="daily upload quota"):
        upload(video)


def test_an_empty_file_is_refused(net, client_set, tmp_path):
    connect_youtube()
    empty = tmp_path / "e.mp4"
    empty.write_bytes(b"")
    with pytest.raises(PublishError, match="empty"):
        upload(empty)


def test_angle_brackets_and_long_tags_are_cleaned(net, client_set, video):
    connect_youtube()
    start_ok(net)
    net.on("PUT", SESSION, Response(200, {"id": "x"}))
    big = PublishMeta("A <b> title", "d <x>", [f"tag{i}" * 10 for i in range(40)], "public", True)
    YouTubeProvider().upload(video, big, lambda p: None, None, lambda u: None)
    body = net.to("upload/youtube")[0]["json"]
    assert "<" not in body["snippet"]["title"] and "<" not in body["snippet"]["description"]
    assert sum(len(t) + 1 for t in body["snippet"]["tags"]) <= 480
    assert body["status"]["selfDeclaredMadeForKids"] is True


# ---- the queue and the API ------------------------------------------------------------------


class FakeProvider:
    name, label = "youtube", "YouTube"
    connected = True
    fail = None
    calls: list = []

    def setup_status(self):
        return {"configured": True, "problem": None}

    def connection(self):
        return {"connected": self.connected, "account": "Chan", "problem": None if self.connected else "Connect it."}

    def upload(self, video, meta, progress, resume_url, on_session):
        FakeProvider.calls.append((video.name, meta.title, resume_url))
        on_session("http://resume/1")
        progress(50)
        if FakeProvider.fail:
            raise PublishError(FakeProvider.fail)
        return UploadResult("abc", "https://youtu.be/abc")


@pytest.fixture
def fake_youtube(monkeypatch):
    FakeProvider.connected, FakeProvider.fail, FakeProvider.calls = True, None, []
    monkeypatch.setattr(registry, "_PROVIDERS", {"youtube": FakeProvider})


def finished_job(client, wait_for):
    job = client.post("/jobs", json={"topic": "Why is the sky blue"}).json()
    wait_for(job["id"], "completed")
    return job["id"]


BODY = {"platforms": ["youtube"], "title": "Sky!", "description": "d", "tags": ["a"], "visibility": "unlisted"}


def wait_pub(client, pub_id, *statuses):
    pub = {}
    for _ in range(100):
        pub = client.get(f"/publish/publications/{pub_id}").json()
        if pub["status"] in statuses:
            return pub
        time.sleep(0.05)
    raise AssertionError(pub)


def test_a_finished_video_is_listed_and_published(client, wait_for, fake_youtube):
    job_id = finished_job(client, wait_for)
    listing = client.get("/publish").json()
    assert [v["job_id"] for v in listing["videos"]] == [job_id]
    assert listing["videos"][0]["title"] == "Why is the sky blue"
    assert [p["name"] for p in listing["platforms"]] == ["youtube", "tiktok", "instagram"]
    assert listing["platforms"][1]["available"] is False

    made = client.post(f"/publish/jobs/{job_id}", json=BODY)
    assert made.status_code == 202
    pub = wait_pub(client, made.json()[0]["id"], "published")
    assert pub["external_url"] == "https://youtu.be/abc" and pub["progress"] == 100 and pub["visibility"] == "unlisted"
    assert "upload_url" not in pub
    assert FakeProvider.calls[0][:2] == ("final.mp4", "Sky!")
    assert client.get("/publish").json()["videos"][0]["publications"][0]["status"] == "published"


def test_the_form_details_include_defaults_and_platforms(client, wait_for, fake_youtube):
    job_id = finished_job(client, wait_for)
    artifact_repo.save_artifact(job_id, "packaging", PACKAGE)
    detail = client.get(f"/publish/jobs/{job_id}").json()
    assert detail["defaults"]["title"] == "Why Is the Sky Blue? (For Kids)" and detail["topic"] == "Why is the sky blue"
    assert detail["platforms"][0]["connected"] is True and detail["publications"] == []


def test_a_failed_upload_can_be_retried_and_resumes(client, wait_for, fake_youtube):
    job_id = finished_job(client, wait_for)
    FakeProvider.fail = "network dropped"
    pub_id = client.post(f"/publish/jobs/{job_id}", json=BODY).json()[0]["id"]
    failed = wait_pub(client, pub_id, "failed")
    assert failed["error"] == "network dropped" and failed["progress"] == 50

    FakeProvider.fail = None
    assert client.post(f"/publish/publications/{pub_id}/retry").status_code == 200
    wait_pub(client, pub_id, "published")
    assert FakeProvider.calls[1][2] == "http://resume/1"  # the retry continued the same upload
    assert client.post(f"/publish/publications/{pub_id}/retry").status_code == 409  # only failed ones


def test_requests_that_cannot_work_are_refused_with_a_reason(client, wait_for, fake_youtube):
    job_id = finished_job(client, wait_for)
    FakeProvider.connected = False
    assert "Connect it" in client.post(f"/publish/jobs/{job_id}", json=BODY).json()["detail"]
    FakeProvider.connected = True
    refused = client.post(f"/publish/jobs/{job_id}", json={**BODY, "platforms": ["tiktok"]})
    assert "not available yet" in refused.json()["detail"]
    assert client.post("/publish/jobs/nope", json=BODY).status_code == 404
    assert client.post(f"/publish/jobs/{job_id}", json={**BODY, "title": ""}).status_code == 422
    assert client.post(f"/publish/jobs/{job_id}", json={**BODY, "visibility": "secret"}).status_code == 422


def test_a_video_that_is_still_being_sent_is_not_sent_twice(client, wait_for, fake_youtube):
    job_id = finished_job(client, wait_for)
    first = client.post(f"/publish/jobs/{job_id}", json=BODY).json()[0]["id"]
    wait_pub(client, first, "published")
    publication_repo.update_publication(first, status="uploading")
    assert client.post(f"/publish/jobs/{job_id}", json=BODY).status_code == 409


def test_jobs_without_a_video_are_not_publishable(client, wait_for, fake_youtube):
    job_id = client.post("/jobs", json={"topic": "Audio only", "make_video": False}).json()["id"]
    wait_for(job_id, "completed")
    assert client.get("/publish").json()["videos"] == []
    assert client.get(f"/publish/jobs/{job_id}").status_code == 404


def test_uploads_interrupted_by_a_restart_can_be_retried(client, wait_for, fake_youtube):
    job_id = finished_job(client, wait_for)
    meta = {"title": "t", "description": "", "tags": [], "visibility": "private", "made_for_kids": False}
    publication_repo.create_publication("p1", job_id, "youtube", meta)
    publication_repo.update_publication("p1", status="uploading")
    assert publishing.mark_interrupted() == 1
    assert client.get("/publish/publications/p1").json()["status"] == "failed"


# ---- the sign-in round trip -----------------------------------------------------------------


def test_connect_then_callback_stores_the_account(client, net, client_set):
    net.on("POST", youtube.TOKEN_URL, Response(200, {"access_token": "a", "refresh_token": "r", "expires_in": 3600}))
    net.on("GET", youtube.CHANNELS_URL, Response(200, {"items": [{"snippet": {"title": "Sky Channel"}}]}))
    ret = "http://localhost:3000/publish/connections"
    url = client.post("/publish/platforms/youtube/connect", params={"return_to": ret}).json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]

    back = client.get("/publish/callback/youtube", params={"state": state, "code": "c"}, follow_redirects=False)
    assert back.status_code == 307
    assert back.headers["location"] == ret + "?platform=youtube&connected=youtube"
    assert YouTubeProvider().connection()["account"] == "Sky Channel"


def test_a_state_works_once_and_must_match(client, client_set):
    url = client.post("/publish/platforms/youtube/connect").json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    bad = client.get("/publish/callback/youtube", params={"state": "forged", "code": "c"}, follow_redirects=False)
    assert "error=" in bad.headers["location"] and "expired" in bad.headers["location"]
    client.get("/publish/callback/youtube", params={"state": state}, follow_redirects=False)  # uses it up
    again = client.get("/publish/callback/youtube", params={"state": state, "code": "c"}, follow_redirects=False)
    assert "error=" in again.headers["location"]


def test_a_cancelled_sign_in_comes_back_with_a_message(client, client_set):
    url = client.post("/publish/platforms/youtube/connect").json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    back = client.get("/publish/callback/youtube", params={"state": state, "error": "access_denied"}, follow_redirects=False)
    assert "cancelled" in back.headers["location"]


def test_the_callback_is_open_but_everything_else_needs_the_api_key(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "gate")
    assert client.get("/publish").status_code == 401
    assert client.post("/publish/platforms/youtube/connect").status_code == 401
    assert client.get("/publish/callback/youtube", params={"state": "x"}, follow_redirects=False).status_code == 307


def test_connect_needs_the_oauth_client_first(client):
    r = client.post("/publish/platforms/youtube/connect")
    assert r.status_code == 409 and "Connectors" in r.json()["detail"]
    assert client.post("/publish/platforms/tiktok/connect").status_code == 409
    assert client.post("/publish/platforms/nope/connect").status_code == 404


def test_disconnect_endpoint(client, client_set, net):
    connect_youtube()
    net.on("POST", youtube.REVOKE_URL, Response(200, {}))
    rows = client.delete("/publish/platforms/youtube/connection").json()["platforms"]
    assert rows[0]["connected"] is False


def test_redirect_uri_follows_public_api_url(monkeypatch):
    assert oauth.redirect_uri("youtube") == "http://localhost:8000/publish/callback/youtube"
    monkeypatch.setenv("PUBLIC_API_URL", "https://studio.example.com/")
    assert oauth.redirect_uri("youtube") == "https://studio.example.com/publish/callback/youtube"


# ---- connectors settings --------------------------------------------------------------------


def test_connector_settings_show_status_never_values(client):
    rows = {r["name"]: r for r in client.get("/settings/connectors").json()}
    yt = rows["youtube"]
    assert [f["name"] for f in yt["fields"]] == ["YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET"]
    assert not any(f["set"] for f in yt["fields"])
    assert yt["redirect_uri"].endswith("/publish/callback/youtube")
    assert yt["setup_url"].startswith("https://console.cloud.google.com")
    assert rows["tiktok"]["available"] is False and rows["tiktok"]["fields"] == []

    assert client.put("/settings/credentials/YOUTUBE_CLIENT_ID", json={"value": "my-client-id-1"}).status_code == 200
    assert client.put("/settings/credentials/YOUTUBE_CLIENT_SECRET", json={"value": "my-client-secret-2"}).status_code == 200
    after = client.get("/settings/connectors")
    assert all(f["set"] for f in after.json()[0]["fields"]) and "my-client-secret-2" not in after.text
    assert os.environ["YOUTUBE_CLIENT_ID"] == "my-client-id-1"  # in memory, ready for the next sign-in
    assert registry.platforms()[0]["configured"] is True


def test_the_api_keys_page_does_not_list_connector_fields(client):
    names = [k["name"] for k in client.get("/settings/credentials").json()["keys"]]
    assert "YOUTUBE_CLIENT_ID" not in names
