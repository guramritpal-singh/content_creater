"""The visual providers (fal.ai, Replicate, Pexels) against a fake network.

Only the network is faked: the real provider code runs, including the URLs, headers, polling and
downloads, so these tests check that we speak each service's documented protocol.
"""

import io

import pytest
from PIL import Image

from content_creater_flow.config.pipeline import PipelineSettings
from content_creater_flow.media.visuals import http
from content_creater_flow.media.visuals.fal import FalProvider
from content_creater_flow.media.visuals.prompts import build_prompt
from content_creater_flow.media.visuals.replicate import ReplicateProvider
from content_creater_flow.media.visuals.stock import StockProvider
from content_creater_flow.media.visuals.types import ProviderUnavailable, VisualError
from content_creater_flow.models import Scene


def picture(fmt="PNG") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 36), (10, 120, 200)).save(buffer, fmt)
    return buffer.getvalue()


class Response:
    def __init__(self, status=200, body=None, content=b"", content_type="application/json", headers=None):
        self.status_code = status
        self._body = body
        self.content = content
        self.text = str(body) if body is not None else content.decode("latin-1")
        self.headers = {"content-type": content_type, **(headers or {})}

    @property
    def ok(self) -> bool:
        return self.status_code < 400

    def json(self):
        return self._body


