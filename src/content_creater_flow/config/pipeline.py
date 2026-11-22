"""Settings for the pipeline steps that are plain code (voiceover and video).

Read from config/pipeline.yaml on every job, so edits apply to the next run with no restart.
Set PIPELINE_CONFIG to use a file somewhere else. A missing file means all defaults.
"""

import os
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

DEFAULT_FILE = Path(__file__).with_name("pipeline.yaml")
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


class SettingsError(Exception):
    """pipeline.yaml is unreadable or has an invalid value; the message says which."""


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a typo like "fpss" is an error, not silently ignored


def _check_color(value: str) -> str:
    if not _HEX_COLOR.match(value):
        raise ValueError('must be a color like "#0f172a"')
    return value


class VoiceoverSettings(_Section):
    voice_id: str | None = None
    model: str | None = None
    stability: float | None = Field(0.5, ge=0, le=1)
    similarity_boost: float | None = Field(0.75, ge=0, le=1)
    style: float | None = Field(None, ge=0, le=1)
    speed: float | None = Field(None, ge=0.7, le=1.2)
    use_speaker_boost: bool | None = None

    def voice_settings(self) -> dict:
        """Only the values that are set; the rest are left to ElevenLabs' defaults."""
        values = {
            "stability": self.stability,
            "similarity_boost": self.similarity_boost,
            "style": self.style,
            "speed": self.speed,
            "use_speaker_boost": self.use_speaker_boost,
        }
        return {k: v for k, v in values.items() if v is not None}


class CaptionSettings(_Section):
    enabled: bool = True
    font_size: int = Field(84, ge=12, le=300)
    font_path: str | None = None
    max_chars_per_line: int = Field(30, ge=8, le=80)
    text_color: str = "#ffffff"
    band_color: str = "#000000"
    band_opacity: float = Field(0.6, ge=0, le=1)
    position: Literal["bottom", "center", "top"] = "bottom"
    margin: int = Field(120, ge=0, le=600)

    _colors = field_validator("text_color", "band_color")(_check_color)


class VideoSettings(_Section):
    width: int = Field(1920, ge=160, le=7680)
    height: int = Field(1080, ge=90, le=4320)
    fps: int = Field(30, ge=1, le=60)
    background_color: str = "#0f172a"
    stock_footage: bool = True
    footage_brightness: float = Field(-0.08, ge=-1, le=1)
    scene_padding_seconds: float = Field(0.4, ge=0, le=5)
    encoder_preset: Literal[
        "ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"
    ] = "veryfast"
    quality_crf: int = Field(22, ge=0, le=51)
    caption: CaptionSettings = Field(default_factory=CaptionSettings)

    _color = field_validator("background_color")(_check_color)

    @field_validator("width", "height")
    @classmethod
    def _even(cls, value: int) -> int:
        if value % 2:
            raise ValueError("must be an even number (required by the H.264 encoder)")
        return value


class PipelineSettings(_Section):
    voiceover: VoiceoverSettings = Field(default_factory=VoiceoverSettings)
    video: VideoSettings = Field(default_factory=VideoSettings)


def settings_path() -> Path:
    return Path(os.getenv("PIPELINE_CONFIG") or DEFAULT_FILE)


def _describe(path: Path, error: ValidationError) -> str:
    problems = [
        f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" if e["loc"] else e["msg"]
        for e in error.errors()
    ]
    return f"{path.name}: " + "; ".join(problems)


def load_settings() -> PipelineSettings:
    path = settings_path()
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        raw = {}
    except yaml.YAMLError as exc:
        raise SettingsError(f"{path.name} is not valid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise SettingsError(f"{path.name} must contain settings as key: value pairs")
    try:
        return PipelineSettings.model_validate(raw)
    except ValidationError as exc:
        raise SettingsError(_describe(path, exc)) from exc
