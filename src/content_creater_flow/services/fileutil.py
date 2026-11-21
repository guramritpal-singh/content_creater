"""Safe file I/O for state files that one thread writes while others read."""

import os
import time
import uuid
from pathlib import Path


def atomic_write_text(path: Path, text: str) -> None:
    """Write via a temp file and swap it in, so readers never see a half-written file."""
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(text, encoding="utf-8")
    for attempt in range(50):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            # Windows refuses to replace a file another thread has open for reading.
            time.sleep(0.005 * (attempt + 1))
    tmp.unlink(missing_ok=True)
    raise PermissionError(f"Could not replace {path}")


def read_text_retry(path: Path, attempts: int = 50) -> str:
    """Read a file, retrying the short sharing violations Windows raises during a swap."""
    for attempt in range(attempts - 1):
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError:
            time.sleep(0.005 * (attempt + 1))
    return path.read_text(encoding="utf-8")
