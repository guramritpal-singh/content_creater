"""The publications table: videos sent to platforms, and their upload status."""

import json
from collections.abc import Iterable
from typing import Any

from sqlalchemy import insert, select, update

from content_creater_backend.persistence.engine import get_engine
from content_creater_backend.persistence.repositories.common import iso, utcnow
from content_creater_backend.persistence.schema import publications


def _publication(row: Any) -> dict:
    return {
        "id": row.id, "job_id": row.job_id, "platform": row.platform, "status": row.status,
        "title": row.title, "description": row.description, "tags": json.loads(row.tags_json),
        "visibility": row.visibility, "made_for_kids": bool(row.made_for_kids),
        "external_id": row.external_id, "external_url": row.external_url,
        "upload_url": row.upload_url, "progress": row.progress, "error": row.error,
        "created_at": iso(row.created_at), "updated_at": iso(row.updated_at),
        "published_at": iso(row.published_at),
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
