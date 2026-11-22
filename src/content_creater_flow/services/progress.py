"""Step-level progress for a job, stored in the database (job_steps table)."""

from content_creater_flow.persistence import repository
from content_creater_flow.services import cancel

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


class Progress:
    """A job's steps. Each is pending, running, done, skipped or failed, with an optional detail."""

    def __init__(self, job_id: str):
        self.job_id = job_id

    def read(self) -> list[dict]:
        return repository.get_steps(self.job_id)

    def status(self, key: str) -> str | None:
        return next((s["status"] for s in self.read() if s["key"] == key), None)

    def is_done(self, key: str) -> bool:
        return self.status(key) == "done"

    def start(self, key: str, detail: str | None = None) -> None:
        cancel.check(self.job_id)  # every step and scene starts here, so this is where a stop lands
        repository.set_step(self.job_id, key, "running", detail)

    def done(self, key: str, detail: str | None = None) -> None:
        repository.set_step(self.job_id, key, "done", detail)

    def skip(self, key: str, detail: str | None = None) -> None:
        repository.set_step(self.job_id, key, "skipped", detail)

    def fail_running(self, detail: str) -> None:
        repository.fail_running_steps(self.job_id, detail)

    def skip_pending(self, detail: str | None = None) -> None:
        repository.skip_pending_steps(self.job_id, detail)
