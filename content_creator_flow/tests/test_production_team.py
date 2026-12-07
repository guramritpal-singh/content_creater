"""The producer, the production team (storyboard, packaging, thumbnail at the same time) and the reviewer."""

import threading

import pytest

from content_creater_flow.flows import ContentFlow
from content_creater_flow.models import Decision, Direction, Issue, Plan, Review, Send
from content_creater_flow.runtime.ports import memory_runtime
from content_creater_flow.runtime.steps import ENGINE_STEPS

PAYLOAD = {"job_id": "prod1", "topic": "Alberta winters", "duration_minutes": 1}


def run(tmp_path, runtime=None):
    runtime = runtime or memory_runtime(ENGINE_STEPS)
    flow = ContentFlow(runtime=runtime)
    flow.kickoff({"crewai_trigger_payload": {**PAYLOAD, "output_dir": str(tmp_path)}})
    return flow, runtime


def called(fakes, name):
    return [inputs for step, inputs in fakes.calls if step == name]


def count(fakes, name):
    return len(called(fakes, name))


@pytest.fixture
def reviewing(monkeypatch):
    """The review on, with one round of sending pieces back."""
    monkeypatch.setenv("ENGINE_REVIEW_ROUNDS", "1")


@pytest.fixture
def producing(monkeypatch):
    monkeypatch.setenv("ENGINE_PRODUCER", "on")


def plan(*names, factcheck=True, focus="Stay on the cold."):
    return Plan(researchers=[Direction(agent=n, instruction=focus) for n in names], factcheck=factcheck)


# ---- the production team ---------------------------------------------------------------------


def test_the_storyboard_packaging_and_thumbnail_really_run_at_the_same_time(fakes, tmp_path):
    arrived = threading.Barrier(3, timeout=10)  # all three must be inside their call together, or this breaks

    def meet(step):
        if step in ("storyboard", "packaging", "thumbnail"):
            arrived.wait()

    fakes.on_call = meet
    run(tmp_path)
    assert sorted(s for s, _ in fakes.calls if s in ("storyboard", "packaging", "thumbnail")) == [
        "packaging", "storyboard", "thumbnail",
    ]


def test_the_thumbnail_is_saved_as_a_checkpoint_and_a_file(fakes, tmp_path):
    fakes.responses = {"thumbnail": ["A frozen lake, text: MINUS 40"]}
    flow, runtime = run(tmp_path)

    assert runtime.checkpoints.get("prod1", "thumbnail") == "A frozen lake, text: MINUS 40"
    assert (tmp_path / "thumbnail_concept.md").read_text(encoding="utf-8") == "A frozen lake, text: MINUS 40"
    assert runtime.progress("prod1").status("thumbnail") == "done"


def test_the_packaging_no_longer_waits_for_the_storyboard(fakes, tmp_path):
    run(tmp_path)
    assert called(fakes, "packaging")[0]["storyboard"] == ""


def test_a_finished_production_step_is_not_run_again_on_resume(fakes, tmp_path):
    runtime = memory_runtime(ENGINE_STEPS)
    fakes.fail_steps = {"thumbnail"}
    with pytest.raises(Exception):
        run(tmp_path, runtime)
    assert runtime.progress("prod1").status("storyboard") == "done"  # the others finished while it failed

    fakes.fail_steps = set()
    before = {k: count(fakes, k) for k in ("storyboard", "packaging", "thumbnail")}
    run(tmp_path, runtime)
    assert count(fakes, "storyboard") == before["storyboard"]
    assert count(fakes, "packaging") == before["packaging"]
    assert count(fakes, "thumbnail") == before["thumbnail"] + 1


# ---- the reviewer ------------------------------------------------------------------------------


def test_the_reviewer_is_not_run_when_the_review_is_off(fakes, tmp_path):
    flow, runtime = run(tmp_path)
    assert count(fakes, "crosscheck") == 0
    assert runtime.progress("prod1").status("crosscheck") == "skipped"


