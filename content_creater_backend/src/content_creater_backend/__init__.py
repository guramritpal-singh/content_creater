"""Web operations for the content creator: the REST API, the job queue, the database, publishing.

The engine (CrewAI crews and flow, LLM access, the media pipeline) is the `content_creater_flow`
package. This package runs it as a service and keeps its state.

Package layout:
    api/          FastAPI app: routes, security, settings, chats, publishing
    jobs/         job lifecycle: create, run, approve, reject, stop, resume (no HTTP)
    persistence/  database: schema, engine, repository, and the runtime handed to the flow
    publish/      publishing videos to platforms (YouTube; TikTok and Instagram later)
    brief/        the planning-chat assistant
    credentials.py  API keys and connector secrets, encrypted in the database
    overview.py   the pipeline description shown on the dashboard
    cli/          command-line entry points
"""

from dotenv import load_dotenv

from content_creater_flow import logs

# Load .env (next to this project) before any module reads configuration from the environment.
load_dotenv()
# This package's loggers share the engine's handlers, so job logs include both.
logs.add_namespace(__name__)
