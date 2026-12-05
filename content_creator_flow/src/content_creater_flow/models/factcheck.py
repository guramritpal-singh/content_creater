from typing import Literal

from pydantic import BaseModel, Field


class Claim(BaseModel):
    claim: str = Field(description="The statement that was checked, in a short sentence")
    section: str = Field(
        description="Which part of the brief it came from: 'topic', 'data' or 'myths'",
    )
    verdict: Literal["supported", "unsupported", "wrong"] = Field(
        description="supported: confirmed by a source; unsupported: no source confirms it; wrong: a source contradicts it",
    )
    fix: str = Field(default="", description="For unsupported or wrong claims: the correct statement, or what to look up")


class FactCheck(BaseModel):
    claims: list[Claim] = Field(description="The claims that matter most for the video, at most 12")
