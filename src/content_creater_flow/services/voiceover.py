import os
from pathlib import Path

import requests

API_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
DEFAULT_VOICE_ID = "21m00Tcm4TlvDq8ikWAM"  # "Rachel", a stock ElevenLabs voice
DEFAULT_MODEL = "eleven_multilingual_v2"


def synthesize(text: str, out_path: Path, voice_id: str | None = None) -> Path:
    """Render `text` to an MP3 file with ElevenLabs and return the path."""
    api_key = os.getenv("ELEVENLABS_API_KEY")
    if not api_key:
        raise RuntimeError("ELEVENLABS_API_KEY is not set")

    voice = voice_id or os.getenv("ELEVENLABS_VOICE_ID") or DEFAULT_VOICE_ID
    response = requests.post(
        API_URL.format(voice_id=voice),
        headers={"xi-api-key": api_key, "Accept": "audio/mpeg"},
        json={
            "text": text,
            "model_id": os.getenv("ELEVENLABS_MODEL", DEFAULT_MODEL),
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        },
        timeout=120,
    )
    if not response.ok:
        raise RuntimeError(
            f"ElevenLabs error {response.status_code}: {response.text[:300]}"
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Write then rename, so an interrupted run never leaves a truncated clip that looks finished.
    partial = out_path.with_name(out_path.name + ".part")
    partial.write_bytes(response.content)
    partial.replace(out_path)
    return out_path
