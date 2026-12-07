"""Routes: /jobs: create, list and follow jobs, their gates (approve, reject, finish), stop, resume and files."""

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from content_creater_backend.jobs import JobRequest, service

jobs_router = APIRouter(prefix="/jobs", tags=["jobs"])


@jobs_router.post("", status_code=202)
def create_job(request: JobRequest) -> dict:
    return service.create_job(request)


@jobs_router.get("")
def list_jobs() -> list[dict]:
    return service.list_jobs()


@jobs_router.get("/{job_id}")
def get_job(job_id: str) -> dict:
    return service.get_job(job_id)


@jobs_router.get("/{job_id}/logs")
def get_logs(
    job_id: str,
    offset: int = Query(0, ge=0, description="Byte position to continue from (a previous next_offset)"),
    tail: int | None = Query(None, ge=1, le=5000, description="Return only the last N lines"),
) -> dict:
    """The job's log. Poll with the returned `next_offset` to follow a running job."""
    return service.read_logs(job_id, offset, tail)


@jobs_router.post("/{job_id}/approve")
def approve_job(job_id: str) -> dict:
    return service.approve_job(job_id)


@jobs_router.post("/{job_id}/reject")
def reject_job(job_id: str) -> dict:
    return service.reject_job(job_id)


@jobs_router.post("/{job_id}/finish")
def finish_job(job_id: str) -> dict:
    """At the audio review, stop with just the audio: the video is skipped and the job completes."""
    return service.finish_job(job_id)


@jobs_router.post("/{job_id}/stop")
def stop_job(job_id: str) -> dict:
    """Stop a queued, running or waiting job. A running one finishes its current step or scene first
    (`stopping` is true meanwhile); what it already finished is kept and it can be resumed."""
    return service.stop_job(job_id)


@jobs_router.post("/{job_id}/resume")
def resume_job(job_id: str) -> dict:
    """Continue a failed job from the step that failed; finished steps are not repeated."""
    return service.resume_job(job_id)


@jobs_router.get("/{job_id}/files/{file_path:path}")
def download_file(job_id: str, file_path: str) -> FileResponse:
    target = service.resolve_file(job_id, file_path)
    if target is None:
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(target)
