import pytest
from fastapi.testclient import TestClient

from content_creater_backend.auth import session as auth
from content_creater_backend.api.app import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.delenv("AUTH_USER", raising=False)
    monkeypatch.setenv("AUTH_PASSWORD", "test-password")
    monkeypatch.delenv("AUTH_SECRET", raising=False)
    auth._failures.clear()
    return TestClient(create_app())


def login(client, user="admin", password="test-password"):
    return client.post("/auth/login", json={"username": user, "password": password})


def test_the_admin_can_sign_in_and_the_token_names_them(client):
    res = login(client)
    assert res.status_code == 200 and res.json()["username"] == "admin"
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {res.json()['token']}"})
    assert me.status_code == 200 and me.json() == {"username": "admin"}


@pytest.mark.parametrize("user,password", [("admin", "wrong"), ("root", "test-password"), ("", ""), ("admin", "TEST-password")])
def test_a_wrong_user_or_password_is_refused(client, user, password):
    assert login(client, user, password).status_code == 401


def test_no_token_a_forged_token_or_an_expired_one_is_not_signed_in(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    token = auth.issue_token("admin")
    forged = token[:-3] + ("aaa" if not token.endswith("aaa") else "bbb")
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    assert auth.verify_token(auth.issue_token("admin", now=0)) is None  # issued in 1970, long expired


def test_five_wrong_attempts_lock_the_user_out_for_a_minute(client):
    for _ in range(auth.MAX_FAILURES):
        assert login(client, password="nope").status_code == 401
    assert login(client).status_code == 429  # even the right password waits


def test_the_user_and_password_can_be_changed_in_the_environment(client, monkeypatch):
    monkeypatch.setenv("AUTH_USER", "boss")
    monkeypatch.setenv("AUTH_PASSWORD", "another one")
    assert login(client).status_code == 401
    assert login(client, "boss", "another one").status_code == 200


def test_there_is_no_way_to_register(client):
    assert client.post("/auth/register", json={"username": "x", "password": "y"}).status_code == 404


def test_the_login_needs_the_api_key_when_one_is_set(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "k")
    assert login(client).status_code == 401
    assert client.post("/auth/login", headers={"X-API-Key": "k"}, json={"username": "admin", "password": "test-password"}).status_code == 200


# ---- the rest of the API needs the token ---------------------------------------------------------

PROTECTED = [
    ("get", "/jobs"), ("get", "/pipeline"), ("get", "/chats"), ("get", "/settings/pipeline"),
    ("get", "/settings/credentials"), ("get", "/publish"), ("post", "/brief/chat"), ("post", "/jobs"),
]


@pytest.mark.parametrize("method,path", PROTECTED)
def test_every_protected_route_refuses_a_request_with_no_token(client, method, path):
    assert getattr(client, method)(path).status_code == 401


def test_a_request_with_a_token_gets_through(client):
    token = login(client).json()["token"]
    assert client.get("/jobs", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert client.get("/jobs", headers={"Authorization": "Bearer forged"}).status_code == 401


def test_the_health_check_stays_open(client):
    assert client.get("/health").status_code == 200


def test_with_no_password_set_nobody_can_sign_in(client, monkeypatch):
    monkeypatch.delenv("AUTH_PASSWORD")
    res = login(client, password="")
    assert res.status_code == 503 and "AUTH_PASSWORD" in res.json()["detail"]
    assert login(client, password="anything").status_code == 503
