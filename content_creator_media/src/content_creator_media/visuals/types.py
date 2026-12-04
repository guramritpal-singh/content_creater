from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from content_creator_media.models import Scene

Kind = Literal["image", "video"]
AI_PROVIDERS = ("fal", "replicate")


class VisualError(Exception):
    """A provider could not make a visual for one scene."""


class ProviderUnavailable(VisualError):
    """The provider cannot be used at all right now (for example, its API key is not set)."""


@dataclass(frozen=True)
class Visual:
    """What one scene shows. `kind` and `path` are None for a plain colored background."""

    scene: int
    kind: Kind | None
    path: Path | None
    provider: str  # fal, replicate, stock or plain
    model: str | None = None
    prompt: str | None = None
    note: str | None = None  # for example why a fallback was used


class VisualProvider(Protocol):
    """Something that can make a picture or clip for a scene."""

    name: str

    def unavailable_reason(self) -> str | None:
        """Why this provider cannot be used at all (missing key, switched off), or None."""

    def generate(self, scene: Scene, dest_dir: Path) -> Visual:
        """Make the visual and save it in `dest_dir`. Raises VisualError if it cannot."""
