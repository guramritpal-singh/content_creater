"""A job's steps from start to finish: the engine's agentic steps, the draft approval, then the media steps."""

from content_creator_media.steps import GATES as MEDIA_GATES
from content_creator_media.steps import STEP_LABELS as MEDIA_LABELS
from content_creator_media.steps import plan_steps as plan_media_steps
from content_creater_flow.services.progress import ENGINE_STEPS
from content_creater_flow.services.progress import STEP_LABELS as ENGINE_LABELS

STEP_LABELS = {**ENGINE_LABELS, "review": "Waiting for your approval", **MEDIA_LABELS}

# Steps where a job pauses for a person. Only one can be waiting at a time.
GATES = ("review", *MEDIA_GATES)


def plan_steps(
    voiceover: bool,
    make_video: bool,
    require_approval: bool,
    require_video_approval: bool = False,
    visuals: str = "stock",
) -> list[str]:
    steps = list(ENGINE_STEPS)
    if require_approval and (voiceover or make_video):
        steps.append("review")
    return steps + plan_media_steps(voiceover, make_video, require_video_approval, visuals)


def labelled_steps(keys: list[str]) -> list[tuple[str, str]]:
    return [(key, STEP_LABELS[key]) for key in keys]
