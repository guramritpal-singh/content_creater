import logging
import math
import subprocess
import time
import textwrap
from collections.abc import Callable
from pathlib import Path

import imageio_ffmpeg
from mutagen.mp3 import MP3
from PIL import Image, ImageColor, ImageDraw, ImageFont

from content_creater_flow.config.pipeline import VideoSettings, load_settings
from content_creater_flow.media.video import captions
from content_creater_flow.media.visuals.types import Visual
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


def _run(cmd: list[str]) -> None:
    log.debug("ffmpeg: %s", " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        log.error("ffmpeg failed (exit %s):\n%s", result.returncode, result.stderr[-1500:])
        raise RuntimeError(f"ffmpeg failed:\n{result.stderr[-1500:]}")


def _slow_zoom(cfg: VideoSettings, frames: int, zoom_in: bool) -> str:
    """A slow zoom (Ken Burns) on a still picture, so AI images are not frozen on screen.

    Works on a double-size copy of the picture so the movement stays smooth, and alternates
    between zooming in and out from scene to scene.
    """
    w2, h2 = cfg.width * 2, cfg.height * 2
    zoom = "min(zoom+0.0007,1.2)" if zoom_in else "if(eq(on,0),1.2,max(zoom-0.0007,1.0))"
    return (
        f"scale={w2}:{h2}:force_original_aspect_ratio=increase,crop={w2}:{h2},"
        f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d={frames}:s={cfg.width}x{cfg.height}:fps={cfg.fps}"
    )


def render_scene(
    scene: Scene,
    audio: Path | None,
    work_dir: Path,
    out_path: Path,
    cfg: VideoSettings,
    visual: Visual | None = None,
    image_motion: str = "ken_burns",
    zoom_in: bool = True,
) -> Path:
    """One scene as an MP4: its picture or clip, the caption and the narration."""
    has_audio = audio is not None and audio.exists()
    duration = (
        MP3(str(audio)).info.length + cfg.scene_padding_seconds
        if has_audio
        else float(scene.duration_seconds)
    )

    size = f"{cfg.width}x{cfg.height}"
    background = "0x" + cfg.background_color.removeprefix("#")
    kind = visual.kind if visual and visual.path else None
    moving_still = kind == "image" and image_motion == "ken_burns"

    cmd = [FFMPEG, "-y"]
    if kind == "video":
        cmd += ["-stream_loop", "-1", "-i", str(visual.path)]
    elif moving_still:
        cmd += ["-i", str(visual.path)]  # one frame in; the zoom makes the rest
    elif kind == "image":
        cmd += ["-loop", "1", "-framerate", str(cfg.fps), "-i", str(visual.path)]
    else:
        cmd += ["-f", "lavfi", "-i", f"color=c={background}:s={size}:r={cfg.fps}"]
    # Captions: a picture per spoken phrase (timed), or one whole-scene picture of the on-screen text.
    cap_pictures: list[tuple[Path, int, int, float, float]] = []
    if cfg.caption.enabled and cfg.caption.mode == "speech":
        speech_length = MP3(str(audio)).info.length if has_audio else duration
        for i, phrase in enumerate(captions.split_phrases(scene.narration, speech_length, cfg), start=1):
            png, w, h = captions.render_phrase(phrase.text, work_dir / f"cap_{scene.number:02d}_{i:02d}.png", cfg)
            cap_pictures.append((png, w, h, phrase.start, phrase.end))
    else:
        overlay = render_overlay(scene.on_screen_text, work_dir / f"overlay_{scene.number:02d}.png", cfg)
        cap_pictures.append((overlay, cfg.width, cfg.height, 0.0, duration))
    for png, *_ in cap_pictures:
        cmd += ["-loop", "1", "-framerate", str(cfg.fps), "-i", str(png)]
    audio_input = 1 + len(cap_pictures)
    if has_audio:
        cmd += ["-i", str(audio)]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]

    if moving_still:
        frames = math.ceil(duration * cfg.fps) + 2
        picture = f"{_slow_zoom(cfg, frames, zoom_in)},setsar=1"
    else:
        brighten = f",eq=brightness={cfg.footage_brightness}" if kind == "video" and cfg.footage_brightness else ""
        picture = (
            f"scale={cfg.width}:{cfg.height}:force_original_aspect_ratio=increase,"
            f"crop={cfg.width}:{cfg.height},setsar=1,fps={cfg.fps}{brighten}"
        )
    whole_frame = cfg.caption.mode != "speech" or not cfg.caption.enabled
    stages, previous = [f"[0:v]{picture}[bg]"], "bg"
    for i, (_, w, h, start, end) in enumerate(cap_pictures, start=1):
        label = "v" if i == len(cap_pictures) else f"c{i}"
        if whole_frame:
            place = "overlay=0:0:format=auto"
        else:
            y = captions.overlay_y(cfg.height, h, cfg)
            place = f"overlay=x=(W-w)/2:y={y}:enable='between(t,{start:.3f},{end:.3f})':format=auto"
        stages.append(f"[{previous}][{i}:v]{place}[{label}]")
        previous = label
    if not cap_pictures:
        stages.append("[bg]null[v]")
    video_filter = ";".join(stages)
    cmd += [
        "-filter_complex", video_filter,
        "-map", "[v]", "-map", f"{audio_input}:a",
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
    visuals: dict[int, Visual] | None = None,
    image_motion: str = "ken_burns",
) -> Path:
    """Render every scene, then join them into out_dir/final.mp4.

    `visuals` maps scene number to its picture or clip; a scene without one gets a plain background.
    """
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
            render_scene(
                scene, audio if audio.exists() else None, work_dir, partial, cfg,
                visual=(visuals or {}).get(scene.number), image_motion=image_motion,
                zoom_in=index % 2 == 1,
            )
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
