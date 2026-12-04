"""What the media app needs from whoever runs it: somewhere to report each step's progress.

The backend passes a database-backed sink. MemoryProgress is enough to run the app on its own.
"""

from collections.abc import Iterable
from typing import Protocol


class ProgressSink(Protocol):
    """One job's media steps: pending, running, done or skipped, with an optional detail line."""

    def status(self, key: str) -> str | None: ...
    def is_done(self, key: str) -> bool: ...
    def start(self, key: str, detail: str | None = None) -> None: ...
    def done(self, key: str, detail: str | None = None) -> None: ...
    def skip(self, key: str, detail: str | None = None) -> None: ...


class MemoryProgress:
    """Progress kept in memory. Steps that were planned start as pending, like in the database."""

    def __init__(self, steps: Iterable[str]) -> None:
        self.steps = {key: "pending" for key in steps}
        self.details: dict[str, str | None] = {}

    def status(self, key: str) -> str | None:
        return self.steps.get(key)

    def is_done(self, key: str) -> bool:
        return self.steps.get(key) == "done"

    def start(self, key: str, detail: str | None = None) -> None:
        self.steps[key] = "running"
        self.details[key] = detail

    def done(self, key: str, detail: str | None = None) -> None:
        self.steps[key] = "done"
        self.details[key] = detail

    def skip(self, key: str, detail: str | None = None) -> None:
        self.steps[key] = "skipped"
        self.details[key] = detail
