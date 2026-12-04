"""The researcher gets web tools (when allowed), and what it looked at is listed, saved and checked."""

import json

import pytest

from content_creater_flow import checks, settings
from content_creater_flow.crews.content_crew.content_crew import TOOL_INSTRUCTIONS
from content_creater_flow.flows import ContentFlow, content_flow
from content_creater_flow.ports import memory_runtime
from content_creater_flow.services import cancel
from content_creater_flow.services.progress import ENGINE_STEPS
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

    def make(on_activity=None):
        session = ResearchSession(provider=FakeProvider(), reader=fake_reader, on_activity=on_activity)
        made.append(session)
        return session

    monkeypatch.setattr(content_flow, "ResearchSession", make)
    return made


def run(tmp_path):
    runtime = memory_runtime(ENGINE_STEPS)
    flow = ContentFlow(runtime=runtime)
    flow.kickoff({"crewai_trigger_payload": {**PAYLOAD, "output_dir": str(tmp_path)}})
    return flow, runtime


def play_agent(tools):
    search, read = tools
    search.session.search("why is the sky blue")
    search.session.fetch(SEEN)


def test_with_tools_off_the_researcher_gets_none(fakes, tmp_path):
    run(tmp_path)
    assert fakes.tools_given["research"] is None
    assert not (tmp_path / "sources.json").exists()


def test_only_the_researcher_gets_tools(fakes, web, tmp_path):
    fakes.on_tools = play_agent
    run(tmp_path)
    assert [t.name for t in fakes.tools_given["research"]] == ["web_search", "read_web_page"]
    assert all(fakes.tools_given[step] is None for step in ("script", "storyboard", "packaging"))


def test_the_pages_read_are_listed_in_the_brief_saved_and_reported(fakes, web, tmp_path):
    fakes.on_tools = play_agent
    flow, runtime = run(tmp_path)

    assert flow.state.research.endswith(f"## Sources\n- Sky facts - {SEEN}")
    assert runtime.checkpoints.get("res1", "research") == flow.state.research  # the script step sees it too
    saved = json.loads((tmp_path / "sources.json").read_text(encoding="utf-8"))
    assert saved == {"queries": ["why is the sky blue"], "sources": [{"title": "Sky facts", "url": SEEN}]}
    assert runtime.progress("res1").details["research"] == "Searched 1x, read 1 page(s)"


def test_each_search_and_page_read_shows_as_the_steps_progress_line(fakes, web, tmp_path):
    seen = []
    runtime = memory_runtime(ENGINE_STEPS)
    progress = runtime.progress("res1")
    real_start = progress.start
    progress.start = lambda key, detail=None: (seen.append(detail), real_start(key, detail))[1]
    fakes.on_tools = play_agent
    flow = ContentFlow(runtime=runtime)
    flow.kickoff({"crewai_trigger_payload": {**PAYLOAD, "output_dir": str(tmp_path)}})
    assert seen[:3] == [None, "Searching: why is the sky blue", "Reading: example.org"]


def test_a_brief_written_without_searching_is_said_so_not_hidden(fakes, web, tmp_path):
    _, runtime = run(tmp_path)  # the agent used no tools
    assert runtime.progress("res1").details["research"] == "No web research was done"
    assert not (tmp_path / "sources.json").exists()


def test_made_up_addresses_are_sent_back_for_revision(fakes, web, monkeypatch, tmp_path):
    monkeypatch.setenv("ENGINE_MAX_REVISIONS", "2")
    fakes.on_tools = play_agent
    fakes.responses = {"research": ["Brief citing https://made-up.example/fact.", f"Brief citing {SEEN}."]}
    flow, _ = run(tmp_path)

    research_calls = [inputs for step, inputs in fakes.calls if step == "research"]
    assert len(research_calls) == 2
    assert "https://made-up.example/fact" in research_calls[1]["revision_notes"]
    assert flow.state.research.startswith(f"Brief citing {SEEN}.")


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
