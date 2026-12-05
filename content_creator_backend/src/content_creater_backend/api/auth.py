"""Logon: one user, no registration. The dashboard signs in here and keeps the token in a cookie.

The user is `admin` (AUTH_USER changes it) and the password is AUTH_PASSWORD in .env. There is no
default password: until it is set, nobody can sign in. The token is stateless: `user.expiry.signature`, signed with a secret that is kept in
output/auth.key (or AUTH_SECRET), so it survives a restart and cannot be forged without that secret.
"""

import base64
import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from content_creater_backend import paths

DEFAULT_USER = "admin"
SESSION_SECONDS = 12 * 3600
MAX_FAILURES = 5  # in a row, per user name
LOCKOUT_SECONDS = 60

_failures: dict[str, tuple[int, float]] = {}  # user name -> (failures in a row, time of the last)

auth_router = APIRouter(prefix="/auth", tags=["auth"])


def _user() -> str:
    return os.getenv("AUTH_USER") or DEFAULT_USER


def _password() -> str | None:
    return os.getenv("AUTH_PASSWORD") or None


def _secret() -> bytes:
    configured = os.getenv("AUTH_SECRET")
    if configured:
        return configured.encode()
    path: Path = paths.data_dir() / "auth.key"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip().encode()


def _sign(payload: str) -> str:
    digest = hmac.new(_secret(), payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def issue_token(user: str, now: float | None = None) -> str:
    expires = int((now if now is not None else time.time()) + SESSION_SECONDS)
    payload = f"{base64.urlsafe_b64encode(user.encode()).decode().rstrip('=')}.{expires}"
    return f"{payload}.{_sign(payload)}"


def verify_token(token: str | None, now: float | None = None) -> str | None:
    """The user name the token was issued to, or None if it is missing, forged or expired."""
    if not token:
        return None
    try:
        name, expires, signature = token.split(".")
        payload = f"{name}.{expires}"
        if not hmac.compare_digest(signature, _sign(payload)):
            return None
        if int(expires) < (now if now is not None else time.time()):
            return None
        user = base64.urlsafe_b64decode(name + "=" * (-len(name) % 4)).decode()
    except (ValueError, UnicodeDecodeError):
        return None
    return user if hmac.compare_digest(user, _user()) else None


def _same(given: str, expected: str) -> bool:
    return hmac.compare_digest(given.encode(), expected.encode())


class LoginRequest(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=200)


@auth_router.post("/login")
def login(body: LoginRequest) -> dict:
    expected = _password()
    if expected is None:
        raise HTTPException(status_code=503, detail="No password is set. Add AUTH_PASSWORD to the backend's .env and restart it.")
    key = body.username.strip().lower()
    count, last = _failures.get(key, (0, 0.0))
    if count >= MAX_FAILURES and time.time() - last < LOCKOUT_SECONDS:
        raise HTTPException(status_code=429, detail="Too many attempts. Wait a minute and try again.")
    right_user = _same(body.username.strip(), _user())
    right_password = _same(body.password, expected)  # both are checked, so timing says nothing about which was wrong
    if not (right_user and right_password):
        _failures[key] = (count + 1 if time.time() - last < LOCKOUT_SECONDS else 1, time.time())
        raise HTTPException(status_code=401, detail="Wrong user name or password.")
    _failures.pop(key, None)
    return {"token": issue_token(_user()), "username": _user(), "expires_in": SESSION_SECONDS}


def _bearer(authorization: str | None) -> str | None:
    return authorization[7:] if authorization and authorization.lower().startswith("bearer ") else None


def require_user(authorization: str | None = Header(default=None)) -> str:
    """The signed-in user, or 401. Every route except the logon, the health check and the platforms' redirect needs it."""
    user = verify_token(_bearer(authorization))
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    return user


@auth_router.get("/me")
def me(user: str = Depends(require_user)) -> dict:
    return {"username": user}
