"""FastAPI dependencies that protect routes: the API key (when one is set) and a signed-in user."""

import hmac
import os

from fastapi import Header, HTTPException

from content_creater_backend.auth.session import verify_token


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """If API_KEY is set, every protected endpoint needs a matching X-API-Key header."""
    expected = os.getenv("API_KEY")
    if not expected:
        return
    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")


def _bearer(authorization: str | None) -> str | None:
    return authorization[7:] if authorization and authorization.lower().startswith("bearer ") else None


def require_user(authorization: str | None = Header(default=None)) -> str:
    """The signed-in user, or 401. Every route except the logon, the health check and the platforms' redirect needs it."""
    user = verify_token(_bearer(authorization))
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    return user
