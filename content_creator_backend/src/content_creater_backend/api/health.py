"""Route: /health. Open to everyone, so a load balancer or a script can check the server is up."""

from fastapi import APIRouter

health_router = APIRouter()


@health_router.get("/health")
def health() -> dict:
    return {"status": "ok"}
