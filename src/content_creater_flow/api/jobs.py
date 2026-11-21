"""Job store and runner: everything about jobs that is independent of HTTP.

Each job lives in <JOBS_DIR>/<id>/ with job.json (status, request, timestamps)
and progress.json (steps), next to the generated files.
"""

import json
import os
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from content_creater_flow.api.schemas import JobRequest
from content_creater_flow.flows import ContentFlow
from content_creater_flow.models import Storyboard
from content_creater_flow.services.fileutil import atomic_write_text, read_text_retry
from content_creater_flow.services.production import produce
from content_creater_flow.services.progress import Progress, plan_steps

JOBS_DIR = Path(os.getenv("JOBS_DIR", "output/jobs")).resolve()
EXECUTOR = ThreadPoolExecutor(max_workers=int(os.getenv("MAX_CONCURRENT_JOBS", "1")))
HIDDEN_FILES = {"job.json", "progress.json"}

_write_lock = threading.Lock()
_transition_lock = threading.Lock()


class JobNotFound(Exception):
    """No job (or file) with that id exists."""


class InvalidJobState(Exception):
    """The requested transition is not allowed from the job's current status."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def job_dir(job_id: str) -> Path:
    if not job_id.isalnum():
        raise JobNotFound(job_id)
    return JOBS_DIR / job_id


def read_job(job_id: str) -> dict:
    meta = job_dir(job_id) / "job.json"
    if not meta.exists():
        raise JobNotFound(job_id)
    return json.loads(read_text_retry(meta))


def write_job(job: dict) -> None:
    with _write_lock:
        atomic_write_text(JOBS_DIR / job["id"] / "job.json", json.dumps(job, indent=2))


def list_files(job_id: str) -> list[str]:
    root = job_dir(job_id)
    return sorted(
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file()
        and p.name not in HIDDEN_FILES
        and p.suffix != ".tmp"
        and "work" not in p.relative_to(root).parts
    )


def resolve_file(job_id: str, file_path: str) -> Path | None:
    """Safe path to a downloadable output file, or None if it is missing or off limits."""
    root = job_dir(job_id).resolve()
    target = (root / file_path).resolve()
    if root not in target.parents or not target.is_file() or target.name in HIDDEN_FILES:
        return None
    return target


def needs_approval(request: dict) -> bool:
    return bool(
        request.get("require_approval")
        and (request.get("voiceover") or request.get("make_video"))
    )


def list_jobs() -> list[dict]:
    if not JOBS_DIR.exists():
        return []
    jobs = [json.loads(read_text_retry(meta)) for meta in JOBS_DIR.glob("*/job.json")]
    return sorted(jobs, key=lambda j: j["created_at"], reverse=True)


def get_job(job_id: str) -> dict:
    """The job plus its step list and output files."""
    job = read_job(job_id)
    job["steps"] = Progress(job_dir(job_id)).read()
    job["files"] = list_files(job_id)
    return job


def create_job(request: JobRequest) -> dict:
    job_id = uuid.uuid4().hex[:12]
    out = JOBS_DIR / job_id
    out.mkdir(parents=True)
    Progress.create(
        out, plan_steps(request.voiceover, request.make_video, request.require_approval)
    )
    job = {
        "id": job_id,
        "status": "queued",
        "request": request.model_dump(),
        "created_at": now(),
        "started_at": None,
        "finished_at": None,
        "error": None,
    }
    write_job(job)
    EXECUTOR.submit(_run_job, job_id)
    return {**job, "steps": Progress(out).read()}


def approve_job(job_id: str) -> dict:
    """Approve a draft; voiceover and video then run in the background."""
    with _transition_lock:
        job = read_job(job_id)
        if job["status"] != "awaiting_approval":
            raise InvalidJobState(f"Job is {job['status']}, not awaiting_approval")
        job["status"] = "running"
        write_job(job)
    EXECUTOR.submit(_run_production, job_id)
    return get_job(job_id)


def reject_job(job_id: str) -> dict:
    """Reject a draft; no voiceover or video credits are spent."""
    with _transition_lock:
        job = read_job(job_id)
        if job["status"] != "awaiting_approval":
            raise InvalidJobState(f"Job is {job['status']}, not awaiting_approval")
        progress = Progress(job_dir(job_id))
        progress.done("review", "Rejected")
        progress.skip_pending("Skipped because the draft was rejected")
        job.update(status="rejected", finished_at=now())
        write_job(job)
    return get_job(job_id)


def mark_interrupted_jobs() -> None:
    """Jobs waiting for approval survive restarts; anything mid-run does not."""
    if not JOBS_DIR.exists():
        return
    for meta in JOBS_DIR.glob("*/job.json"):
        job = json.loads(read_text_retry(meta))
        if job.get("status") in ("queued", "running"):
            message = "Server restarted before the job finished"
            Progress(meta.parent).fail_running(message)
            job.update(status="failed", error=message, finished_at=now())
            atomic_write_text(meta, json.dumps(job, indent=2))


def _fail(job: dict, out: Path, exc: Exception) -> None:
    traceback.print_exc()
    message = f"{type(exc).__name__}: {exc}"
    Progress(out).fail_running(message)
    job.update(status="failed", error=message, finished_at=now())


def _run_job(job_id: str) -> None:
    """Phase 1: research, script, storyboard, packaging (and production if no approval)."""
    job = read_job(job_id)
    out = job_dir(job_id)
    job.update(status="running", started_at=now())
    write_job(job)
    try:
        payload = {**job["request"], "output_dir": str(out)}
        ContentFlow().kickoff({"crewai_trigger_payload": payload})
        if needs_approval(job["request"]):
            if not (out / "storyboard.json").exists():
                raise RuntimeError("No storyboard was generated, so there is nothing to approve")
            Progress(out).start("review")
            job.update(status="awaiting_approval", error=None)
        else:
            job.update(status="completed", error=None, finished_at=now())
    except Exception as exc:  # noqa: BLE001 - report any failure on the job
        _fail(job, out, exc)
    write_job(job)


def _run_production(job_id: str) -> None:
    """Phase 2, after approval: voiceover and video from the saved storyboard."""
    job = read_job(job_id)
    out = job_dir(job_id)
    progress = Progress(out)
    try:
        storyboard = Storyboard.model_validate_json(
            (out / "storyboard.json").read_text(encoding="utf-8")
        )
        progress.done("review", "Approved")
        request = job["request"]
        produce(out, storyboard, request["voiceover"], request["make_video"], progress)
        job.update(status="completed", error=None, finished_at=now())
    except Exception as exc:  # noqa: BLE001
        _fail(job, out, exc)
    write_job(job)
