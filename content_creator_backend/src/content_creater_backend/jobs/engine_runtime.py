"""The database-backed runtime for the engine: step progress (job_steps) and checkpoints (job_artifacts)."""

from content_creater_backend.persistence.repositories import artifacts as artifact_repo, steps as step_repo
from content_creater_flow.runtime.ports import Runtime
from content_creater_flow.runtime import cancel


class DbProgress:
    """A job's steps. Each is pending, running, done, skipped or failed, with an optional detail."""

    def __init__(self, job_id: str):
        self.job_id = job_id

    def read(self) -> list[dict]:
        return step_repo.get_steps(self.job_id)

    def status(self, key: str) -> str | None:
        return next((s["status"] for s in self.read() if s["key"] == key), None)

    def is_done(self, key: str) -> bool:
        return self.status(key) == "done"

    def start(self, key: str, detail: str | None = None) -> None:
        cancel.check(self.job_id)  # every step and scene starts here, so this is where a stop lands
        step_repo.set_step(self.job_id, key, "running", detail)

    def done(self, key: str, detail: str | None = None) -> None:
        step_repo.set_step(self.job_id, key, "done", detail)

    def skip(self, key: str, detail: str | None = None) -> None:
        step_repo.set_step(self.job_id, key, "skipped", detail)

    def fail_running(self, detail: str) -> None:
        step_repo.fail_running_steps(self.job_id, detail)

    def skip_pending(self, detail: str | None = None) -> None:
        step_repo.skip_pending_steps(self.job_id, detail)


class DbCheckpoints:
    def get(self, job_id: str, key: str) -> str | None:
        return artifact_repo.get_artifact(job_id, key)

    def save(self, job_id: str, key: str, value: str) -> None:
        artifact_repo.save_artifact(job_id, key, value)


def db_runtime() -> Runtime:
    """What the web backend hands the flow: progress and checkpoints stored in the database."""
    return Runtime(progress=DbProgress, checkpoints=DbCheckpoints())
