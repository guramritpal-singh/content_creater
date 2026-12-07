"""The job_artifacts table: each step's accepted output, saved so a job can resume."""

from sqlalchemy import insert, select, update

from content_creater_backend.persistence.engine import get_engine
from content_creater_backend.persistence.repositories.common import utcnow
from content_creater_backend.persistence.schema import job_artifacts


def save_artifact(job_id: str, name: str, content: str) -> None:
    with get_engine().begin() as conn:
        updated = conn.execute(
            update(job_artifacts)
            .where(job_artifacts.c.job_id == job_id, job_artifacts.c.name == name)
            .values(content=content, updated_at=utcnow())
        )
        if updated.rowcount == 0:
            conn.execute(
                insert(job_artifacts).values(
                    job_id=job_id, name=name, content=content, updated_at=utcnow()
                )
            )


def get_artifact(job_id: str, name: str) -> str | None:
    with get_engine().connect() as conn:
        return conn.execute(
            select(job_artifacts.c.content).where(
                job_artifacts.c.job_id == job_id, job_artifacts.c.name == name
            )
        ).scalar()
