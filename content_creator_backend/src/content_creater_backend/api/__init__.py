"""HTTP API: `app` is the FastAPI application, `serve` starts it with uvicorn.

app.py       builds the app: routers, who may call them, startup
server.py    `uv run serve`
One module of routes per area: health, auth, jobs, brief, chats, pipeline, settings, publish.
"""
