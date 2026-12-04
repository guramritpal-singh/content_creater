import re
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from content_creater_flow.config.pipeline import (
    DEFAULT_FILE,
    PipelineSettings,
    SettingsError,
    load_settings,
)
from content_creater_flow.crews.content_crew.describe import describe
from content_creater_flow.jobs import JobRequest, service
from content_creater_flow.models import Scene, Storyboard
from content_creater_flow.media import studio as production
from content_creater_flow.media.audio import elevenlabs as voiceover
from content_creater_flow.media.video import assemble as video
from content_creater_flow.media.visuals import http
from content_creater_flow.media.visuals.stock import StockProvider
from content_creater_flow.media.visuals.types import ProviderUnavailable, Visual
from content_creater_flow.persistence.progress import DbProgress as Progress


@pytest.fixture
def config(tmp_path, monkeypatch):
    """Write a pipeline.yaml to a temp file and point the app at it."""
    path = tmp_path / "pipeline.yaml"
    monkeypatch.setenv("PIPELINE_CONFIG", str(path))

    def write(text: str) -> Path:
        path.write_text(text, encoding="utf-8")
        return path

    return write


# ---- loading and validation ---------------------------------------------------------------


def test_shipped_defaults_match_the_original_hard_coded_behaviour(monkeypatch):
    monkeypatch.delenv("PIPELINE_CONFIG", raising=False)
    s = load_settings()
    assert (s.video.width, s.video.height, s.video.fps) == (1920, 1080, 30)
    assert s.video.background_color == "#0f172a" and s.video.quality_crf == 22
    assert s.video.encoder_preset == "veryfast" and s.video.scene_padding_seconds == 0.4
    assert s.video.caption.font_size == 84 and s.video.caption.max_chars_per_line == 30
    assert s.voiceover.voice_settings() == {"stability": 0.5, "similarity_boost": 0.75}
    assert DEFAULT_FILE.exists()


def test_missing_file_and_empty_file_mean_defaults(tmp_path, monkeypatch, config):
    monkeypatch.setenv("PIPELINE_CONFIG", str(tmp_path / "does-not-exist.yaml"))
    assert load_settings() == PipelineSettings()
    config("")
    assert load_settings() == PipelineSettings()


def test_only_what_you_write_changes(config):
    config("video:\n  fps: 24\n  caption:\n    position: top\n")
    s = load_settings()
    assert s.video.fps == 24 and s.video.caption.position == "top"
    assert s.video.width == 1920 and s.video.caption.font_size == 84


def test_edits_apply_without_a_restart(config):
    config("video:\n  fps: 24\n")
    assert load_settings().video.fps == 24
    config("video:\n  fps: 50\n")
    assert load_settings().video.fps == 50


@pytest.mark.parametrize(
    "text,expected",
    [
        ("video:\n  fps: 120\n", "video.fps"),
        ("video:\n  width: 1921\n", "video.width"),
        ("video:\n  background_color: red\n", "video.background_color"),
        ("video:\n  caption:\n    position: sideways\n", "video.caption.position"),
        ("video:\n  quality_crf: 99\n", "video.quality_crf"),
        ("voiceover:\n  stability: 2\n", "voiceover.stability"),
        ("voiceover:\n  speed: 3\n", "voiceover.speed"),
        ("video:\n  fpss: 30\n", "video.fpss"),  # a typo is an error, not silently ignored
        ("vidio:\n  fps: 30\n", "vidio"),
    ],
)
def test_invalid_values_are_rejected_naming_the_setting(config, text, expected):
    config(text)
    with pytest.raises(SettingsError) as error:
        load_settings()
    assert expected in str(error.value) and "pipeline.yaml" in str(error.value)


def test_broken_yaml_and_wrong_shape_are_clear_errors(config):
    config("video: [unclosed")
    with pytest.raises(SettingsError, match="not valid YAML"):
        load_settings()
    config("- just\n- a list\n")
    with pytest.raises(SettingsError, match="key: value"):
        load_settings()


# ---- voiceover ----------------------------------------------------------------------------


