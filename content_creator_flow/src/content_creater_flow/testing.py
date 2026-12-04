"""Helpers for tests: stand-ins for the paid calls (Claude, ElevenLabs, ffmpeg).

The engine's own tests and the backend's tests both use them, so the same fakes stand in
for the same calls everywhere.
"""

from types import SimpleNamespace

from content_creater_flow.crews.content_crew.content_crew import ContentCrew
from content_creater_flow.media import studio
from content_creater_flow.models import Scene, Storyboard

STORYBOARD = Storyboard(
    scenes=[Scene(number=1, narration="n", visual_direction="v", duration_seconds=3)]
)


class Fakes:
    """Stands in for the paid calls (Claude, ElevenLabs, ffmpeg) and records what ran.

    The real ContentFlow, job service, production logic (including the approval pauses) and
    database all run. Set `fail_steps` / `fail_produce` to make a call raise, and clear them to let
    a resume succeed.
    """

    def __init__(self) -> None:
        self.crew_calls: list[str] = []
        self.crew_inputs: dict[str, dict] = {}
        self.synth_calls: list[str] = []  # narration text sent to the voice service
        self.video_calls = 0
        self.rendered_visuals = None  # what the video step was given for each scene
        self.fail_steps: set[str] = set()
        self.fail_produce = False  # makes the voice service fail
        self.fail_video = False  # makes the video render fail
        self.no_storyboard = False
        self.on_step = None  # called with the step name as each crew step starts

    def run_step(self, step: str, inputs: dict):
        self.crew_calls.append(step)
        self.crew_inputs[step] = dict(inputs)
        if self.on_step:
            self.on_step(step)
        if step in self.fail_steps:
            raise ValueError(f"{step} failed")
        if step == "storyboard":
            return SimpleNamespace(raw="", pydantic=None if self.no_storyboard else STORYBOARD)
        return SimpleNamespace(raw=f"{step} output for {inputs['topic']}", pydantic=None)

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


def install_fakes(monkeypatch) -> Fakes:
    """Replace the paid calls with a Fakes instance. Pass pytest's monkeypatch fixture."""
    fake = Fakes()
    monkeypatch.setattr(ContentCrew, "run_step", fake.run_step)
    monkeypatch.setattr(studio, "synthesize", fake.synthesize)
    monkeypatch.setattr(studio, "assemble_video", fake.assemble_video)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")  # so the voiceover step is not skipped
    return fake
