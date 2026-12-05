"""What the producer plans and decides, and what the reviewer finds."""

from typing import Literal

from pydantic import BaseModel, Field

Researcher = Literal["topic", "data", "myths"]
Deliverable = Literal["script", "storyboard", "packaging", "thumbnail"]


class Direction(BaseModel):
    agent: Researcher = Field(description="Which researcher: 'topic' (the explanation), 'data' (facts and figures) or 'myths' (misconceptions and questions)")
    instruction: str = Field(default="", description="What this researcher should focus on for this video, in one or two sentences")


class Plan(BaseModel):
    """The producer's plan for the research."""

    researchers: list[Direction] = Field(description="The researchers to use, at least one, each with a focus")
    factcheck: bool = Field(default=True, description="False only when the video has almost no factual claims to check")
    reason: str = Field(default="", description="Why this plan, in one sentence")


class Issue(BaseModel):
    target: Deliverable = Field(description="Which piece has the problem: 'script', 'storyboard', 'packaging' or 'thumbnail'")
    problem: str = Field(description="What is wrong, specific enough to fix, e.g. 'scene 4 has nothing to show'")


class Review(BaseModel):
    """The reviewer's findings across the script, storyboard, title and thumbnail."""

    issues: list[Issue] = Field(description="Real problems only, at most 8. Empty when everything agrees")


class Send(BaseModel):
    agent: Deliverable = Field(description="Who should redo their piece: 'script', 'storyboard', 'packaging' or 'thumbnail'")
    instruction: str = Field(description="What they must change")


class Decision(BaseModel):
    """The producer's call on the review: who redoes what (empty means ship it)."""

    sends: list[Send] = Field(description="Pieces to send back; empty to accept the work as it is")
