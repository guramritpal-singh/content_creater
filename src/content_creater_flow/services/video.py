import logging
import os
import subprocess
import time
import textwrap
from collections.abc import Callable
from pathlib import Path

import imageio_ffmpeg
import requests
from mutagen.mp3 import MP3
from PIL import Image, ImageColor, ImageDraw, ImageFont

from content_creater_flow.config.pipeline import VideoSettings, load_settings
from content_creater_flow.models import Scene, Storyboard

log = logging.getLogger(__name__)

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
FONT_CANDIDATES = [
    "C:/Windows/Fonts/arialbd.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def _font(size: int, custom_path: str | None = None) -> ImageFont.ImageFont:
    for candidate in ([custom_path] if custom_path else []) + FONT_CANDIDATES:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def render_overlay(text: str, path: Path, cfg: VideoSettings) -> Path:
    """Transparent PNG, the size of the video, holding the scene's on-screen text on a band."""
    cap = cfg.caption
    image = Image.new("RGBA", (cfg.width, cfg.height), (0, 0, 0, 0))
    if cap.enabled and text.strip():
        draw = ImageDraw.Draw(image)
        font = _font(cap.font_size, cap.font_path)
        lines = textwrap.wrap(text.strip(), width=cap.max_chars_per_line)
        line_height = round(cap.font_size * 1.24)
        block_height = line_height * len(lines)
        if cap.position == "top":
            top = cap.margin + 40
        elif cap.position == "center":
            top = (cfg.height - block_height) // 2
        else:
            top = cfg.height - cap.margin - block_height
        band = (*ImageColor.getrgb(cap.band_color), round(255 * cap.band_opacity))
        draw.rectangle([0, top - 40, cfg.width, top + block_height + 30], fill=band)
        text_color = (*ImageColor.getrgb(cap.text_color), 255)
        for i, line in enumerate(lines):
            width = draw.textlength(line, font=font)
            draw.text(
                ((cfg.width - width) / 2, top + i * line_height),
                line,
                font=font,
                fill=text_color,
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def fetch_stock_clip(keywords: list[str], dest: Path, cfg: VideoSettings) -> Path | None:
    """Download a landscape HD clip from Pexels. Returns None if unavailable or switched off."""
    api_key = os.getenv("PEXELS_API_KEY")
    if not cfg.stock_footage or not api_key or not keywords:
        log.debug("No stock footage for this scene (switched off, no key, or no keywords)")
        return None
    if dest.exists():
        log.info("Pexels: reusing the clip already downloaded for %r", " ".join(keywords[:3]))
        return dest
    log.info("Pexels: searching for %r", " ".join(keywords[:3]))
    try:
        response = requests.get(
            "https://api.pexels.com/videos/search",
            headers={"Authorization": api_key},
            params={
                "query": " ".join(keywords[:3]),
                "orientation": "landscape",
                "per_page": 5,
            },
            timeout=30,
        )
        response.raise_for_status()
        for video in response.json().get("videos", []):
            files = [
                f
                for f in video.get("video_files", [])
                if f.get("file_type") == "video/mp4" and 1280 <= (f.get("width") or 0) <= 1920
            ]
            if not files:
                continue
            data = requests.get(files[0]["link"], timeout=120)
            data.raise_for_status()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data.content)
            log.info("Pexels: downloaded a %.1f MB clip", len(data.content) / 1_000_000)
            return dest
        log.info("Pexels: no suitable clip found; using a plain background")
    except requests.RequestException as exc:
        log.warning("Pexels lookup failed (%s); using a plain background", exc)
    return None


def _run(cmd: list[str]) -> None:
    log.debug("ffmpeg: %s", " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        log.error("ffmpeg failed (exit %s):\n%s", result.returncode, result.stderr[-1500:])
        raise RuntimeError(f"ffmpeg failed:\n{result.stderr[-1500:]}")


def render_scene(
    scene: Scene, audio: Path | None, work_dir: Path, out_path: Path, cfg: VideoSettings
) -> Path:
    overlay = render_overlay(scene.on_screen_text, work_dir / f"overlay_{scene.number:02d}.png", cfg)
    clip = fetch_stock_clip(scene.footage_keywords, work_dir / f"clip_{scene.number:02d}.mp4", cfg)

    has_audio = audio is not None and audio.exists()
    duration = (
        MP3(str(audio)).info.length + cfg.scene_padding_seconds
        if has_audio
        else float(scene.duration_seconds)
    )

    size = f"{cfg.width}x{cfg.height}"
    background = "0x" + cfg.background_color.removeprefix("#")
    cmd = [FFMPEG, "-y"]
    if clip:
        cmd += ["-stream_loop", "-1", "-i", str(clip)]
    else:
        cmd += ["-f", "lavfi", "-i", f"color=c={background}:s={size}:r={cfg.fps}"]
    cmd += ["-loop", "1", "-framerate", str(cfg.fps), "-i", str(overlay)]
    if has_audio:
        cmd += ["-i", str(audio)]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]

    brighten = f",eq=brightness={cfg.footage_brightness}" if clip and cfg.footage_brightness else ""
    video_filter = (
        f"[0:v]scale={cfg.width}:{cfg.height}:force_original_aspect_ratio=increase,"
        f"crop={cfg.width}:{cfg.height},setsar=1,fps={cfg.fps}{brighten}[bg];"
        "[bg][1:v]overlay=0:0:format=auto[v]"
    )
    cmd += [
        "-filter_complex", video_filter,
        "-map", "[v]", "-map", "2:a",
        "-t", f"{duration:.2f}",
        "-c:v", "libx264", "-preset", cfg.encoder_preset, "-crf", str(cfg.quality_crf),
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "44100", "-ac", "2",
        str(out_path),
    ]
    _run(cmd)
    return out_path


def assemble_video(
    storyboard: Storyboard,
    audio_dir: Path,
    out_dir: Path,
    on_scene: Callable[[int, int], None] | None = None,
    settings: VideoSettings | None = None,
) -> Path:
    """Render every scene, then join them into out_dir/final.mp4."""
    cfg = settings or load_settings().video
    work_dir = out_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)

    scene_files = []
    total = len(storyboard.scenes)
    for index, scene in enumerate(storyboard.scenes, start=1):
        audio = audio_dir / f"scene_{scene.number:02d}.mp3"
        scene_out = work_dir / f"scene_{scene.number:02d}.mp4"
        if scene_out.exists() and scene_out.stat().st_size > 0:
            log.info("Scene %s: reusing the clip rendered in an earlier attempt", scene.number)  # resume
        else:
            # Render to a temp name and rename, so a crash never leaves a clip that looks finished.
            partial = scene_out.with_name(f"scene_{scene.number:02d}.part.mp4")
            started = time.monotonic()
            render_scene(scene, audio if audio.exists() else None, work_dir, partial, cfg)
            partial.replace(scene_out)
            log.info("Scene %s of %s rendered in %.1fs (%s)", index, total, time.monotonic() - started, "with narration" if audio.exists() else "silent")
        scene_files.append(scene_out)
        if on_scene:
            on_scene(index, total)

    list_file = work_dir / "concat.txt"
    list_file.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in scene_files),
        encoding="utf-8",
    )
    final = out_dir / "final.mp4"
    log.info("Joining %d scene clips into final.mp4", len(scene_files))
    _run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(final)])
    return final
