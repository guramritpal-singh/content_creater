from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from content_creater_flow.api.routes import (
    brief_router,
    health_router,
    jobs_router,
    pipeline_router,
)
from content_creater_flow.api.security import require_api_key
from content_creater_flow.jobs import service
from content_creater_flow.persistence import engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Connect first so a bad DATABASE_URL stops startup with a clear error.
    engine.get_engine()
    print(f"Database: {engine.describe()}")
    interrupted = service.mark_interrupted_jobs()
    if interrupted:
        print(f"Marked {interrupted} interrupted job(s) as failed; they can be resumed")
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="YouTube Content Flow API", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(jobs_router, dependencies=[Depends(require_api_key)])
    app.include_router(brief_router, dependencies=[Depends(require_api_key)])
    app.include_router(pipeline_router, dependencies=[Depends(require_api_key)])

    @app.exception_handler(service.JobNotFound)
    async def _not_found(_: Request, __: service.JobNotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Job not found"})

    @app.exception_handler(service.InvalidJobState)
    async def _conflict(_: Request, exc: service.InvalidJobState) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    return app


app = create_app()
