"""Step-level progress for a job, stored as progress.json in the job folder."""

import json
import threading
from pathlib import Path

STEP_LABELS = {
    "research": "Researching the topic",
    "script": "Writing the script",
    "storyboard": "Building the storyboard",
    "packaging": "Writing title, description and tags",
    "review": "Waiting for your approval",
    "voiceover": "Recording the voiceover",
    "video": "Rendering the video",
}

_lock = threading.Lock()


def plan_steps(voiceover: bool, make_video: bool, require_approval: bool) -> list[str]:
    steps = ["research", "script", "storyboard", "packaging"]
    if require_approval and (voiceover or make_video):
        steps.append("review")
    if voiceover:
        steps.append("voiceover")
    if make_video:
        steps.append("video")
    return steps


class Progress:
    """Each step is pending, running, done, skipped or failed, with an optional detail."""

    def __init__(self, out_dir: Path | str):
        self.path = Path(out_dir) / "progress.json"

    @classmethod
    def create(cls, out_dir: Path | str, keys: list[str]) -> "Progress":
        progress = cls(out_dir)
        with _lock:
            if not progress.path.exists():
                progress.path.parent.mkdir(parents=True, exist_ok=True)
                progress._write(
                    [
                        {"key": k, "label": STEP_LABELS[k], "status": "pending", "detail": None}
                        for k in keys
                    ]
                )
        return progress

    def read(self) -> list[dict]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []

    def _write(self, steps: list[dict]) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(steps, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def _set(self, key: str, status: str, detail: str | None) -> None:
        with _lock:
            steps = self.read()
            for step in steps:
                if step["key"] == key:
                    step["status"] = status
                    step["detail"] = detail
            if steps:
                self._write(steps)

    def start(self, key: str, detail: str | None = None) -> None:
        self._set(key, "running", detail)

    def done(self, key: str, detail: str | None = None) -> None:
        self._set(key, "done", detail)

    def skip(self, key: str, detail: str | None = None) -> None:
        self._set(key, "skipped", detail)

    def fail_running(self, detail: str) -> None:
        with _lock:
            steps = self.read()
            for step in steps:
                if step["status"] == "running":
                    step["status"] = "failed"
                    step["detail"] = detail[:300]
            if steps:
                self._write(steps)

    def skip_pending(self, detail: str | None = None) -> None:
        with _lock:
            steps = self.read()
            for step in steps:
                if step["status"] == "pending":
                    step["status"] = "skipped"
                    step["detail"] = detail
            if steps:
                self._write(steps)
