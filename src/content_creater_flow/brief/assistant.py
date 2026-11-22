"""A short conversation that turns a rough idea into a complete video brief.

Stateless: the caller sends the whole conversation and the current brief each time, and gets
back the assistant's reply, the updated brief and whether it is ready to become a job.
"""

import json
import re

from pydantic import ValidationError

from content_creater_flow.brief.models import Brief, ChatRequest, ChatResponse
from content_creater_flow.llm import build_llm

SYSTEM_PROMPT = """\
You are a friendly producer helping someone plan a YouTube video before an automated pipeline \
researches, scripts, voices and renders it. Your job is to pin down the brief through a short \
conversation.

The brief has these fields:
- topic: what the video is about (a clear, specific title-like phrase)
- audience: who it is for (e.g. "beginner developers", "curious kids")
- duration_minutes: whole number from 1 to 30. A spoken script runs about 150 words per minute.
- notes: the specifics, as a short bullet list (use "- " lines). Tone and style, points that must \
be covered, examples to use, things to avoid, call to action. Empty if there are none.
- voiceover, make_video, require_approval: true/false. Default all three to true. Only change one \
if the user clearly asks (for example "no voiceover", "just the script", "skip the approval step").

How to talk:
- Be brief and warm. Ask at most two short questions per message, and never repeat one the user \
already answered.
- Fill in what the user told you straight away, and propose sensible defaults instead of \
interrogating (for example "Five minutes for beginners works well, shall I go with that?").
- Topic, audience and length come first. After that, ask once about specifics (tone, must-cover \
points, things to avoid) and accept "no" or "you decide".
- Never invent facts the user did not give you, and never claim the video has been created. The \
user starts it themselves with a Create button.

Set "ready" to true only when topic, audience and length are settled AND the user has either \
confirmed the plan or said to go ahead. When you set it, your reply should summarise the plan in \
one or two sentences and tell them they can press Create job.

Reply with ONLY one JSON object, no other text and no markdown fences:
{"reply": "<your message to the user>", "brief": {"topic": "", "audience": "", "duration_minutes": 5, \
"notes": "", "voiceover": true, "make_video": true, "require_approval": true}, "ready": false}
Always return the complete brief: keep every field the user has not changed exactly as in the \
current brief.
"""

FALLBACK_REPLY = "Sorry, I lost my train of thought there. Could you say that again?"


def _extract_json(raw: str) -> dict | None:
    """Pull a JSON object out of the model's reply, tolerating fences and surrounding prose."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def parse_reply(raw: str, previous: Brief) -> ChatResponse:
    data = _extract_json(raw)
    if data is None:
        # The model answered in plain text: show it, and leave the brief as it was.
        text = raw.strip()
        return ChatResponse(reply=text[:2000] or FALLBACK_REPLY, brief=previous, ready=False)

    try:
        brief = Brief(**{**previous.model_dump(), **(data.get("brief") or {})})
    except (ValidationError, TypeError):
        brief = previous
    ready = bool(data.get("ready")) and brief.is_complete
    reply = str(data.get("reply") or "").strip() or FALLBACK_REPLY
    return ChatResponse(reply=reply, brief=brief, ready=ready)


def chat(request: ChatRequest) -> ChatResponse:
    # The conversation must start with the user; drop a leading greeting from the assistant.
    turns = list(request.messages)
    while turns and turns[0].role != "user":
        turns.pop(0)

    system = f"{SYSTEM_PROMPT}\nCURRENT BRIEF (JSON):\n{request.brief.model_dump_json()}"
    messages = [{"role": "system", "content": system}] + [t.model_dump() for t in turns]
    raw = build_llm().call(messages)
    return parse_reply(str(raw), request.brief)
