"""The jobs table: create, read and move a job between statuses."""

import json
import logging
from collections.abc import Iterable
from typing import Any

from sqlalchemy import func, insert, select, update

from content_creater_backend.persistence.engine import get_engine
from content_creater_backend.persistence.repositories.common import iso, utcnow
from content_creater_backend.persistence.schema import job_steps, jobs

jobs_log = logging.getLogger("content_creater_backend.jobs")


def _job_dict(row: Any) -> dict:
    return {
        "id": row.id,
        "status": row.status,
        "request": json.loads(row.request_json),
        "created_at": iso(row.created_at),
        "started_at": iso(row.started_at),
        "finished_at": iso(row.finished_at),
        "error": row.error,
        "resume_count": row.resume_count,
    }


def create_job(job_id: str, request: dict, steps: list[tuple[str, str]]) -> dict:
    """Insert a queued job and its (key, label) steps in one transaction."""
    with get_engine().begin() as conn:
        conn.execute(
            insert(jobs).values(
                id=job_id,
                status="queued",
                topic=request["topic"],
                request_json=json.dumps(request),
                created_at=utcnow(),
                resume_count=0,
            )
        )
        conn.execute(
            insert(job_steps),
            [
                {"job_id": job_id, "step_key": key, "position": i, "label": label,
                 "status": "pending", "attempts": 0}
                for i, (key, label) in enumerate(steps)
            ],
        )
    return get_job(job_id)  # type: ignore[return-value]


def get_job(job_id: str) -> dict | None:
    with get_engine().connect() as conn:
        row = conn.execute(select(jobs).where(jobs.c.id == job_id)).first()
    return _job_dict(row) if row else None


def list_jobs() -> list[dict]:
    with get_engine().connect() as conn:
        rows = conn.execute(select(jobs).order_by(jobs.c.created_at.desc(), jobs.c.id)).all()
    return [_job_dict(r) for r in rows]


def update_job(job_id: str, **values: Any) -> None:
    with get_engine().begin() as conn:
        conn.execute(update(jobs).where(jobs.c.id == job_id).values(**values))


def mark_running(job_id: str) -> bool:
    """status=running; started_at is set on the first run only (resumes keep it).

    False if the job is no longer queued or running (for example it was stopped while waiting).
    """
    with get_engine().begin() as conn:
        result = conn.execute(
            update(jobs)
            .where(jobs.c.id == job_id, jobs.c.status.in_(["queued", "running"]))
            .values(status="running", started_at=func.coalesce(jobs.c.started_at, utcnow()))
        )
        return result.rowcount == 1


def transition(job_id: str, allowed: Iterable[str], to_status: str, **values: Any) -> bool:
    """Atomically move a job to `to_status` only if it is currently in `allowed`.

    Returns False if the status was different, so two concurrent requests (for example a
    double-clicked Approve) cannot both win.
    """
    with get_engine().begin() as conn:
        result = conn.execute(
            update(jobs)
            .where(jobs.c.id == job_id, jobs.c.status.in_(list(allowed)))
            .values(status=to_status, **values)
        )
        return result.rowcount == 1


def mark_interrupted(message: str) -> int:
    """After a restart: jobs that were queued or running can no longer be running."""
    with get_engine().begin() as conn:
        stuck = [
            r.id for r in conn.execute(select(jobs.c.id).where(jobs.c.status.in_(["queued", "running"])))
        ]
        if not stuck:
            return 0
        for job_id in stuck:
            jobs_log.warning("%s", message, extra={"job_id": job_id})
        conn.execute(
            update(jobs).where(jobs.c.id.in_(stuck))
            .values(status="failed", error=message, finished_at=utcnow())
        )
        conn.execute(
            update(job_steps)
            .where(job_steps.c.job_id.in_(stuck), job_steps.c.status == "running")
            .values(status="failed", detail=message, finished_at=utcnow())
        )
        return len(stuck)
