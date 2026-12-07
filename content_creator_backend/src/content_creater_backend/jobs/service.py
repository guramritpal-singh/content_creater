"""Job lifecycle: create, run, approve, reject, finish with audio only, resume. Independent of HTTP and the CLI.

State lives in the database (see persistence/). Generated files live in <JOBS_DIR>/<id>/.
"""

import logging
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from content_creater_backend import paths
from content_creater_flow import logs
from content_creator_media import studio
from content_creator_media.config.pipeline import SettingsError, load_settings
from content_creator_media.models import Storyboard as MediaStoryboard
from content_creater_flow.flows import ContentFlow
from content_creater_backend.jobs.models import JobRequest
from content_creater_backend.persistence.repositories import artifacts as artifact_repo, jobs as job_repo, steps as step_repo
from content_creater_backend.persistence.repositories.common import utcnow
from content_creater_backend.persistence.schema import jobs as jobs_table
from content_creater_flow.runtime import cancel
from content_creater_backend.jobs.engine_runtime import DbProgress as Progress, db_runtime
from content_creater_backend.jobs.steps import GATES, labelled_steps, plan_steps

JOBS_DIR = paths.jobs_dir()
EXECUTOR = ThreadPoolExecutor(max_workers=int(os.getenv("MAX_CONCURRENT_JOBS", "1")))
log = logging.getLogger(__name__)


class JobNotFound(Exception):
    """No job (or file) with that id exists."""


class InvalidJobState(Exception):
    """The requested transition is not allowed from the job's current status."""


def job_dir(job_id: str) -> Path:
    if not job_id.isalnum():
        raise JobNotFound(job_id)
    return JOBS_DIR / job_id


logs.set_job_dir_resolver(job_dir)  # job.log files live in each job's folder


def _jlog(job_id: str) -> logging.LoggerAdapter:
    """Logger for API-side actions on a job, which run outside the job's own thread."""
    return logs.job_logger(job_id, __name__)


def _require(job_id: str) -> dict:
    job = job_repo.get_job(job_id) if job_id.isalnum() else None
    if job is None:
        raise JobNotFound(job_id)
    return job


def _waiting_gate(steps: list[dict]) -> str | None:
    """The approval step a job is currently paused at, if any: 'review' or 'audio_review'."""
    return next((s["key"] for s in steps if s["key"] in GATES and s["status"] == "running"), None)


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


def read_logs(job_id: str, offset: int = 0, tail: int | None = None) -> dict:
    """A job's log, in complete lines. Use `next_offset` to follow a running job."""
    _require(job_id)
    return {"job_id": job_id, **logs.read_log(job_dir(job_id) / logs.LOG_FILE_NAME, offset, tail)}


def list_jobs() -> list[dict]:
    return job_repo.list_jobs()


def get_job(job_id: str) -> dict:
    """The job plus its steps, output files and whether it can be resumed."""
    job = _require(job_id)
    steps = step_repo.get_steps(job_id)
    job["steps"] = steps
    job["files"] = list_files(job_id)
    job["awaiting_step"] = _waiting_gate(steps) if job["status"] == "awaiting_approval" else None
    resumable = job["status"] in ("failed", "cancelled")
    job["resumable"] = resumable
    job["resume_from"] = _resume_from(steps) if resumable else None
    # A stop has been asked for and the job is finishing the step or scene it is on.
    job["stopping"] = job["status"] in ("queued", "running") and cancel.requested(job_id)
    return job


def _resolve_visuals(requested: str) -> str:
    """"default" means whatever pipeline.yaml says; the job then keeps that choice for good."""
    if requested != "default":
        return requested
    try:
        return load_settings().visuals.default
    except SettingsError as exc:  # the job will fail clearly when it needs the settings
        log.warning("Using stock footage as the default: %s", exc)
        return "plain"


