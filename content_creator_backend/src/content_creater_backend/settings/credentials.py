"""API keys saved from the dashboard: encrypted in the database, loaded into memory at launch.

The rest of the app reads keys from environment variables (ELEVENLABS_API_KEY and so on), so a saved
key is simply placed into the process environment when the backend starts and whenever it is saved.
A key saved here wins over the same name in .env; removing it brings the .env value back.

The database only ever holds encrypted values. The encryption key is generated on first use and kept
in a file next to the local database (output/credentials.key), or taken from CREDENTIALS_KEY if you
set it. Keeping it out of the database means a copy of the database alone does not reveal the keys.
Do not commit or share that file. If it is lost, saved keys cannot be read and must be entered again.
"""

import json
import logging
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from content_creater_backend import paths
from content_creater_backend.persistence.repositories import settings as setting_repo

log = logging.getLogger(__name__)

# The keys that can be saved from the dashboard, with what each is for.
NAMES: dict[str, str] = {
    "ELEVENLABS_API_KEY": "Voiceover (ElevenLabs)",
    "PEXELS_API_KEY": "Stock footage (Pexels)",
    "PIXABAY_API_KEY": "Stock footage (Pixabay)",
    "FAL_KEY": "AI images and video (fal.ai)",
    "REPLICATE_API_TOKEN": "AI images and video (Replicate)",
    "ANTHROPIC_API_KEY": "Claude API (without it the Claude Code CLI is used)",
}
# OAuth clients for the publishing platforms, set on the Settings, Connectors page.
CONNECTOR_NAMES: dict[str, str] = {
    "YOUTUBE_CLIENT_ID": "YouTube OAuth client ID",
    "YOUTUBE_CLIENT_SECRET": "YouTube OAuth client secret",
}
ALL: dict[str, str] = {**NAMES, **CONNECTOR_NAMES}
_PREFIX = "credential:"

_from_env: dict[str, str | None] = {}  # what .env or the shell had, to restore on removal


class CredentialError(Exception):
    """A key could not be saved or read."""


def _key_file() -> Path:
    return paths.data_dir() / "credentials.key"


def _fernet() -> Fernet:
    configured = os.getenv("CREDENTIALS_KEY")
    if configured:
        try:
            return Fernet(configured.encode())
        except ValueError as exc:
            raise CredentialError("CREDENTIALS_KEY is not a valid key (make one with Fernet.generate_key())") from exc
    path = _key_file()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(Fernet.generate_key())
        try:
            path.chmod(0o600)  # best effort; Windows ignores most of this
        except OSError:
            pass
        log.info("Created the credentials encryption key at %s", path)
    return Fernet(path.read_bytes().strip())


def _check(name: str) -> None:
    if name not in ALL:
        raise KeyError(name)


def _apply(name: str, value: str | None) -> None:
    """Put the value in the process environment (or restore what was there before)."""
    if name not in _from_env:
        _from_env[name] = os.environ.get(name)
    if value is None:
        original = _from_env.pop(name)
        if original is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = original
    else:
        os.environ[name] = value


def save(name: str, value: str) -> None:
    _check(name)
    value = value.strip()
    if not value:
        raise CredentialError("The key is empty.")
    if len(value) > 500 or any(c.isspace() for c in value):
        raise CredentialError("That does not look like an API key (it has spaces or is far too long).")
    token = _fernet().encrypt(value.encode()).decode()
    setting_repo.set_setting(_PREFIX + name, token)
    _apply(name, value)
    log.info("Saved %s from the dashboard", name)


def delete(name: str) -> None:
    _check(name)
    setting_repo.delete_setting(_PREFIX + name)
    _apply(name, None)
    log.info("Removed the saved %s", name)


def load_into_environ() -> int:
    """Decrypt every saved key into the process environment. Called when the backend starts."""
    loaded = 0
    for name in ALL:
        token = setting_repo.get_setting(_PREFIX + name)
        if not isinstance(token, str):
            continue
        try:
            _apply(name, _fernet().decrypt(token.encode()).decode())
            loaded += 1
        except (InvalidToken, CredentialError) as exc:
            log.warning("Could not decrypt the saved %s (%s); it is ignored. Enter it again.", name, type(exc).__name__)
    if loaded:
        log.info("Loaded %d saved API key(s) from the database", loaded)
    return loaded


def status(names: dict[str, str] | None = None) -> list[dict]:
    """For each key: whether it is set and where from. Never the value."""
    names = NAMES if names is None else names
    saved = {name for name in names if setting_repo.get_setting(_PREFIX + name) is not None}
    rows = []
    for name, purpose in names.items():
        if name in saved and os.getenv(name):
            source = "database"
        elif os.getenv(name):
            source = "env"
        else:
            source = None
        rows.append({"name": name, "purpose": purpose, "set": source is not None, "source": source})
    return rows


# ---- small encrypted JSON values (OAuth tokens), kept under their own names ------------------------


def save_json(key: str, data: dict) -> None:
    token = _fernet().encrypt(json.dumps(data).encode()).decode()
    setting_repo.set_setting(_PREFIX + key, token)


def load_json(key: str) -> dict | None:
    token = setting_repo.get_setting(_PREFIX + key)
    if not isinstance(token, str):
        return None
    try:
        return json.loads(_fernet().decrypt(token.encode()).decode())
    except (InvalidToken, CredentialError, ValueError):
        log.warning("Could not decrypt the saved %s; it is ignored. Connect the account again.", key)
        return None


def delete_json(key: str) -> None:
    setting_repo.delete_setting(_PREFIX + key)
