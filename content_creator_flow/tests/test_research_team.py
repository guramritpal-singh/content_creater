"""The research team (three specialists at the same time) and the fact-checker that can send claims back."""

import threading

import pytest

from content_creater_flow import settings
from content_creater_flow.flows import ContentFlow, research_team
from content_creater_flow.models import Claim, FactCheck
from content_creater_flow.runtime.ports import memory_runtime
from content_creater_flow.runtime.steps import ENGINE_STEPS

PAYLOAD = {"job_id": "team1", "topic": "Alberta winters", "duration_minutes": 1}


def run(tmp_path, runtime=None):
    runtime = runtime or memory_runtime(ENGINE_STEPS)
    flow = ContentFlow(runtime=runtime)
    flow.kickoff({"crewai_trigger_payload": {**PAYLOAD, "output_dir": str(tmp_path)}})
    return flow, runtime


def claim(text="The average is -40", section="data", verdict="unsupported", fix="It is about -12."):
    return Claim(claim=text, section=section, verdict=verdict, fix=fix)


@pytest.fixture
def checking(monkeypatch):
    """The fact-check step on, with one round of sending claims back."""
    monkeypatch.setenv("ENGINE_FACTCHECK_ROUNDS", "1")


def steps_called(fakes, name):
    return [inputs for step, inputs in fakes.calls if step == name]


# ---- the team ------------------------------------------------------------------------------


def test_the_three_specialists_really_run_at_the_same_time(fakes, tmp_path):
    arrived = threading.Barrier(3, timeout=10)  # all three must be inside their call together, or this breaks

    def meet(step):
        if step.startswith("research_"):
            arrived.wait()

    fakes.on_call = meet
    run(tmp_path)
    assert sorted(step for step, _ in fakes.calls if step.startswith("research_")) == [
        "research_data", "research_myths", "research_topic",
    ]


def test_their_sections_become_one_brief_in_a_fixed_order(fakes, tmp_path):
    fakes.responses = {
        "research_topic": ["why it is cold"], "research_data": ["the numbers"], "research_myths": ["the myths"],
    }
    flow, runtime = run(tmp_path)

    brief = runtime.checkpoints.get("team1", "research")
    assert brief == flow.state.research
    order = [brief.index(h) for h in ("## Subject research", "## Data and facts", "## Myths and audience questions")]
    assert order == sorted(order)
    assert "why it is cold" in brief and "the numbers" in brief and "the myths" in brief


def test_the_script_is_written_from_the_whole_brief(fakes, tmp_path):
    fakes.responses = {"research_topic": ["alpha"], "research_data": ["beta"], "research_myths": ["gamma"]}
    run(tmp_path)
    given = steps_called(fakes, "script")[0]["research"]
    assert "alpha" in given and "beta" in given and "gamma" in given


def test_each_part_is_saved_on_its_own_so_a_claim_can_be_sent_back_later(fakes, tmp_path):
    fakes.responses = {"research_data": ["the numbers"]}
    _, runtime = run(tmp_path)
    assert runtime.checkpoints.get("team1", "research_data") == "the numbers"
    assert runtime.checkpoints.get("team1", "research_topic") is not None


def test_a_specialist_that_fails_fails_the_research_step(fakes, tmp_path):
    fakes.fail_steps = {"research_myths"}
    with pytest.raises(ValueError, match="research failed"):
        run(tmp_path)
    assert fakes.crew_calls == ["research"]  # nothing after it ran


# ---- the fact-checker ----------------------------------------------------------------------


def test_the_fact_check_is_a_step_of_its_own_and_can_be_turned_off(fakes, tmp_path):
    _, runtime = run(tmp_path)  # off, as in every test unless asked for
    assert runtime.progress("team1").status("factcheck") == "skipped"
    assert runtime.progress("team1").details["factcheck"] == "Fact-checking is turned off"
    assert "factcheck" not in fakes.crew_calls


def test_supported_claims_pass_and_the_brief_is_kept(fakes, checking, tmp_path):
    fakes.responses = {"factcheck": [FactCheck(claims=[claim("It is cold", "topic", "supported", "")])]}
    flow, runtime = run(tmp_path)

    assert fakes.crew_calls.count("factcheck") == 1
    assert [s for s, _ in fakes.calls if s == "research_data"] == ["research_data"]  # nobody was sent back
    assert runtime.progress("team1").details["factcheck"] == "Checked 1 claim(s); all supported"
    assert runtime.checkpoints.get("team1", "factcheck") == flow.state.research
    assert "Unverified" not in flow.state.research


