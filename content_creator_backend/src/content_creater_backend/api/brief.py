"""Route: /brief/chat: the chat that turns an idea into a job request."""

from fastapi import APIRouter, HTTPException

from content_creater_backend.brief import assistant
from content_creater_backend.brief.models import ChatRequest, ChatResponse

brief_router = APIRouter(prefix="/brief", tags=["brief"])


@brief_router.post("/chat")
def chat(request: ChatRequest) -> ChatResponse:
    """One turn of the brief conversation. Send the whole chat and the current brief each time."""
    try:
        return assistant.chat(request)
    except Exception as exc:  # noqa: BLE001 - the LLM backend can fail in many ways
        raise HTTPException(
            status_code=502, detail=f"The assistant could not answer: {type(exc).__name__}: {exc}"
        ) from exc
