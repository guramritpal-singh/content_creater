"""A description of the crew and pipeline for display, read from the real config files.

Agents and tasks come straight from config/agents.yaml and config/tasks.yaml, so the overview
stays accurate when you edit them. The non-agent steps (approval, voiceover, video) are described
here because they are code, not crew config.
"""

import os
import re
from pathlib import Path

import yaml

from content_creator_media.config.pipeline import (
    PipelineSettings,
    SettingsError,
    load_settings,
    settings_path,
)
from content_creater_flow.crews.content_crew import CONFIG_DIR
from content_creater_flow.crews.content_crew.content_crew import TASK_STEP
from content_creater_flow.llm.factory import llm_info
from content_creater_backend.jobs.steps import STEP_LABELS, plan_steps
from content_creator_media.audio.elevenlabs import resolve_model, resolve_voice_id


# Fields the user supplies, and the output each step hands to the ones after it.
BRIEF_FIELDS = {
    "topic": "What the video is about",
    "audience": "Who it is for",
    "duration_minutes": "Target length",
    "notes": "Specifics: tone, points to cover, things to avoid",
}
STEP_OUTPUTS = {
    "plan": "The producer's plan",
    "research": "Research brief",
    "factcheck": "Fact-checked research brief",
    "script": "Narration script",
    "storyboard": "Storyboard (scenes as JSON)",
    "packaging": "Title, description, tags",
    "thumbnail": "Thumbnail concept",
    "crosscheck": "Review of script, scenes and title",
}


# Steps whose agents work at the same time, and what to say about the agent steps that need explaining.
PARALLEL = {"storyboard": "production", "packaging": "production", "thumbnail": "production"}
STEP_NOTES = {
    "plan": "The producer picks which researchers this video needs and gives each a short focus. "
            "Set ENGINE_PRODUCER=off and the whole team works instead.",
    "research": "The chosen researchers work at the same time, each on their own part: the explanation, the data, the myths.",
    "factcheck": "Checks the brief and sends claims it cannot confirm back to the researcher who wrote them "
                 "(ENGINE_FACTCHECK_ROUNDS, 0 turns it off).",
    "storyboard": "Made at the same time as the packaging and the thumbnail, all from the script.",
    "packaging": "Made at the same time as the storyboard and the thumbnail, so its chapter times are estimates from the script.",
    "thumbnail": "Made at the same time as the storyboard and the packaging, from the script.",
    "crosscheck": "The reviewer reads script, scenes, title and thumbnail together. The producer then decides which "
                  "pieces to send back, and those are redone. A new script means the storyboard, packaging and "
                  "thumbnail are made again (ENGINE_REVIEW_ROUNDS, 0 turns it off).",
}
PLACEHOLDER_STEP = {"package": "packaging"}  # a prompt's {package} is the packaging step's output
STRUCTURED_TASKS = {"scene_task", "factcheck_task", "review_task", "producer_plan_task", "producer_decide_task"}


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
    step_of = TASK_STEP  # the research team's three tasks all belong to the one research step
    tasks = []
    for key, cfg in tasks_cfg.items():
        names = [PLACEHOLDER_STEP.get(n, n) for n in _placeholders(cfg["description"])]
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
                "structured_output": key in STRUCTURED_TASKS,
            }
        )
    return tasks


def _voiceover_settings(settings: PipelineSettings) -> dict[str, str]:
    cfg = settings.voiceover
    shown = {
        "Voice ID": resolve_voice_id(cfg),
        "Model": resolve_model(cfg),
        **{k.replace("_", " ").capitalize(): str(v) for k, v in cfg.voice_settings().items()},
    }
    shown["API key"] = "set" if os.getenv("ELEVENLABS_API_KEY") else "missing (step is skipped)"
    return shown


def _visuals_settings(settings: PipelineSettings) -> dict[str, str]:
    cfg = settings.visuals
    service = cfg.fal if cfg.provider == "fal" else cfg.replicate
    key = "FAL_KEY" if cfg.provider == "fal" else "REPLICATE_API_TOKEN"
    return {
        "Default for jobs": cfg.default,
        "My footage folder": cfg.footage_folder or "not set",
        "Stock source": cfg.stock_source,
        "AI service": cfg.provider,
        "Image model": service.image_model,
        "Video model": service.video_model,
        "Style": cfg.style or "none",
        "If a scene fails": cfg.fallback,
        "AI scene limit": str(cfg.max_ai_scenes),
        "Image motion": cfg.image_motion,
        "Scenes at a time": str(cfg.concurrency),
        "API key": f"{key} set" if os.getenv(key) else f"{key} missing (scenes use the fallback)",
    }