def test_voice_and_model_precedence_is_file_then_env_then_default(config, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_VOICE_ID", raising=False)
    monkeypatch.delenv("ELEVENLABS_MODEL", raising=False)
    cfg = load_settings().voiceover
    assert voiceover.resolve_voice_id(cfg) == voiceover.DEFAULT_VOICE_ID
    assert voiceover.resolve_model(cfg) == voiceover.DEFAULT_MODEL

    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "from-env")
    monkeypatch.setenv("ELEVENLABS_MODEL", "env-model")
    assert voiceover.resolve_voice_id(cfg) == "from-env"
    assert voiceover.resolve_model(cfg) == "env-model"

    config('voiceover:\n  voice_id: "from-file"\n  model: "file-model"\n')
    cfg = load_settings().voiceover
    assert voiceover.resolve_voice_id(cfg) == "from-file"  # the file wins over .env
    assert voiceover.resolve_model(cfg) == "file-model"


def test_only_set_voice_settings_are_sent(config):
    config("voiceover:\n  stability: 0.2\n  similarity_boost: null\n  speed: 1.1\n  use_speaker_boost: true\n")
    assert load_settings().voiceover.voice_settings() == {
        "stability": 0.2,
        "speed": 1.1,
        "use_speaker_boost": True,
    }


def test_synthesize_sends_the_configured_voice_and_settings(config, monkeypatch, tmp_path):
    config('voiceover:\n  voice_id: "abc123"\n  model: "m2"\n  stability: 0.9\n  similarity_boost: null\n  speed: 1.2\n')
    monkeypatch.setenv("ELEVENLABS_API_KEY", "key")
    sent = {}

    class Response:
        ok, content = True, b"mp3"

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, json=json, headers=headers)
        return Response()

    monkeypatch.setattr(voiceover.requests, "post", fake_post)
    out = voiceover.synthesize("Hello", tmp_path / "a.mp3")

    assert sent["url"].endswith("/abc123")
    assert sent["json"] == {
        "text": "Hello",
        "model_id": "m2",
        "voice_settings": {"stability": 0.9, "speed": 1.2},
    }
    assert out.read_bytes() == b"mp3"


# ---- video: captions ----------------------------------------------------------------------


def _alpha_rows(path: Path) -> list[int]:
    """Rows of the overlay that have anything drawn on them."""
    alpha = Image.open(path).split()[3]
    width, height = alpha.size
    return [y for y in range(height) if alpha.crop((0, y, width, y + 1)).getbbox()]


def _caption_cfg(config, extra: str = ""):
    config(f"video:\n  width: 640\n  height: 360\n  caption:\n    font_size: 24\n{extra}")
    return load_settings().video


@pytest.mark.parametrize("position", ["top", "center", "bottom"])
def test_caption_band_is_drawn_where_configured(config, tmp_path, position):
    cfg = _caption_cfg(config, f"    position: {position}\n    margin: 20\n")
    rows = _alpha_rows(video.render_overlay("Hello world", tmp_path / "o.png", cfg))
    middle = (rows[0] + rows[-1]) / 2
    assert {"top": middle < 120, "center": 120 < middle < 240, "bottom": middle > 240}[position]


def test_captions_can_be_switched_off(config, tmp_path):
    cfg = _caption_cfg(config, "    enabled: false\n")
    assert _alpha_rows(video.render_overlay("Hello", tmp_path / "o.png", cfg)) == []


def test_empty_scene_text_draws_nothing(config, tmp_path):
    cfg = _caption_cfg(config)
    assert _alpha_rows(video.render_overlay("   ", tmp_path / "o.png", cfg)) == []


def test_band_opacity_and_colors_are_applied(config, tmp_path):
    cfg = _caption_cfg(config, '    band_color: "#ff0000"\n    band_opacity: 0.5\n    position: bottom\n    margin: 20\n')
    image = Image.open(video.render_overlay("Hi", tmp_path / "o.png", cfg))
    band_row = _alpha_rows(tmp_path / "o.png")[0]
    r, g, b, a = image.getpixel((5, band_row))  # far left: band only, no text
    assert (r, g, b) == (255, 0, 0) and a == 128


def test_overlay_matches_the_configured_video_size(config, tmp_path):
    cfg = _caption_cfg(config)
    assert Image.open(video.render_overlay("x", tmp_path / "o.png", cfg)).size == (640, 360)


# ---- video: encoding ----------------------------------------------------------------------


def _scene_command(config, monkeypatch, tmp_path, yaml_text: str, with_clip: bool):
    config(yaml_text)
    cfg = load_settings().video
    captured = {}
    monkeypatch.setattr(video, "_run", lambda cmd: captured.setdefault("cmd", cmd))
    visual = Visual(1, "video", tmp_path / "clip.mp4", "stock") if with_clip else None
    scene = Scene(number=1, narration="n", on_screen_text="Hi", visual_direction="v", duration_seconds=3)
    video.render_scene(scene, None, tmp_path, tmp_path / "out.mp4", cfg, visual=visual)
    return captured["cmd"]


