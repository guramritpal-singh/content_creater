"""All reads and writes of job state. No other module talks to the database."""

import json
import logging
from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, func, insert, select, update

from content_creater_backend.persistence.engine import get_engine
from content_creater_backend.persistence.schema import app_settings, chats, job_artifacts, job_steps, jobs, publications


steps_log = logging.getLogger("content_creater_flow.steps")
jobs_log = logging.getLogger("content_creater_backend.jobs")


def utcnow() -> datetime:
    """Naive UTC, which is how timestamps are stored."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.replace(tzinfo=timezone.utc).isoformat(timespec="seconds")


def _job_dict(row: Any) -> dict:
    return {
        "id": row.id,
        "status": row.status,
        "request": json.loads(row.request_json),
        "created_at": _iso(row.created_at),
        "started_at": _iso(row.started_at),
        "finished_at": _iso(row.finished_at),
        "error": row.error,
        "resume_count": row.resume_count,
    }


# ---- jobs ------------------------------------------------------------------------------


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


# ---- steps -----------------------------------------------------------------------------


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
            "started_at": _iso(r.started_at),
            "finished_at": _iso(r.finished_at),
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


# ---- artifacts (checkpointed step outputs) ----------------------------------------------


def save_artifact(job_id: str, name: str, content: str) -> None:
    with get_engine().begin() as conn:
        updated = conn.execute(
            update(job_artifacts)
            .where(job_artifacts.c.job_id == job_id, job_artifacts.c.name == name)
            .values(content=content, updated_at=utcnow())
        )
        if updated.rowcount == 0:
            conn.execute(
                insert(job_artifacts).values(
                    job_id=job_id, name=name, content=content, updated_at=utcnow()
                )
            )


def get_artifact(job_id: str, name: str) -> str | None:
    with get_engine().connect() as conn:
        return conn.execute(
            select(job_artifacts.c.content).where(
                job_artifacts.c.job_id == job_id, job_artifacts.c.name == name
            )
        ).scalar()


# ---- app settings (small JSON values kept apart from the config files) ------------------------


def get_setting(key: str) -> Any | None:
    with get_engine().connect() as conn:
        row = conn.execute(select(app_settings.c.value).where(app_settings.c.key == key)).first()
    return None if row is None else json.loads(row.value)


def set_setting(key: str, value: Any) -> None:
    with get_engine().begin() as conn:
        updated = conn.execute(
            update(app_settings)
            .where(app_settings.c.key == key)
            .values(value=json.dumps(value), updated_at=utcnow())
        )
        if updated.rowcount == 0:
            conn.execute(
                insert(app_settings).values(key=key, value=json.dumps(value), updated_at=utcnow())
            )


def delete_setting(key: str) -> None:
    with get_engine().begin() as conn:
        conn.execute(delete(app_settings).where(app_settings.c.key == key))


# ---- planning chats ----------------------------------------------------------------------------


def _chat_summary(row: Any) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "ready": bool(row.ready),
        "job_id": row.job_id,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _chat_full(row: Any) -> dict:
    return {
        **_chat_summary(row),
        "messages": json.loads(row.messages_json),
        "brief": json.loads(row.brief_json),
    }


def create_chat(chat_id: str, title: str, messages: list, brief: dict, ready: bool) -> dict:
    now = utcnow()
    with get_engine().begin() as conn:
        conn.execute(
            insert(chats).values(
                id=chat_id, title=title, messages_json=json.dumps(messages),
                brief_json=json.dumps(brief), ready=ready, created_at=now, updated_at=now,
            )
        )
    return get_chat(chat_id)  # type: ignore[return-value]


def get_chat(chat_id: str) -> dict | None:
    with get_engine().connect() as conn:
        row = conn.execute(select(chats).where(chats.c.id == chat_id)).first()
    return None if row is None else _chat_full(row)


def list_chats(limit: int = 100) -> list[dict]:
    """Newest first, without the messages."""
    with get_engine().connect() as conn:
        rows = conn.execute(select(chats).order_by(chats.c.updated_at.desc()).limit(limit)).all()
    return [_chat_summary(r) for r in rows]


def update_chat(chat_id: str, **values: Any) -> bool:
    """Change a chat. `messages` and `brief` are stored as JSON; updated_at is refreshed."""
    columns: dict[str, Any] = {"updated_at": utcnow()}
    for key, value in values.items():
        if key in ("messages", "brief"):
            columns[f"{key}_json"] = json.dumps(value)
        else:
            columns[key] = value
    with get_engine().begin() as conn:
        return conn.execute(update(chats).where(chats.c.id == chat_id).values(**columns)).rowcount == 1


def delete_chat(chat_id: str) -> bool:
    with get_engine().begin() as conn:
        return conn.execute(delete(chats).where(chats.c.id == chat_id)).rowcount == 1


# ---- publications (videos sent to platforms) ----------------------------------------------------


def _publication(row: Any) -> dict:
    return {
        "id": row.id, "job_id": row.job_id, "platform": row.platform, "status": row.status,
        "title": row.title, "description": row.description, "tags": json.loads(row.tags_json),
        "visibility": row.visibility, "made_for_kids": bool(row.made_for_kids),
        "external_id": row.external_id, "external_url": row.external_url,
        "upload_url": row.upload_url, "progress": row.progress, "error": row.error,
        "created_at": _iso(row.created_at), "updated_at": _iso(row.updated_at),
        "published_at": _iso(row.published_at),
    }


def create_publication(pub_id: str, job_id: str, platform: str, meta: dict) -> dict:
    now = utcnow()
    with get_engine().begin() as conn:
        conn.execute(
            insert(publications).values(
                id=pub_id, job_id=job_id, platform=platform, status="queued",
                title=meta["title"], description=meta["description"], tags_json=json.dumps(meta["tags"]),
                visibility=meta["visibility"], made_for_kids=meta["made_for_kids"], progress=0,
                created_at=now, updated_at=now,
            )
        )
    return get_publication(pub_id)  # type: ignore[return-value]


def get_publication(pub_id: str) -> dict | None:
    with get_engine().connect() as conn:
        row = conn.execute(select(publications).where(publications.c.id == pub_id)).first()
    return None if row is None else _publication(row)


def list_publications(job_id: str | None = None) -> list[dict]:
    query = select(publications).order_by(publications.c.created_at.desc())
    if job_id:
        query = query.where(publications.c.job_id == job_id)
    with get_engine().connect() as conn:
        return [_publication(r) for r in conn.execute(query).all()]


def update_publication(pub_id: str, **values: Any) -> None:
    values["updated_at"] = utcnow()
    with get_engine().begin() as conn:
        conn.execute(update(publications).where(publications.c.id == pub_id).values(**values))


def transition_publication(pub_id: str, allowed: Iterable[str], to_status: str, **values: Any) -> bool:
    """Atomically change the status only from one of `allowed` (so a double click cannot start two uploads)."""
    with get_engine().begin() as conn:
        result = conn.execute(
            update(publications)
            .where(publications.c.id == pub_id, publications.c.status.in_(list(allowed)))
            .values(status=to_status, updated_at=utcnow(), **values)
        )
        return result.rowcount == 1


def mark_interrupted_publications(message: str) -> int:
    """After a restart: uploads that were queued or running can no longer be running. Retry resumes them."""
    with get_engine().begin() as conn:
        result = conn.execute(
            update(publications)
            .where(publications.c.status.in_(["queued", "uploading"]))
            .values(status="failed", error=message, updated_at=utcnow())
        )
        return result.rowcount
