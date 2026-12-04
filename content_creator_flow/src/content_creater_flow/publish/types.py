from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

Visibility = Literal["private", "unlisted", "public"]


class PublishError(Exception):
    """A video could not be published. The message is meant to be read by the user."""


class NotConnected(PublishError):
    """The platform has no connected account (or no OAuth client set up yet)."""


@dataclass(frozen=True)
class PublishMeta:
    title: str
    description: str = ""
    tags: list[str] = field(default_factory=list)
    visibility: Visibility = "private"
    made_for_kids: bool = False


@dataclass(frozen=True)
class UploadResult:
    external_id: str
    url: str


class PublishProvider(Protocol):
    """One platform a video can be published to. Adding TikTok or Instagram means writing one of these."""

    name: str
    label: str

    def setup_status(self) -> dict:
        """Whether the app's OAuth client is configured: {"configured": bool, "problem": str | None}."""

    def connection(self) -> dict:
        """{"connected": bool, "account": str | None, "problem": str | None}"""

    def auth_url(self, state: str, redirect_uri: str) -> str:
        """The platform's sign-in page, where the user approves access."""

    def finish_auth(self, code: str, redirect_uri: str) -> str:
        """Exchange the sign-in result for tokens and keep them. Returns the account's name."""

    def disconnect(self) -> None:
        """Forget the connected account."""

    def upload(
        self,
        video: Path,
        meta: PublishMeta,
        progress: Callable[[int], None],
        resume_url: str | None,
        on_session: Callable[[str], None],
    ) -> UploadResult:
        """Upload the file. `resume_url` continues an interrupted upload; `on_session` is told the
        URL to resume from as soon as the platform provides one."""


# What the app lists. Platforms that are not built yet show as "coming soon" in the UI.
CATALOG: list[dict] = [
    {"name": "youtube", "label": "YouTube", "available": True, "note": "Videos of any length"},
    {"name": "tiktok", "label": "TikTok", "available": False, "note": "Short vertical videos"},
    {"name": "instagram", "label": "Instagram", "available": False, "note": "Reels"},
]
