# Content Creator Engine

The agentic part: CrewAI agents (research, script, storyboard, packaging) running on Claude. A topic goes in;
a researched script, a storyboard (one entry per scene) and a title, description and tags come out. That is all
it does, which keeps it lean. Turning the storyboard into a voiceover and a video is the
[media app](../content_creator_media)'s job, and the [backend](../content_creator_backend) runs the two in order.

```
src/content_creater_flow/
├── flows/      the CrewAI Flow: the four steps in order, with checkpoints
├── crews/      the agents and tasks (config/agents.yaml and tasks.yaml)
├── llm/        picks the Anthropic API or the local Claude Code CLI
├── services/   step labels and stop requests
├── ports.py    what the engine needs from whoever runs it: step progress and checkpoints
├── logs/       per-job logging
├── models/     Scene and Storyboard, the agents' structured output
├── testing.py  a stand-in for the paid agent calls, shared by the engine's and the backend's tests
└── main.py     `uv run engine`: run the flow on its own
tests/          the engine's own tests: no database, no web stack, no media libraries
```

Its only dependency is CrewAI.

## Using it

Install from the repo root (`uv sync`), then:

```bash
uv run engine '{"topic": "Why the sky is blue", "audience": "kids", "duration_minutes": 2}'
uv run engine_plot          # an HTML diagram of the flow
uv run pytest               # from this folder: the engine's tests
```

`engine` runs the flow with progress and checkpoints kept in memory and writes `script.md`, `storyboard.json`
and `youtube_package.md` to `output/engine/<id>/`. To make the audio and video from that storyboard:
`uv run media output/engine/<id>/storyboard.json`.

## How a host plugs in

The flow reports each step and saves each step's output through two small interfaces in `ports.py`:

- `ProgressSink`: `status`, `is_done`, `start`, `done`, `skip` for a job's steps
- `CheckpointStore`: `get` and `save` a step's output

```python
ContentFlow(runtime=Runtime(progress=my_progress_factory, checkpoints=my_store)).kickoff(...)
```

With no runtime the flow uses in-memory ones. The backend passes database-backed ones, so a failed job resumes
from its last finished step.

## Configuration

With no `ANTHROPIC_API_KEY` the agents use your logged-in Claude Code CLI. Put keys in this folder's own `.env` (see
`.env.example`); `uv run engine` reads that file and no other, and the engine never reads a `.env` when it is
used as a library. The agents and prompts are in `src/content_creater_flow/crews/content_crew/config/`.
