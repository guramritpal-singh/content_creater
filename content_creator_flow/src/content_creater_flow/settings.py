"""The engine's few settings, read from the environment when they are needed.

    ENGINE_MAX_REVISIONS   how many times a step may be redone when its result fails a check (default 2;
                           0 turns the check-and-revise loop off)
"""

import logging
import os

log = logging.getLogger(__name__)

DEFAULT_REVISIONS = 2
MAX_REVISIONS = 5  # a ceiling, so a typo cannot turn into a long, expensive loop


def max_revisions() -> int:
    raw = os.getenv("ENGINE_MAX_REVISIONS")
    if raw is None or not raw.strip():
        return DEFAULT_REVISIONS
    try:
        return max(0, min(MAX_REVISIONS, int(raw)))
    except ValueError:
        log.warning("ENGINE_MAX_REVISIONS=%r is not a whole number; using %d", raw, DEFAULT_REVISIONS)
        return DEFAULT_REVISIONS
