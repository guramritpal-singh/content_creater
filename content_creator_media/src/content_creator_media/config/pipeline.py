"""Settings for the pipeline steps that are plain code (voiceover and video).

Read from config/pipeline.yaml on every job, so edits apply to the next run with no restart.
Set PIPELINE_CONFIG to use a file somewhere else. A missing file means all defaults.

Values saved from the dashboard's Settings page are laid over the file, so the file stays untouched.
Where they are stored is not this module's business: whoever runs the engine registers an
"overrides source" with set_overrides_source(). With none registered, only the file applies.
Only the `visuals` section can be overridden this way.
"""

import logging

import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

log = logging.getLogger(__name__)

_overrides_source: Callable[[], dict | None] | None = None
OVERRIDABLE = ("visuals",)  # the sections the dashboard may change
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
    provider: Literal["elevenlabs"] = "elevenlabs"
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
    # speech: subtitles that follow the narration. title: the scene's on-screen text, all scene long.
    mode: Literal["speech", "title"] = "speech"
    speech_font_size: int = Field(46, ge=16, le=160)  # at 1080p; scaled for other sizes
    speech_max_chars_per_line: int = Field(42, ge=16, le=80)
    speech_box_opacity: float = Field(0.5, ge=0, le=1)
    speech_margin: int = Field(70, ge=0, le=400)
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


VisualsMode = Literal["plain", "stock", "own", "ai_image", "ai_video"]

# An AI model's name: "owner/name", fal's "fal-ai/flux/schnell", or Replicate's "owner/name:version".
# It becomes part of the service's URL, so every part must start with a letter or digit (no "..").
MODEL_NAME_PATTERN = r"[A-Za-z0-9][\w.-]*(/[A-Za-z0-9][\w.-]*)+(:[A-Za-z0-9]+)?"
MODEL_NAME = re.compile(MODEL_NAME_PATTERN)


class FalSettings(_Section):
    """fal.ai. The `*_input` dicts are sent to the model as-is next to the prompt, because
    parameter names differ from model to model; check the model's API page on fal.ai."""

    image_model: str = "fal-ai/flux/schnell"
    image_input: dict = Field(default_factory=lambda: {"image_size": "landscape_16_9"})
    video_model: str = "fal-ai/minimax/video-01"
    video_input: dict = Field(default_factory=dict)


class ReplicateSettings(_Section):
    """Replicate. Same idea: the `*_input` dicts follow the model's own input schema."""

    image_model: str = "black-forest-labs/flux-schnell"
    image_input: dict = Field(default_factory=lambda: {"aspect_ratio": "16:9"})
    video_model: str = "minimax/video-01"
    video_input: dict = Field(default_factory=dict)


class VisualsSettings(_Section):
    default: VisualsMode = "plain"
    stock_source: Literal["auto", "pexels", "pixabay"] = "auto"
    footage_folder: str | None = None  # your own clips, named by scene number
    provider: Literal["fal", "replicate"] = "fal"
    style: str | None = Field(None, max_length=300)
    fallback: Literal["stock", "plain", "fail"] = "stock"
    max_ai_scenes: int = Field(15, ge=1, le=100)
    image_motion: Literal["none", "ken_burns"] = "ken_burns"
    timeout_seconds: int = Field(600, ge=30, le=3600)
    concurrency: int = Field(3, ge=1, le=8)
    fal: FalSettings = Field(default_factory=FalSettings)
    replicate: ReplicateSettings = Field(default_factory=ReplicateSettings)


class PipelineSettings(_Section):
    voiceover: VoiceoverSettings = Field(default_factory=VoiceoverSettings)
    visuals: VisualsSettings = Field(default_factory=VisualsSettings)
    video: VideoSettings = Field(default_factory=VideoSettings)

    def with_ai_model(self, mode: str, model: str | None) -> "PipelineSettings":
        """These settings with a job's own AI model in place of the configured provider's one.

        Only the model name changes: the provider's `*_input` values are kept, since models on one
        service mostly share names like aspect_ratio. A model that rejects them fails its scenes,
        which then use the fallback with the service's error shown.
        """
        if not model or mode not in ("ai_image", "ai_video"):
            return self
        if not MODEL_NAME.fullmatch(model):
            raise SettingsError(f"'{model}' is not a model name like owner/name")
        field = "image_model" if mode == "ai_image" else "video_model"
        service = getattr(self.visuals, self.visuals.provider).model_copy(update={field: model})
        visuals = self.visuals.model_copy(update={self.visuals.provider: service})
        return self.model_copy(update={"visuals": visuals})


def settings_path() -> Path:
    return Path(os.getenv("PIPELINE_CONFIG") or DEFAULT_FILE)


def _describe(path: Path, error: ValidationError) -> str:
    problems = [
        f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" if e["loc"] else e["msg"]
        for e in error.errors()
    ]
    return f"{path.name}: " + "; ".join(problems)


def merge(base: dict, over: dict) -> dict:
    """`over` laid on `base`. Sections merge key by key; a model's `*_input` dict is replaced whole,
    because its parameter names belong to that one model."""
    merged = dict(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict) and not key.endswith("_input"):
            merged[key] = merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def read_file() -> dict:
    """pipeline.yaml as plain data (empty if missing)."""
    path = settings_path()
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        raw = {}
    except yaml.YAMLError as exc:
        raise SettingsError(f"{path.name} is not valid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise SettingsError(f"{path.name} must contain settings as key: value pairs")
    return raw


def set_overrides_source(source: Callable[[], dict | None] | None) -> None:
    """Register where saved overrides come from (None removes it)."""
    global _overrides_source
    _overrides_source = source


def saved_overrides() -> dict:
    """What was saved from the dashboard. No source, or one that fails, means no overrides."""
    if _overrides_source is None:
        return {}
    try:
        data = _overrides_source()
    except Exception as exc:  # noqa: BLE001 - settings must still load without a database
        log.warning("Could not read the saved settings (%s: %s); using the file only", type(exc).__name__, exc)
        return {}
    return data if isinstance(data, dict) else {}


def load_settings() -> PipelineSettings:
    raw = merge(read_file(), saved_overrides())
    try:
        return PipelineSettings.model_validate(raw)
    except ValidationError as exc:
        raise SettingsError(_describe(settings_path(), exc)) from exc


def validate_overrides(overrides: dict) -> PipelineSettings:
    """The settings these overrides would give on top of the file; raises SettingsError if invalid."""
    unknown = set(overrides) - set(OVERRIDABLE)
    if unknown:
        raise SettingsError(f"Only {', '.join(OVERRIDABLE)} can be changed here, not {', '.join(sorted(unknown))}")
    try:
        return PipelineSettings.model_validate(merge(read_file(), overrides))
    except ValidationError as exc:
        raise SettingsError(_describe(settings_path(), exc)) from exc