def test_a_clean_review_sends_nothing_back(fakes, tmp_path, reviewing):
    flow, runtime = run(tmp_path)
    progress = runtime.progress("prod1")
    assert count(fakes, "crosscheck") == 1 and count(fakes, "storyboard") == 1
    assert progress.status("crosscheck") == "done" and progress.details["crosscheck"] == "No problems found"
    assert "No problems left." in (tmp_path / "review.md").read_text(encoding="utf-8")


def test_a_problem_in_the_scenes_sends_only_the_storyboard_back(fakes, tmp_path, reviewing):
    fakes.responses = {
        "crosscheck": [Review(issues=[Issue(target="storyboard", problem="Scene 4 has nothing to show")]), Review(issues=[])],
    }
    flow, runtime = run(tmp_path)

    assert count(fakes, "storyboard") == 2
    assert count(fakes, "script") == count(fakes, "packaging") == count(fakes, "thumbnail") == 1
    assert "Scene 4 has nothing to show" in called(fakes, "storyboard")[-1]["revision_notes"]
    assert runtime.progress("prod1").details["crosscheck"] == "Found 1 problem(s); sent back: Storyboard; all resolved"
    assert runtime.progress("prod1").status("storyboard") == "done"  # the redo does not reopen the finished step


def test_a_problem_in_the_script_makes_everything_after_it_again(fakes, tmp_path, reviewing):
    fakes.responses = {
        "crosscheck": [Review(issues=[Issue(target="script", problem="Section 2 never explains the cause")]), Review(issues=[])],
    }
    run(tmp_path)

    assert count(fakes, "script") == 2
    assert "Section 2 never explains the cause" in called(fakes, "script")[-1]["revision_notes"]
    for step in ("storyboard", "packaging", "thumbnail"):
        assert count(fakes, step) == 2, step
    assert called(fakes, "storyboard")[-1]["revision_notes"] == ""  # they only follow the new script


def test_problems_left_after_the_last_round_are_reported_not_hidden(fakes, tmp_path, reviewing):
    issue = Issue(target="thumbnail", problem="It promises a storm the video never shows")
    fakes.responses = {"crosscheck": [Review(issues=[issue])]}  # the reviewer keeps finding it
    flow, runtime = run(tmp_path)

    assert count(fakes, "thumbnail") == 2 and count(fakes, "crosscheck") == 2
    assert runtime.progress("prod1").details["crosscheck"] == "Found 1 problem(s); sent back: Thumbnail; 1 left"
    assert "It promises a storm the video never shows" in (tmp_path / "review.md").read_text(encoding="utf-8")


def test_an_unreadable_review_does_not_stop_the_job(fakes, tmp_path, reviewing):
    fakes.responses = {"crosscheck": [None]}
    flow, runtime = run(tmp_path)
    assert runtime.progress("prod1").status("crosscheck") == "done"
    assert "could not be read" in runtime.progress("prod1").details["crosscheck"]


def test_a_finished_review_is_not_run_again_on_resume(fakes, tmp_path, reviewing):
    runtime = memory_runtime(ENGINE_STEPS)
    run(tmp_path, runtime)
    run(tmp_path, runtime)
    assert count(fakes, "crosscheck") == 1


# ---- the producer -----------------------------------------------------------------------------


def test_the_producer_chooses_the_researchers_and_gives_each_a_focus(fakes, tmp_path, producing):
    fakes.responses = {"plan": [plan("topic", "myths", focus="Stay on the Arctic air.")]}
    flow, runtime = run(tmp_path)

    researched = sorted(s for s, _ in fakes.calls if s.startswith("research_"))
    assert researched == ["research_myths", "research_topic"]  # no data researcher
    assert called(fakes, "research_topic")[0]["direction"] == "Stay on the Arctic air."
    assert runtime.progress("prod1").details["plan"] == "Researchers: Subject, Myths"
    assert set(flow.state.sections) == {"topic", "myths"}
    assert "## Data and facts" not in flow.state.research


