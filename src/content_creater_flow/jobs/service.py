"""Job lifecycle: create, run, approve, reject, resume. Independent of HTTP and the CLI.

State lives in the database (see persistence/). Generated files live in <JOBS_DIR>/<id>/.
"""

import os
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from content_creater_flow.flows import ContentFlow
from content_creater_flow.jobs.models import JobRequest
from content_creater_flow.persistence import repository
from content_creater_flow.persistence.schema import jobs as jobs_table
from content_creater_flow.services.progress import Progress, labelled_steps, plan_steps

JOBS_DIR = Path(os.getenv("JOBS_DIR", "output/jobs")).resolve()
EXECUTOR = ThreadPoolExecutor(max_workers=int(os.getenv("MAX_CONCURRENT_JOBS", "1")))


class JobNotFound(Exception):
    """No job (or file) with that id exists."""


class InvalidJobState(Exception):
    """The requested transition is not allowed from the job's current status."""


def job_dir(job_id: str) -> Path:
    if not job_id.isalnum():
        raise JobNotFound(job_id)
    return JOBS_DIR / job_id


def _require(job_id: str) -> dict:
    job = repository.get_job(job_id) if job_id.isalnum() else None
    if job is None:
        raise JobNotFound(job_id)
    return job


def needs_approval(request: dict) -> bool:
    return bool(
        request.get("require_approval")
        and (request.get("voiceover") or request.get("make_video"))
    )


def _resume_from(steps: list[dict]) -> str | None:
    """Key of the first step a resume would run."""
    return next((s["key"] for s in steps if s["status"] not in ("done", "skipped")), None)


def list_files(job_id: str) -> list[str]:
    root = job_dir(job_id)
    if not root.exists():
        return []
    return sorted(
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file()
        and p.suffix != ".part"
        and not p.name.endswith(".part.mp4")
        and "work" not in p.relative_to(root).parts
    )


def resolve_file(job_id: str, file_path: str) -> Path | None:
    """Safe path to a downloadable output file, or None if it is missing or off limits."""
    root = job_dir(job_id).resolve()
    target = (root / file_path).resolve()
    if root not in target.parents or not target.is_file() or "work" in target.relative_to(root).parts:
        return None
    return target


def list_jobs() -> list[dict]:
    return repository.list_jobs()


def get_job(job_id: str) -> dict:
    """The job plus its steps, output files and whether it can be resumed."""
    job = _require(job_id)
    steps = repository.get_steps(job_id)
    job["steps"] = steps
    job["files"] = list_files(job_id)
    job["resumable"] = job["status"] == "failed"
    job["resume_from"] = _resume_from(steps) if job["status"] == "failed" else None
    return job


def create_job(request: JobRequest, start: bool = True) -> dict:
    job_id = uuid.uuid4().hex[:12]
    steps = labelled_steps(
        plan_steps(request.voiceover, request.make_video, request.require_approval)
    )
    repository.create_job(job_id, request.model_dump(), steps)
    job_dir(job_id).mkdir(parents=True, exist_ok=True)
    if start:
        EXECUTOR.submit(run_job, job_id)
    return get_job(job_id)


def approve_job(job_id: str) -> dict:
    """Approve a draft; voiceover and video then run in the background."""
    _require(job_id)
    if not repository.transition(job_id, {"awaiting_approval"}, "queued"):
        raise InvalidJobState(f"Job is {_require(job_id)['status']}, not awaiting_approval")
    Progress(job_id).done("review", "Approved")
    EXECUTOR.submit(run_job, job_id)
    return get_job(job_id)


def reject_job(job_id: str) -> dict:
    """Reject a draft; no voiceover or video credits are spent."""
    _require(job_id)
    if not repository.transition(
        job_id, {"awaiting_approval"}, "rejected", finished_at=repository.utcnow()
    ):
        raise InvalidJobState(f"Job is {_require(job_id)['status']}, not awaiting_approval")
    progress = Progress(job_id)
    progress.done("review", "Rejected")
    progress.skip_pending("Skipped because the draft was rejected")
    return get_job(job_id)


def resume_job(job_id: str, start: bool = True) -> dict:
    """Continue a failed job from its first unfinished step; finished steps are not repeated."""
    _require(job_id)
    if not repository.transition(
        job_id,
        {"failed"},
        "queued",
        error=None,
        finished_at=None,
        resume_count=jobs_table.c.resume_count + 1,
    ):
        raise InvalidJobState(f"Job is {_require(job_id)['status']}, only failed jobs can be resumed")
    repository.reset_unfinished_steps(job_id)
    if start:
        EXECUTOR.submit(run_job, job_id)
    return get_job(job_id)


def mark_interrupted_jobs() -> int:
    """Jobs waiting for approval survive restarts; anything mid-run does not (it can be resumed)."""
    return repository.mark_interrupted("Server restarted before the job finished")


def run_job(job_id: str) -> None:
    """Run (or continue) a job's workflow. Safe to call again: finished steps are skipped."""
    job = repository.get_job(job_id)
    if job is None:
        return
    repository.mark_running(job_id)
    try:
        payload = {**job["request"], "job_id": job_id, "output_dir": str(job_dir(job_id))}
        ContentFlow().kickoff({"crewai_trigger_payload": payload})

        progress = Progress(job_id)
        if needs_approval(job["request"]) and not progress.is_done("review"):
            if repository.get_artifact(job_id, "storyboard") is None:
                raise RuntimeError("No storyboard was generated, so there is nothing to approve")
            progress.start("review")
            repository.update_job(job_id, status="awaiting_approval", error=None)
        else:
            repository.update_job(
                job_id, status="completed", error=None, finished_at=repository.utcnow()
            )
    except Exception as exc:  # noqa: BLE001 - report any failure on the job
        traceback.print_exc()
        message = f"{type(exc).__name__}: {exc}"
        Progress(job_id).fail_running(message)
        repository.update_job(
            job_id, status="failed", error=message, finished_at=repository.utcnow()
        )
