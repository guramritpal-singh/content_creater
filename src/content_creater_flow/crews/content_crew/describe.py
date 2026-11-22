"""A description of the crew and pipeline for display, read from the real config files.

Agents and tasks come straight from config/agents.yaml and config/tasks.yaml, so the overview
stays accurate when you edit them. The non-agent steps (approval, voiceover, video) are described
here because they are code, not crew config.
"""

import os
import re
from pathlib import Path

import yaml

from content_creater_flow.crews.content_crew.content_crew import STEP_TASKS
from content_creater_flow.llm.factory import llm_info
from content_creater_flow.services.progress import STEP_LABELS, plan_steps
from content_creater_flow.services.video import FPS, HEIGHT, WIDTH
from content_creater_flow.services.voiceover import DEFAULT_MODEL, DEFAULT_VOICE_ID

CONFIG_DIR = Path(__file__).parent / "config"

# Fields the user supplies, and the output each step hands to the ones after it.
BRIEF_FIELDS = {
    "topic": "What the video is about",
    "audience": "Who it is for",
    "duration_minutes": "Target length",
    "notes": "Specifics: tone, points to cover, things to avoid",
}
STEP_OUTPUTS = {
    "research": "Research brief",
    "script": "Narration script",
    "storyboard": "Storyboard (scenes as JSON)",
    "packaging": "Title, description, tags, thumbnail",
}


def _load(name: str) -> dict:
    return yaml.safe_load((CONFIG_DIR / name).read_text(encoding="utf-8"))


def _text(value: str) -> str:
    return value.strip()


def _placeholders(text: str) -> list[str]:
    seen: list[str] = []
    for name in re.findall(r"\{(\w+)\}", text):
        if name not in seen:
            seen.append(name)
    return seen


def _agents(agents_cfg: dict, tasks_cfg: dict) -> list[dict]:
    return [
        {
            "key": key,
            "role": _text(cfg["role"]),
            "goal": _text(cfg["goal"]),
            "backstory": _text(cfg["backstory"]),
            "tasks": [t for t, c in tasks_cfg.items() if c.get("agent") == key],
        }
        for key, cfg in agents_cfg.items()
    ]


def _tasks(tasks_cfg: dict) -> list[dict]:
    step_of = {task: step for step, task in STEP_TASKS.items()}
    tasks = []
    for key, cfg in tasks_cfg.items():
        names = _placeholders(cfg["description"])
        tasks.append(
            {
                "key": key,
                "step": step_of.get(key),
                "agent": cfg.get("agent"),
                "description": _text(cfg["description"]),
                "expected_output": _text(cfg["expected_output"]),
                "receives_brief": [n for n in names if n in BRIEF_FIELDS],
                "receives_steps": [n for n in names if n in STEP_OUTPUTS],
                "produces": step_of.get(key),
                "structured_output": key == "scene_task",
            }
        )
    return tasks


def _pipeline(tasks: list[dict]) -> list[dict]:
    """Every stage in order, including the ones that are not crew agents."""
    task_for = {t["step"]: t for t in tasks}
    nodes: list[dict] = [
        {
            "key": "brief",
            "kind": "input",
            "label": "Your brief",
            "summary": "Planned in the chat, or filled in by hand.",
            "fields": [{"name": n, "meaning": m} for n, m in BRIEF_FIELDS.items()],
        }
    ]

    for key in plan_steps(True, True, True):
        node = {"key": key, "label": STEP_LABELS[key], "optional": False}
        if key in task_for:
            task = task_for[key]
            node.update(kind="agent", agent=task["agent"], task=task["key"], produces=STEP_OUTPUTS[key])
        elif key == "review":
            node.update(
                kind="human",
                optional=True,
                summary=(
                    "Optional gate (the 'ask for my approval' option). The job pauses with the "
                    "script, storyboard and title ready to read. Approve to continue, or reject "
                    "to stop before any voiceover or video work is paid for."
                ),
            )
        elif key == "voiceover":
            node.update(
                kind="service",
                optional=True,
                tool="ElevenLabs",
                summary="Each scene's narration is turned into an MP3, then joined into one narration track.",
                settings={
                    "Voice ID": os.getenv("ELEVENLABS_VOICE_ID") or DEFAULT_VOICE_ID,
                    "Model": os.getenv("ELEVENLABS_MODEL", DEFAULT_MODEL),
                    "API key": "set" if os.getenv("ELEVENLABS_API_KEY") else "missing (step is skipped)",
                },
            )
        elif key == "video":
            node.update(
                kind="service",
                optional=True,
                tool="ffmpeg",
                summary=(
                    "Each scene becomes a clip: stock footage (or a plain background), the "
                    "on-screen text, and that scene's voiceover. The clips are joined into one video."
                ),
                settings={
                    "Output": f"{WIDTH}x{HEIGHT}, {FPS} fps",
                    "Stock footage (Pexels)": "on" if os.getenv("PEXELS_API_KEY") else "off (plain background)",
                },
            )
        nodes.append(node)

    nodes.append(
        {
            "key": "outputs",
            "kind": "output",
            "label": "What you get",
            "summary": "Everything is saved with the job and available from its page.",
            "files": [
                "script.md",
                "storyboard.json",
                "youtube_package.md",
                "audio/*.mp3",
                "video/final.mp4",
            ],
        }
    )
    return nodes


def describe() -> dict:
    agents_cfg, tasks_cfg = _load("agents.yaml"), _load("tasks.yaml")
    tasks = _tasks(tasks_cfg)
    return {
        "llm": llm_info(),
        "agents": _agents(agents_cfg, tasks_cfg),
        "tasks": tasks,
        "pipeline": _pipeline(tasks),
        "brief_fields": BRIEF_FIELDS,
        "step_outputs": STEP_OUTPUTS,
    }
