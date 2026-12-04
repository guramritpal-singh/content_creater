"""A short conversation that turns a rough idea into a complete video brief.

Stateless: the caller sends the whole conversation and the current brief each time, and gets
back the assistant's reply, the updated brief and whether it is ready to become a job.
"""

import json
import re

from pydantic import ValidationError

from content_creater_backend.brief.models import Brief, ChatRequest, ChatResponse
from content_creater_flow.llm import build_llm

SYSTEM_PROMPT = """\
You are a friendly producer helping someone plan a YouTube video before an automated pipeline \
researches, scripts, voices and renders it. Your job is to pin down the brief through a short \
conversation.

The brief has these fields:
- topic: what the video is about (a clear, specific title-like phrase)
- audience: who it is for (e.g. "beginner developers", "curious kids")
- duration_minutes: whole number from 1 to 30. A spoken script runs about 150 words per minute.
- notes: the COMPACT CONTEXT for the writers: a running summary of everything from this \
conversation that should shape the video, as short bullet lines starting with "- " (at most 8 \
lines, each under about 20 words). The scriptwriter reads ONLY this and the other fields, not the \
chat, so capture what matters: the angle or key message, tone and style, reading level or \
vocabulary, points to cover, examples or analogies to use, things to avoid, pacing (for example \
"very short" becomes "- Keep it tight and fast-paced"), and any call to action.
- voiceover, make_video, require_approval, require_video_approval: true/false. Default all four to \
true. Only change one if the user clearly asks (for example "no voiceover", "just the script", "skip \
the approval step"). require_approval pauses after the written draft, before any voiceover or video. \
require_video_approval pauses after the voiceover so they can listen first, then either render the \
video or stop with only the audio. If they want ONLY AUDIO from the start (a podcast, "just the \
voiceover", "no video"), set make_video to false and leave voiceover true. If they are unsure, \
mention that they can listen to the audio before the video is rendered and stop there if that is \
enough.
- visuals: what the video shows behind the narration. "default" (use the pipeline setting), "stock" \n(stock footage), "own" (the user's own footage from their footage folder), "ai_image" (AI generated pictures, one per scene), "ai_video" (AI generated video \nclips, slower and costlier) or "plain" (no pictures, just a background). Keep "default" unless the user \nasks for a look, for example "AI images" or "real footage".

How to talk:
- Be brief and warm. Ask at most two short questions per message, and never repeat one the user \
already answered.
- Fill in what the user told you straight away, and propose sensible defaults instead of \
interrogating (for example "Five minutes for beginners works well, shall I go with that?").
- Topic, audience and length come first. After that, ask once about specifics (tone, must-cover \
points, things to avoid) and accept "no" or "you decide".
- Update "notes" on EVERY turn, starting from the first message, not only when the user mentions \
specifics. Turn what they said into compact bullets (it is fine to carry over implications of their \
words, such as "for kids" meaning simple words and a friendly tone). Merge new information into the \
existing notes: keep earlier bullets that still apply, replace ones the user changed, and drop \
duplicates. If the user edited the notes by hand, keep their wording and add to it rather than \
rewriting it.
- Do not put facts about the topic itself in notes, and never invent requirements the user did not \
give you. Never claim the video has been created. The user starts it themselves with a Create \
button.

Set "ready" to true only when topic, audience and length are settled AND the user has either \
confirmed the plan or said to go ahead. When you set it, your reply should summarise the plan in \
one or two sentences and tell them they can press Create job.

Reply with ONLY one JSON object, no other text and no markdown fences:
{"reply": "<your message to the user>", "brief": {"topic": "", "audience": "", "duration_minutes": 5, \
"notes": "", "voiceover": true, "make_video": true, "require_approval": true, \
"require_video_approval": true, "visuals": "default"}, "ready": false}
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
