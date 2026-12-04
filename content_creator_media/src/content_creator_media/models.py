"""The storyboard this app consumes: one entry per scene.

The engine's agents write a storyboard of the same shape. The two are separate models on purpose, so
neither project depends on the other; the backend checks that they agree.
"""

from pydantic import BaseModel, Field


class Scene(BaseModel):
    number: int
    narration: str = Field(description="Exact spoken narration for this scene")
    on_screen_text: str = Field(default="", description="Overlay text, max 8 words")
    visual_direction: str = Field(description="What the viewer sees")
    footage_keywords: list[str] = Field(default_factory=list)
    visual_prompt: str = Field(
        default="",
        description="A self-contained description of the picture for an AI image or video generator",
    )
    duration_seconds: int = Field(description="Estimated scene length in seconds")


class Storyboard(BaseModel):
    scenes: list[Scene]
