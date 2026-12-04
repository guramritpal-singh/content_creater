"""The Settings page's endpoints: view and change the visuals settings saved in the database."""

import os

from fastapi import APIRouter, Body, HTTPException

from content_creater_flow.config import credentials, pipeline
from content_creater_flow.publish import oauth
from content_creater_flow.publish.types import CATALOG
from content_creater_flow.media.visuals.own import OwnFootageProvider, scan
from content_creater_flow.persistence import repository

settings_router = APIRouter(prefix="/settings", tags=["settings"])

KEYS = {"fal": "FAL_KEY", "replicate": "REPLICATE_API_TOKEN", "stock": "PEXELS_API_KEY", "pixabay": "PIXABAY_API_KEY"}


def _differences(values: dict, base: dict) -> dict:
    """Only the values that differ from the file, so a setting left alone keeps following the file."""
    changed = {}
    for key, value in values.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict) and not key.endswith("_input"):
            nested = _differences(value, base[key])
            if nested:
                changed[key] = nested
        elif key not in base or value != base[key]:
            changed[key] = value
    return changed


def _footage(settings: pipeline.PipelineSettings) -> dict:
    """Whether the "my footage" folder is usable and which scene numbers it has a clip for."""
    provider = OwnFootageProvider(settings)
    problem = provider.unavailable_reason()
    clips = {} if problem else scan(provider.folder)  # type: ignore[arg-type]
    return {"folder": settings.visuals.footage_folder, "problem": problem, "scenes": sorted(clips)}


def _view() -> dict:
    try:
        file_settings = pipeline.validate_overrides({})
        effective = pipeline.load_settings()
        error = None
    except pipeline.SettingsError as exc:
        file_settings = effective = pipeline.PipelineSettings()
        error = str(exc)
    return {
        "visuals": effective.visuals.model_dump(),
        "file": file_settings.visuals.model_dump(),
        "overrides": pipeline.saved_overrides().get("visuals", {}),
        "footage": _footage(effective),
        "keys": {name: bool(os.getenv(env)) for name, env in KEYS.items()},
        "key_names": KEYS,
        "config_file": pipeline.settings_path().name,
        "error": error,
    }


@settings_router.get("/pipeline")
def get_pipeline_settings() -> dict:
    """Effective visuals settings, the file's values, what is overridden, and which keys are set."""
    return _view()


@settings_router.put("/pipeline/visuals")
def save_visuals(values: dict) -> dict:
    """Save visuals overrides (replacing any saved before). Validated first; values equal to the file's are not stored."""
    overrides = {"visuals": values}
    try:
        pipeline.validate_overrides(overrides)
        file_visuals = pipeline.validate_overrides({}).visuals.model_dump()
    except pipeline.SettingsError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    changed = _differences(values, file_visuals)
    if changed:
        repository.set_setting(pipeline.OVERRIDES_KEY, {"visuals": changed})
    else:
        repository.delete_setting(pipeline.OVERRIDES_KEY)
    return _view()


@settings_router.delete("/pipeline/visuals")
def reset_visuals() -> dict:
    """Forget the saved overrides, so pipeline.yaml applies again."""
    repository.delete_setting(pipeline.OVERRIDES_KEY)
    return _view()


# ---- API keys ----------------------------------------------------------------------------------


def _credentials_view() -> dict:
    return {
        "keys": credentials.status(),
        # Without API_KEY, anyone who can reach this API can replace or remove a saved key.
        "api_protected": bool(os.getenv("API_KEY")),
    }


@settings_router.get("/credentials")
def get_credentials() -> dict:
    """Which API keys are set and where from (database or .env). Values are never returned."""
    return _credentials_view()


@settings_router.put("/credentials/{name}")
def save_credential(name: str, body: dict = Body(...)) -> dict:
    """Save a key, encrypted, and use it at once. Body: {"value": "..."}."""
    if name not in credentials.ALL:
        raise HTTPException(status_code=404, detail="Unknown key")
    value = body.get("value")
    if not isinstance(value, str):
        raise HTTPException(status_code=422, detail="Send the key as {\"value\": \"...\"}")
    try:
        credentials.save(name, value)
    except credentials.CredentialError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc  # never echoes the value
    return _credentials_view()


@settings_router.delete("/credentials/{name}")
def delete_credential(name: str) -> dict:
    """Forget a saved key; a value in .env, if there is one, applies again."""
    if name not in credentials.ALL:
        raise HTTPException(status_code=404, detail="Unknown key")
    credentials.delete(name)
    return _credentials_view()


# ---- connectors: the OAuth client of each publishing platform ------------------------------------

SETUP_URLS = {"youtube": "https://console.cloud.google.com/apis/credentials"}


@settings_router.get("/connectors")
def get_connectors() -> list[dict]:
    """Each platform with its OAuth client fields (set or not, never the values) and the redirect
    address to register in the platform's console. Save the values with PUT /settings/credentials/{name}."""
    rows = []
    for entry in CATALOG:
        prefix = entry["name"].upper() + "_"
        rows.append({
            **entry,
            "fields": [r for r in credentials.status(credentials.CONNECTOR_NAMES) if r["name"].startswith(prefix)],
            "redirect_uri": oauth.redirect_uri(entry["name"]),
            "setup_url": SETUP_URLS.get(entry["name"]),
        })
    return rows
