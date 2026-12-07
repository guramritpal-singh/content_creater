"""Publish endpoints: what can be published, the platforms, and the upload queue."""

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from content_creater_backend.persistence.repositories import publications as publication_repo
from content_creater_backend.publish import oauth, registry
from content_creater_backend.publish import service as publishing
from content_creater_backend.publish.types import CATALOG, PublishError, Visibility

publish_router = APIRouter(prefix="/publish", tags=["publish"])  # protected by the API key
publish_callback_router = APIRouter(prefix="/publish", tags=["publish"])  # opened by the platform's redirect


class PublishRequest(BaseModel):
    platforms: list[str] = Field(min_length=1, max_length=5)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=30)
    visibility: Visibility = "private"
    made_for_kids: bool = False


def _known(name: str) -> None:
    if name not in {entry["name"] for entry in CATALOG}:
        raise HTTPException(status_code=404, detail="Unknown platform")


@publish_router.get("")
def overview() -> dict:
    """Finished videos with what was published of each, and the platforms."""
    return {"videos": publishing.list_videos(), "platforms": registry.platforms()}


@publish_router.get("/platforms")
def get_platforms() -> list[dict]:
    rows = registry.platforms()
    for row in rows:
        row["redirect_uri"] = oauth.redirect_uri(row["name"])
    return rows


@publish_router.post("/platforms/{name}/connect")
def connect(name: str, return_to: str | None = Query(default=None)) -> dict:
    """The sign-in URL for the platform. Send the browser there; it comes back through the callback."""
    _known(name)
    try:
        return {"url": oauth.begin(name, return_to)}
    except KeyError:
        raise HTTPException(status_code=409, detail="This platform is not available yet.") from None
    except PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@publish_router.delete("/platforms/{name}/connection")
def disconnect(name: str) -> dict:
    _known(name)
    try:
        registry.get_provider(name).disconnect()
    except KeyError:
        pass
    return {"platforms": registry.platforms()}


@publish_router.get("/jobs/{job_id}")
def video_detail(job_id: str) -> dict:
    """Everything the publish form needs for one video: prefilled text, platforms, earlier uploads."""
    return publishing.job_detail(job_id)


@publish_router.post("/jobs/{job_id}", status_code=202)
def publish_video(job_id: str, body: PublishRequest) -> list[dict]:
    meta = {
        "title": body.title.strip(), "description": body.description, "visibility": body.visibility,
        "tags": [t.strip() for t in body.tags if t.strip()], "made_for_kids": body.made_for_kids,
    }
    try:
        return publishing.publish(job_id, body.platforms, meta)
    except publishing.InvalidPublish as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@publish_router.get("/publications/{pub_id}")
def get_publication(pub_id: str) -> dict:
    pub = publication_repo.get_publication(pub_id)
    if pub is None:
        raise HTTPException(status_code=404, detail="Not found")
    return {k: v for k, v in pub.items() if k != "upload_url"}


@publish_router.post("/publications/{pub_id}/retry")
def retry_publication(pub_id: str) -> dict:
    try:
        return publishing.retry(pub_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Not found") from None
    except publishing.InvalidPublish as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@publish_callback_router.get("/callback/{name}", include_in_schema=False)
def callback(name: str, state: str | None = None, code: str | None = None, error: str | None = None) -> RedirectResponse:
    """Where the platform sends the user after signing in. Back to the app with the result."""
    _known(name)
    if error and not code:
        target, problem = oauth.finish(name, state, None)
        return RedirectResponse(oauth.with_query(target, error=problem or error, platform=name))
    target, problem = oauth.finish(name, state, code)
    params = {"platform": name, **({"error": problem} if problem else {"connected": name})}
    return RedirectResponse(oauth.with_query(target, **params))
