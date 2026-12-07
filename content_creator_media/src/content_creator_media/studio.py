"""Audio, visuals and video production, run after the draft (and optional approval).

Both steps are resumable: a step already marked done is skipped, and within a step
scenes whose output file already exists are reused, so a retry after a failure
continues where it stopped instead of paying for the same work again.
"""

import logging
import os
from pathlib import Path

from content_creator_media.config.pipeline import SettingsError, load_settings
from content_creator_media.models import Storyboard
from content_creator_media.ports import ProgressSink
from content_creator_media.audio.elevenlabs import synthesize
from content_creator_media.video.assemble import assemble_video
from content_creator_media.visuals import generate_visuals, load_all


log = logging.getLogger(__name__)


def _already_made(path: Path) -> bool:
    return path.exists() and path.stat().st_size > 0


def _prepare_visuals(
    folder: Path, storyboard: Storyboard, settings, mode: str, progress: ProgressSink
) -> dict:
    """Each scene's picture or clip, ready for the video step.

    AI visuals are their own step (planned when the job was created), so they can be seen as
    progress, resumed scene by scene and paid for once. Stock footage is quick, so it is
    fetched here as part of rendering; a plain background needs nothing.
    """
    ai = mode in ("ai_image", "ai_video")
    total = len(storyboard.scenes)

    def show(step: str):
        def report(done: int, count: int, visual) -> None:
            tag = visual.provider + (" fallback" if visual.note and visual.provider != settings.visuals.provider else "")
            progress.start(step, f"Scene {done} of {count} ({tag})")

        return report

    if ai and progress.status("visuals") not in (None, "done", "skipped"):
        models = getattr(settings.visuals, settings.visuals.provider)
        model = models.image_model if mode == "ai_image" else models.video_model
        log.info("Generating the visuals: mode %s, provider %s, model %s", mode, settings.visuals.provider, model)
        progress.start("visuals", f"Scene 0 of {total}")
        made = generate_visuals(storyboard, folder, settings, mode, on_scene=show("visuals"))
        fell_back = sum(1 for v in made.values() if v.note)
        progress.done("visuals", f"{fell_back} of {total} scenes used a fallback" if fell_back else None)
        return made
    if ai and progress.status("visuals") == "done":
        return load_all(folder)
    if mode == "plain":
        return {}
    # Stock footage, or AI visuals on a job that has no separate step: done inline.
    progress.start("video", "Preparing the visuals")
    return generate_visuals(storyboard, folder, settings, mode, on_scene=show("video"))


def produce(
    out_dir: Path,
    storyboard: Storyboard,
    voiceover: bool,
    make_video: bool,
    progress: ProgressSink,
    visuals_mode: str = "plain",
    visuals_model: str | None = None,
) -> None:
    """`visuals_model` is a job's own AI model, used instead of the one pipeline.yaml names."""
    audio_dir = out_dir / "audio"
    scenes = storyboard.scenes

    # Read pipeline.yaml once, before any paid call, so a typo fails fast and a resume picks up the fix.
    try:
        settings = load_settings().with_ai_model(visuals_mode, visuals_model)
    except SettingsError:
        for key in ("voiceover", "video"):
            if progress.status(key) not in (None, "done"):
                progress.start(key)  # so the failure is shown on the step it would have blocked
                break
        raise

    log.info(
        "Production settings: video %sx%s at %s fps, voice %s",
        settings.video.width, settings.video.height, settings.video.fps,
        settings.voiceover.voice_id or os.getenv("ELEVENLABS_VOICE_ID") or "default",
    )

    if voiceover and not progress.is_done("voiceover"):
        if not os.getenv("ELEVENLABS_API_KEY"):
            log.warning("ELEVENLABS_API_KEY is not set, so the voiceover is skipped")
            progress.skip("voiceover", "ELEVENLABS_API_KEY is not set")
        else:
            progress.start("voiceover", f"Scene 0 of {len(scenes)}")
            parts = []
            for i, scene in enumerate(scenes, start=1):
                path = audio_dir / f"scene_{scene.number:02d}.mp3"
                if _already_made(path):
                    log.info("Voiceover scene %s of %s: reusing the clip from an earlier attempt", i, len(scenes))
                else:
                    log.info("Voiceover scene %s of %s: %d chars of narration", i, len(scenes), len(scene.narration))
                    synthesize(scene.narration, path, settings=settings)
                parts.append(path)
                progress.start("voiceover", f"Scene {i} of {len(scenes)}")
            # MP3 frames can be concatenated directly for a full-length narration track.
            (audio_dir / "narration.mp3").write_bytes(
                b"".join(p.read_bytes() for p in parts)
            )
            log.info("Voiceover finished: %d scenes joined into narration.mp3", len(scenes))
            progress.done("voiceover")

    if make_video and not progress.is_done("video"):
        # The audio review, if the job has one, is a pause between the audio and the video. Once it
        # is approved its status is done and we go straight on to the video.
        if progress.status("audio_review") == "pending":
            if progress.status("voiceover") == "skipped":
                log.info("No audio was made, so there is nothing to review; going on to the video")
                progress.skip("audio_review", "There is no audio to review")
            else:
                log.info("Voiceover is ready; waiting for your approval before rendering the video")
                progress.start("audio_review")  # the job runner sees a waiting gate and pauses
                return

        visuals = _prepare_visuals(out_dir / "visuals", storyboard, settings, visuals_mode, progress)

        log.info("Rendering the video: %d scenes", len(scenes))
        progress.start("video", f"Scene 0 of {len(scenes)}")
        assemble_video(
            storyboard,
            audio_dir,
            out_dir / "video",
            on_scene=lambda i, total: progress.start("video", f"Scene {i} of {total}"),
            settings=settings.video,
            visuals=visuals,
            image_motion=settings.visuals.image_motion,
        )
        log.info("Video finished")
        progress.done("video")
