"""Where the backend keeps its data.

Anchored to this project's folder, not to wherever the server happens to be started from, so
`uv run serve` finds the same jobs, database and encryption key from the repo root or from here.
JOBS_DIR (and DATABASE_URL) in .env still override these defaults; a relative JOBS_DIR is
relative to the current directory, as before.
"""

import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]  # .../content_creater_backend
OUTPUT_DIR = PROJECT_DIR / "output"


def jobs_dir() -> Path:
    """Where each job's generated files live: JOBS_DIR, or output/jobs next to this project."""
    configured = os.getenv("JOBS_DIR")
    return Path(configured).resolve() if configured else (OUTPUT_DIR / "jobs")


def data_dir() -> Path:
    """The folder next to the jobs folder: the local SQLite file and the credentials key live here."""
    return jobs_dir().parent
