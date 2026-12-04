"""Visuals through the whole job: the option, the planned step, resume, and a real ffmpeg render."""

import subprocess

import pytest
from PIL import Image

from content_creater_flow.media.video import assemble
from content_creater_flow.media.visuals import generate as gen
from content_creater_flow.media.visuals.types import Visual, VisualError
from content_creater_flow.models import Scene
from content_creater_flow.config.pipeline import VideoSettings
from content_creater_flow.services.progress import plan_steps


class Maker:
    name = "fal"

    def __init__(self):
        self.fail = False
        self.made = 0

    def unavailable_reason(self):
        return None

    def generate(self, scene, dest):
        if self.fail:
            raise VisualError("fal down")
        self.made += 1
        path = dest / f"scene_{scene.number:02d}.png"
        path.write_bytes(b"x")
        return Visual(scene.number, "image", path, "fal", "m", "p", None)


@pytest.fixture
def maker(monkeypatch):
    m = Maker()
    monkeypatch.setattr(gen, "build_provider", lambda mode, s: m)
    monkeypatch.setattr(gen, "_fallback_provider", lambda s: None)
    return m


def steps(job):
    return {s["key"]: s["status"] for s in job["steps"]}


def test_ai_modes_plan_a_visuals_step_before_the_video():
    assert plan_steps(True, True, False, False, "ai_image")[-2:] == ["visuals", "video"]
    assert "visuals" in plan_steps(True, True, True, True, "ai_video")
    for mode in ("stock", "plain"):
        assert "visuals" not in plan_steps(True, True, True, True, mode)
    assert "visuals" not in plan_steps(True, False, False, False, "ai_image")  # no video, no visuals


def test_a_job_with_ai_images(client, wait_for, fakes, maker):
    job_id = client.post("/jobs", json={"topic": "Topic", "visuals": "ai_image"}).json()["id"]
    job = wait_for(job_id, "completed", "failed")
    assert job["status"] == "completed" and steps(job)["visuals"] == "done"
    assert set(fakes.rendered_visuals) == {1} and fakes.rendered_visuals[1].provider == "fal"
    assert "visuals/manifest.json" in job["files"]


def test_the_default_comes_from_pipeline_yaml_and_stock_has_no_step(client, wait_for, fakes):
    job = client.post("/jobs", json={"topic": "Topic"}).json()
    assert "visuals" not in steps(job)
    wait_for(job["id"], "completed", "failed")


def test_an_invalid_option_is_rejected(client):
    assert client.post("/jobs", json={"topic": "Topic", "visuals": "dalle"}).status_code == 422


def test_a_visuals_failure_ends_on_a_plain_background_without_redoing_the_voice(client, wait_for, fakes, maker):
    from content_creater_flow.config.pipeline import PipelineSettings

    maker.fail = True
    job_id = client.post("/jobs", json={"topic": "Topic", "visuals": "ai_image"}).json()["id"]
    # fallback is stock by default; with no usable fallback the scene ends plain, so the job completes.
    job = wait_for(job_id, "completed", "failed")
    assert job["status"] == "completed"
    assert fakes.rendered_visuals[1].provider == "plain"
    assert len(fakes.synth_calls) == 1


def test_no_pipeline_file_visuals_option_is_validated_in_settings():
    from content_creater_flow.config.pipeline import PipelineSettings

    with pytest.raises(Exception):
        PipelineSettings.model_validate({"visuals": {"default": "magic"}})


def test_the_pipeline_overview_has_a_visuals_node(client):
    nodes = [n for n in client.get("/pipeline").json()["services"] if n["id"] == "visuals"] \
        if "services" in client.get("/pipeline").json() else []
    assert nodes or "visuals" in client.get("/pipeline").text


# ---- a real ffmpeg render of a picture ------------------------------------------------------


def test_a_picture_scene_renders_with_the_slow_zoom(tmp_path):
    picture = tmp_path / "scene_01.png"
    Image.new("RGB", (320, 180), (200, 30, 30)).save(picture)
    cfg = VideoSettings(width=320, height=180, fps=10)
    scene = Scene(number=1, narration="n", visual_direction="v", duration_seconds=1, on_screen_text="Hi")
    out = assemble.render_scene(
        scene, None, tmp_path, tmp_path / "s.mp4", cfg,
        visual=Visual(1, "image", picture, "fal", None, None, None),
    )
    probe = subprocess.run([assemble.FFMPEG, "-i", str(out)], capture_output=True, text=True).stderr
    assert "320x180" in probe and "Duration: 00:00:0" in probe
