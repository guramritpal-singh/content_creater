"""The job_steps table: each job's steps, their status, detail and attempts."""

import logging
from typing import Any

from sqlalchemy import select, update

from content_creater_backend.persistence.engine import get_engine
from content_creater_backend.persistence.repositories.common import iso, utcnow
from content_creater_backend.persistence.schema import job_steps

steps_log = logging.getLogger("content_creater_flow.steps")


def get_steps(job_id: str) -> list[dict]:
    with get_engine().connect() as conn:
        rows = conn.execute(
            select(job_steps).where(job_steps.c.job_id == job_id).order_by(job_steps.c.position)
        ).all()
    return [
        {
            "key": r.step_key,
            "label": r.label,
            "status": r.status,
            "detail": r.detail,
            "attempts": r.attempts,
            "started_at": iso(r.started_at),
            "finished_at": iso(r.finished_at),
        }
        for r in rows
    ]


def set_step(job_id: str, key: str, status: str, detail: str | None = None) -> None:
    """Record a step transition. Entering `running` from another state counts as an attempt."""
    with get_engine().begin() as conn:
        row = conn.execute(
            select(job_steps.c.status, job_steps.c.attempts, job_steps.c.started_at).where(
                job_steps.c.job_id == job_id, job_steps.c.step_key == key
            )
        ).first()
        if row is None:
            return
        values: dict[str, Any] = {"status": status, "detail": detail[:400] if detail else None}
        if status == "running":
            if row.status != "running":
                values.update(attempts=row.attempts + 1, started_at=utcnow(), finished_at=None)
        elif status in ("done", "skipped", "failed"):
            values["finished_at"] = utcnow()
        conn.execute(
            update(job_steps)
            .where(job_steps.c.job_id == job_id, job_steps.c.step_key == key)
            .values(**values)
        )
    _log_step_change(job_id, key, row, status, detail)


def _log_step_change(job_id: str, key: str, row: Any, status: str, detail: str | None) -> None:
    extra = {"job_id": job_id}
    if status == row.status:  # same status again: a progress detail such as "Scene 3 of 9"
        steps_log.debug("%s: %s", key, detail, extra=extra)
        return
    if status == "running":
        steps_log.info("%s: started (attempt %s)", key, row.attempts + 1, extra=extra)
        return
    took = ""
    if status in ("done", "failed") and row.started_at is not None:
        took = f" after {(utcnow() - row.started_at).total_seconds():.1f}s"
    level = logging.WARNING if status == "failed" else logging.INFO
    steps_log.log(level, "%s: %s%s%s", key, status, took, f" ({detail})" if detail else "", extra=extra)


def fail_running_steps(job_id: str, detail: str) -> None:
    with get_engine().begin() as conn:
        for r in conn.execute(
            select(job_steps.c.step_key).where(
                job_steps.c.job_id == job_id, job_steps.c.status == "running"
            )
        ):
            steps_log.warning("%s: failed (%s)", r.step_key, detail[:200], extra={"job_id": job_id})
        conn.execute(
            update(job_steps)
            .where(job_steps.c.job_id == job_id, job_steps.c.status == "running")
            .values(status="failed", detail=detail[:400], finished_at=utcnow())
        )


def skip_pending_steps(job_id: str, detail: str | None) -> None:
    with get_engine().begin() as conn:
        conn.execute(
            update(job_steps)
            .where(job_steps.c.job_id == job_id, job_steps.c.status == "pending")
            .values(status="skipped", detail=detail)
        )


def reset_unfinished_steps(job_id: str) -> None:
    """For resume: failed or interrupted steps go back to pending; done steps stay done."""
    with get_engine().begin() as conn:
        reset = [
            r.step_key
            for r in conn.execute(
                select(job_steps.c.step_key).where(
                    job_steps.c.job_id == job_id, job_steps.c.status.in_(["failed", "running"])
                )
            )
        ]
        if reset:
            steps_log.info("Reset to pending for another try: %s", ", ".join(reset), extra={"job_id": job_id})
        conn.execute(
            update(job_steps)
            .where(job_steps.c.job_id == job_id, job_steps.c.status.in_(["failed", "running"]))
            .values(status="pending", detail=None, finished_at=None)
        )
