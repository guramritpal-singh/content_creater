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
instead. Optional keys go in `.env`: `ELEVENLABS_API_KEY` (voiceover), `PEXELS_API_KEY` (stock
footage), `API_KEY` (protect the API).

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
├── cli/commands.py     kickoff, plot, run_with_trigger
├── flows/              the CrewAI Flow: draft, then voiceover and video
├── crews/content_crew/ agents and tasks (config/*.yaml)
├── llm/                picks the Anthropic API or the Claude Code CLI
├── services/           progress tracking, voiceover, video assembly, production
├── models/             Scene and Storyboard
└── tools/              CrewAI tools agents can call (none yet)
tests/                  pytest suite
docs/API.md             API reference
```

Dependencies point one way: `api` and `cli` call `flows`, which use `crews`, `services` and `llm`;
nothing in the lower layers imports `api` or `cli`.

## How a job runs

1. `POST /jobs` creates `output/jobs/<id>/` and queues the job.
2. The flow runs four agents: research, script, storyboard, packaging.
3. With `require_approval`, the job pauses as `awaiting_approval` until you approve or reject it.
4. Voiceover and video are produced; `GET /jobs/{id}` shows step-by-step progress throughout.

## Configuration

Settings come from environment variables or `.env`; the full table is in
[docs/API.md](docs/API.md#configuration). Agents and tasks are plain YAML in
`src/content_creater_flow/crews/content_crew/config/`.
