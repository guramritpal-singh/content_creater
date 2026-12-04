# Content Creator Engine

The part that makes the content: CrewAI agents (research, script, storyboard, packaging) running on
Claude, plus the media pipeline that turns the result into a voiceover, per-scene visuals, subtitles and a
rendered video. It has no web server and no database; the [backend](../content_creator_backend) runs
it as a service.

```
src/content_creater_flow/
├── flows/      the CrewAI Flow: the steps in order, with checkpoints and approval pauses
├── crews/      the agents and tasks (config/agents.yaml and tasks.yaml)
├── llm/        picks the Anthropic API or the local Claude Code CLI
├── media/      studio.py orchestrates: audio/ (ElevenLabs), visuals/ (stock, your own, fal.ai,
│               Replicate), video/ (ffmpeg assembly and subtitles)
├── config/     the settings schema and pipeline.yaml
├── services/   step planning and stop requests
├── ports.py    what the engine needs from whoever runs it: step progress and checkpoints
├── logs/       per-job logging
├── models/     Scene and Storyboard
├── testing.py  stand-ins for the paid calls, shared by both projects' tests
└── main.py     `uv run engine`: run the pipeline on its own
tests/          127+ tests, no database and no web stack
```

## Using it

Install from the repo root (`uv sync`), then:

```bash
uv run engine '{"topic": "Why the sky is blue", "audience": "kids", "duration_minutes": 2}'
uv run engine_plot          # an HTML diagram of the flow
uv run pytest               # from this folder: the engine's tests
```

`engine` runs the whole pipeline with progress and checkpoints kept in memory and the files written
to `output/engine/<id>/`. It has nobody to approve a draft, so leave `require_approval` off. Resuming
after a failure, approvals, the job queue and saved settings are the backend's job.

## How a host plugs in

The flow reports each step and saves each step's output through two small interfaces in `ports.py`:

- `ProgressSink`: `status`, `is_done`, `start`, `done`, `skip` for a job's steps
- `CheckpointStore`: `get` and `save` a step's output

```python
ContentFlow(runtime=Runtime(progress=my_progress_factory, checkpoints=my_store)).kickoff(...)
```

With no runtime the flow uses in-memory ones. The backend passes database-backed ones. Saved pipeline
settings work the same way: `config.pipeline.set_overrides_source(fn)` registers where they come from.

## Configuration

API keys are read from the environment (`ELEVENLABS_API_KEY`, `PEXELS_API_KEY`, `FAL_KEY` and so on); put
them in a `.env` next to where you run it. With no `ANTHROPIC_API_KEY` the agents use your logged-in Claude
Code CLI. Voiceover, video and visuals settings are in `src/content_creater_flow/config/pipeline.yaml`.
