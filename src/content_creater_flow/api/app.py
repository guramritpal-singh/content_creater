from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from content_creater_flow.api import jobs
from content_creater_flow.api.routes import health_router, jobs_router
from content_creater_flow.api.security import require_api_key


@asynccontextmanager
async def lifespan(_: FastAPI):
    jobs.mark_interrupted_jobs()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="YouTube Content Flow API", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(jobs_router, dependencies=[Depends(require_api_key)])

    @app.exception_handler(jobs.JobNotFound)
    async def _not_found(_: Request, __: jobs.JobNotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Job not found"})

    @app.exception_handler(jobs.InvalidJobState)
    async def _conflict(_: Request, exc: jobs.InvalidJobState) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    return app


app = create_app()
