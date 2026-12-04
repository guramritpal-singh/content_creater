# Content Creator Flow

Generates YouTube content from a topic: research, script, storyboard, title/description/tags, an
optional voiceover (ElevenLabs) and an optional rendered video (ffmpeg). Built on
[CrewAI](https://crewai.com) agents running on Claude, with a REST API and a CLI.

## Quick start

Requires Python 3.10 to 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync                 # install dependencies
uv run serve            # start the API on http://127.0.0.1:8000  (docs at /docs)
```

**LLM:** with no `ANTHROPIC_API_KEY`, the agents use your logged-in
[Claude Code](https://claude.com/claude-code) CLI (your Claude plan). Set the key to use the API
instead. Optional keys go in `.env`: `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID` (voiceover),
`PEXELS_API_KEY` or `PIXABAY_API_KEY` (stock footage), `FAL_KEY` or `REPLICATE_API_TOKEN` (AI images/video), `API_KEY` (protect the API). Provider keys can also be saved from the dashboard's Settings page instead (encrypted in the database).

**Database:** jobs and workflow state are stored in a database. Set `DATABASE_URL` in `.env` to a
SQL Server JDBC string (needs the Microsoft ODBC Driver 17/18) or any SQLAlchemy URL; tables are
created automatically. With no `DATABASE_URL` a local SQLite file is used.

**Configure voiceover and video:** the agents and prompts are in `crews/content_crew/config/`, and the
settings for the two non-AI steps (voice and speaking style, video size, captions, quality) are in
`src/content_creater_flow/config/pipeline.yaml`. Edits apply to the next job with no restart.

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
| `uv run pytest` | Run the tests (no LLM or network calls) |

## Project layout

```
src/content_creater_flow/
├── main.py             shim so `crewai run` finds kickoff()
├── api/                REST API
│   ├── app.py            FastAPI app and error handling
│   ├── routes.py         the endpoints
│   ├── schemas.py        request payloads
│   ├── security.py       X-API-Key check
│   ├── jobs.py           job store, runner, approve/reject (no HTTP code)
│   └── server.py         `serve` entry point (uvicorn)
├── cli/commands.py     kickoff, run_with_trigger, resume, plot
├── brief/              the chat assistant that turns an idea into a job request
├── logs/               per-job logging: job context, job.log files, secret redaction
├── jobs/               job lifecycle: create, run, approve, reject, resume (no HTTP)
├── flows/              the CrewAI Flow; every step is checkpointed
├── crews/content_crew/ agents and tasks (config/*.yaml)
├── llm/                picks the Anthropic API or the Claude Code CLI
├── persistence/        database: schema, engine, JDBC URL parsing, repository
├── media/              the production layer: studio.py (orchestrates), audio/ (ElevenLabs),
│                       visuals/ (stock, fal.ai, Replicate, fallbacks), video/ (ffmpeg assembly)
├── publish/            publishing finished videos to platforms (YouTube; TikTok and Instagram later)
├── services/           step progress tracking
├── models/             Scene and Storyboard
└── tools/              CrewAI tools agents can call (none yet)
tests/                  pytest suite
docs/API.md             API reference
```

Dependencies point one way: `api` and `cli` call `jobs`, which runs `flows`; flows use `crews`,
`media`, `services`, `llm` and `persistence`. Nothing in the lower layers imports `api` or `cli`.

## How a job runs

1. `POST /jobs` saves the job and its steps in the database, creates `output/jobs/<id>/` and queues it.
2. The flow runs four agents: research, script, storyboard, packaging. Each step's output is saved
   to the database as soon as it finishes.
3. With `require_approval`, the job pauses as `awaiting_approval` until you approve or reject the draft. With
   `require_video_approval` it pauses again after the voiceover, so you can listen and then render the video
   or finish with just the audio.
4. Voiceover, visuals and video are produced (visuals are a separate step for AI modes); `GET /jobs/{id}` shows step-by-step progress throughout.

**Resume:** if a step fails (say the voiceover), `POST /jobs/{id}/resume` (or `uv run resume <id>`)
continues from that step. Finished steps are not repeated, so no Claude or ElevenLabs credits are
spent twice. See [Checkpoints and resume](docs/API.md#checkpoints-and-resume).

## Configuration

Settings come from environment variables or `.env`; the full table is in
[docs/API.md](docs/API.md#configuration). Agents and tasks are plain YAML in
`src/content_creater_flow/crews/content_crew/config/`.
