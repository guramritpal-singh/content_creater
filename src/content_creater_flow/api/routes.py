from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from content_creater_flow.api import jobs
from content_creater_flow.api.schemas import JobRequest

# Public: no API key needed.
health_router = APIRouter()

# Protected: app.py attaches the API-key dependency when including this router.
jobs_router = APIRouter(prefix="/jobs", tags=["jobs"])


@health_router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@jobs_router.post("", status_code=202)
def create_job(request: JobRequest) -> dict:
    return jobs.create_job(request)


@jobs_router.get("")
def list_jobs() -> list[dict]:
    return jobs.list_jobs()


@jobs_router.get("/{job_id}")
def get_job(job_id: str) -> dict:
    return jobs.get_job(job_id)


@jobs_router.post("/{job_id}/approve")
def approve_job(job_id: str) -> dict:
    return jobs.approve_job(job_id)


@jobs_router.post("/{job_id}/reject")
def reject_job(job_id: str) -> dict:
    return jobs.reject_job(job_id)


@jobs_router.get("/{job_id}/files/{file_path:path}")
def download_file(job_id: str, file_path: str) -> FileResponse:
    target = jobs.resolve_file(job_id, file_path)
    if target is None:
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(target)