def test_the_producer_can_say_the_fact_check_is_not_needed(fakes, tmp_path, producing, monkeypatch):
    monkeypatch.setenv("ENGINE_FACTCHECK_ROUNDS", "1")
    fakes.responses = {"plan": [plan("topic", factcheck=False)]}
    flow, runtime = run(tmp_path)
    assert count(fakes, "factcheck") == 0
    assert runtime.progress("prod1").status("factcheck") == "skipped"
    assert runtime.progress("prod1").details["plan"].endswith("no fact-check needed")


def test_a_plan_that_cannot_be_used_means_the_whole_team_works(fakes, tmp_path, producing):
    fakes.responses = {"plan": [None]}
    flow, runtime = run(tmp_path)
    assert sorted(s for s, _ in fakes.calls if s.startswith("research_")) == ["research_data", "research_myths", "research_topic"]
    assert runtime.progress("prod1").status("plan") == "done"


def test_the_plan_is_restored_on_resume_without_asking_again(fakes, tmp_path, producing):
    runtime = memory_runtime(ENGINE_STEPS)
    fakes.responses = {"plan": [plan("topic")]}
    fakes.fail_steps = {"script"}
    with pytest.raises(Exception):
        run(tmp_path, runtime)

    fakes.fail_steps = set()
    flow, _ = run(tmp_path, runtime)
    assert count(fakes, "plan") == 1
    assert flow.state.plan is not None and [d.agent for d in flow.state.plan.researchers] == ["topic"]


def test_the_producer_off_means_the_whole_team_and_no_plan_call(fakes, tmp_path):
    flow, runtime = run(tmp_path)
    assert count(fakes, "plan") == 0 and flow.state.plan is None
    assert runtime.progress("prod1").status("plan") == "skipped"


def test_the_producer_decides_what_the_review_sends_back(fakes, tmp_path, reviewing, producing):
    fakes.responses = {
        "crosscheck": [
            Review(issues=[
                Issue(target="storyboard", problem="Scene 4 has nothing to show"),
                Issue(target="packaging", problem="The title is a little dull"),
            ]),
            Review(issues=[]),
        ],
        "decide": [Decision(sends=[Send(agent="storyboard", instruction="Give scene 4 a visual")])],  # the title is only taste
    }
    flow, runtime = run(tmp_path)

    assert count(fakes, "storyboard") == 2 and count(fakes, "packaging") == 1
    assert "Give scene 4 a visual" in called(fakes, "storyboard")[-1]["revision_notes"]
    assert "Scene 4 has nothing to show" in called(fakes, "decide")[0]["review"]


def test_the_producer_can_decide_to_ship_with_problems_left(fakes, tmp_path, reviewing, producing):
    fakes.responses = {
        "crosscheck": [Review(issues=[Issue(target="packaging", problem="The title is a little dull")])],
        "decide": [Decision(sends=[])],
    }
    flow, runtime = run(tmp_path)

    assert count(fakes, "packaging") == 1 and count(fakes, "crosscheck") == 1
    assert runtime.progress("prod1").details["crosscheck"] == "Found 1 problem(s); 1 left"
    assert "the producer decided to ship" in (tmp_path / "review.md").read_text(encoding="utf-8")


def test_an_unreadable_decision_falls_back_to_sending_every_problem_back(fakes, tmp_path, reviewing, producing):
    fakes.responses = {
        "crosscheck": [Review(issues=[Issue(target="thumbnail", problem="Too much text")]), Review(issues=[])],
        "decide": [None],
    }
    run(tmp_path)
    assert count(fakes, "thumbnail") == 2


# ---- a fact-check that checked nothing ---------------------------------------------------------


def test_a_fact_check_that_lists_no_claims_is_asked_again_and_then_reported_as_not_done(fakes, tmp_path, monkeypatch):
    monkeypatch.setenv("ENGINE_FACTCHECK_ROUNDS", "1")
    monkeypatch.setenv("ENGINE_MAX_REVISIONS", "1")
    flow, runtime = run(tmp_path)  # the stand-in fact-checker always lists nothing

    assert count(fakes, "factcheck") == 2  # the empty answer was sent back once
    assert "You listed no claims" in called(fakes, "factcheck")[-1]["revision_notes"]
    assert runtime.progress("prod1").details["factcheck"] == "The fact-checker listed no claims, so the research was not checked"
