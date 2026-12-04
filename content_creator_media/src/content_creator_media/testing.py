"""Helpers for tests: stand-ins for the paid media calls (ElevenLabs, ffmpeg).

The media app's own tests and the backend's tests both use them.
"""

from content_creator_media import studio
from content_creator_media.models import Scene, Storyboard

STORYBOARD = Storyboard(
    scenes=[Scene(number=1, narration="n", visual_direction="v", duration_seconds=3)]
)


class MediaFakes:
    """Stands in for the voice service and ffmpeg, and records what ran."""

    def __init__(self) -> None:
        self.synth_calls: list[str] = []  # narration text sent to the voice service
        self.video_calls = 0
        self.rendered_visuals = None  # what the video step was given for each scene
        self.fail_produce = False  # makes the voice service fail
        self.fail_video = False  # makes the video render fail

    def synthesize(self, text, path, voice_id=None, settings=None):
        if self.fail_produce:
            raise RuntimeError("elevenlabs down")
        self.synth_calls.append(text)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"mp3")
        return path

    def assemble_video(self, storyboard, audio_dir, out_dir, on_scene=None, settings=None, visuals=None, image_motion="ken_burns"):
        self.rendered_visuals = visuals
        if self.fail_video:
            raise RuntimeError("ffmpeg down")
        self.video_calls += 1
        out_dir.mkdir(parents=True, exist_ok=True)
        final = out_dir / "final.mp4"
        final.write_bytes(b"mp4")
        total = len(storyboard.scenes)
        for i in range(1, total + 1):
            if on_scene:
                on_scene(i, total)
        return final


def install_media_fakes(monkeypatch, fake: MediaFakes | None = None):
    """Replace the voice service and ffmpeg with `fake` (a new MediaFakes if none is given)."""
    fake = fake or MediaFakes()
    monkeypatch.setattr(studio, "synthesize", fake.synthesize)
    monkeypatch.setattr(studio, "assemble_video", fake.assemble_video)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")  # so the voiceover step is not skipped
    return fake
