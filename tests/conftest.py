import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from content_creater_flow.api import jobs
from content_creater_flow.api.app import create_app
from content_creater_flow.models import Scene, Storyboard
from content_creater_flow.services.progress import Progress

STORYBOARD = Storyboard(
    scenes=[Scene(number=1, narration="n", visual_direction="v", duration_seconds=3)]
)


class FakeFlow:
    """Stands in for ContentFlow: no LLM calls. Topics 'boom' and 'nosb' simulate failures."""

    def kickoff(self, inputs):
        payload = inputs["crewai_trigger_payload"]
        out = Path(payload["output_dir"])
        progress = Progress(out)
        if payload["topic"] == "boom":
            progress.start("research")
            raise ValueError("llm down")
        for key in ["research", "script", "storyboard", "packaging"]:
            progress.start(key)
            progress.done(key)
        (out / "script.md").write_text("script", encoding="utf-8")
        if payload["topic"] != "nosb":
            (out / "storyboard.json").write_text(STORYBOARD.model_dump_json(), encoding="utf-8")
        if not payload["require_approval"]:
            jobs.produce(out, STORYBOARD, payload["voiceover"], payload["make_video"], progress)


def fake_produce(out, storyboard, voiceover, make_video, progress):
    if voiceover:
        progress.start("voiceover")
        (out / "audio").mkdir(exist_ok=True)
        (out / "audio" / "narration.mp3").write_bytes(b"x")
        progress.done("voiceover")
    if make_video:
        progress.start("video")
        (out / "video").mkdir(exist_ok=True)
        (out / "video" / "final.mp4").write_bytes(b"x")
        progress.done("video")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "JOBS_DIR", tmp_path)
    monkeypatch.setattr(jobs, "ContentFlow", FakeFlow)
    monkeypatch.setattr(jobs, "produce", fake_produce)
    monkeypatch.delenv("API_KEY", raising=False)
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def wait_for(client):
    def _wait(job_id: str, *statuses: str) -> dict:
        job = {}
        for _ in range(100):
            job = client.get(f"/jobs/{job_id}").json()
            if job["status"] in statuses:
                return job
            time.sleep(0.05)
        raise AssertionError(f"job stayed {job.get('status')}, wanted {statuses}")

    return _wait
