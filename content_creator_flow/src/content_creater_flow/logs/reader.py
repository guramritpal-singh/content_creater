"""Reading a job's log back, in pieces, so a page can follow a running job."""

from pathlib import Path

MAX_READ_BYTES = 2_000_000


def read_log(path: Path, offset: int = 0, tail: int | None = None) -> dict:
    """Complete lines of a job log.

    - `offset`: byte position to continue from (use the `next_offset` of the previous call).
    - `tail`: instead return only the last N lines (for the first load).

    A line still being written is not returned until it is finished, so a reader never sees
    half of one. `next_offset` is where to continue from next time.
    """
    if not path.exists():
        return {"lines": [], "next_offset": 0, "size": 0}

    size = path.stat().st_size
    with path.open("rb") as f:
        if tail is not None:
            start = max(0, size - MAX_READ_BYTES)
        else:
            start = min(max(0, offset), size)
        f.seek(start)
        data = f.read(MAX_READ_BYTES)

    complete = data[: data.rfind(b"\n") + 1]
    if tail is not None and start > 0:
        complete = complete[complete.find(b"\n") + 1 :]  # drop the cut-off first line
    lines = complete.decode("utf-8", errors="replace").splitlines()
    if tail is not None:
        lines = lines[-tail:]
    return {"lines": lines, "next_offset": start + len(data[: data.rfind(b"\n") + 1]), "size": size}
