"""Route: /pipeline: the agents, their tasks and how work flows between steps."""

from fastapi import APIRouter

from content_creater_backend.pipeline.overview import describe

pipeline_router = APIRouter(prefix="/pipeline", tags=["pipeline"])


@pipeline_router.get("")
def get_pipeline() -> dict:
    """The pipeline: agents, their tasks and every step in order, read from the crew's config files."""
    return describe()
