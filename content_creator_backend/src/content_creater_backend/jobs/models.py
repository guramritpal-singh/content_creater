from typing import Literal

from content_creator_media.config.pipeline import MODEL_NAME_PATTERN
from pydantic import BaseModel, Field, field_validator

from content_creater_backend.brief.models import ChatMessage


class JobRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=300)
    audience: str = "a general audience"
    duration_minutes: int = Field(default=5, ge=1, le=30)
    # Free-text specifics: tone, points to cover, things to avoid, style. Given to every agent.
    notes: str = Field(default="", max_length=2000)
    voiceover: bool = True
    make_video: bool = True
    require_approval: bool = False
    # Pause after the voiceover and before the video, so you can listen first and either
    # render the video or finish with just the audio. Needs voiceover and make_video.
    require_video_approval: bool = False
    # Where each scene's picture comes from. "default" uses pipeline.yaml's visuals.default and is
    # replaced by the actual choice when the job is created.
    visuals: Literal["default", "plain", "stock", "own", "ai_image", "ai_video"] = "default"
    # The AI model for ai_image / ai_video, on the service pipeline.yaml names (fal or Replicate),
    # e.g. "bytedance/seedance-1-lite". None uses that service's model from pipeline.yaml.
    # Dropped when the job's visuals are not AI.
    visuals_model: str | None = Field(default=None, max_length=200, pattern=f"^{MODEL_NAME_PATTERN}$")

    @field_validator("visuals_model", mode="before")
    @classmethod
    def _blank_is_default(cls, value):
        return value.strip() or None if isinstance(value, str) else value
    # The planning chat this job came from, kept as its source. Not used to run the job; the
    # brief above is what the agents receive.
    conversation: list[ChatMessage] = Field(default_factory=list, max_length=100)
