"""The engine's steps: the agentic part of a job, in order."""

STEP_LABELS = {
    "research": "Researching the topic",
    "script": "Writing the script",
    "storyboard": "Building the storyboard",
    "packaging": "Writing title, description and tags",
}

ENGINE_STEPS = list(STEP_LABELS)


def labelled_steps(keys: list[str]) -> list[tuple[str, str]]:
    return [(key, STEP_LABELS[key]) for key in keys]