def create_job(request: JobRequest, start: bool = True) -> dict:
    job_id = uuid.uuid4().hex[:12]
    visuals = _resolve_visuals(request.visuals)
    model = request.visuals_model if visuals in ("ai_image", "ai_video") else None  # only AI visuals have one
    request = request.model_copy(update={"visuals": visuals, "visuals_model": model})
    steps = labelled_steps(
        plan_steps(
            request.voiceover,
            request.make_video,
            request.require_approval,
            request.require_video_approval,
            request.visuals,
        )
    )
    job_repo.create_job(job_id, request.model_dump(), steps)
    job_dir(job_id).mkdir(parents=True, exist_ok=True)
    _jlog(job_id).info(
        "Job created: topic=%r audience=%r length=%s min, voiceover=%s video=%s, draft approval=%s, "
        "audio approval=%s, visuals=%s (model %s), notes=%d chars; steps: %s",
        request.topic, request.audience, request.duration_minutes, request.voiceover,
        request.make_video, request.require_approval, request.require_video_approval,
        request.visuals, request.visuals_model or "pipeline default", len(request.notes), " > ".join(key for key, _ in steps),
    )
    if start:
        EXECUTOR.submit(run_job, job_id)
    return get_job(job_id)


def approve_job(job_id: str) -> dict:
    """Approve whatever the job is waiting on: the draft (voiceover and video then run) or the
    audio (the video then renders)."""
    _require(job_id)
    gate = _waiting_gate(step_repo.get_steps(job_id))
    if not job_repo.transition(job_id, {"awaiting_approval"}, "queued"):
        raise InvalidJobState(f"Job is {_require(job_id)['status']}, not awaiting_approval")
    Progress(job_id).done(gate or "review", "Approved")
    _jlog(job_id).info("Approved at the %s pause; continuing", gate or "review")
    EXECUTOR.submit(run_job, job_id)
    return get_job(job_id)


def reject_job(job_id: str) -> dict:
    """Reject a draft; no voiceover or video credits are spent."""
    _require(job_id)
    if _waiting_gate(step_repo.get_steps(job_id)) == "audio_review":
        raise InvalidJobState(
            "The audio is ready: approve to render the video, or finish with audio only"
        )
    if not job_repo.transition(
        job_id, {"awaiting_approval"}, "rejected", finished_at=utcnow()
    ):
        raise InvalidJobState(f"Job is {_require(job_id)['status']}, not awaiting_approval")
    progress = Progress(job_id)
    progress.done("review", "Rejected")
    progress.skip_pending("Skipped because the draft was rejected")
    _jlog(job_id).info("Draft rejected; the job stops here and nothing more is spent")
    return get_job(job_id)


def finish_job(job_id: str) -> dict:
    """At the audio review: keep the audio, skip the video and complete the job."""
    _require(job_id)
    if _waiting_gate(step_repo.get_steps(job_id)) != "audio_review":
        raise InvalidJobState(
            f"Job is {_require(job_id)['status']}, not waiting at the audio review"
        )
    if not job_repo.transition(
        job_id, {"awaiting_approval"}, "completed", error=None, finished_at=utcnow()
    ):
        raise InvalidJobState(f"Job is {_require(job_id)['status']}, not awaiting_approval")
    progress = Progress(job_id)
    progress.done("audio_review", "You chose audio only")
    progress.skip("video", "Skipped because you chose audio only")
    _jlog(job_id).info("Finished with audio only; the video step is skipped")
    return get_job(job_id)


def stop_job(job_id: str) -> dict:
    """Stop a job. One that is waiting (queued or at an approval) stops at once. One that is running
    stops at the next safe point, after the step or scene it is on; what it finished is kept, and it
    can be resumed."""
    for _ in range(2):  # a queued job may start running between looking and acting
        status = _require(job_id)["status"]
        if status in ("queued", "awaiting_approval"):
            if job_repo.transition(job_id, {status}, "cancelled", finished_at=utcnow()):
                step_repo.reset_unfinished_steps(job_id)
                _jlog(job_id).info("Stopped by request while %s", status.replace("_", " "))
                return get_job(job_id)
            continue
        if status == "running":
            cancel.request(job_id)
            _jlog(job_id).info("Stop requested; the job will stop after its current step or scene")
            return get_job(job_id)
        break
    raise InvalidJobState(
        f"Job is {_require(job_id)['status']}; only a queued, running or waiting job can be stopped"
    )


