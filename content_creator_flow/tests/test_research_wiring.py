"""The researcher gets web tools (when allowed), and what it looked at is listed, saved and checked."""

import json
import threading

import pytest

from content_creater_flow import settings
from content_creater_flow.crews.content_crew.content_crew import TOOL_INSTRUCTIONS
from content_creater_flow.flows import ContentFlow, checks, content_flow
from content_creater_flow.runtime.ports import memory_runtime
from content_creater_flow.runtime import cancel
from content_creater_flow.runtime.steps import ENGINE_STEPS
from content_creater_flow.tools import ResearchSession
from content_creater_flow.tools.fetch import Page
from content_creater_flow.tools.search import SearchResult

PAYLOAD = {"job_id": "res1", "topic": "The sky", "duration_minutes": 1}
SEEN = "https://example.org/sky"


class FakeProvider:
    name = "fake"

    def search(self, query, max_results=5):
        return [SearchResult("Sky facts", SEEN, "Why the sky is blue")]


def fake_reader(url):
    return Page(url=url, title="Sky facts", text="Rayleigh scattering.", truncated=False)


@pytest.fixture
def web(monkeypatch):
    """Tools on, with a search and a page reader that never touch the internet."""
    monkeypatch.setenv("ENGINE_TOOLS", "on")
    made = []

    def make(max_searches=8, max_fetches=6, on_activity=None):
        session = ResearchSession(
            provider=FakeProvider(), reader=fake_reader, max_searches=max_searches, max_fetches=max_fetches,
            on_activity=on_activity,
        )
        made.append(session)
        return session

    monkeypatch.setattr(content_flow, "ResearchSession", make)
    return made


def run(tmp_path, runtime=None):
    runtime = runtime or memory_runtime(ENGINE_STEPS)
    flow = ContentFlow(runtime=runtime)
    flow.kickoff({"crewai_trigger_payload": {**PAYLOAD, "output_dir": str(tmp_path)}})
    return flow, runtime


def play_agent(tools):
    search, read = tools
    search.session.search("why is the sky blue")
    search.session.fetch(SEEN)


SPECIALIST_STEPS = ("research_topic", "research_data", "research_myths")


def test_with_tools_off_nobody_gets_any(fakes, tmp_path):
    run(tmp_path)
    assert all(tools is None for tools in fakes.tools_given.values())
    assert not (tmp_path / "sources.json").exists()


def test_the_research_team_and_the_fact_checker_get_tools_and_nobody_else(fakes, web, monkeypatch, tmp_path):
    monkeypatch.setenv("ENGINE_FACTCHECK_ROUNDS", "1")
    fakes.on_tools = play_agent
    run(tmp_path)
    for step in (*SPECIALIST_STEPS, "factcheck"):
        assert [t.name for t in fakes.tools_given[step]] == ["web_search", "read_web_page"]
    assert all(fakes.tools_given[step] is None for step in ("script", "storyboard", "packaging"))


def test_each_specialist_has_its_own_budget(fakes, web, tmp_path):
    fakes.on_tools = play_agent
    run(tmp_path)
    assert len(web) == 3 and all(session.max_searches == 5 and session.max_fetches == 4 for session in web)


def test_the_pages_read_are_listed_in_the_brief_saved_and_reported(fakes, web, tmp_path):
    fakes.on_tools = play_agent
    flow, runtime = run(tmp_path)

    assert flow.state.research.endswith("## Sources" + chr(10) + f"- Sky facts - {SEEN}")  # once, though all three read it
    assert runtime.checkpoints.get("res1", "research") == flow.state.research  # the script step sees it too
    saved = json.loads((tmp_path / "sources.json").read_text(encoding="utf-8"))
    assert saved == {"queries": ["why is the sky blue"], "sources": [{"title": "Sky facts", "url": SEEN}]}
    assert runtime.progress("res1").details["research"] == "Searched 1x, read 1 page(s)"


def test_each_search_and_page_read_shows_as_the_steps_progress_line_with_who_did_it(fakes, web, tmp_path):
    seen = []
    runtime = memory_runtime(ENGINE_STEPS)
    progress = runtime.progress("res1")
    real_start = progress.start
    progress.start = lambda key, detail=None: (seen.append(detail), real_start(key, detail))[1]
    fakes.on_tools = play_agent
    run(tmp_path, runtime)
    for who in ("Subject", "Data", "Myths"):
        assert f"{who}: Searching: why is the sky blue" in seen and f"{who}: Reading: example.org" in seen


def test_a_brief_written_without_searching_is_said_so_not_hidden(fakes, web, tmp_path):
    _, runtime = run(tmp_path)  # the agents used no tools
    assert runtime.progress("res1").details["research"] == "No web research was done"
    assert not (tmp_path / "sources.json").exists()