def _video_settings(settings: PipelineSettings) -> dict[str, str]:
    cfg = settings.video
    cap = cfg.caption
    if not cfg.stock_footage:
        footage = "off (disabled in pipeline.yaml)"
    elif os.getenv("PEXELS_API_KEY") or os.getenv("PIXABAY_API_KEY"):
        footage = "on"
    else:
        footage = "off (no PEXELS_API_KEY or PIXABAY_API_KEY, plain background)"
    return {
        "Output": f"{cfg.width}x{cfg.height}, {cfg.fps} fps",
        "Background": cfg.background_color,
        "Stock footage (Pexels / Pixabay)": footage,
        "Captions": f"{cap.font_size}px, {cap.position}" if cap.enabled else "off",
        "Quality": f"crf {cfg.quality_crf}, {cfg.encoder_preset}",
    }


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return str(path)


def _pipeline(tasks: list[dict], settings: PipelineSettings) -> list[dict]:
    """Every stage in order, including the ones that are not crew agents."""
    task_for: dict[str, dict] = {}
    team_of: dict[str, list[dict]] = {}
    for t in tasks:  # a step run by several agents (the research team) shows its first as the lead
        task_for.setdefault(t["step"], t)
        team_of.setdefault(t["step"], []).append({"agent": t["agent"], "task": t["key"]})
    nodes: list[dict] = [
        {
            "key": "brief",
            "kind": "input",
            "label": "Your brief",
            "summary": "Planned in the chat, or filled in by hand.",
            "fields": [{"name": n, "meaning": m} for n, m in BRIEF_FIELDS.items()],
        }
    ]

    for key in plan_steps(True, True, True, True, "ai_image"):
        node = {"key": key, "label": STEP_LABELS[key], "optional": False}
        if key in task_for:
            task = task_for[key]
            node.update(kind="agent", agent=task["agent"], task=task["key"], produces=STEP_OUTPUTS[key])
            if key in STEP_NOTES:
                node["summary"] = STEP_NOTES[key]
            if key in PARALLEL:
                node["parallel"] = PARALLEL[key]  # nodes with the same value run at the same time
            if key == "research" and len(team_of[key]) > 1:
                node["team"] = team_of[key]  # these agents work at the same time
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
        elif key == "audio_review":
            node.update(
                kind="human",
                optional=True,
                summary=(
                    "Optional gate (the 'ask before rendering the video' option). The job pauses "
                    "once the voiceover is done so you can listen. Approve to render the video, or "
                    "finish with audio only: you keep the audio and the video step is skipped."
                ),
            )
        elif key == "voiceover":
            node.update(
                kind="service",
                optional=True,
                tool="ElevenLabs",
                summary="Each scene's narration is turned into an MP3, then joined into one narration track.",
                settings=_voiceover_settings(settings),
            )
        elif key == "visuals":
            node.update(
                kind="service",
                optional=True,
                tool="fal.ai or Replicate",
                summary=(
                    "Only when the job's visuals are AI-made. Each scene gets a picture (slowly zoomed) "
                    "or a short video clip, generated from the scene director's visual prompt. A scene "
                    "that fails falls back to stock footage or a plain background, and the number of "
                    "paid generations per job is capped. Stock footage is fetched while the video "
                    "renders and needs no step of its own."
                ),
                settings=_visuals_settings(settings),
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
                settings=_video_settings(settings),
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
                "thumbnail_concept.md",
                "review.md",
                "audio/*.mp3",
                "video/final.mp4",
            ],
        }
    )
    return nodes


def describe() -> dict:
    agents_cfg, tasks_cfg = _load("agents.yaml"), _load("tasks.yaml")
    tasks = _tasks(tasks_cfg)
    try:
        settings, settings_error = load_settings(), None
    except SettingsError as exc:
        settings, settings_error = PipelineSettings(), str(exc)  # show defaults, and say what is wrong
    return {
        "llm": llm_info(),
        "agents": _agents(agents_cfg, tasks_cfg),
        "tasks": tasks,
        "pipeline": _pipeline(tasks, settings),
        "brief_fields": BRIEF_FIELDS,
        "step_outputs": STEP_OUTPUTS,
        "config_files": {
            "agents": _relative(CONFIG_DIR / "agents.yaml"),
            "tasks": _relative(CONFIG_DIR / "tasks.yaml"),
            "pipeline": _relative(settings_path()),
        },
        "settings_error": settings_error,
    }
