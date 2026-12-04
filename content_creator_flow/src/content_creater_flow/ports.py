"""What the engine needs from whoever runs it.

The flow reports each step's progress and saves each step's output so a job can resume. It does not
care where: the web backend supplies versions that write to its database, and the in-memory
versions below are enough to run the engine on its own (for example from a script or a test).
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Protocol

from content_creater_flow.services import cancel


class ProgressSink(Protocol):
    """One job's steps: pending, running, done or skipped, with an optional detail line."""

    def status(self, key: str) -> str | None: ...
    def is_done(self, key: str) -> bool: ...
    def start(self, key: str, detail: str | None = None) -> None: ...
    def done(self, key: str, detail: str | None = None) -> None: ...
    def skip(self, key: str, detail: str | None = None) -> None: ...


class CheckpointStore(Protocol):
    """The saved output of each finished step, per job."""

    def get(self, job_id: str, key: str) -> str | None: ...
    def save(self, job_id: str, key: str, value: str) -> None: ...


@dataclass
class Runtime:
    """What a flow run is given: a progress sink per job, and a checkpoint store."""

    progress: Callable[[str], ProgressSink]
    checkpoints: CheckpointStore


class MemoryProgress:
    """Progress kept in memory. Steps that were planned start as pending, like in the database."""

    def __init__(self, job_id: str, steps: Iterable[str]) -> None:
        self.job_id = job_id
        self.steps = {key: "pending" for key in steps}
        self.details: dict[str, str | None] = {}

    def status(self, key: str) -> str | None:
        return self.steps.get(key)

    def is_done(self, key: str) -> bool:
        return self.steps.get(key) == "done"

    def start(self, key: str, detail: str | None = None) -> None:
        cancel.check(self.job_id)  # a stop request lands at the start of every step and scene
        self.steps[key] = "running"
        self.details[key] = detail

    def done(self, key: str, detail: str | None = None) -> None:
        self.steps[key] = "done"
        self.details[key] = detail

    def skip(self, key: str, detail: str | None = None) -> None:
        self.steps[key] = "skipped"
        self.details[key] = detail


class MemoryCheckpoints:
    def __init__(self) -> None:
        self._saved: dict[tuple[str, str], str] = {}

    def get(self, job_id: str, key: str) -> str | None:
        return self._saved.get((job_id, key))

    def save(self, job_id: str, key: str, value: str) -> None:
        self._saved[(job_id, key)] = value


def memory_runtime(steps: Iterable[str]) -> Runtime:
    """A runtime that keeps everything in memory. `steps` is the planned step list for the job."""
    planned = list(steps)
    sinks: dict[str, MemoryProgress] = {}

    def progress(job_id: str) -> MemoryProgress:
        return sinks.setdefault(job_id, MemoryProgress(job_id, planned))

    return Runtime(progress=progress, checkpoints=MemoryCheckpoints())
