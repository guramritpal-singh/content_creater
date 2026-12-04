import logging
import os
import time
from pathlib import Path

import requests

from content_creator_media.config.pipeline import PipelineSettings, VoiceoverSettings, load_settings

log = logging.getLogger(__name__)

API_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
DEFAULT_VOICE_ID = "21m00Tcm4TlvDq8ikWAM"  # "Rachel", a stock ElevenLabs voice
DEFAULT_MODEL = "eleven_multilingual_v2"


def resolve_voice_id(cfg: VoiceoverSettings) -> str:
    """pipeline.yaml wins, then ELEVENLABS_VOICE_ID, then the built-in default."""
    return cfg.voice_id or os.getenv("ELEVENLABS_VOICE_ID") or DEFAULT_VOICE_ID


def resolve_model(cfg: VoiceoverSettings) -> str:
    return cfg.model or os.getenv("ELEVENLABS_MODEL") or DEFAULT_MODEL


def synthesize(
    text: str,
    out_path: Path,
    voice_id: str | None = None,
    settings: PipelineSettings | None = None,
) -> Path:
    """Render `text` to an MP3 file with ElevenLabs and return the path."""
    api_key = os.getenv("ELEVENLABS_API_KEY")
    if not api_key:
        raise RuntimeError("ELEVENLABS_API_KEY is not set")

    cfg = (settings or load_settings()).voiceover
    payload = {"text": text, "model_id": resolve_model(cfg)}
    if voice_settings := cfg.voice_settings():
        payload["voice_settings"] = voice_settings

    voice = voice_id or resolve_voice_id(cfg)
    log.info("ElevenLabs request: %d chars, voice %s, model %s", len(text), voice, payload["model_id"])
    started = time.monotonic()
    response = requests.post(
        API_URL.format(voice_id=voice),
        headers={"xi-api-key": api_key, "Accept": "audio/mpeg"},
        json=payload,
        timeout=120,
    )
    if not response.ok:
        log.error("ElevenLabs answered %s: %s", response.status_code, response.text[:300])
        raise RuntimeError(
            f"ElevenLabs error {response.status_code}: {response.text[:300]}"
        )
    log.info("ElevenLabs answered in %.1fs with %.1f KB of audio", time.monotonic() - started, len(response.content) / 1024)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Write then rename, so an interrupted run never leaves a truncated clip that looks finished.
    partial = out_path.with_name(out_path.name + ".part")
    partial.write_bytes(response.content)
    partial.replace(out_path)
    return out_path
