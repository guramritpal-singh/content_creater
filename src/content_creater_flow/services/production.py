"""Voiceover and video production, run after the draft (and optional approval).

Both steps are resumable: a step already marked done is skipped, and within a step
scenes whose output file already exists are reused, so a retry after a failure
continues where it stopped instead of paying for the same work again.
"""

import os
from pathlib import Path

from content_creater_flow.config.pipeline import SettingsError, load_settings
from content_creater_flow.models import Storyboard
from content_creater_flow.services.progress import Progress
from content_creater_flow.services.video import assemble_video
from content_creater_flow.services.voiceover import synthesize


def _already_made(path: Path) -> bool:
    return path.exists() and path.stat().st_size > 0


def produce(
    out_dir: Path,
    storyboard: Storyboard,
    voiceover: bool,
    make_video: bool,
    progress: Progress,
) -> None:
    audio_dir = out_dir / "audio"
    scenes = storyboard.scenes

    # Read pipeline.yaml once, before any paid call, so a typo fails fast and a resume picks up the fix.
    try:
        settings = load_settings()
    except SettingsError:
        for key in ("voiceover", "video"):
            if progress.status(key) not in (None, "done"):
                progress.start(key)  # so the failure is shown on the step it would have blocked
                break
        raise

    if voiceover and not progress.is_done("voiceover"):
        if not os.getenv("ELEVENLABS_API_KEY"):
            progress.skip("voiceover", "ELEVENLABS_API_KEY is not set")
        else:
            progress.start("voiceover", f"Scene 0 of {len(scenes)}")
            parts = []
            for i, scene in enumerate(scenes, start=1):
                path = audio_dir / f"scene_{scene.number:02d}.mp3"
                if not _already_made(path):
                    synthesize(scene.narration, path, settings=settings)
                parts.append(path)
                progress.start("voiceover", f"Scene {i} of {len(scenes)}")
            # MP3 frames can be concatenated directly for a full-length narration track.
            (audio_dir / "narration.mp3").write_bytes(
                b"".join(p.read_bytes() for p in parts)
            )
            progress.done("voiceover")

    if make_video and not progress.is_done("video"):
        progress.start("video", f"Scene 0 of {len(scenes)}")
        assemble_video(
            storyboard,
            audio_dir,
            out_dir / "video",
            on_scene=lambda i, total: progress.start("video", f"Scene {i} of {total}"),
            settings=settings.video,
        )
        progress.done("video")