def test_an_unsupported_claim_goes_back_to_the_specialist_who_wrote_it(fakes, checking, tmp_path):
    fakes.responses = {
        "research_data": ["Winters hit -40 every year.", "Winters average about -12 in January."],
        "factcheck": [FactCheck(claims=[claim()]), FactCheck(claims=[claim(verdict="supported", fix="")])],
    }
    flow, runtime = run(tmp_path)

    assert len(steps_called(fakes, "research_data")) == 2
    assert len(steps_called(fakes, "research_topic")) == len(steps_called(fakes, "research_myths")) == 1
    notes = steps_called(fakes, "research_data")[1]["revision_notes"]
    assert 'found this claim unsupported: "The average is -40"' in notes and "It is about -12." in notes
    assert "Winters hit -40 every year." in notes  # the specialist is shown what it wrote
    assert len(steps_called(fakes, "factcheck")) == 2  # and the brief is checked again
    assert "average about -12" in flow.state.research and "-40 every year" not in flow.state.research
    assert runtime.progress("team1").details["factcheck"] == "Checked 1 claim(s); sent back to Data; all supported now"
    assert runtime.progress("team1").status("research") == "done"  # sending a claim back does not reopen the research step
    assert runtime.checkpoints.get("team1", "research_data") == "Winters average about -12 in January."


def test_the_fact_checker_sees_the_brief_the_team_wrote(fakes, checking, tmp_path):
    fakes.responses = {"research_myths": ["Altitude is not the reason."]}
    run(tmp_path)
    assert "Altitude is not the reason." in steps_called(fakes, "factcheck")[0]["research"]


def test_a_claim_that_stays_doubtful_is_marked_unverified_for_the_script(fakes, checking, tmp_path):
    fakes.responses = {"factcheck": [FactCheck(claims=[claim()])]}  # flagged again after being sent back
    flow, runtime = run(tmp_path)

    assert len(steps_called(fakes, "factcheck")) == 2
    assert "## Unverified: do not state these as fact" in flow.state.research
    assert "- The average is -40 (unsupported): It is about -12." in flow.state.research
    assert runtime.progress("team1").details["factcheck"] == "Checked 1 claim(s); sent back to Data; 1 left unverified"
    assert steps_called(fakes, "script")[0]["research"] == flow.state.research


def test_a_claim_from_an_unknown_section_is_not_sent_anywhere(fakes, checking, tmp_path):
    fakes.responses = {"factcheck": [FactCheck(claims=[claim(section="elsewhere")])]}
    flow, runtime = run(tmp_path)
    assert len(steps_called(fakes, "factcheck")) == 1
    assert sum(1 for step, _ in fakes.calls if step.startswith("research_")) == 3
    assert "(unsupported)" in flow.state.research
    assert runtime.progress("team1").details["factcheck"] == "Checked 1 claim(s); 1 left unverified"


def test_with_zero_rounds_claims_are_only_marked_never_sent_back(fakes, monkeypatch, tmp_path):
    monkeypatch.setenv("ENGINE_FACTCHECK_ROUNDS", "0")
    fakes.responses = {"factcheck": [FactCheck(claims=[claim()])]}
    _, runtime = run(tmp_path)
    assert runtime.progress("team1").status("factcheck") == "skipped"  # off means off


def test_an_unreadable_answer_does_not_stop_the_job_and_says_so(fakes, checking, tmp_path):
    fakes.responses = {"factcheck": [None]}
    flow, runtime = run(tmp_path)
    assert runtime.progress("team1").details["factcheck"] == "The fact-check could not be read, so the research was not checked"
    assert steps_called(fakes, "script")  # the job went on
    assert "Unverified" not in flow.state.research


def test_the_most_it_will_send_back_is_the_number_of_rounds(fakes, monkeypatch, tmp_path):
    monkeypatch.setenv("ENGINE_FACTCHECK_ROUNDS", "3")
    fakes.responses = {"factcheck": [FactCheck(claims=[claim()])]}  # never satisfied
    run(tmp_path)
    assert len(steps_called(fakes, "factcheck")) == 4 and len(steps_called(fakes, "research_data")) == 4


# ---- resuming ------------------------------------------------------------------------------


