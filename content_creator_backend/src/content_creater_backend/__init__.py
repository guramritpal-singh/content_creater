"""Web operations for the content creator: the REST API, the job queue, the database, publishing.

The engine (CrewAI crews and flow, LLM access, the media pipeline) is the `content_creater_flow`
package. This package runs it as a service and keeps its state.

Package layout:
    api/          HTTP routes, one module per area, and the app that puts them together
    auth/         who may call the API: the one user, session tokens, the API key
    jobs/         job lifecycle: create, run, approve, reject, stop, resume (no HTTP)
    brief/        the planning-chat assistant
    publish/      publishing videos to platforms (YouTube; TikTok and Instagram later)
    pipeline/     the pipeline description shown on the dashboard
    settings/     what is saved from the dashboard: API keys, pipeline settings
    persistence/  the database: connection, tables, and repositories (all reads and writes)
    cli/          command-line entry points
"""

from dotenv import load_dotenv

from content_creater_backend.paths import PROJECT_DIR
from content_creater_flow import logs

# Load this project's .env before any module reads configuration from the environment. The path is
# explicit, so it is found whatever directory (or launcher) the server was started from.
load_dotenv(PROJECT_DIR / ".env")
# This package's loggers share the engine's handlers, so job logs include both.
logs.add_namespace(__name__)
logs.add_namespace("content_creator_media")
