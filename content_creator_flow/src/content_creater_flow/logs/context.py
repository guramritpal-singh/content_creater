"""Which job the current code is working for, so every log line can say so.

The job id travels in a context variable. It follows the job through the thread pool, the
CrewAI flow and the threads CrewAI starts for each step, so modules just call `logging` normally
and the line ends up in the right job's log.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_job_id: ContextVar[str | None] = ContextVar("job_id", default=None)


def current_job_id() -> str | None:
    return _job_id.get()


@contextmanager
def job_context(job_id: str) -> Iterator[None]:
    """Everything logged inside this block belongs to `job_id`."""
    token = _job_id.set(job_id)
    try:
        yield
    finally:
        _job_id.reset(token)


def job_logger(job_id: str, name: str) -> logging.LoggerAdapter:
    """A logger for code that runs outside the job's own thread (for example an API request)."""
    return logging.LoggerAdapter(logging.getLogger(name), {"job_id": job_id})
