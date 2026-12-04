"""The media app's steps: what a job's production stage consists of, in order."""

STEP_LABELS = {
    "voiceover": "Recording the voiceover",
    "audio_review": "Waiting for your approval to render the video",
    "visuals": "Generating the visuals",
    "video": "Rendering the video",
}

# Steps where production pauses for a person.
GATES = ("audio_review",)


def plan_steps(
    voiceover: bool,
    make_video: bool,
    require_video_approval: bool = False,
    visuals: str = "plain",
) -> list[str]:
    steps = []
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
