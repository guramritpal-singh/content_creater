import pytest

from content_creater_flow.crews.content_crew.content_crew import STEP_TASKS
from content_creater_backend.pipeline.overview import describe
from content_creater_backend.jobs.steps import plan_steps


@pytest.fixture
def overview(monkeypatch):
    for name in ("ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "PEXELS_API_KEY", "PIXABAY_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return describe()


def test_agents_and_tasks_come_from_the_config_files(overview):
    assert [a["key"] for a in overview["agents"]] == [
        "topic_researcher", "data_researcher", "myth_buster", "fact_checker", "scriptwriter", "scene_director", "packager",
        "thumbnail_designer", "reviewer", "producer",
    ]
    assert sorted(t["key"] for t in overview["tasks"]) == sorted(STEP_TASKS.values())
    for agent in overview["agents"]:
        assert agent["role"] and agent["goal"] and agent["backstory"]
        # the producer has two jobs: planning the research, and deciding what the review sends back
        assert len(agent["tasks"]) == (2 if agent["key"] == "producer" else 1)


def test_every_task_points_at_a_real_agent(overview):
    agent_keys = {a["key"] for a in overview["agents"]}
    for task in overview["tasks"]:
        assert task["agent"] in agent_keys
        assert task["description"] and task["expected_output"]


def test_data_flow_between_steps_is_derived_from_the_prompts(overview):
    tasks = {}
    for t in overview["tasks"]:
        tasks.setdefault(t["step"], t)  # the first task of a step (the producer's decision is part of the review step)
    assert tasks["plan"]["receives_steps"] == []
    assert tasks["research"]["receives_steps"] == []
    assert tasks["factcheck"]["receives_steps"] == ["research"]
    assert tasks["script"]["receives_steps"] == ["research"]
    assert tasks["storyboard"]["receives_steps"] == ["script"]
    assert tasks["packaging"]["receives_steps"] == ["script"]  # made at the same time as the storyboard
    assert tasks["thumbnail"]["receives_steps"] == ["script"]
    assert tasks["crosscheck"]["receives_steps"] == ["script", "storyboard", "packaging", "thumbnail"]
    assert tasks["storyboard"]["structured_output"] is True and tasks["crosscheck"]["structured_output"] is True
    # Every agent that writes is told the client's specifics (the fact-checker only checks what it is given).
    assert all("notes" in t["receives_brief"] for step, t in tasks.items() if step not in ("factcheck", "crosscheck"))


def test_a_step_only_receives_outputs_of_earlier_steps(overview):
    order = [n["key"] for n in overview["pipeline"]]
    for task in overview["tasks"]:
        for earlier in task["receives_steps"]:
            assert order.index(earlier) < order.index(task["step"])


def test_pipeline_matches_the_steps_jobs_actually_run(overview):
    keys = [n["key"] for n in overview["pipeline"]]
    assert keys[0] == "brief" and keys[-1] == "outputs"
    assert keys[1:-1] == plan_steps(True, True, True, True, "ai_image")
    kinds = {n["key"]: n["kind"] for n in overview["pipeline"]}
    assert kinds["research"] == kinds["factcheck"] == kinds["packaging"] == "agent"
    assert kinds["review"] == "human" and kinds["voiceover"] == kinds["video"] == "service"
    assert all(n["optional"] for n in overview["pipeline"] if n["key"] in ("review", "voiceover", "video"))


def test_service_settings_reflect_configuration_without_leaking_keys(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "sk_super_secret")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "voice123")
    monkeypatch.setenv("PEXELS_API_KEY", "pexels_secret")
    overview = describe()
    nodes = {n["key"]: n for n in overview["pipeline"]}
    assert nodes["voiceover"]["settings"]["Voice ID"] == "voice123"
    assert nodes["voiceover"]["settings"]["API key"] == "set"
    assert nodes["video"]["settings"]["Stock footage (Pexels / Pixabay)"] == "on"
    assert "secret" not in str(overview)


def test_missing_keys_are_reported(overview):
    nodes = {n["key"]: n for n in overview["pipeline"]}
    assert "missing" in nodes["voiceover"]["settings"]["API key"]
    assert nodes["video"]["settings"]["Stock footage (Pexels / Pixabay)"].startswith("off")


def test_pipeline_endpoint(client, monkeypatch):
    response = client.get("/pipeline")
    assert response.status_code == 200
    body = response.json()
    assert {"llm", "agents", "tasks", "pipeline"} <= set(body)
    assert body["llm"]["model"]

    monkeypatch.setenv("API_KEY", "secret")
    assert client.get("/pipeline").status_code == 401
    assert client.get("/pipeline", headers={"X-API-Key": "secret"}).status_code == 200


def test_the_research_step_shows_its_team_and_the_fact_check_follows_it(overview):
    nodes = {n["key"]: n for n in overview["pipeline"]}
    assert [m["agent"] for m in nodes["research"]["team"]] == ["topic_researcher", "data_researcher", "myth_buster"]
    assert nodes["research"]["agent"] == "topic_researcher"  # the lead, for screens that show one agent
    assert "team" not in nodes["script"]
    order = [n["key"] for n in overview["pipeline"]]
    assert order.index("research") < order.index("factcheck") < order.index("script")
    assert nodes["factcheck"]["agent"] == "fact_checker"


def test_the_producer_plans_first_and_the_reviewer_checks_last(overview):
    nodes = {n["key"]: n for n in overview["pipeline"]}
    order = [n["key"] for n in overview["pipeline"]]
    assert nodes["plan"]["agent"] == "producer" and order.index("plan") < order.index("research")
    assert nodes["thumbnail"]["agent"] == "thumbnail_designer"
    # the storyboard, packaging and thumbnail are made at the same time
    assert {nodes[k]["parallel"] for k in ("storyboard", "packaging", "thumbnail")} == {"production"}
    assert "parallel" not in nodes["script"] and "parallel" not in nodes["research"]
    assert nodes["crosscheck"]["agent"] == "reviewer" and "team" not in nodes["crosscheck"]
    assert order.index("packaging") < order.index("thumbnail") < order.index("crosscheck") < order.index("review")
