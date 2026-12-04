import os


def serve() -> None:
    """Run the API with uvicorn (`uv run serve`). HOST and PORT come from the environment."""
    import uvicorn

    uvicorn.run(
        "content_creater_backend.api.app:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
    )
