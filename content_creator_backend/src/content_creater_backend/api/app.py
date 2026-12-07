import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from content_creater_flow import logs
from content_creater_backend.api.auth import auth_router
from content_creater_backend.api.brief import brief_router
from content_creater_backend.api.chats import chats_router
from content_creater_backend.api.health import health_router
from content_creater_backend.api.jobs import jobs_router
from content_creater_backend.api.pipeline import pipeline_router
from content_creater_backend.api.publish import publish_callback_router, publish_router
from content_creater_backend.api.settings import settings_router
from content_creater_backend.auth.guards import require_api_key, require_user
from content_creater_backend.jobs import service
from content_creater_backend.persistence import engine
from content_creater_backend.publish import service as publishing
from content_creater_backend.settings import credentials, pipeline_overrides


log = logging.getLogger(__name__)

SIGNED_IN = [Depends(require_api_key), Depends(require_user)]  # the API key when one is set, and always a signed-in user


@asynccontextmanager
async def lifespan(_: FastAPI):
    logs.configure()
    # Connect first so a bad DATABASE_URL stops startup with a clear error.
    engine.get_engine()
    log.info("Database: %s", engine.describe())
    pipeline_overrides.install()  # saved pipeline settings come from the database
    try:
        credentials.load_into_environ()  # keys saved from the dashboard, decrypted into memory
    except Exception as exc:  # noqa: BLE001 - the app still starts; keys from .env keep working
        log.warning("Could not load the saved API keys (%s: %s)", type(exc).__name__, exc)
    interrupted = service.mark_interrupted_jobs()
    if interrupted:
        log.warning("Marked %d interrupted job(s) as failed; they can be resumed", interrupted)
    stopped = publishing.mark_interrupted()
    if stopped:
        log.warning("Marked %d interrupted upload(s) as failed; they can be retried", stopped)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="YouTube Content Flow API", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(auth_router, dependencies=[Depends(require_api_key)])
    app.include_router(jobs_router, dependencies=SIGNED_IN)
    app.include_router(brief_router, dependencies=SIGNED_IN)
    app.include_router(pipeline_router, dependencies=SIGNED_IN)
    app.include_router(settings_router, dependencies=SIGNED_IN)
    app.include_router(chats_router, dependencies=SIGNED_IN)
    app.include_router(publish_router, dependencies=SIGNED_IN)
    app.include_router(publish_callback_router)  # the platform's redirect carries no API key; its state value protects it

    @app.exception_handler(service.JobNotFound)
    async def _not_found(_: Request, __: service.JobNotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Job not found"})

    @app.exception_handler(service.InvalidJobState)
    async def _conflict(_: Request, exc: service.InvalidJobState) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    return app


app = create_app()
