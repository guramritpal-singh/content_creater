import pytest

from content_creater_flow.crews.content_crew.content_crew import STEP_TASKS
from content_creater_flow.crews.content_crew.describe import describe
from content_creater_flow.services.progress import plan_steps


@pytest.fixture
def overview(monkeypatch):
    for name in ("ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "PEXELS_API_KEY", "PIXABAY_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return describe()


def test_agents_and_tasks_come_from_the_config_files(overview):
    assert [a["key"] for a in overview["agents"]] == ["researcher", "scriptwriter", "scene_director", "packager"]
    assert [t["key"] for t in overview["tasks"]] == list(STEP_TASKS.values())
    for agent in overview["agents"]:
        assert agent["role"] and agent["goal"] and agent["backstory"]
        assert len(agent["tasks"]) == 1


def test_every_task_points_at_a_real_agent(overview):
    agent_keys = {a["key"] for a in overview["agents"]}
    for task in overview["tasks"]:
        assert task["agent"] in agent_keys
        assert task["description"] and task["expected_output"]


def test_data_flow_between_steps_is_derived_from_the_prompts(overview):
    tasks = {t["step"]: t for t in overview["tasks"]}
    assert tasks["research"]["receives_steps"] == []
    assert tasks["script"]["receives_steps"] == ["research"]
    assert tasks["storyboard"]["receives_steps"] == ["script"]
    assert tasks["packaging"]["receives_steps"] == ["script", "storyboard"]
    assert tasks["storyboard"]["structured_output"] is True
    # Every agent is told the client's specifics.
    assert all("notes" in t["receives_brief"] for t in tasks.values())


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
    assert kinds["research"] == kinds["packaging"] == "agent"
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