def test_ffmpeg_command_uses_the_configured_size_fps_and_quality(config, monkeypatch, tmp_path):
    cmd = _scene_command(
        config, monkeypatch, tmp_path,
        'video:\n  width: 1280\n  height: 720\n  fps: 24\n  background_color: "#112233"\n'
        "  quality_crf: 18\n  encoder_preset: slow\n",
        with_clip=False,
    )
    joined = " ".join(cmd)
    assert "color=c=0x112233:s=1280x720:r=24" in joined
    assert "-preset slow" in joined and "-crf 18" in joined
    assert "scale=1280:720" in joined and "fps=24" in joined
    assert "eq=brightness" not in joined  # plain background is never darkened


def test_footage_brightness_only_applies_to_video_clips(config, monkeypatch, tmp_path):
    cmd = _scene_command(config, monkeypatch, tmp_path, "video:\n  footage_brightness: -0.3\n", with_clip=True)
    assert "eq=brightness=-0.3" in " ".join(cmd)
    cmd = _scene_command(config, monkeypatch, tmp_path, "video:\n  footage_brightness: 0\n", with_clip=True)
    assert "eq=brightness" not in " ".join(cmd)


def test_stock_footage_can_be_switched_off_even_with_a_key(config, monkeypatch, tmp_path):
    config("video:\n  stock_footage: false\n")
    monkeypatch.setenv("PEXELS_API_KEY", "key")
    monkeypatch.setattr(http.requests, "request", lambda *a, **k: pytest.fail("Pexels must not be called"))
    provider = StockProvider(load_settings())
    assert "switched off" in provider.unavailable_reason()
    scene = Scene(number=1, narration="n", visual_direction="v", duration_seconds=3, footage_keywords=["robot"])
    with pytest.raises(ProviderUnavailable):
        provider.generate(scene, tmp_path)


def test_a_real_render_comes_out_at_the_configured_size(config, tmp_path):
    config("video:\n  width: 320\n  height: 180\n  fps: 10\n  quality_crf: 35\n  encoder_preset: ultrafast\n")
    storyboard = Storyboard(scenes=[
        Scene(number=1, narration="n", on_screen_text="First", visual_direction="v", duration_seconds=1),
        Scene(number=2, narration="n", on_screen_text="", visual_direction="v", duration_seconds=1),
    ])
    final = video.assemble_video(storyboard, tmp_path / "audio", tmp_path / "video")
    assert final.exists() and final.stat().st_size > 0
    info = subprocess.run([video.FFMPEG, "-i", str(final)], capture_output=True, text=True).stderr
    assert "320x180" in info and re.search(r"\b10 fps\b", info)


# ---- running a job ------------------------------------------------------------------------


def test_a_broken_settings_file_fails_before_any_paid_call_and_names_the_step(config, monkeypatch, tmp_path):
    config("video:\n  fps: 500\n")
    monkeypatch.setattr(production, "synthesize", lambda *a, **k: pytest.fail("voiceover must not start"))
    job = service.create_job(JobRequest(topic="Settings test"), start=False)
    progress = Progress(job["id"])
    storyboard = Storyboard(scenes=[Scene(number=1, narration="n", visual_direction="v", duration_seconds=1)])

    with pytest.raises(SettingsError, match="video.fps"):
        production.produce(tmp_path, storyboard, True, True, progress)
    assert progress.status("voiceover") == "running"  # the job runner then marks it failed


def test_overview_reports_the_settings_file_and_survives_a_broken_one(config):
    config("video:\n  fps: 500\n")
    overview = describe()
    assert "video.fps" in overview["settings_error"]
    assert overview["config_files"]["pipeline"].endswith("pipeline.yaml")
    video_node = next(n for n in overview["pipeline"] if n["key"] == "video")
    assert video_node["settings"]["Output"] == "1920x1080, 30 fps"  # shows defaults, not a crash

    config("video:\n  fps: 24\n")
    overview = describe()
    assert overview["settings_error"] is None
    assert next(n for n in overview["pipeline"] if n["key"] == "video")["settings"]["Output"] == "1920x1080, 24 fps"
