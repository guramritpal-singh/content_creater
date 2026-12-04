"""Helpers for tests: a stand-in for the paid agent calls (Claude), shared by the engine's and the backend's tests."""

from types import SimpleNamespace

from content_creater_flow.crews.content_crew.content_crew import ContentCrew
from content_creater_flow.models import Scene, Storyboard

STORYBOARD = Storyboard(
    scenes=[Scene(number=1, narration="n", visual_direction="v", duration_seconds=3)]
)


class EngineFakes:
    """Stands in for the crew's agents and records which steps ran.

    Set `fail_steps` to make a step raise, and clear it to let a resume succeed.
    """

    def __init__(self) -> None:
        self.crew_calls: list[str] = []
        self.crew_inputs: dict[str, dict] = {}
        self.fail_steps: set[str] = set()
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


def install_fakes(monkeypatch, fake: EngineFakes | None = None) -> EngineFakes:
    """Replace the agent calls with `fake` (a new EngineFakes if none is given)."""
    fake = fake or EngineFakes()
    monkeypatch.setattr(ContentCrew, "run_step", fake.run_step)
    return fake