def resume_job(job_id: str, start: bool = True) -> dict:
    """Continue a failed or stopped job from its first unfinished step; finished steps are not repeated."""
    _require(job_id)
    cancel.clear(job_id)
    if not job_repo.transition(
        job_id,
        {"failed", "cancelled"},
        "queued",
        error=None,
        finished_at=None,
        resume_count=jobs_table.c.resume_count + 1,
    ):
        raise InvalidJobState(
            f"Job is {_require(job_id)['status']}, only failed or stopped jobs can be resumed"
        )
    step_repo.reset_unfinished_steps(job_id)
    resumed = get_job(job_id)
    _jlog(job_id).info(
        "Resume requested (resume #%s); continuing from step %s",
        resumed["resume_count"], _resume_from(resumed["steps"]),
    )
    if start:
        EXECUTOR.submit(run_job, job_id)
    return resumed


def mark_interrupted_jobs() -> int:
    """Jobs waiting for approval survive restarts; anything mid-run does not (it can be resumed)."""
    return job_repo.mark_interrupted("Server restarted before the job finished")


def _produce_media(request: dict, job_id: str) -> None:
    """The media app's part: voiceover, visuals and video, once the engine has written the draft and
    (if the job asks for it) the draft was approved."""
    voiceover, make_video = request["voiceover"], request["make_video"]
    if not (voiceover or make_video):
        return
    progress = Progress(job_id)
    if request["require_approval"] and not progress.is_done("review"):
        log.info("Draft is ready; waiting for your approval before voiceover and video")
        progress.start("review")  # run_job sees the waiting gate and pauses the job
        return
    saved = artifact_repo.get_artifact(job_id, "storyboard")
    if saved is None:
        log.warning("No storyboard, skipping voiceover and video")
        return
    studio.produce(
        job_dir(job_id), MediaStoryboard.model_validate_json(saved), voiceover, make_video, progress,
        request["visuals"], request.get("visuals_model"),  # jobs from before the model picker have none
    )


def run_job(job_id: str) -> None:
    """Run (or continue) a job's workflow. Safe to call again: finished steps are skipped."""
    job = job_repo.get_job(job_id)
    if job is None:
        return
    if not job_repo.mark_running(job_id):  # stopped while it was waiting its turn
        cancel.clear(job_id)
        return
    # Every log line from here on, in any module or thread the job uses, belongs to this job.
    with logs.job_context(job_id):
        started = time.monotonic()
        log.info("Job started (attempt %s)", job["resume_count"] + 1)
        try:
            payload = {**job["request"], "job_id": job_id, "output_dir": str(job_dir(job_id))}
            ContentFlow(runtime=db_runtime()).kickoff({"crewai_trigger_payload": payload})
            _produce_media(job["request"], job_id)

            gate = _waiting_gate(step_repo.get_steps(job_id))
            if gate:
                if gate == "review" and artifact_repo.get_artifact(job_id, "storyboard") is None:
                    raise RuntimeError("No storyboard was generated, so there is nothing to approve")
                job_repo.update_job(job_id, status="awaiting_approval", error=None)
                log.info("Paused for your approval at the %s step (%.1fs this run)", gate, time.monotonic() - started)
            else:
                job_repo.update_job(
                    job_id, status="completed", error=None, finished_at=utcnow()
                )
                log.info("Job completed (%.1fs this run)", time.monotonic() - started)
        except Exception as exc:  # noqa: BLE001 - report any failure on the job
            if cancel.requested(job_id):  # whatever surfaced, it is because the job was stopped
                step_repo.reset_unfinished_steps(job_id)  # the step it was on goes back to pending
                job_repo.update_job(
                    job_id, status="cancelled", error=None, finished_at=utcnow()
                )
                log.info("Job stopped by request after %.1fs; finished steps are kept", time.monotonic() - started)
                return
            message = f"{type(exc).__name__}: {exc}"
            log.exception("Job failed after %.1fs: %s", time.monotonic() - started, message)
            Progress(job_id).fail_running(message)
            job_repo.update_job(
                job_id, status="failed", error=message, finished_at=utcnow()
            )
        finally:
            cancel.clear(job_id)
