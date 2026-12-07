"""Saved planning chats: the conversation and the brief, so a chat can be reopened later."""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from content_creater_backend.brief.models import Brief, ChatMessage
from content_creater_backend.persistence.repositories import chats as chat_repo

chats_router = APIRouter(prefix="/chats", tags=["chats"])


class ChatBody(BaseModel):
    messages: list[ChatMessage] = Field(default_factory=list, max_length=100)
    brief: Brief = Field(default_factory=Brief)
    ready: bool = False
    # Set when a job was created from this chat.
    job_id: str | None = Field(default=None, max_length=12)


def _title(body: ChatBody) -> str:
    """The topic once there is one, otherwise what the user first said."""
    if body.brief.topic.strip():
        return body.brief.topic.strip()[:120]
    first = next((m.content for m in body.messages if m.role == "user"), "")
    return (" ".join(first.split())[:120]) or "New chat"


@chats_router.get("")
def list_chats() -> list[dict]:
    """Saved chats, newest first (without their messages)."""
    return chat_repo.list_chats()


@chats_router.post("", status_code=201)
def create_chat(body: ChatBody) -> dict:
    return chat_repo.create_chat(
        uuid.uuid4().hex[:12], _title(body), [m.model_dump() for m in body.messages],
        body.brief.model_dump(), body.ready,
    )


@chats_router.get("/{chat_id}")
def get_chat(chat_id: str) -> dict:
    chat = chat_repo.get_chat(chat_id)
    if chat is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    return chat


@chats_router.put("/{chat_id}")
def save_chat(chat_id: str, body: ChatBody) -> dict:
    values = dict(
        title=_title(body), messages=[m.model_dump() for m in body.messages],
        brief=body.brief.model_dump(), ready=body.ready,
    )
    if body.job_id:
        values["job_id"] = body.job_id
    if not chat_repo.update_chat(chat_id, **values):
        raise HTTPException(status_code=404, detail="Chat not found")
    return chat_repo.get_chat(chat_id)  # type: ignore[return-value]


@chats_router.delete("/{chat_id}", status_code=204)
def delete_chat(chat_id: str) -> None:
    if not chat_repo.delete_chat(chat_id):
        raise HTTPException(status_code=404, detail="Chat not found")
