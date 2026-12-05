"""The engine's steps: the agentic part of a job, in order."""

STEP_LABELS = {
    "plan": "Planning the work",
    "research": "Researching the topic",
    "factcheck": "Fact-checking the research",
    "script": "Writing the script",
    "storyboard": "Building the storyboard",
    "packaging": "Writing title, description and tags",
    "thumbnail": "Designing the thumbnail",
    "crosscheck": "Checking script, scenes and title agree",
}

ENGINE_STEPS = list(STEP_LABELS)


def labelled_steps(keys: list[str]) -> list[tuple[str, str]]:
    return [(key, STEP_LABELS[key]) for key in keys]
