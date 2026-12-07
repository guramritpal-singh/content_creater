# Content Creator Backend

The web operations layer: the REST API, the job queue, the database and publishing. It runs the
[engine](../content_creator_flow) (the CrewAI agents that write the script and storyboard) and the
[media app](../content_creator_media) (voiceover, visuals and video) as a service, one after the other, and keeps
their state.

Generates YouTube content from a topic: research, script, storyboard, title/description/tags, an
optional voiceover (ElevenLabs) and an optional rendered video (ffmpeg). Built on
[CrewAI](https://crewai.com) agents running on Claude, with a REST API and a CLI.

## Quick start

Requires Python 3.10 to 3.13 and [uv](https://docs.astral.sh/uv/). The two Python projects share one
environment (a uv workspace at the repo root), so you can run these from the repo root or from here:

```bash
uv sync                 # install dependencies for both projects
uv run serve            # start the API on http://127.0.0.1:8000  (docs at /docs)
```

The `.env` file and the `output/` folder (jobs, the local SQLite file, the encryption key) live in this
folder, wherever you start the server from.

**LLM:** with no `ANTHROPIC_API_KEY`, the agents use your logged-in
[Claude Code](https://claude.com/claude-code) CLI (your Claude plan). Set the key to use the API
instead. Optional keys go in `.env`: `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID` (voiceover),
`PEXELS_API_KEY` or `PIXABAY_API_KEY` (stock footage), `FAL_KEY` or `REPLICATE_API_TOKEN` (AI images/video), `API_KEY` (protect the API). Provider keys can also be saved from the dashboard's Settings page instead (encrypted in the database).

**Database:** jobs and workflow state are stored in a database. Set `DATABASE_URL` in `.env` to a
SQL Server JDBC string (needs the Microsoft ODBC Driver 17/18) or any SQLAlchemy URL; tables are
created automatically. With no `DATABASE_URL` a local SQLite file is used.

**Configure voiceover and video:** the agents and prompts are in `crews/content_crew/config/`, and the
settings for the non-AI steps (voice and speaking style, visuals, video size, subtitles, quality) are in the
media app, in `content_creator_media/src/content_creator_media/config/pipeline.yaml`. Edits apply to the next job with no restart.

**See the pipeline:** the dashboard's **Pipeline** page (backed by `GET /pipeline`) shows the agents, each task
and how data flows from your brief to the finished video. It is read from the YAML config, so edit
`config/agents.yaml` or `config/tasks.yaml` and the page follows.

**Logs:** every job writes its own `job.log` (in `output/jobs/<id>/`) with each step, decision, timing and
error, with the job id on every line; read it from the job page, `GET /jobs/{id}/logs`, or the file. Set
`LOG_LEVEL=DEBUG` for more detail. Keys and passwords are never written.

**Plan by chatting:** `POST /brief/chat` (used by the dashboard's chat window) turns a rough idea into
a complete brief through a short conversation with Claude, then you create the job from it.

Start a job:

```bash
curl -X POST http://127.0.0.1:8000/jobs -H "Content-Type: application/json" \
  -d '{"topic": "How RAG works", "duration_minutes": 5, "require_approval": true}'
```

Full endpoint, payload and settings reference: [docs/API.md](docs/API.md).

## Commands

| Command | What it does |
|---|---|
| `uv run serve` | Start the REST API |
| `uv run kickoff` | Run the flow once with default inputs |
| `uv run run_with_trigger '{"topic": "..."}'` | Run the flow once with a JSON payload |
| `uv run resume <job_id>` | Continue a failed job from the step that failed |
| `uv run plot` | Write an HTML diagram of the flow |
| `uv run pytest` | Run this project's tests (no LLM or network calls); run it from this folder |

## Project layout

```
src/content_creater_backend/
├── api/                HTTP routes, one module per area
│   ├── app.py            builds the app: routers, who may call them, startup, error handling
│   ├── health.py         /health (open)
│   ├── auth.py           /auth/login, /auth/me (no registration)
│   ├── jobs.py           /jobs: create, follow, approve, stop, resume, files
│   ├── brief.py          /brief/chat
│   ├── chats.py          /chats: saved planning chats
│   ├── pipeline.py       /pipeline
│   ├── settings.py       /settings: pipeline settings, API keys, connectors
│   ├── publish.py        /publish and the platforms' sign-in callback
│   └── server.py         `serve` entry point (uvicorn)
├── auth/               who may call the API
│   ├── session.py        the one user: password check, lockout, session tokens
│   └── guards.py         route dependencies: X-API-Key and a signed-in user
├── jobs/               job lifecycle (no HTTP)
│   ├── models.py         the job request
│   ├── steps.py          which steps a job has
│   ├── service.py        create, run, approve, reject, stop, resume
│   └── engine_runtime.py the database-backed progress and checkpoints handed to the engine
├── brief/              the chat assistant that turns an idea into a job request
├── publish/            publishing finished videos to platforms (YouTube; TikTok and Instagram later)
├── pipeline/
│   └── overview.py       the pipeline description shown on the dashboard
├── settings/           what is saved from the dashboard
│   ├── credentials.py    API keys and connector secrets, encrypted in the database
│   └── pipeline_overrides.py  pipeline settings laid over pipeline.yaml
├── persistence/        the database
│   ├── engine.py         the connection (DATABASE_URL, SQLite by default)
│   ├── url.py            JDBC SQL Server strings to SQLAlchemy URLs
│   ├── schema.py         the tables
│   └── repositories/     every read and write: jobs, steps, artifacts, settings, chats, publications
├── paths.py            where the data folder is (next to this project, not the current directory)
├── cli/commands.py     kickoff, run_with_trigger, resume, plot
└── main.py             the same commands, for `crewai run`-style entry
tests/                  pytest suite (no LLM or network calls)
docs/API.md             API reference
```

The engine (`../content_creator_flow`) and the media app (`../content_creator_media`) know nothing about this
project, or about each other. This project gives them database-backed runtimes: step progress and saved
checkpoints (`jobs/engine_runtime.py`) and saved pipeline settings (`settings/pipeline_overrides.py`). `jobs/steps.py` puts a job's steps together:
the engine's four, the draft approval, then the media app's. The storyboard the engine writes is handed to the
media app as JSON, and `tests/test_storyboard_contract.py` fails if the two projects' models drift apart.
Dependencies point one way: `api` and `cli` call `jobs`, which runs the engine's flow and then the media app's
`produce`; `jobs`, `publish`, `settings` and the chat routes read and write through `persistence/repositories`. Neither project below this one imports it.

## How a job runs

1. `POST /jobs` saves the job and its steps in the database, creates `output/jobs/<id>/` and queues it.
2. The engine's flow runs a research team (three researchers at once), a fact-check, then the script, storyboard and packaging agents. Each step's output is saved
   to the database as soon as it finishes.
3. With `require_approval`, the job pauses as `awaiting_approval` until you approve or reject the draft. With
   `require_video_approval` it pauses again after the voiceover, so you can listen and then render the video
   or finish with just the audio.
4. The media app produces the voiceover, visuals and video from the saved storyboard (visuals are a separate step for AI modes); `GET /jobs/{id}` shows step-by-step progress throughout.

**Resume:** if a step fails (say the voiceover), `POST /jobs/{id}/resume` (or `uv run resume <id>`)
continues from that step. Finished steps are not repeated, so no Claude or ElevenLabs credits are
spent twice. See [Checkpoints and resume](docs/API.md#checkpoints-and-resume).

## Configuration

Settings come from environment variables or `.env`; the full table is in
[docs/API.md](docs/API.md#configuration). Agents and tasks are plain YAML in
`src/content_creater_flow/crews/content_crew/config/`.
