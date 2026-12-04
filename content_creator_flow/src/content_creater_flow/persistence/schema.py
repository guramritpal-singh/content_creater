"""Tables for jobs, their workflow steps and the checkpointed step outputs.

Large binary files (audio, video) stay on disk in the job folder; the database holds
state and text. Unicode columns map to NVARCHAR on SQL Server.
"""

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Unicode,
    UnicodeText,
)

metadata = MetaData()

jobs = Table(
    "jobs",
    metadata,
    Column("id", String(12), primary_key=True),
    Column("status", String(24), nullable=False),
    Column("topic", Unicode(300), nullable=False),
    Column("request_json", UnicodeText, nullable=False),
    Column("created_at", DateTime, nullable=False),
    Column("started_at", DateTime),
    Column("finished_at", DateTime),
    Column("error", UnicodeText),
    Column("resume_count", Integer, nullable=False, server_default="0"),
    Index("ix_jobs_status", "status"),
    Index("ix_jobs_created_at", "created_at"),
)

job_steps = Table(
    "job_steps",
    metadata,
    Column("job_id", String(12), ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
    Column("step_key", String(24), primary_key=True),
    Column("position", Integer, nullable=False),
    Column("label", Unicode(120), nullable=False),
    Column("status", String(16), nullable=False),
    Column("detail", Unicode(400)),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("started_at", DateTime),
    Column("finished_at", DateTime),
)

job_artifacts = Table(
    "job_artifacts",
    metadata,
    Column("job_id", String(12), ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
    Column("name", String(24), primary_key=True),
    Column("content", UnicodeText, nullable=False),
    Column("updated_at", DateTime, nullable=False),
)

app_settings = Table(
    "app_settings",
    metadata,
    Column("key", String(64), primary_key=True),
    Column("value", UnicodeText, nullable=False),
    Column("updated_at", DateTime, nullable=False),
)

# Planning chats: the conversation and brief being worked out, saved so they can be reopened.
chats = Table(
    "chats",
    metadata,
    Column("id", String(12), primary_key=True),
    Column("title", Unicode(200), nullable=False),
    Column("messages_json", UnicodeText, nullable=False),
    Column("brief_json", UnicodeText, nullable=False),
    Column("ready", Boolean, nullable=False, server_default="0"),
    Column("job_id", String(12)),  # set once a job was created from this chat
    Column("created_at", DateTime, nullable=False),
    Column("updated_at", DateTime, nullable=False),
    Index("ix_chats_updated_at", "updated_at"),
)

# A video sent (or being sent) to a platform. One row per attempt to publish a job's video.
publications = Table(
    "publications",
    metadata,
    Column("id", String(12), primary_key=True),
    Column("job_id", String(12), nullable=False),
    Column("platform", String(24), nullable=False),
    Column("status", String(16), nullable=False),  # queued, uploading, published, failed
    Column("title", Unicode(200), nullable=False),
    Column("description", UnicodeText, nullable=False),
    Column("tags_json", UnicodeText, nullable=False),
    Column("visibility", String(12), nullable=False),
    Column("made_for_kids", Boolean, nullable=False, server_default="0"),
    Column("external_id", String(64)),
    Column("external_url", Unicode(300)),
    Column("upload_url", Unicode(1000)),  # where an interrupted upload can be resumed
    Column("progress", Integer, nullable=False, server_default="0"),
    Column("error", UnicodeText),
    Column("created_at", DateTime, nullable=False),
    Column("updated_at", DateTime, nullable=False),
    Column("published_at", DateTime),
    Index("ix_publications_job_id", "job_id"),
)
