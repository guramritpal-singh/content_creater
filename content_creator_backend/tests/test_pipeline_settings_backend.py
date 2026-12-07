"""Pipeline settings as the web backend uses them: a broken file stops a job, the overview reports it."""

from pathlib import Path

import pytest

from content_creater_backend.jobs import JobRequest, service
from content_creater_backend.pipeline.overview import describe
from content_creater_backend.jobs.engine_runtime import DbProgress as Progress
from content_creator_media.config.pipeline import SettingsError
from content_creator_media import studio as production
from content_creator_media.models import Scene, Storyboard


@pytest.fixture
def config(tmp_path, monkeypatch):
    """Write a pipeline.yaml to a temp file and point the app at it."""
    path = tmp_path / "pipeline.yaml"
    monkeypatch.setenv("PIPELINE_CONFIG", str(path))

    def write(text: str) -> Path:
        path.write_text(text, encoding="utf-8")
        return path

    return write


def test_a_broken_settings_file_fails_before_any_paid_call_and_names_the_step(config, monkeypatch, tmp_path):
    config("video:\n  fps: 500\n")
    monkeypatch.setattr(production, "synthesize", lambda *a, **k: pytest.fail("voiceover must not start"))
    job = service.create_job(JobRequest(topic="Settings test"), start=False)
    progress = Progress(job["id"])
    storyboard = Storyboard(scenes=[Scene(number=1, narration="n", visual_direction="v", duration_seconds=1)])

    with pytest.raises(SettingsError, match="video.fps"):
        production.produce(tmp_path, storyboard, True, True, progress)
    assert progress.status("voiceover") == "running"  # the job runner then marks it failed


def test_overview_reports_the_settings_file_and_survives_a_broken_one(config):
    config("video:\n  fps: 500\n")
    overview = describe()
    assert "video.fps" in overview["settings_error"]
    assert overview["config_files"]["pipeline"].endswith("pipeline.yaml")
    video_node = next(n for n in overview["pipeline"] if n["key"] == "video")
    assert video_node["settings"]["Output"] == "1920x1080, 30 fps"  # shows defaults, not a crash

    config("video:\n  fps: 24\n")
    overview = describe()
    assert overview["settings_error"] is None
    assert next(n for n in overview["pipeline"] if n["key"] == "video")["settings"]["Output"] == "1920x1080, 24 fps"
