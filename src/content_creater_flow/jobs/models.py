from pydantic import BaseModel, Field


class JobRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=300)
    audience: str = "a general audience"
    duration_minutes: int = Field(default=5, ge=1, le=30)
    # Free-text specifics: tone, points to cover, things to avoid, style. Given to every agent.
    notes: str = Field(default="", max_length=2000)
    voiceover: bool = True
    make_video: bool = True
    require_approval: bool = False