def test_after_a_failed_fact_check_the_research_is_not_redone(fakes, checking, tmp_path):
    runtime = memory_runtime(ENGINE_STEPS)
    fakes.fail_steps = {"factcheck"}
    with pytest.raises(ValueError):
        run(tmp_path, runtime)
    assert runtime.progress("team1").status("research") == "done"

    fakes.fail_steps = set()
    run(tmp_path, runtime)
    assert sum(1 for step, _ in fakes.calls if step.startswith("research_")) == 3  # once, in the first attempt
    assert runtime.progress("team1").status("factcheck") == "done"


def test_a_resume_can_still_send_a_claim_back_because_each_part_was_saved(fakes, checking, tmp_path):
    runtime = memory_runtime(ENGINE_STEPS)
    fakes.fail_steps = {"script"}  # research and the fact-check finish, then the job fails
    with pytest.raises(ValueError):
        run(tmp_path, runtime)

    fakes.fail_steps = set()
    flow, _ = run(tmp_path, runtime)  # both are skipped: their checkpoints are there
    assert len(steps_called(fakes, "factcheck")) == 1
    assert flow.state.sections["data"] and flow.state.research == runtime.checkpoints.get("team1", "factcheck")


def test_a_job_from_before_the_team_existed_skips_the_fact_check_and_says_why(fakes, checking, tmp_path):
    runtime = memory_runtime(ENGINE_STEPS)
    runtime.checkpoints.save("team1", "research", "an old single brief")
    runtime.progress("team1").done("research")
    _, runtime = run(tmp_path, runtime)
    assert runtime.progress("team1").status("factcheck") == "skipped"
    assert "not saved" in runtime.progress("team1").details["factcheck"]
    assert steps_called(fakes, "script")[0]["research"] == "an old single brief"


# ---- the setting ---------------------------------------------------------------------------


@pytest.mark.parametrize("value,expected", [(None, 1), ("", 1), ("0", 0), ("2", 2), ("99", 3), ("-4", 0), ("lots", 1)])
def test_factcheck_rounds_setting(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("ENGINE_FACTCHECK_ROUNDS", raising=False)
    else:
        monkeypatch.setenv("ENGINE_FACTCHECK_ROUNDS", value)
    assert settings.factcheck_rounds() == expected


# ---- the helpers ---------------------------------------------------------------------------


def test_compose_leaves_out_empty_parts_and_lists_what_is_unverified_before_the_sources():
    text = research_team.compose(
        {"topic": "T", "data": "  ", "myths": "M"},
        [{"title": "A page", "url": "https://a.example"}],
        [claim()],
    )
    assert "## Data and facts" not in text
    assert text.index("## Subject research") < text.index("## Myths") < text.index("## Unverified") < text.index("## Sources")
    assert text.endswith("- A page - https://a.example")


def test_sources_are_added_once():
    class Page:
        def __init__(self, url, title):
            self.url, self.title = url, title

    known = [{"title": "A", "url": "https://a.example"}]
    merged = research_team.merge_sources(known, [Page("https://a.example", "A again"), Page("https://b.example", "B")])
    assert [s["url"] for s in merged] == ["https://a.example", "https://b.example"]


def test_claims_are_grouped_by_section_and_unknown_sections_are_dropped():
    grouped = research_team.by_section([claim(section="Data"), claim(section=" myths "), claim(section="x")])
    assert sorted(grouped) == ["data", "myths"]


def test_while_a_claim_is_sent_back_the_progress_shows_on_the_fact_check_step(fakes, checking, tmp_path):
    seen = []
    runtime = memory_runtime(ENGINE_STEPS)
    progress = runtime.progress("team1")
    real_start = progress.start
    progress.start = lambda key, detail=None: (seen.append((key, detail)), real_start(key, detail))[1]
    fakes.responses = {
        "research_data": ["old", "new"],
        "factcheck": [FactCheck(claims=[claim()]), FactCheck(claims=[claim(verdict="supported", fix="")])],
    }
    run(tmp_path, runtime)
    assert ("factcheck", "Sending 1 claim(s) back to: Data") in seen
    sent = seen.index(("factcheck", "Sending 1 claim(s) back to: Data"))
    script_starts = next(i for i, (key, _) in enumerate(seen) if key == "script")
    # Everything between the send-back and the next step belongs to the fact-check step: nothing moved the
    # finished research step back to running.
    assert sent < script_starts and all(key == "factcheck" for key, _ in seen[sent:script_starts])
