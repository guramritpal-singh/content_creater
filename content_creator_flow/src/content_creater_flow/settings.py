"""The engine's few settings, read from the environment when they are needed.

    ENGINE_FACTCHECK_ROUNDS  how many times the fact-checker may send claims back to the researchers who wrote
                           them (default 1; 0 turns the fact-check step off, at most 3)
    ENGINE_REVIEW_ROUNDS   how many times the reviewer's findings may send pieces back to be redone (default 1;
                           0 turns the review step off, at most 3)
    ENGINE_PRODUCER        on (default) or off: whether a producer agent plans the research and decides what to
                           send back after the review. Off, the whole team always works and every finding is sent back.
    ENGINE_TOOLS           auto (default), on or off: whether the researcher can search the web and read pages
    ENGINE_MAX_REVISIONS  how many times a step may be redone when its result fails a check (default 2;
                           0 turns the check-and-revise loop off)
"""

import logging
import os

log = logging.getLogger(__name__)

DEFAULT_REVISIONS = 2
DEFAULT_FACTCHECK_ROUNDS = 1
MAX_FACTCHECK_ROUNDS = 3
DEFAULT_REVIEW_ROUNDS = 1
MAX_REVIEW_ROUNDS = 3
MAX_REVISIONS = 5  # a ceiling, so a typo cannot turn into a long, expensive loop


def tools_enabled() -> bool:
    """Whether the researcher gets web tools. ENGINE_TOOLS: auto (default; only with the Anthropic API, where
    the model calls tools natively), on, or off. Through the Claude Code login tools are off in auto,
    because they depend on a text-based tool loop that is fragile there."""
    choice = (os.getenv("ENGINE_TOOLS") or "auto").strip().lower()
    if choice in ("off", "false", "no", "0"):
        return False
    if choice in ("on", "true", "yes", "1"):
        return True
    if choice != "auto":
        log.warning("ENGINE_TOOLS=%r is not one of auto, on, off; using auto", choice)
    from content_creater_flow.llm.factory import resolve_provider

    return resolve_provider() != "claude_cli"


def factcheck_rounds() -> int:
    raw = os.getenv("ENGINE_FACTCHECK_ROUNDS")
    if raw is None or not raw.strip():
        return DEFAULT_FACTCHECK_ROUNDS
    try:
        return max(0, min(MAX_FACTCHECK_ROUNDS, int(raw)))
    except ValueError:
        log.warning("ENGINE_FACTCHECK_ROUNDS=%r is not a whole number; using %d", raw, DEFAULT_FACTCHECK_ROUNDS)
        return DEFAULT_FACTCHECK_ROUNDS


def review_rounds() -> int:
    raw = os.getenv("ENGINE_REVIEW_ROUNDS")
    if raw is None or not raw.strip():
        return DEFAULT_REVIEW_ROUNDS
    try:
        return max(0, min(MAX_REVIEW_ROUNDS, int(raw)))
    except ValueError:
        log.warning("ENGINE_REVIEW_ROUNDS=%r is not a whole number; using %d", raw, DEFAULT_REVIEW_ROUNDS)
        return DEFAULT_REVIEW_ROUNDS


def producer_enabled() -> bool:
    choice = (os.getenv("ENGINE_PRODUCER") or "on").strip().lower()
    if choice in ("off", "false", "no", "0"):
        return False
    if choice not in ("on", "true", "yes", "1"):
        log.warning("ENGINE_PRODUCER=%r is not on or off; using on", choice)
    return True


def max_revisions() -> int:
    raw = os.getenv("ENGINE_MAX_REVISIONS")
    if raw is None or not raw.strip():
        return DEFAULT_REVISIONS
    try:
        return max(0, min(MAX_REVISIONS, int(raw)))
    except ValueError:
        log.warning("ENGINE_MAX_REVISIONS=%r is not a whole number; using %d", raw, DEFAULT_REVISIONS)
        return DEFAULT_REVISIONS
