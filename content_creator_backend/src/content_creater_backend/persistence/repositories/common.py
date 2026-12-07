"""What every repository shares: how times are stored and shown."""

from datetime import datetime, timezone


def utcnow() -> datetime:
    """Naive UTC, which is how timestamps are stored."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(value: datetime | None) -> str | None:
    return None if value is None else value.replace(tzinfo=timezone.utc).isoformat(timespec="seconds")
