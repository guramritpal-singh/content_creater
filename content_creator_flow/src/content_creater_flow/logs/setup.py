"""Logging setup: a console handler and one `job.log` file per job.

Settings (environment or .env):
    LOG_LEVEL       DEBUG, INFO (default), WARNING or ERROR
    LOG_MAX_BYTES   Largest a single job.log may grow (default 5 MB)

Secrets (API keys, the database password) are replaced with *** in every line.
"""

import logging
import os
import re
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from content_creater_flow.logs.context import current_job_id

ROOT = "content_creater_flow"
_NAMESPACES = [ROOT]  # logger names whose lines are handled here; other packages add theirs
_handlers: list[logging.Handler] = []
LOG_FILE_NAME = "job.log"
_FORMAT = "%(asctime)s %(levelname)-7s [%(job_id)s] %(short_name)s: %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_SECRET_ENV = (
    "ELEVENLABS_API_KEY",
    "ANTHROPIC_API_KEY",
    "PEXELS_API_KEY",
    "PIXABAY_API_KEY",
    "FAL_KEY",
    "REPLICATE_API_TOKEN",
    "LLM_API_KEY",
    "API_KEY",
    "CREDENTIALS_KEY",
    "YOUTUBE_CLIENT_SECRET",
)

_job_dir_resolver: Callable[[str], Path] | None = None


def set_job_dir_resolver(resolver: Callable[[str], Path]) -> None:
    """Tell the file handler where a job's folder is. Set once by the job service."""
    global _job_dir_resolver
    _job_dir_resolver = resolver


def _secrets() -> list[str]:
    values = [os.getenv(name, "") for name in _SECRET_ENV]
    database = os.getenv("DATABASE_URL", "")
    # jdbc:...;password=xxx;  and  scheme://user:xxx@host
    values += re.findall(r"password=([^;]+)", database, flags=re.IGNORECASE)
    values += re.findall(r"://[^:/@]+:([^@]+)@", database)
    return sorted({v for v in values if len(v) >= 6}, key=len, reverse=True)


class JobIdFilter(logging.Filter):
    """Stamps each record with its job id and a short logger name."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.job_id = getattr(record, "job_id", None) or current_job_id() or "-"
        record.short_name = next(
            (record.name[len(ns) + 1 :] for ns in _NAMESPACES if record.name.startswith(ns + ".")), record.name
        )
        return True


class SafeFormatter(logging.Formatter):
    """Hides secrets, and can degrade characters the console cannot print instead of failing."""

    def __init__(self, console_encoding: str | None = None) -> None:
        super().__init__(_FORMAT, _DATE_FORMAT)
        self.console_encoding = console_encoding

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for secret in _secrets():
            text = text.replace(secret, "***")
        if self.console_encoding:
            text = text.encode(self.console_encoding, errors="replace").decode(self.console_encoding)
        return text


class JobFileHandler(logging.Handler):
    """Appends each record to the log file of the job it belongs to; ignores records of no job."""

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._capped: set[str] = set()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            job_id = getattr(record, "job_id", None)
            if not job_id or job_id == "-" or _job_dir_resolver is None:
                return
            folder = _job_dir_resolver(job_id)
            if not folder.is_dir():
                return
            path = folder / LOG_FILE_NAME
            limit = int(os.getenv("LOG_MAX_BYTES", "5000000"))
            line = self.format(record) + "\n"
            with self._lock:
                if path.exists() and path.stat().st_size > limit:
                    if job_id not in self._capped:
                        self._capped.add(job_id)
                        with path.open("a", encoding="utf-8", newline="\n") as f:
                            f.write(f"... log is over {limit} bytes; further lines are not saved\n")
                    return
                # newline="\n" keeps the file identical on every platform (no \r\n on Windows).
                with path.open("a", encoding="utf-8", newline="\n") as f:
                    f.write(line)
        except Exception:  # noqa: BLE001 - logging must never break the job
            self.handleError(record)


def _attach(logger: logging.Logger, level: str) -> None:
    logger.setLevel(level)
    logger.propagate = False  # we own our handlers, so lines are not printed twice
    for handler in _handlers:
        if handler not in logger.handlers:
            logger.addHandler(handler)


def add_namespace(name: str) -> None:
    """Handle the loggers under `name` the same way as this package's own (same format, job logs)."""
    if name not in _NAMESPACES:
        _NAMESPACES.append(name)
        if _handlers:  # logging is already set up: bring the new package in
            _attach(logging.getLogger(name), logging.getLogger(ROOT).level and logging.getLevelName(logging.getLogger(ROOT).level))


def configure(level: str | None = None) -> None:
    """Set up logging for the engine and any package that joined with add_namespace(). Safe to call
    again; it only updates the level."""
    chosen = (level or os.getenv("LOG_LEVEL") or "INFO").upper()
    if not _handlers:
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(SafeFormatter(console_encoding=getattr(sys.stderr, "encoding", None) or "utf-8"))
        console.addFilter(JobIdFilter())

        files = JobFileHandler()
        files.setFormatter(SafeFormatter())
        files.addFilter(JobIdFilter())
        _handlers.extend([console, files])
    for namespace in _NAMESPACES:
        _attach(logging.getLogger(namespace), chosen)
