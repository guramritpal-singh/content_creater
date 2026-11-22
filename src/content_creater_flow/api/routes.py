from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from content_creater_flow.brief import assistant
from content_creater_flow.brief.models import ChatRequest, ChatResponse
from content_creater_flow.crews.content_crew.describe import describe
from content_creater_flow.jobs import JobRequest, service

# Public: no API key needed.
health_router = APIRouter()

# Protected: the pipeline: its agents, tasks and how work flows between steps.
pipeline_router = APIRouter(prefix="/pipeline", tags=["pipeline"])

# Protected: the chat that builds a job request.
brief_router = APIRouter(prefix="/brief", tags=["brief"])

# Protected: app.py attaches the API-key dependency when including this router.
jobs_router = APIRouter(prefix="/jobs", tags=["jobs"])


@health_router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@pipeline_router.get("")
def get_pipeline() -> dict:
    """The pipeline: agents, their tasks and every step in order, read from the crew's config files."""
    return describe()


@brief_router.post("/chat")
def chat(request: ChatRequest) -> ChatResponse:
    """One turn of the brief conversation. Send the whole chat and the current brief each time."""
    try:
        return assistant.chat(request)
    except Exception as exc:  # noqa: BLE001 - the LLM backend can fail in many ways
        raise HTTPException(
            status_code=502, detail=f"The assistant could not answer: {type(exc).__name__}: {exc}"
        ) from exc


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
