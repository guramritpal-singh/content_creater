import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from content_creater_flow.api.app import create_app
from content_creater_flow.crews.content_crew.content_crew import ContentCrew
from content_creater_flow.flows import content_flow
from content_creater_flow.jobs import service
from content_creater_flow.models import Scene, Storyboard
from content_creater_flow.persistence import engine

STORYBOARD = Storyboard(
    scenes=[Scene(number=1, narration="n", visual_direction="v", duration_seconds=3)]
)


class Fakes:
    """Stands in for the LLM crew and for voiceover/video, and records what ran.

    The real ContentFlow, job service and database all run; only the paid calls are faked.
    Set `fail_steps` / `fail_produce` to make them raise, and clear them to let a resume succeed.
    """

    def __init__(self) -> None:
        self.crew_calls: list[str] = []
        self.crew_inputs: dict[str, dict] = {}
        self.produce_calls = 0
        self.fail_steps: set[str] = set()
        self.fail_produce = False
        self.no_storyboard = False

    def run_step(self, step: str, inputs: dict):
        self.crew_calls.append(step)
        self.crew_inputs[step] = dict(inputs)
        if step in self.fail_steps:
            raise ValueError(f"{step} failed")
        if step == "storyboard":
            return SimpleNamespace(raw="", pydantic=None if self.no_storyboard else STORYBOARD)
        return SimpleNamespace(raw=f"{step} output for {inputs['topic']}", pydantic=None)

    def produce(self, out, storyboard, voiceover, make_video, progress):
        self.produce_calls += 1
        if voiceover and not progress.is_done("voiceover"):
            progress.start("voiceover")
            if self.fail_produce:
                raise RuntimeError("elevenlabs down")
            (out / "audio").mkdir(exist_ok=True)
            (out / "audio" / "narration.mp3").write_bytes(b"x")
            progress.done("voiceover")
        if make_video and not progress.is_done("video"):
            progress.start("video")
            (out / "video").mkdir(exist_ok=True)
            (out / "video" / "final.mp4").write_bytes(b"x")
            progress.done("video")


@pytest.fixture
def fakes(monkeypatch) -> Fakes:
    fake = Fakes()
    monkeypatch.setattr(ContentCrew, "run_step", fake.run_step)
    monkeypatch.setattr(content_flow, "produce", fake.produce)
    return fake


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    """A fresh SQLite database and jobs folder per test."""
    monkeypatch.setattr(service, "JOBS_DIR", tmp_path / "jobs")
    monkeypatch.delenv("API_KEY", raising=False)
    engine.configure(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    yield tmp_path / "test.db"
    engine.get_engine().dispose()


@pytest.fixture
def client(fakes):
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def wait_for(client):
    def _wait(job_id: str, *statuses: str) -> dict:
        job = {}
        for _ in range(200):
            job = client.get(f"/jobs/{job_id}").json()
            if job["status"] in statuses:
                return job
            time.sleep(0.05)
        raise AssertionError(f"job stayed {job.get('status')}, wanted {statuses}")

    return _wait
