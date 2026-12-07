"""The publish queue: send a finished video to one or more platforms, in the background."""

import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from content_creater_flow import logs
from content_creater_backend.jobs import service as jobs
from content_creater_backend.persistence.repositories import artifacts as artifact_repo, jobs as job_repo, publications as publication_repo
from content_creater_backend.persistence.repositories.common import utcnow
from content_creater_backend.publish import defaults, registry
from content_creater_backend.publish.types import PublishError, PublishMeta

log = logging.getLogger(__name__)
EXECUTOR = ThreadPoolExecutor(max_workers=1)  # one upload at a time: they are slow and use the whole connection


class InvalidPublish(Exception):
    """The request cannot be done now; the message says why."""


def video_path(job_id: str) -> Path:
    return jobs.job_dir(job_id) / "video" / "final.mp4"


def _has_video(job: dict) -> bool:
    return job["status"] == "completed" and video_path(job["id"]).is_file()


def _summary(pub: dict) -> dict:
    return {k: pub[k] for k in ("id", "platform", "status", "progress", "error", "external_url", "title", "published_at", "created_at")}


def list_videos() -> list[dict]:
    """Finished videos, newest first, each with what was published of it."""
    by_job: dict[str, list[dict]] = {}
    for pub in publication_repo.list_publications():
        by_job.setdefault(pub["job_id"], []).append(_summary(pub))
    videos = []
    for job in job_repo.list_jobs():
        if _has_video(job):
            size = video_path(job["id"]).stat().st_size
            videos.append({
                "job_id": job["id"], "title": job["request"]["topic"], "created_at": job["created_at"],
                "size_bytes": size, "publications": by_job.get(job["id"], []),
            })
    return videos


def job_detail(job_id: str) -> dict:
    job = job_repo.get_job(job_id) if job_id.isalnum() else None
    if job is None or not _has_video(job):
        raise jobs.JobNotFound(job_id)
    return {
        "job_id": job_id, "topic": job["request"]["topic"],
        "size_bytes": video_path(job_id).stat().st_size,
        "defaults": defaults.from_package(artifact_repo.get_artifact(job_id, "packaging") or "", job["request"]["topic"]),
        "publications": [_summary(p) for p in publication_repo.list_publications(job_id)],
        "platforms": registry.platforms(),
    }


def publish(job_id: str, platforms: list[str], meta: dict) -> list[dict]:
    """Queue the video for each platform. Checks everything first, so it is all or nothing."""
    job = job_repo.get_job(job_id) if job_id.isalnum() else None
    if job is None or not _has_video(job):
        raise jobs.JobNotFound(job_id)
    busy = {p["platform"] for p in publication_repo.list_publications(job_id) if p["status"] in ("queued", "uploading")}
    for name in platforms:
        try:
            provider = registry.get_provider(name)
        except KeyError:
            raise InvalidPublish(f"Publishing to {name} is not available yet.") from None
        if name in busy:
            raise InvalidPublish(f"This video is already being sent to {provider.label}.")
        connection = provider.connection()
        if not connection["connected"]:
            raise InvalidPublish(connection["problem"] or f"{provider.label} is not connected. Connect it under Publish, Connections.")
    created = []
    for name in platforms:
        pub = publication_repo.create_publication(uuid.uuid4().hex[:12], job_id, name, meta)
        created.append(pub)
        logs.job_logger(job_id, __name__).info("Queued for %s: %r (%s)", name, meta["title"], meta["visibility"])
        EXECUTOR.submit(run, pub["id"])
    return [_summary(p) for p in created]


def retry(pub_id: str) -> dict:
    """Try a failed upload again; it continues from where it stopped when the platform allows."""
    pub = publication_repo.get_publication(pub_id)
    if pub is None:
        raise KeyError(pub_id)
    if not publication_repo.transition_publication(pub_id, {"failed"}, "queued", error=None):
        raise InvalidPublish(f"This upload is {pub['status']}; only a failed one can be retried.")
    EXECUTOR.submit(run, pub_id)
    return _summary(publication_repo.get_publication(pub_id))  # type: ignore[arg-type]


def mark_interrupted() -> int:
    return publication_repo.mark_interrupted_publications("Server restarted before the upload finished. Retry to continue.")


def run(pub_id: str) -> None:
    pub = publication_repo.get_publication(pub_id)
    if pub is None or not publication_repo.transition_publication(pub_id, {"queued"}, "uploading", error=None):
        return
    with logs.job_context(pub["job_id"]):
        started = time.monotonic()
        log.info("Uploading to %s: %r", pub["platform"], pub["title"])
        meta = PublishMeta(pub["title"], pub["description"], pub["tags"], pub["visibility"], pub["made_for_kids"])
        try:
            result = registry.get_provider(pub["platform"]).upload(
                video_path(pub["job_id"]), meta,
                progress=lambda percent: publication_repo.update_publication(pub_id, progress=percent),
                resume_url=pub["upload_url"],
                on_session=lambda url: publication_repo.update_publication(pub_id, upload_url=url),
            )
            publication_repo.update_publication(
                pub_id, status="published", progress=100, external_id=result.external_id,
                external_url=result.url, error=None, upload_url=None, published_at=utcnow(),
            )
            log.info("Published to %s in %.0fs: %s", pub["platform"], time.monotonic() - started, result.url)
        except PublishError as exc:
            log.warning("Publishing to %s failed: %s", pub["platform"], exc)
            publication_repo.update_publication(pub_id, status="failed", error=str(exc))
        except Exception as exc:  # noqa: BLE001 - report any failure on the publication
            log.exception("Publishing to %s failed", pub["platform"])
            publication_repo.update_publication(pub_id, status="failed", error=f"{type(exc).__name__}: {exc}")
