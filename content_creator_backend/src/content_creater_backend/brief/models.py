from typing import Literal

from pydantic import BaseModel, Field, field_validator


class Brief(BaseModel):
    """The video plan being worked out in the chat. Fields may be empty while it is a draft."""

    topic: str = Field(default="", max_length=300)
    audience: str = Field(default="", max_length=200)
    duration_minutes: int = 5
    notes: str = Field(default="", max_length=2000)
    voiceover: bool = True
    make_video: bool = True
    require_approval: bool = True
    require_video_approval: bool = True
    visuals: Literal["default", "plain", "stock", "own", "ai_image", "ai_video"] = "default"

    @field_validator("duration_minutes", mode="before")
    @classmethod
    def _clamp_duration(cls, value):  # the assistant may answer "about 4 min" or 0 or 99
        try:
            return max(1, min(30, int(float(value))))
        except (TypeError, ValueError):
            return 5

    @property
    def is_complete(self) -> bool:
        return len(self.topic.strip()) >= 3 and bool(self.audience.strip())


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)
    brief: Brief = Field(default_factory=Brief)


class ChatResponse(BaseModel):
    reply: str
    brief: Brief
    ready: bool
