"""Which steps a job has, in what order, and how they are labelled. Pure planning, no storage."""

STEP_LABELS = {
    "research": "Researching the topic",
    "script": "Writing the script",
    "storyboard": "Building the storyboard",
    "packaging": "Writing title, description and tags",
    "review": "Waiting for your approval",
    "voiceover": "Recording the voiceover",
    "audio_review": "Waiting for your approval to render the video",
    "visuals": "Generating the visuals",
    "video": "Rendering the video",
}

# Steps where a job pauses for a person. Only one can be waiting at a time.
GATES = ("review", "audio_review")


def plan_steps(
    voiceover: bool,
    make_video: bool,
    require_approval: bool,
    require_video_approval: bool = False,
    visuals: str = "stock",
) -> list[str]:
    steps = ["research", "script", "storyboard", "packaging"]
    if require_approval and (voiceover or make_video):
        steps.append("review")
    if voiceover:
        steps.append("voiceover")
    # A pause between the audio and the video, so you can listen and stop with audio only.
    # It only makes sense when there is audio to hear and a video still to come.
    if require_video_approval and voiceover and make_video:
        steps.append("audio_review")
    # AI visuals cost money and take time, so they are their own step (after the audio review,
    # which is the last chance to stop). Stock footage and plain backgrounds happen while the
    # video renders and need no step of their own.
    if make_video and visuals in ("ai_image", "ai_video"):
        steps.append("visuals")
    if make_video:
        steps.append("video")
    return steps


def labelled_steps(keys: list[str]) -> list[tuple[str, str]]:
    return [(key, STEP_LABELS[key]) for key in keys]
