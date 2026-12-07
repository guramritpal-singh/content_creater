"""The flow checks each step's result and has the agent revise it, a few times at most."""

import pytest

from content_creater_flow import settings
from content_creater_flow.crews.content_crew.content_crew import STEP_TASKS, ContentCrew
from content_creater_flow.flows import ContentFlow
from content_creater_flow.models import Scene, Storyboard
from content_creater_flow.runtime.ports import memory_runtime
from content_creater_flow.runtime import cancel
from content_creater_flow.runtime.steps import ENGINE_STEPS

PAYLOAD = {"job_id": "rev1", "topic": "A topic", "duration_minutes": 1}  # one minute: about 150 words
GOOD = " ".join(["alpha"] * 150)
SHORT = " ".join(["alpha"] * 30)


def board(narration_words=150, seconds=60):
    half = " ".join(["alpha"] * (narration_words // 2))
    return Storyboard(scenes=[Scene(number=i, narration=half, visual_direction="v", footage_keywords=["k"], duration_seconds=seconds // 2) for i in (1, 2)])


@pytest.fixture
def revising(monkeypatch):
    monkeypatch.setenv("ENGINE_MAX_REVISIONS", "2")


def run(tmp_path, runtime=None):
    runtime = runtime or memory_runtime(ENGINE_STEPS)
    flow = ContentFlow(runtime=runtime)
    flow.kickoff({"crewai_trigger_payload": {**PAYLOAD, "output_dir": str(tmp_path)}})
    return flow, runtime


def script_calls(fakes):
    return [c for c in fakes.crew_calls if c == "script"]


def test_a_script_that_is_too_short_is_redone_and_only_the_good_one_is_kept(fakes, revising, tmp_path):
    fakes.responses = {"script": [SHORT, GOOD]}
    flow, runtime = run(tmp_path)

    assert len(script_calls(fakes)) == 2
    assert runtime.checkpoints.get("rev1", "script") == GOOD and flow.state.script == GOOD
    assert (tmp_path / "script.md").read_text(encoding="utf-8") == GOOD
    assert runtime.progress("rev1").details["script"] == "Passed after 1 revision(s)"


def test_the_agent_is_told_what_was_wrong_and_shown_its_earlier_attempt(fakes, revising, tmp_path):
    fakes.responses = {"script": [SHORT, GOOD]}
    run(tmp_path)

    first, second = [inputs for step, inputs in fakes.calls if step == "script"]
    assert first["revision_notes"] == ""
    assert "The script is 30 words" in second["revision_notes"] and SHORT in second["revision_notes"]


def test_a_good_first_attempt_is_not_revised(fakes, revising, tmp_path):
    fakes.responses = {"script": [GOOD]}
    _, runtime = run(tmp_path)
    assert len(script_calls(fakes)) == 1
    assert runtime.progress("rev1").details["script"] is None


def test_it_gives_up_after_the_limit_and_accepts_with_a_note(fakes, revising, tmp_path):
    fakes.responses = {"script": [SHORT]}  # always too short
    flow, runtime = run(tmp_path)
    assert len(script_calls(fakes)) == 3  # the first try and two revisions
    assert runtime.checkpoints.get("rev1", "script") == SHORT  # the job goes on with the best it got
    assert runtime.progress("rev1").details["script"].startswith("Accepted with 1 issue(s) left: The script is 30 words")
    assert runtime.progress("rev1").is_done("script") and runtime.progress("rev1").is_done("packaging")


def test_a_limit_of_zero_turns_the_loop_off(fakes, monkeypatch, tmp_path):
    monkeypatch.setenv("ENGINE_MAX_REVISIONS", "0")
    fakes.responses = {"script": [SHORT]}
    run(tmp_path)
    assert len(script_calls(fakes)) == 1


def test_a_storyboard_that_drops_lines_is_redone(fakes, revising, tmp_path):
    fakes.responses = {"script": [GOOD], "storyboard": [board(narration_words=60), board()]}
    flow, runtime = run(tmp_path)
    assert fakes.crew_calls.count("storyboard") == 2
    assert flow.state.storyboard == board() and runtime.progress("rev1").details["storyboard"] == "Passed after 1 revision(s)"


def test_a_package_with_a_long_title_is_redone(fakes, revising, tmp_path):
    bad = "## Best title\n" + "x" * 80 + "\n\n## Tags\na, b, c, d, e, f\n"
    ok = "## Best title\nA short title\n\n## Tags\na, b, c, d, e, f\n"
    fakes.responses = {"script": [GOOD], "storyboard": [board()], "packaging": [bad, ok]}
    _, runtime = run(tmp_path)
    assert fakes.crew_calls.count("packaging") == 2 and runtime.checkpoints.get("rev1", "packaging") == ok


def test_steps_finished_earlier_are_not_checked_or_redone_on_a_resume(fakes, revising, tmp_path):
    fakes.responses = {"script": [SHORT, GOOD]}
    _, runtime = run(tmp_path)
    calls = len(fakes.crew_calls)
    run(tmp_path, runtime)
    assert len(fakes.crew_calls) == calls  # nothing new was asked


def test_a_stop_request_lands_between_attempts(fakes, revising, tmp_path):
    fakes.responses = {"script": [SHORT, GOOD]}
    fakes.on_step = lambda step: cancel.request("rev1") if step == "script" else None
    try:
        with pytest.raises(cancel.JobCancelled):
            run(tmp_path)
        assert len(script_calls(fakes)) == 1  # it did not start the revision
    finally:
        cancel.clear("rev1")


# ---- the setting ---------------------------------------------------------------------------


@pytest.mark.parametrize("value,expected", [(None, 2), ("", 2), ("0", 0), ("1", 1), ("3", 3), ("99", 5), ("-4", 0), ("lots", 2)])
def test_the_revision_limit_is_read_safely(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("ENGINE_MAX_REVISIONS", raising=False)
    else:
        monkeypatch.setenv("ENGINE_MAX_REVISIONS", value)
    assert settings.max_revisions() == expected


# ---- the prompt ----------------------------------------------------------------------------


def test_every_step_prompt_gets_one_revision_placeholder_at_the_end():
    crew = ContentCrew()
    for step in STEP_TASKS:  # every crew step, including the research team and the fact-checker
        description = crew._task_for(step).description
        assert description.rstrip().endswith("{revision_notes}") and description.count("{revision_notes}") == 1
        assert crew._task_for(step).description.count("{revision_notes}") == 1  # adding it twice does nothing
