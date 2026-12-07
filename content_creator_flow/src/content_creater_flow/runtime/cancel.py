"""Stopping a running job.

A job runs in a background thread, so it cannot simply be killed. Instead a stop request is noted
here, and the job checks it at every safe point: each time a step or a scene starts (see
the progress sinks' start) and while waiting for the Claude CLI. It then stops, and everything already
finished stays saved, so the job can be resumed later.
"""

import threading

_requested: set[str] = set()
_lock = threading.Lock()


class JobCancelled(Exception):
    """The job was stopped on request."""


def request(job_id: str) -> None:
    with _lock:
        _requested.add(job_id)


def requested(job_id: str | None) -> bool:
    with _lock:
        return job_id in _requested


def clear(job_id: str) -> None:
    with _lock:
        _requested.discard(job_id)


def check(job_id: str) -> None:
    """Raise JobCancelled if a stop was requested for this job."""
    if requested(job_id):
        raise JobCancelled(job_id)
