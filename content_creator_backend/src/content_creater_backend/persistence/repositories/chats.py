"""The chats table: saved planning chats (the conversation and the brief)."""

import json
from typing import Any

from sqlalchemy import delete, insert, select, update

from content_creater_backend.persistence.engine import get_engine
from content_creater_backend.persistence.repositories.common import iso, utcnow
from content_creater_backend.persistence.schema import chats


def _chat_summary(row: Any) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "ready": bool(row.ready),
        "job_id": row.job_id,
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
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
