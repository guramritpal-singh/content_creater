import os
import threading
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine

from content_creater_backend.persistence.schema import metadata
from content_creater_backend.persistence.url import to_sqlalchemy_url

_engine: Engine | None = None
_lock = threading.Lock()


def default_url() -> str:
    """Local SQLite file next to the jobs folder, used when DATABASE_URL is not set."""
    jobs_dir = Path(os.getenv("JOBS_DIR", "output/jobs")).resolve()
    return f"sqlite:///{(jobs_dir.parent / 'content_flow.db').as_posix()}"


def _build(url: str) -> Engine:
    resolved = to_sqlalchemy_url(url)
    is_sqlite = str(resolved).startswith("sqlite")
    engine = create_engine(
        resolved,
        pool_pre_ping=True,
        connect_args={"timeout": 30} if is_sqlite else {},
    )
    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _):  # noqa: ANN001
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def configure(url: str | None = None) -> Engine:
    """(Re)create the engine from `url` or DATABASE_URL, and make sure the tables exist."""
    global _engine
    with _lock:
        if _engine is not None:
            _engine.dispose()
        target = url or os.getenv("DATABASE_URL") or default_url()
        if str(target).startswith("sqlite:///"):
            Path(str(target).removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        engine = _build(target)
        metadata.create_all(engine)  # creates missing tables only; never alters or drops
        _engine = engine
        return engine


def get_engine() -> Engine:
    if _engine is None:
        return configure()
    return _engine


def describe() -> str:
    """Connection target for logs, with the password hidden."""
    return get_engine().url.render_as_string(hide_password=True)
