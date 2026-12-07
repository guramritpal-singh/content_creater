"""The dashboard's one user: checking the password and issuing and checking session tokens.

The user is `admin` (AUTH_USER changes it) and the password is AUTH_PASSWORD in .env. There is no
default password: until it is set, nobody can sign in. There is no registration.

A token is stateless: `user.expiry.signature`, signed with a secret kept in output/auth.key (or
AUTH_SECRET), so it survives a restart and cannot be forged without that secret.
"""

import base64
import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path

from content_creater_backend import paths

DEFAULT_USER = "admin"
SESSION_SECONDS = 12 * 3600
MAX_FAILURES = 5  # in a row, per user name
LOCKOUT_SECONDS = 60

_failures: dict[str, tuple[int, float]] = {}  # user name -> (failures in a row, time of the last)


class NoPasswordSet(Exception):
    """AUTH_PASSWORD is not set, so nobody can sign in."""


class LockedOut(Exception):
    """Too many wrong passwords in a row for this user name."""


class WrongCredentials(Exception):
    """The user name or the password is wrong."""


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


def _same(given: str, expected: str) -> bool:
    return hmac.compare_digest(given.encode(), expected.encode())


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


def sign_in(username: str, password: str) -> dict:
    """A new session for the right user name and password; raises NoPasswordSet, LockedOut or WrongCredentials."""
    expected = _password()
    if expected is None:
        raise NoPasswordSet()
    key = username.strip().lower()
    count, last = _failures.get(key, (0, 0.0))
    if count >= MAX_FAILURES and time.time() - last < LOCKOUT_SECONDS:
        raise LockedOut()
    right_user = _same(username.strip(), _user())
    right_password = _same(password, expected)  # both are checked, so timing says nothing about which was wrong
    if not (right_user and right_password):
        _failures[key] = (count + 1 if time.time() - last < LOCKOUT_SECONDS else 1, time.time())
        raise WrongCredentials()
    _failures.pop(key, None)
    return {"token": issue_token(_user()), "username": _user(), "expires_in": SESSION_SECONDS}
