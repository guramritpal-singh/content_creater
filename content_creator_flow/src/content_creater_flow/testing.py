"""Helpers for tests: a stand-in for the paid agent calls (Claude), shared by the engine's and the backend's tests."""

from types import SimpleNamespace

from content_creater_flow.crews.content_crew.content_crew import ContentCrew
from content_creater_flow.models import Decision, Direction, FactCheck, Plan, Review, Scene, Storyboard

STRUCTURED = ("storyboard", "factcheck", "plan", "crosscheck", "decide")  # steps whose fake answer is a model

STORYBOARD = Storyboard(
    scenes=[Scene(number=1, narration="n", visual_direction="v", duration_seconds=3)]
)


class EngineFakes:
    """Stands in for the crew's agents and records which steps ran.

    Set `fail_steps` to make a step raise, and clear it to let a resume succeed.
    """

    def __init__(self) -> None:
        self.crew_calls: list[str] = []
        self.crew_inputs: dict[str, dict] = {}  # the latest inputs per step
        self.calls: list[tuple[str, dict]] = []  # every call, in order, with its inputs
        self.tools_given: dict[str, list | None] = {}  # the tools each step was run with (None: none)
        self.on_call = None  # called with the real step name on every call, from whichever thread makes it
        self.on_tools = None  # called with the tools when a step is run with tools
        self.fail_steps: set[str] = set()
        self.no_storyboard = False
        self.on_step = None  # called with the step name as each crew step starts
        self.responses: dict[str, list] = {}  # step -> answers to give in turn (text, or a Storyboard for 'storyboard')

    def in_order(self) -> list[str]:
        """`crew_calls`, with the steps that run at the same time (storyboard, packaging, thumbnail) in a fixed order,
        because their real order is not fixed."""
        rank = {"storyboard": 0, "packaging": 1, "thumbnail": 2}
        ordered: list[str] = []
        together: list[str] = []
        for call in [*self.crew_calls, None]:
            if call in rank:
                together.append(call)
                continue
            ordered += sorted(together, key=rank.get)
            together = []
            if call:
                ordered.append(call)
        return ordered

    def run_step(self, step: str, inputs: dict, tools=None):
        """`step` is a crew step. The three research specialists are one step to the tests: `crew_calls` and
        `crew_inputs` see them as 'research' (once), while `calls` and `tools_given` keep the real names."""
        shown = "research" if step.startswith("research_") else step
        self.tools_given[step] = tools
        if self.on_call:
            self.on_call(step)
        if tools and self.on_tools:
            self.on_tools(tools)  # lets a test play the agent using its tools
        first = step not in ("research_data", "research_myths")  # the team counts once
        if first:
            self.crew_calls.append(shown)
        self.crew_inputs[shown] = dict(inputs)
        self.calls.append((step, dict(inputs)))
        if first and self.on_step:
            self.on_step(shown)
        if step in self.fail_steps or shown in self.fail_steps:
            raise ValueError(f"{shown} failed")
        queued = self.responses.get(step) or self.responses.get(shown)
        if queued:
            answer = queued.pop(0) if len(queued) > 1 else queued[0]
            if step in STRUCTURED:
                return SimpleNamespace(raw="", pydantic=answer)
            return SimpleNamespace(raw=answer, pydantic=None)
        if step == "storyboard":
            return SimpleNamespace(raw="", pydantic=None if self.no_storyboard else STORYBOARD)
        if step == "factcheck":
            return SimpleNamespace(raw="", pydantic=FactCheck(claims=[]))
        if step == "plan":
            return SimpleNamespace(raw="", pydantic=Plan(researchers=[Direction(agent=n) for n in ("topic", "data", "myths")]))
        if step == "crosscheck":
            return SimpleNamespace(raw="", pydantic=Review(issues=[]))
        if step == "decide":
            return SimpleNamespace(raw="", pydantic=Decision(sends=[]))
        return SimpleNamespace(raw=f"{shown} output for {inputs['topic']}", pydantic=None)


def install_fakes(monkeypatch, fake: EngineFakes | None = None) -> EngineFakes:
    """Replace the agent calls with `fake` (a new EngineFakes if none is given)."""
    fake = fake or EngineFakes()
    monkeypatch.setattr(ContentCrew, "run_step", fake.run_step)
    # The fake answers are tiny stubs that would fail the length checks, so the revise loop is off unless a test
    # turns it on (monkeypatch.setenv("ENGINE_MAX_REVISIONS", "2")).
    monkeypatch.setenv("ENGINE_MAX_REVISIONS", "0")
    monkeypatch.setenv("ENGINE_FACTCHECK_ROUNDS", "0")  # the fact-check agent is only run by the tests that want it
    monkeypatch.setenv("ENGINE_REVIEW_ROUNDS", "0")  # nor the reviewer
    monkeypatch.setenv("ENGINE_PRODUCER", "off")  # nor the producer
    monkeypatch.setenv("ENGINE_TOOLS", "off")  # no web access in tests unless a test turns it on
    return fake
