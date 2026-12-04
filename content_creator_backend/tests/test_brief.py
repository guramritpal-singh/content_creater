import json

import pytest

from content_creater_backend.brief import assistant
from content_creater_backend.brief.assistant import parse_reply
from content_creater_backend.brief.models import Brief, ChatMessage, ChatRequest

COMPLETE = Brief(topic="How RAG works", audience="beginners", duration_minutes=5)


class ScriptedLLM:
    """Returns canned replies and records what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.sent: list[list[dict]] = []

    def call(self, messages):
        self.sent.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)


@pytest.fixture
def llm(monkeypatch):
    def install(*replies):
        fake = ScriptedLLM(*replies)
        monkeypatch.setattr(assistant, "build_llm", lambda: fake)
        return fake

    return install


# ---- parsing the model's reply ------------------------------------------------------------


def test_reply_updates_the_brief():
    raw = json.dumps({
        "reply": "Great. Five minutes for beginners?",
        "brief": {"topic": "How RAG works", "audience": "beginners", "duration_minutes": 5, "notes": "- playful"},
        "ready": False,
    })
    result = parse_reply(raw, Brief())
    assert result.reply == "Great. Five minutes for beginners?"
    assert (result.brief.topic, result.brief.audience, result.brief.notes) == ("How RAG works", "beginners", "- playful")
    assert result.ready is False


def test_partial_brief_keeps_fields_the_model_left_out():
    previous = Brief(topic="Keep me", audience="devs", notes="- n", voiceover=False)
    result = parse_reply(json.dumps({"reply": "ok", "brief": {"duration_minutes": 8}, "ready": False}), previous)
    assert result.brief.duration_minutes == 8
    assert (result.brief.topic, result.brief.audience, result.brief.notes) == ("Keep me", "devs", "- n")
    assert result.brief.voiceover is False


def test_ready_needs_topic_and_audience():
    ready = {"reply": "go", "brief": {"topic": "Okay topic"}, "ready": True}
    assert parse_reply(json.dumps(ready), Brief()).ready is False  # audience missing
    full = {"reply": "go", "brief": {"topic": "Okay topic", "audience": "kids"}, "ready": True}
    assert parse_reply(json.dumps(full), Brief()).ready is True


@pytest.mark.parametrize("raw_duration,expected", [(99, 30), (0, 1), ("7", 7), ("about 4", 5), (None, 5), (3.9, 3)])
def test_duration_is_clamped_to_what_the_pipeline_accepts(raw_duration, expected):
    raw = json.dumps({"reply": "x", "brief": {"duration_minutes": raw_duration}, "ready": False})
    assert parse_reply(raw, Brief()).brief.duration_minutes == expected


def test_json_in_fences_or_with_chatter_still_parses():
    body = json.dumps({"reply": "hello", "brief": {"topic": "Fenced topic"}, "ready": False})
    assert parse_reply(f"```json\n{body}\n```", Brief()).brief.topic == "Fenced topic"
    assert parse_reply(f"Sure! Here you go:\n{body}\nHope that helps.", Brief()).brief.topic == "Fenced topic"


def test_plain_text_reply_is_shown_and_brief_is_untouched():
    result = parse_reply("Could you tell me who the audience is?", COMPLETE)
    assert result.reply == "Could you tell me who the audience is?"
    assert result.brief == COMPLETE and result.ready is False


def test_malformed_brief_falls_back_to_previous():
    raw = json.dumps({"reply": "hi", "brief": {"topic": "x" * 500}, "ready": True})  # over the length limit
    result = parse_reply(raw, COMPLETE)
    assert result.brief == COMPLETE and result.reply == "hi"


def test_empty_reply_gets_a_fallback_message():
    assert parse_reply("", Brief()).reply == assistant.FALLBACK_REPLY
    assert parse_reply(json.dumps({"reply": "", "brief": {}}), Brief()).reply == assistant.FALLBACK_REPLY


# ---- the conversation ---------------------------------------------------------------------


def test_chat_sends_system_prompt_with_current_brief_and_drops_leading_greeting(llm):
    fake = llm({"reply": "ok", "brief": {}, "ready": False})
    assistant.chat(ChatRequest(
        messages=[
            ChatMessage(role="assistant", content="What video do you want to make?"),
            ChatMessage(role="user", content="Something about RAG"),
        ],
        brief=COMPLETE,
    ))
    sent = fake.sent[0]
    assert [m["role"] for m in sent] == ["system", "user"]
    assert "CURRENT BRIEF" in sent[0]["content"] and "How RAG works" in sent[0]["content"]
    assert sent[1]["content"] == "Something about RAG"


def test_multi_turn_history_is_passed_in_order(llm):
    fake = llm({"reply": "ok", "brief": {}, "ready": False})
    assistant.chat(ChatRequest(messages=[
        ChatMessage(role="user", content="one"),
        ChatMessage(role="assistant", content="two"),
        ChatMessage(role="user", content="three"),
    ]))
    assert [(m["role"], m["content"]) for m in fake.sent[0][1:]] == [("user", "one"), ("assistant", "two"), ("user", "three")]


# ---- HTTP endpoint ------------------------------------------------------------------------


def test_chat_endpoint_returns_reply_brief_and_ready(client, llm):
    llm({"reply": "Plan looks good - press Create job.",
         "brief": {"topic": "How RAG works", "audience": "beginners", "duration_minutes": 6, "notes": "- no jargon"},
         "ready": True})
    response = client.post("/brief/chat", json={"messages": [{"role": "user", "content": "go ahead"}]})
    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True and body["brief"]["duration_minutes"] == 6
    assert body["brief"]["notes"] == "- no jargon" and "Create job" in body["reply"]


def test_chat_endpoint_validates_input(client):
    assert client.post("/brief/chat", json={"messages": []}).status_code == 422
    too_many = [{"role": "user", "content": "x"}] * 41
    assert client.post("/brief/chat", json={"messages": too_many}).status_code == 422
    assert client.post("/brief/chat", json={"messages": [{"role": "system", "content": "x"}]}).status_code == 422
    assert client.post("/brief/chat", json={"messages": [{"role": "user", "content": "x" * 4001}]}).status_code == 422


def test_chat_endpoint_needs_the_api_key_when_set(client, llm, monkeypatch):
    llm({"reply": "hi", "brief": {}, "ready": False})
    monkeypatch.setenv("API_KEY", "secret")
    body = {"messages": [{"role": "user", "content": "hello"}]}
    assert client.post("/brief/chat", json=body).status_code == 401
    assert client.post("/brief/chat", json=body, headers={"X-API-Key": "secret"}).status_code == 200


def test_llm_failure_is_a_clear_502(client, llm):
    llm(RuntimeError("claude CLI not found"))
    response = client.post("/brief/chat", json={"messages": [{"role": "user", "content": "hello"}]})
    assert response.status_code == 502
    assert "claude CLI not found" in response.json()["detail"]


# ---- notes reach the pipeline -------------------------------------------------------------


def test_notes_are_stored_and_given_to_every_agent_step(client, wait_for, fakes):
    notes = "- playful tone\n- mention apples\n- avoid jargon"
    job_id = client.post("/jobs", json={"topic": "Why 1+1 equals 2", "notes": notes}).json()["id"]
    job = wait_for(job_id, "completed", "failed")

    assert job["request"]["notes"] == notes
    for step in ("research", "script", "storyboard", "packaging"):
        assert fakes.crew_inputs[step]["notes"] == notes


def test_no_notes_means_the_agents_see_none(client, wait_for, fakes):
    wait_for(client.post("/jobs", json={"topic": "No notes here"}).json()["id"], "completed")
    assert fakes.crew_inputs["research"]["notes"] == "None"


def test_overlong_notes_are_rejected(client):
    assert client.post("/jobs", json={"topic": "valid topic", "notes": "x" * 2001}).status_code == 422
