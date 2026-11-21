"""Regression: listing jobs while a worker rewrites job.json must never see a torn file."""

import threading

from content_creater_flow.api import jobs
from content_creater_flow.services.progress import Progress


def test_readers_never_see_partial_job_json(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "JOBS_DIR", tmp_path)
    (tmp_path / "abc").mkdir()
    job = {"id": "abc", "status": "running", "created_at": "2026-01-01", "request": {}, "pad": "x" * 5000}
    jobs.write_job(job)

    stop = threading.Event()
    errors: list[Exception] = []

    def writer():
        i = 0
        while not stop.is_set():
            jobs.write_job({**job, "status": "running", "n": i})
            i += 1

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        for _ in range(400):
            try:
                assert jobs.list_jobs()[0]["id"] == "abc"
                assert jobs.read_job("abc")["id"] == "abc"
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
    finally:
        stop.set()
        thread.join()

    assert errors == []


def test_progress_reads_are_never_empty_during_updates(tmp_path):
    progress = Progress.create(tmp_path, ["research", "script", "video"])
    stop = threading.Event()

    def writer():
        while not stop.is_set():
            progress.start("research", "a")
            progress.done("research")

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        for _ in range(400):
            assert len(progress.read()) == 3
    finally:
        stop.set()
        thread.join()
