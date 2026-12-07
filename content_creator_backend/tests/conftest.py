import time

import pytest
from fastapi.testclient import TestClient

from content_creater_backend.auth import session as auth
from content_creater_backend.api.app import create_app
from content_creater_backend.jobs import service
from content_creator_media import studio as production  # noqa: F401
from content_creator_media.testing import MediaFakes, install_media_fakes
from content_creater_flow.testing import STORYBOARD, EngineFakes, install_fakes  # noqa: F401 - STORYBOARD is re-exported for the tests
from content_creater_backend.persistence import engine
from content_creater_backend.settings import pipeline_overrides

class Fakes(EngineFakes, MediaFakes):
    """Every paid call (agents, voice, ffmpeg) faked at once, with one object to inspect."""

    def __init__(self) -> None:
        EngineFakes.__init__(self)
        MediaFakes.__init__(self)


@pytest.fixture
def fakes(monkeypatch) -> Fakes:
    fake = Fakes()
    install_fakes(monkeypatch, fake)
    install_media_fakes(monkeypatch, fake)
    return fake


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    """A fresh SQLite database and jobs folder per test."""
    monkeypatch.setattr(service, "JOBS_DIR", tmp_path / "jobs")
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.setenv("AUTH_PASSWORD", "test-password")
    monkeypatch.setenv("AUTH_SECRET", "test-secret")  # not the real output/auth.key
    engine.configure(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    pipeline_overrides.install()
    yield tmp_path / "test.db"
    engine.get_engine().dispose()


def signed_in() -> dict:
    """The header a signed-in user's requests carry."""
    return {"Authorization": f"Bearer {auth.issue_token(auth._user())}"}


@pytest.fixture
def client(fakes):
    with TestClient(create_app(), headers=signed_in()) as test_client:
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
