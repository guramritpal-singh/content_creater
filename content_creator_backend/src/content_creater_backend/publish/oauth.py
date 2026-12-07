"""The sign-in round trip: send the user to the platform, get them back with a code.

`state` is a one-time random value tied to this request, so the callback cannot be forged or replayed.
"""

import logging
import os
import secrets
import time
from urllib.parse import urlencode, urlparse

from content_creater_backend.persistence.repositories import settings as setting_repo
from content_creater_backend.publish import registry
from content_creater_backend.publish.types import PublishError

log = logging.getLogger(__name__)

STATE_TTL = 600  # seconds the user has to finish signing in
_KEY = "oauth_state:"


def redirect_uri(platform: str) -> str:
    """Where the platform sends the user back to. Register exactly this in the platform's console."""
    base = (os.getenv("PUBLIC_API_URL") or "http://localhost:8000").rstrip("/")
    return f"{base}/publish/callback/{platform}"


def default_return_url() -> str:
    return (os.getenv("WEB_APP_URL") or "http://localhost:3000").rstrip("/") + "/publish/connections"


def _safe_return(url: str | None) -> str:
    parsed = urlparse(url or "")
    return url if url and parsed.scheme in ("http", "https") and parsed.netloc else default_return_url()


def begin(platform: str, return_to: str | None) -> str:
    """The URL to send the user to for signing in."""
    provider = registry.get_provider(platform)
    state = secrets.token_urlsafe(24)
    setting_repo.set_setting(_KEY + state, {"platform": platform, "return_to": _safe_return(return_to), "at": time.time()})
    return provider.auth_url(state, redirect_uri(platform))


def finish(platform: str, state: str | None, code: str | None) -> tuple[str, str | None]:
    """Complete the sign-in. Returns (where to send the browser next, an error message or None)."""
    saved = setting_repo.get_setting(_KEY + state) if state else None
    if state:
        setting_repo.delete_setting(_KEY + state)  # one use only
    if not isinstance(saved, dict) or saved.get("platform") != platform or time.time() - saved.get("at", 0) > STATE_TTL:
        return default_return_url(), "The sign-in link expired or was not started here. Try connecting again."
    return_to = saved["return_to"]
    if not code:
        return return_to, "The sign-in was cancelled."
    try:
        registry.get_provider(platform).finish_auth(code, redirect_uri(platform))
    except PublishError as exc:
        log.warning("Sign-in to %s failed: %s", platform, exc)
        return return_to, str(exc)
    return return_to, None


def with_query(url: str, **params: str) -> str:
    return url + ("&" if "?" in url else "?") + urlencode(params)
