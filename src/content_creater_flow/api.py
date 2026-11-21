import hmac
import json
import os
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

from content_creater_flow.main import ContentFlow  # noqa: E402
from content_creater_flow.models import Storyboard  # noqa: E402
from content_creater_flow.production import produce  # noqa: E402
from content_creater_flow.progress import Progress, plan_steps  # noqa: E402

JOBS_DIR = Path(os.getenv("JOBS_DIR", "output/jobs")).resolve()
EXECUTOR = ThreadPoolExecutor(max_workers=int(os.getenv("MAX_CONCURRENT_JOBS", "1")))
_write_lock = threading.Lock()
_transition_lock = threading.Lock()
HIDDEN_FILES = {"job.json", "progress.json"}


class JobRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=300)
    audience: str = "a general audience"
    duration_minutes: int = Field(default=5, ge=1, le=30)
    voiceover: bool = True
    make_video: bool = True
    require_approval: bool = False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _job_dir(job_id: str) -> Path:
    if not job_id.isalnum():
        raise HTTPException(status_code=404, detail="Job not found")
    return JOBS_DIR / job_id


def _read_job(job_id: str) -> dict:
    meta = _job_dir(job_id) / "job.json"
    if not meta.exists():
        raise HTTPException(status_code=404, detail="Job not found")
    return json.loads(meta.read_text(encoding="utf-8"))


def _write_job(job: dict) -> None:
    with _write_lock:
        (JOBS_DIR / job["id"] / "job.json").write_text(
            json.dumps(job, indent=2), encoding="utf-8"
        )


def _list_files(job_id: str) -> list[str]:
    root = _job_dir(job_id)
    return sorted(
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file()
        and p.name not in HIDDEN_FILES
        and p.suffix != ".tmp"
        and "work" not in p.relative_to(root).parts
    )


def _needs_approval(request: dict) -> bool:
    return bool(
        request.get("require_approval")
        and (request.get("voiceover") or request.get("make_video"))
    )


def _fail(job: dict, out: Path, exc: Exception) -> None:
    traceback.print_exc()
    message = f"{type(exc).__name__}: {exc}"
    Progress(out).fail_running(message)
    job.update(status="failed", error=message, finished_at=_now())


def _run_job(job_id: str) -> None:
    """Phase 1: research, script, storyboard, packaging (and production if no approval)."""
    job = _read_job(job_id)
    out = _job_dir(job_id)
    job.update(status="running", started_at=_now())
    _write_job(job)
    try:
        payload = {**job["request"], "output_dir": str(out)}
        ContentFlow().kickoff({"crewai_trigger_payload": payload})
        if _needs_approval(job["request"]):
            if not (out / "storyboard.json").exists():
                raise RuntimeError("No storyboard was generated, so there is nothing to approve")
            Progress(out).start("review")
            job.update(status="awaiting_approval", error=None)
        else:
            job.update(status="completed", error=None, finished_at=_now())
    except Exception as exc:  # noqa: BLE001 - report any failure on the job
        _fail(job, out, exc)
    _write_job(job)


def _run_production(job_id: str) -> None:
    """Phase 2, after approval: voiceover and video from the saved storyboard."""
    job = _read_job(job_id)
    out = _job_dir(job_id)
    progress = Progress(out)
    try:
        storyboard = Storyboard.model_validate_json(
            (out / "storyboard.json").read_text(encoding="utf-8")
        )
        progress.done("review", "Approved")
        request = job["request"]
        produce(out, storyboard, request["voiceover"], request["make_video"], progress)
        job.update(status="completed", error=None, finished_at=_now())
    except Exception as exc:  # noqa: BLE001
        _fail(job, out, exc)
    _write_job(job)


def _mark_interrupted_jobs() -> None:
    """Jobs waiting for approval survive restarts; anything mid-run does not."""
    if not JOBS_DIR.exists():
        return
    for meta in JOBS_DIR.glob("*/job.json"):
        job = json.loads(meta.read_text(encoding="utf-8"))
        if job.get("status") in ("queued", "running"):
            message = "Server restarted before the job finished"
            Progress(meta.parent).fail_running(message)
            job.update(status="failed", error=message, finished_at=_now())
            meta.write_text(json.dumps(job, indent=2), encoding="utf-8")


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = os.getenv("API_KEY")
    if not expected:
        return
    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")


app = FastAPI(title="YouTube Content Flow API")
_mark_interrupted_jobs()


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/jobs", status_code=202, dependencies=[Depends(require_api_key)])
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
        "created_at": _now(),
        "started_at": None,
        "finished_at": None,
        "error": None,
    }
    _write_job(job)
    EXECUTOR.submit(_run_job, job_id)
    return {**job, "steps": Progress(out).read()}


@app.get("/jobs", dependencies=[Depends(require_api_key)])
def list_jobs() -> list[dict]:
    if not JOBS_DIR.exists():
        return []
    jobs = [
        json.loads(meta.read_text(encoding="utf-8"))
        for meta in JOBS_DIR.glob("*/job.json")
    ]
    return sorted(jobs, key=lambda j: j["created_at"], reverse=True)


@app.get("/jobs/{job_id}", dependencies=[Depends(require_api_key)])
def get_job(job_id: str) -> dict:
    job = _read_job(job_id)
    job["steps"] = Progress(_job_dir(job_id)).read()
    job["files"] = _list_files(job_id)
    return job


@app.post("/jobs/{job_id}/approve", dependencies=[Depends(require_api_key)])
def approve_job(job_id: str) -> dict:
    """Approve the draft; voiceover and video then run in the background."""
    with _transition_lock:
        job = _read_job(job_id)
        if job["status"] != "awaiting_approval":
            raise HTTPException(
                status_code=409, detail=f"Job is {job['status']}, not awaiting_approval"
            )
        job["status"] = "running"
        _write_job(job)
    EXECUTOR.submit(_run_production, job_id)
    return get_job(job_id)


@app.post("/jobs/{job_id}/reject", dependencies=[Depends(require_api_key)])
def reject_job(job_id: str) -> dict:
    """Reject the draft; no voiceover or video credits are spent."""
    with _transition_lock:
        job = _read_job(job_id)
        if job["status"] != "awaiting_approval":
            raise HTTPException(
                status_code=409, detail=f"Job is {job['status']}, not awaiting_approval"
            )
        progress = Progress(_job_dir(job_id))
        progress.done("review", "Rejected")
        progress.skip_pending("Skipped because the draft was rejected")
        job.update(status="rejected", finished_at=_now())
        _write_job(job)
    return get_job(job_id)


@app.get("/jobs/{job_id}/files/{file_path:path}", dependencies=[Depends(require_api_key)])
def download_file(job_id: str, file_path: str) -> FileResponse:
    root = _job_dir(job_id).resolve()
    target = (root / file_path).resolve()
    if root not in target.parents or not target.is_file() or target.name in HIDDEN_FILES:
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(target)


def serve() -> None:
    import uvicorn

    uvicorn.run(
        "content_creater_flow.api:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
    )