def test_made_up_addresses_are_sent_back_to_the_specialist_who_wrote_them(fakes, web, monkeypatch, tmp_path):
    monkeypatch.setenv("ENGINE_MAX_REVISIONS", "2")
    fakes.on_tools = play_agent
    fakes.responses = {"research_data": ["Facts citing https://made-up.example/fact.", f"Facts citing {SEEN}."]}
    flow, _ = run(tmp_path)

    data_calls = [inputs for step, inputs in fakes.calls if step == "research_data"]
    assert len(data_calls) == 2
    assert "https://made-up.example/fact" in data_calls[1]["revision_notes"]
    assert len([1 for step, _ in fakes.calls if step == "research_topic"]) == 1  # the others were fine
    assert f"Facts citing {SEEN}." in flow.state.sections["data"]


def test_a_stop_request_during_a_search_stops_the_job(fakes, web, tmp_path):
    def stop_then_search(tools):
        cancel.request("res1")
        tools[0].session.search("anything")  # the stop lands here, but a tool cannot raise to its caller

    fakes.on_tools = stop_then_search
    try:
        with pytest.raises(cancel.JobCancelled):
            run(tmp_path)
    finally:
        cancel.clear("res1")


def test_once_stopped_the_tools_do_nothing_more():
    def stop(message):
        raise cancel.JobCancelled("j")

    session = ResearchSession(provider=FakeProvider(), reader=fake_reader, on_activity=stop)
    assert "stopped" in session.search("x").lower()
    assert isinstance(session.interrupted, cancel.JobCancelled)
    assert "stopped" in session.fetch(SEEN).lower()
    assert session.sources == []


# ---- the cited-address check ---------------------------------------------------------------


def test_addresses_the_agent_saw_pass_whatever_the_punctuation():
    brief = f"See {SEEN}/, and ({SEEN}). Also {SEEN.upper()}."
    assert checks.check_sources(brief, {SEEN}) == []


def test_invented_addresses_are_named_once_each_and_capped():
    brief = "A https://a.example/1 B https://a.example/1 C https://b.example D https://c.example E https://d.example"
    [problem] = checks.check_sources(brief, set())
    assert problem.count("https://a.example/1") == 1 and "and 1 more" in problem and "web_search" in problem


def test_a_brief_with_no_addresses_has_nothing_to_check():
    assert checks.check_sources("No links here.", set()) == []
    assert checks.check_sources("", {"https://x.example"}) == []


# ---- ENGINE_TOOLS --------------------------------------------------------------------------


@pytest.mark.parametrize("value,expected", [("off", False), ("on", True), ("ON", True), ("0", False), ("yes", True)])
def test_engine_tools_on_and_off(monkeypatch, value, expected):
    monkeypatch.setenv("ENGINE_TOOLS", value)
    assert settings.tools_enabled() is expected


def test_auto_means_tools_with_the_api_but_not_through_the_claude_login(monkeypatch):
    monkeypatch.setenv("ENGINE_TOOLS", "auto")
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    assert settings.tools_enabled() is True
    monkeypatch.setenv("LLM_PROVIDER", "claude_cli")
    assert settings.tools_enabled() is False


def test_the_tool_instructions_have_no_braces_that_would_be_read_as_inputs():
    assert "{" not in TOOL_INSTRUCTIONS and "}" not in TOOL_INSTRUCTIONS


def test_a_section_sent_back_may_keep_the_addresses_it_cited_before(fakes, web, monkeypatch, tmp_path):
    """The new search session has not seen the earlier attempt's pages, but the section was checked against them then."""
    from content_creater_flow.models import Claim, FactCheck

    old = "https://old.example/page"
    monkeypatch.setenv("ENGINE_MAX_REVISIONS", "2")
    monkeypatch.setenv("ENGINE_FACTCHECK_ROUNDS", "1")
    data_attempts = []
    current = threading.local()  # the researchers work at the same time, so each thread notes whose call it is

    def note(step):
        current.step = step

    def play(tools):
        search, _ = tools
        play_agent(tools)
        if getattr(current, "step", None) == "research_data":
            if not data_attempts:  # only the first attempt of the data researcher found the old page
                search.session.seen_urls.add(old)
            data_attempts.append(search.session)

    fakes.on_call = note
    fakes.on_tools = play
    flagged = Claim(claim="A wrong number", section="data", verdict="wrong", fix="Use the right one.")
    fakes.responses = {
        "research_data": [f"Facts citing {old} and {SEEN}.", f"Better facts citing {old} and {SEEN}."],
        "factcheck": [FactCheck(claims=[flagged]), FactCheck(claims=[flagged])],
    }
    # Only the data researcher is sent back, and only its first attempt saw the old page.
    flow, _ = run(tmp_path)

    data_calls = [inputs for step, inputs in fakes.calls if step == "research_data"]
    assert len(data_calls) == 2, "the revised section was not sent back a second time for citing its own earlier pages"
    assert f"Better facts citing {old}" in flow.state.sections["data"]