class FakeNet:
    """Stands in for requests.request. Each rule answers a method and URL prefix, in order."""

    def __init__(self) -> None:
        self.rules: list[tuple[str, str, list]] = []
        self.calls: list[dict] = []

    def on(self, method: str, url: str, *responses: Response) -> None:
        self.rules.append((method, url, list(responses)))

    def __call__(self, method, url, timeout=None, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        for rule_method, prefix, queue in self.rules:
            if method == rule_method and url.startswith(prefix):
                return queue.pop(0) if len(queue) > 1 else queue[0]
        raise AssertionError(f"unexpected request: {method} {url}")

    def to(self, url_part: str) -> list[dict]:
        return [c for c in self.calls if url_part in c["url"]]


@pytest.fixture
def net(monkeypatch):
    fake = FakeNet()
    monkeypatch.setattr(http.requests, "request", fake)
    monkeypatch.setattr(http, "sleep", lambda seconds: None)  # no real waiting
    return fake


@pytest.fixture
def scene():
    return Scene(
        number=3, narration="n", visual_direction="A robot waves", duration_seconds=5,
        footage_keywords=["robot", "wave"], visual_prompt="A friendly robot waving at a crowd, golden hour",
    )


def settings(**visuals) -> PipelineSettings:
    return PipelineSettings.model_validate({"visuals": visuals})


# ---- prompts and helpers ------------------------------------------------------------------


def test_the_prompt_uses_the_directors_visual_prompt_and_the_style(scene):
    assert build_prompt(scene, "flat vector art") == (
        "A friendly robot waving at a crowd, golden hour. Style: flat vector art"
    )
    assert build_prompt(scene, None) == "A friendly robot waving at a crowd, golden hour"


def test_older_storyboards_without_a_visual_prompt_still_work(scene):
    old = scene.model_copy(update={"visual_prompt": ""})
    assert build_prompt(old, None) == "A robot waves. robot, wave"


def test_prompts_are_capped():
    long = Scene(number=1, narration="n", visual_direction="v", duration_seconds=1, visual_prompt="x" * 5000)
    assert len(build_prompt(long, "style")) == 1500


@pytest.mark.parametrize(
    "data,expected",
    [
        ({"images": [{"url": "https://cdn/a.png", "width": 1}], "prompt": "text"}, "https://cdn/a.png"),
        ({"video": {"url": "https://cdn/v.mp4"}}, "https://cdn/v.mp4"),
        ("https://replicate.delivery/x/out.webp", "https://replicate.delivery/x/out.webp"),
        (["https://replicate.delivery/x/1.png", "https://replicate.delivery/x/2.png"], "https://replicate.delivery/x/1.png"),
        ({"info": "https://example.com/page", "file": "https://cdn/clip.mp4"}, "https://cdn/clip.mp4"),  # media link wins
        ({"file": "https://cdn/blob"}, "https://cdn/blob"),
        ({"message": "no links here", "n": 3}, None),
        (None, None),
    ],
)
def test_the_file_link_is_found_whatever_the_answers_shape(data, expected):
    assert http.find_media_url(data) == expected


def test_downloads_choose_the_extension_from_what_the_server_says(net, tmp_path):
    net.on("GET", "https://cdn/file", Response(content=picture("WEBP"), content_type="image/webp"))
    saved = http.download("https://cdn/file", tmp_path / "scene_01")
    assert saved.suffix == ".webp" and saved.read_bytes()[:4] == b"RIFF"
    assert not list(tmp_path.glob("*.part"))  # no temporary file is left behind


def test_webp_images_are_converted_for_ffmpeg(tmp_path):
    webp = tmp_path / "scene_01.webp"
    webp.write_bytes(picture("WEBP"))
    converted = http.normalize_image(webp)
    assert converted.suffix == ".png" and not webp.exists()
    with Image.open(converted) as image:
        assert image.size == (64, 36)


def test_a_corrupt_image_is_reported_clearly(tmp_path):
    bad = tmp_path / "scene_01.webp"
    bad.write_bytes(b"not an image")
    with pytest.raises(VisualError, match="could not be read"):
        http.normalize_image(bad)


def test_rate_limits_and_server_errors_are_retried(net):
    net.on("GET", "https://x/", Response(429, {"detail": "slow down"}, headers={"Retry-After": "1"}),
           Response(503, {}), Response(200, {"ok": True}))
    assert http.request("GET", "https://x/y").json() == {"ok": True}
    assert len(net.calls) == 3


def test_a_service_that_keeps_failing_gives_up(net):
    net.on("GET", "https://x/", Response(500, {"detail": "down"}))
    assert http.request("GET", "https://x/y", retries=2).status_code == 500
    assert len(net.calls) == 3


def test_network_errors_are_retried_then_reported(monkeypatch):
    def boom(*a, **k):
        raise http.requests.ConnectionError("no route")

    monkeypatch.setattr(http.requests, "request", boom)
    monkeypatch.setattr(http, "sleep", lambda s: None)
    with pytest.raises(VisualError, match="could not reach"):
        http.request("GET", "https://x/y", retries=1)


# ---- fal.ai -------------------------------------------------------------------------------

FAL_QUEUE = "https://queue.fal.run/fal-ai/flux/schnell"
FAL_STATUS = "https://queue.fal.run/fal-ai/flux/schnell/requests/r1/status"
FAL_RESULT = "https://queue.fal.run/fal-ai/flux/schnell/requests/r1"


@pytest.fixture
def fal_key(monkeypatch):
    monkeypatch.setenv("FAL_KEY", "fal-test-key")


def fal_submitted() -> Response:
    return Response(200, {"status": "IN_QUEUE", "request_id": "r1", "status_url": FAL_STATUS, "response_url": FAL_RESULT})


def test_fal_image_follows_the_queue_protocol(net, fal_key, scene, tmp_path):
    net.on("POST", FAL_QUEUE, fal_submitted())
    net.on("GET", FAL_STATUS, Response(202, {"status": "IN_QUEUE"}), Response(202, {"status": "IN_PROGRESS"}),
           Response(200, {"status": "COMPLETED"}))
    net.on("GET", FAL_RESULT, Response(200, {"images": [{"url": "https://v3.fal.media/files/a/b.png", "content_type": "image/png"}]}))
    net.on("GET", "https://v3.fal.media/", Response(content=picture(), content_type="image/png"))

    provider = FalProvider(settings(style="soft light"), "image")
    visual = provider.generate(scene, tmp_path)

    assert (visual.kind, visual.provider, visual.model) == ("image", "fal", "fal-ai/flux/schnell")
    assert visual.path == tmp_path / "scene_03.png" and visual.path.exists()
    assert visual.prompt == "A friendly robot waving at a crowd, golden hour. Style: soft light"

    submit = net.to("queue.fal.run/fal-ai/flux/schnell")[0]
    assert submit["method"] == "POST" and submit["headers"]["Authorization"] == "Key fal-test-key"
    assert submit["json"] == {"image_size": "landscape_16_9", "prompt": visual.prompt}  # input sent directly
    assert len(net.to("/status")) == 3  # polled until COMPLETED
    file_request = net.to("v3.fal.media")[0]
    assert "Authorization" not in (file_request.get("headers") or {})  # the key never goes to the file host


def test_fal_video(net, fal_key, scene, tmp_path):
    queue = "https://queue.fal.run/fal-ai/minimax/video-01"
    net.on("POST", queue, Response(200, {"status_url": "https://queue.fal.run/m/s", "response_url": "https://queue.fal.run/m/r"}))
    net.on("GET", "https://queue.fal.run/m/s", Response(200, {"status": "COMPLETED"}))
    net.on("GET", "https://queue.fal.run/m/r", Response(200, {"video": {"url": "https://v3.fal.media/files/x/y.mp4"}}))
    net.on("GET", "https://v3.fal.media/", Response(content=b"mp4bytes", content_type="video/mp4"))

    visual = FalProvider(settings(), "video").generate(scene, tmp_path)
    assert (visual.kind, visual.path.name, visual.model) == ("video", "scene_03.mp4", "fal-ai/minimax/video-01")
    assert visual.path.read_bytes() == b"mp4bytes"


def test_fal_uses_the_configured_model_and_extra_input(net, fal_key, scene, tmp_path):
    config = settings(fal={"image_model": "fal-ai/flux/dev", "image_input": {"image_size": "square", "num_inference_steps": 8}})
    net.on("POST", "https://queue.fal.run/fal-ai/flux/dev", fal_submitted())
    net.on("GET", FAL_STATUS, Response(200, {"status": "COMPLETED"}))
    net.on("GET", FAL_RESULT, Response(200, {"images": [{"url": "https://v3.fal.media/f.png"}]}))
    net.on("GET", "https://v3.fal.media/", Response(content=picture(), content_type="image/png"))
    FalProvider(config, "image").generate(scene, tmp_path)
    assert net.to("flux/dev")[0]["json"]["num_inference_steps"] == 8


def test_fal_failures_reported_as_completed_are_caught(net, fal_key, scene, tmp_path):
    net.on("POST", FAL_QUEUE, fal_submitted())
    net.on("GET", FAL_STATUS, Response(200, {"status": "COMPLETED", "error": "model crashed", "error_type": "runner_error"}))
    with pytest.raises(VisualError, match="runner_error: model crashed"):
        FalProvider(settings(), "image").generate(scene, tmp_path)


@pytest.mark.parametrize(
    "submit_status,message",
    [(422, "fal.ai refused the request \\(422\\)"), (401, "refused the request \\(401\\)"), (404, "refused the request \\(404\\)")],
)
def test_fal_rejections_are_explained(net, fal_key, scene, tmp_path, submit_status, message):
    net.on("POST", FAL_QUEUE, Response(submit_status, {"detail": "no"}))
    with pytest.raises(VisualError, match=message):
        FalProvider(settings(), "image").generate(scene, tmp_path)


def test_fal_result_errors_are_explained(net, fal_key, scene, tmp_path):
    net.on("POST", FAL_QUEUE, fal_submitted())
    net.on("GET", FAL_STATUS, Response(200, {"status": "COMPLETED"}))
    net.on("GET", FAL_RESULT, Response(500, {"detail": "gone"}))
    with pytest.raises(VisualError, match="could not return the result \\(500\\)"):
        FalProvider(settings(), "image").generate(scene, tmp_path)


def test_fal_gives_up_after_the_timeout(net, fal_key, scene, tmp_path, monkeypatch):
    net.on("POST", FAL_QUEUE, fal_submitted())
    net.on("GET", FAL_STATUS, Response(202, {"status": "IN_PROGRESS"}))
    clock = iter(range(0, 100000, 20))  # every look at the clock is 20 seconds later
    monkeypatch.setattr("content_creater_flow.media.visuals.fal.time.monotonic", lambda: next(clock))
    with pytest.raises(VisualError, match="did not finish within 30s"):
        FalProvider(settings(timeout_seconds=30), "image").generate(scene, tmp_path)


def test_fal_answer_with_no_file_link_is_an_error(net, fal_key, scene, tmp_path):
    net.on("POST", FAL_QUEUE, fal_submitted())
    net.on("GET", FAL_STATUS, Response(200, {"status": "COMPLETED"}))
    net.on("GET", FAL_RESULT, Response(200, {"seed": 4}))
    with pytest.raises(VisualError, match="without an image or video link"):
        FalProvider(settings(), "image").generate(scene, tmp_path)


def test_fal_without_a_key_is_unavailable_and_makes_no_requests(net, scene, tmp_path, monkeypatch):
    monkeypatch.delenv("FAL_KEY", raising=False)
    provider = FalProvider(settings(), "image")
    assert provider.unavailable_reason() == "FAL_KEY is not set"
    with pytest.raises(ProviderUnavailable):
        provider.generate(scene, tmp_path)
    assert net.calls == []


def test_fal_webp_output_is_converted(net, fal_key, scene, tmp_path):
    net.on("POST", FAL_QUEUE, fal_submitted())
    net.on("GET", FAL_STATUS, Response(200, {"status": "COMPLETED"}))
    net.on("GET", FAL_RESULT, Response(200, {"images": [{"url": "https://v3.fal.media/f.webp"}]}))
    net.on("GET", "https://v3.fal.media/", Response(content=picture("WEBP"), content_type="image/webp"))
    assert FalProvider(settings(), "image").generate(scene, tmp_path).path.suffix == ".png"


# ---- Replicate ----------------------------------------------------------------------------

REP_OFFICIAL = "https://api.replicate.com/v1/models/black-forest-labs/flux-schnell/predictions"
REP_GET = "https://api.replicate.com/v1/predictions/p1"


@pytest.fixture
def replicate_token(monkeypatch):
    monkeypatch.setenv("REPLICATE_API_TOKEN", "r8_test_token")


def prediction(status, **extra) -> Response:
    return Response(201 if status == "starting" else 200,
                    {"id": "p1", "status": status, "urls": {"get": REP_GET}, **extra})


def test_replicate_official_model_flow(net, replicate_token, scene, tmp_path):
    net.on("POST", REP_OFFICIAL, prediction("starting"))
    net.on("GET", REP_GET, prediction("processing"),
           prediction("succeeded", output=["https://replicate.delivery/pbxt/abc/out-0.webp"]))
    net.on("GET", "https://replicate.delivery/", Response(content=picture("WEBP"), content_type="image/webp"))

    visual = ReplicateProvider(settings(provider="replicate"), "image").generate(scene, tmp_path)

    assert (visual.kind, visual.provider, visual.model) == ("image", "replicate", "black-forest-labs/flux-schnell")
    assert visual.path.name == "scene_03.png"  # the WebP was converted
    create = net.to("/models/black-forest-labs")[0]
    assert create["headers"]["Authorization"] == "Bearer r8_test_token"
    assert create["headers"]["Prefer"] == "wait=30"
    assert create["json"] == {"input": {"aspect_ratio": "16:9", "prompt": visual.prompt}}
    # Output files are served from replicate.delivery and need the Authorization header.
    assert net.to("replicate.delivery")[0]["headers"]["Authorization"] == "Bearer r8_test_token"


def test_replicate_finishing_within_the_wait_needs_no_polling(net, replicate_token, scene, tmp_path):
    net.on("POST", REP_OFFICIAL, prediction("succeeded", output="https://replicate.delivery/x/out.png"))
    net.on("GET", "https://replicate.delivery/", Response(content=picture(), content_type="image/png"))
    ReplicateProvider(settings(provider="replicate"), "image").generate(scene, tmp_path)
    assert net.to("/v1/predictions/") == []


def test_replicate_community_model_uses_the_version_endpoint(net, replicate_token, scene, tmp_path):
    config = settings(provider="replicate", replicate={"video_model": "someone/animator:abc123def"})
    net.on("POST", "https://api.replicate.com/v1/predictions", prediction("succeeded", output="https://replicate.delivery/x/clip.mp4"))
    net.on("GET", "https://replicate.delivery/", Response(content=b"mp4", content_type="video/mp4"))
    visual = ReplicateProvider(config, "video").generate(scene, tmp_path)
    body = net.to("api.replicate.com/v1/predictions")[0]["json"]
    assert body["version"] == "someone/animator:abc123def" and body["input"]["prompt"] == visual.prompt
    assert visual.kind == "video" and visual.path.name == "scene_03.mp4"


@pytest.mark.parametrize("status,reason", [("failed", "out of memory"), ("canceled", None)])
def test_replicate_failures_are_reported(net, replicate_token, scene, tmp_path, status, reason):
    net.on("POST", REP_OFFICIAL, prediction("processing"))
    net.on("GET", REP_GET, prediction(status, error=reason))
    with pytest.raises(VisualError, match=f"Replicate {status}: {reason or 'no reason given'}"):
        ReplicateProvider(settings(provider="replicate"), "image").generate(scene, tmp_path)


def test_replicate_refusals_are_explained(net, replicate_token, scene, tmp_path):
    net.on("POST", REP_OFFICIAL, Response(422, {"detail": "bad input"}))
    with pytest.raises(VisualError, match="refused the request \\(422\\)"):
        ReplicateProvider(settings(provider="replicate"), "image").generate(scene, tmp_path)


def test_replicate_without_a_token_is_unavailable(net, scene, tmp_path, monkeypatch):
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    provider = ReplicateProvider(settings(provider="replicate"), "image")
    assert provider.unavailable_reason() == "REPLICATE_API_TOKEN is not set"
    with pytest.raises(ProviderUnavailable):
        provider.generate(scene, tmp_path)
    assert net.calls == []


# ---- Pexels stock footage -----------------------------------------------------------------


def test_stock_footage_search_and_download(net, scene, tmp_path, monkeypatch):
    monkeypatch.setenv("PEXELS_API_KEY", "pexels-key")
    net.on("GET", "https://api.pexels.com/videos/search", Response(200, {"videos": [
        {"video_files": [{"file_type": "video/mp4", "width": 640, "link": "https://p/small.mp4"}]},
        {"video_files": [{"file_type": "video/mp4", "width": 1920, "link": "https://videos.pexels.com/big.mp4"}]},
    ]}))
    net.on("GET", "https://videos.pexels.com/", Response(content=b"clip", content_type="video/mp4"))
    visual = StockProvider(PipelineSettings()).generate(scene, tmp_path)
    assert (visual.kind, visual.provider, visual.path.name, visual.prompt) == ("video", "stock", "scene_03.mp4", "robot wave")
    search = net.to("pexels.com/videos/search")[0]
    assert search["headers"]["Authorization"] == "pexels-key" and search["params"]["query"] == "robot wave"


def test_stock_with_no_matching_clip_or_keywords_is_an_error(net, scene, tmp_path, monkeypatch):
    monkeypatch.setenv("PEXELS_API_KEY", "pexels-key")
    net.on("GET", "https://api.pexels.com/videos/search", Response(200, {"videos": []}))
    with pytest.raises(VisualError, match="no suitable clip"):
        StockProvider(PipelineSettings()).generate(scene, tmp_path)
    with pytest.raises(VisualError, match="no footage keywords"):
        StockProvider(PipelineSettings()).generate(scene.model_copy(update={"footage_keywords": []}), tmp_path)


def test_stock_without_a_key_is_unavailable(scene, tmp_path, monkeypatch):
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    assert StockProvider(settings(stock_source="pexels")).unavailable_reason() == "PEXELS_API_KEY is not set"


# ---- the generator: fallbacks, cap, resume -------------------------------------------------

import logging  # noqa: E402

from content_creater_flow.media.visuals import generate as gen  # noqa: E402
from content_creater_flow.media.visuals import manifest  # noqa: E402
from content_creater_flow.media.visuals.types import Visual  # noqa: E402
from content_creater_flow.models import Storyboard  # noqa: E402


class FakeProvider:
    def __init__(self, name="fal", kind="image", unavailable=None, fail=()):
        self.name, self.kind, self._unavailable, self.fail = name, kind, unavailable, set(fail)
        self.made: list[int] = []

    def unavailable_reason(self):
        return self._unavailable

    def generate(self, scene, dest_dir):
        if scene.number in self.fail:
            raise VisualError("boom")
        self.made.append(scene.number)
        path = dest_dir / f"scene_{scene.number:02d}.png"
        path.write_bytes(b"x")
        return Visual(scene.number, self.kind, path, self.name, "m", "p", None)


def board(count=4) -> Storyboard:
    return Storyboard(scenes=[
        Scene(number=i, narration="n", visual_direction="v", duration_seconds=2, footage_keywords=["k"])
        for i in range(1, count + 1)
    ])


@pytest.fixture
def providers(monkeypatch):
    """Primary (fal) and fallback (stock) fakes wired into the generator."""
    box = type("Box", (), {})()
    box.primary, box.stock = FakeProvider("fal"), FakeProvider("stock", "video")
    monkeypatch.setattr(gen, "build_provider", lambda mode, s: box.stock if mode == "stock" else box.primary)
    monkeypatch.setattr(gen, "StockProvider", lambda s: box.stock)
    return box


def test_every_scene_gets_an_ai_visual(providers, tmp_path):
    result = gen.generate_visuals(board(), tmp_path, settings(), "ai_image")
    assert sorted(result) == [1, 2, 3, 4] and {v.provider for v in result.values()} == {"fal"}
    assert sorted(manifest.load_all(tmp_path)) == [1, 2, 3, 4]


def test_a_failed_scene_falls_back_to_stock(providers, tmp_path):
    providers.primary.fail = {2}
    result = gen.generate_visuals(board(), tmp_path, settings(), "ai_image")
    assert result[2].provider == "stock" and "fal failed (boom)" in result[2].note
    assert result[1].provider == "fal" and result[1].note is None


def test_fallback_plain_uses_a_plain_background(providers, tmp_path):
    providers.primary.fail = {1}
    result = gen.generate_visuals(board(2), tmp_path, settings(fallback="plain"), "ai_image")
    assert result[1].provider == "plain" and result[1].path is None and providers.stock.made == []


def test_fallback_fail_stops_the_job_on_the_first_error(providers, tmp_path):
    providers.primary.fail = {2}
    with pytest.raises(VisualError, match="boom"):
        gen.generate_visuals(board(), tmp_path, settings(fallback="fail"), "ai_image")


def test_fallback_that_also_fails_ends_on_a_plain_background(providers, tmp_path):
    providers.primary.fail, providers.stock.fail = {1}, {1}
    note = gen.generate_visuals(board(1), tmp_path, settings(), "ai_image")[1].note
    assert "fal failed" in note and "stock fallback failed" in note and "plain background" in note


def test_the_ai_cap_sends_the_rest_to_the_fallback(providers, tmp_path):
    result = gen.generate_visuals(board(5), tmp_path, settings(max_ai_scenes=2), "ai_image")
    assert sorted(providers.primary.made) == [1, 2]
    assert [result[n].provider for n in (3, 4, 5)] == ["stock"] * 3
    assert "AI limit of 2 scenes" in result[3].note


def test_a_missing_key_uses_the_fallback_for_every_scene_and_warns(providers, tmp_path, caplog):
    providers.primary._unavailable = "FAL_KEY is not set"
    with caplog.at_level(logging.WARNING):
        result = gen.generate_visuals(board(3), tmp_path, settings(), "ai_image")
    assert providers.primary.made == [] and {v.provider for v in result.values()} == {"stock"}
    assert any("FAL_KEY is not set" in r.message and r.levelno == logging.WARNING for r in caplog.records)


def test_a_missing_key_with_fallback_fail_stops_before_any_work(providers, tmp_path):
    providers.primary._unavailable = "FAL_KEY is not set"
    with pytest.raises(ProviderUnavailable, match="FAL_KEY"):
        gen.generate_visuals(board(), tmp_path, settings(fallback="fail"), "ai_image")


def test_unavailable_fallback_goes_straight_to_plain(providers, tmp_path):
    providers.primary.fail = {1}
    providers.stock._unavailable = "PEXELS_API_KEY is not set"
    assert gen.generate_visuals(board(1), tmp_path, settings(), "ai_image")[1].provider == "plain"


def test_resume_reuses_what_was_already_paid_for(providers, tmp_path):
    providers.primary.fail = {3}
    gen.generate_visuals(board(), tmp_path, settings(), "ai_image")  # scene 3 fell back
    providers.primary.made.clear()
    providers.primary.fail = set()
    result = gen.generate_visuals(board(), tmp_path, settings(), "ai_image")
    assert providers.primary.made == [3]  # only the one that fell back is retried
    assert {v.provider for v in result.values()} == {"fal"}


def test_reused_scenes_count_against_the_cap(providers, tmp_path):
    gen.generate_visuals(board(2), tmp_path, settings(max_ai_scenes=3), "ai_image")
    providers.primary.made.clear()
    result = gen.generate_visuals(board(5), tmp_path, settings(max_ai_scenes=3), "ai_image")
    assert providers.primary.made == [3] and result[4].provider == "stock"


def test_a_deleted_file_is_regenerated(providers, tmp_path):
    gen.generate_visuals(board(2), tmp_path, settings(), "ai_image")
    (tmp_path / "scene_01.png").unlink()
    providers.primary.made.clear()
    gen.generate_visuals(board(2), tmp_path, settings(), "ai_image")
    assert providers.primary.made == [1]


def test_plain_mode_makes_nothing(providers, tmp_path):
    assert gen.generate_visuals(board(), tmp_path, settings(), "plain") == {}
    assert providers.primary.made == [] and providers.stock.made == []


def test_progress_is_reported_per_scene(providers, tmp_path):
    seen = []
    gen.generate_visuals(board(3), tmp_path, settings(concurrency=1), "ai_image", on_scene=lambda d, t, v: seen.append((d, t)))
    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_log_lines_from_worker_threads_keep_the_job_id(providers, tmp_path):
    from content_creater_flow.logs import current_job_id, job_context

    seen = []

    class Spy(FakeProvider):
        def generate(self, scene, dest_dir):
            seen.append(current_job_id())
            return super().generate(scene, dest_dir)

    providers.primary = Spy("fal")
    with job_context("job123"):
        gen.generate_visuals(board(3), tmp_path, settings(), "ai_image")
    assert seen == ["job123"] * 3


def test_stock_mode_without_a_key_is_quiet(providers, tmp_path, caplog):
    providers.stock._unavailable = "PEXELS_API_KEY is not set"
    with caplog.at_level(logging.WARNING):
        result = gen.generate_visuals(board(2), tmp_path, settings(), "stock")
    assert {v.provider for v in result.values()} == {"plain"} and not caplog.records


def test_secrets_are_redacted_from_logs():
    from content_creater_flow.logs import setup

    assert {"FAL_KEY", "REPLICATE_API_TOKEN"} <= set(setup._SECRET_ENV)


# ---- Pixabay stock footage ------------------------------------------------------------------

PIXABAY = "https://pixabay.com/api/videos/"


def pixabay_hit(**sizes) -> dict:
    return {"videos": {name: {"url": f"https://cdn.pixabay.com/{name}.mp4", "width": w, "height": h}
                       for name, (w, h) in sizes.items()}}


@pytest.fixture
def only_pixabay(monkeypatch):
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.setenv("PIXABAY_API_KEY", "pix-secret")


def test_pixabay_search_and_download(net, only_pixabay, scene, tmp_path):
    net.on("GET", PIXABAY, Response(200, {"hits": [pixabay_hit(large=(3840, 2160), medium=(1920, 1080), small=(1280, 720))]}))
    net.on("GET", "https://cdn.pixabay.com/", Response(content=b"clip", content_type="video/mp4"))
    visual = StockProvider(PipelineSettings()).generate(scene, tmp_path)
    assert (visual.kind, visual.provider, visual.model, visual.path.name) == ("video", "stock", "pixabay", "scene_03.mp4")
    search = net.to("pixabay.com/api/videos")[0]
    assert search["params"]["q"] == "robot wave" and search["params"]["key"] == "pix-secret"
    assert net.to("cdn.pixabay.com")[0]["url"].endswith("/medium.mp4")  # 1920 wide beats 4K


def test_pixabay_takes_the_smallest_file_that_is_at_least_hd(net, only_pixabay, scene, tmp_path):
    net.on("GET", PIXABAY, Response(200, {"hits": [pixabay_hit(large=(3840, 2160), medium=(2560, 1440), small=(960, 540))]}))
    net.on("GET", "https://cdn.pixabay.com/", Response(content=b"c", content_type="video/mp4"))
    StockProvider(PipelineSettings()).generate(scene, tmp_path)
    assert net.to("cdn.pixabay.com")[0]["url"].endswith("/medium.mp4")


def test_pixabay_skips_portrait_and_tiny_files_and_reports_no_match(net, only_pixabay, scene, tmp_path):
    net.on("GET", PIXABAY, Response(200, {"hits": [pixabay_hit(large=(1080, 1920), small=(640, 360)), {"videos": {}}]}))
    with pytest.raises(VisualError, match="Pixabay had no suitable clip"):
        StockProvider(PipelineSettings()).generate(scene, tmp_path)


def test_pixabay_errors_are_reported(net, only_pixabay, scene, tmp_path):
    net.on("GET", PIXABAY, Response(400, {}))
    with pytest.raises(VisualError, match="Pixabay answered 400"):
        StockProvider(PipelineSettings()).generate(scene, tmp_path)


def test_auto_prefers_pexels_when_both_keys_are_set(monkeypatch):
    monkeypatch.setenv("PEXELS_API_KEY", "a")
    monkeypatch.setenv("PIXABAY_API_KEY", "b")
    assert StockProvider(PipelineSettings())._chosen() == "pexels"
    assert StockProvider(settings(stock_source="pixabay"))._chosen() == "pixabay"


def test_an_explicit_source_needs_its_own_key(monkeypatch):
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.setenv("PIXABAY_API_KEY", "b")
    assert StockProvider(settings(stock_source="pexels")).unavailable_reason() == "PEXELS_API_KEY is not set"
    assert StockProvider(PipelineSettings()).unavailable_reason() is None  # auto finds Pixabay


def test_stock_without_any_key_names_both(monkeypatch):
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    assert StockProvider(PipelineSettings()).unavailable_reason() == "neither PEXELS_API_KEY nor PIXABAY_API_KEY is set"


def test_a_key_in_a_url_never_ends_up_in_error_messages(monkeypatch, scene, tmp_path):
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.setenv("PIXABAY_API_KEY", "pix-secret")

    def boom(*a, **k):
        raise http.requests.ConnectionError("HTTPSConnectionPool: /api/videos/?key=pix-secret&q=robot failed")

    monkeypatch.setattr(http.requests, "request", boom)
    monkeypatch.setattr(http, "sleep", lambda s: None)
    with pytest.raises(VisualError) as caught:
        StockProvider(PipelineSettings()).generate(scene, tmp_path)
    assert "pix-secret" not in str(caught.value) and "key=***" in str(caught.value)


def test_plain_is_the_default_visuals_mode():
    assert PipelineSettings().visuals.default == "plain"
