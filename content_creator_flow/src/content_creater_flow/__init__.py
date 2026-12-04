"""The content creator engine: CrewAI agents, LLM access and the media pipeline. No web, no database.

Package layout:
    flows/     the CrewAI Flow that orchestrates a run
    crews/     CrewAI agents and tasks (YAML config)
    llm/       LLM selection: Anthropic API or the local Claude Code CLI
    media/     production: audio (ElevenLabs), visuals (stock, fal.ai, Replicate), video (ffmpeg)
    config/    pipeline settings schema and pipeline.yaml
    services/  step planning and stop requests
    ports.py   what the engine needs from whoever runs it (progress, checkpoints)
    logs/      per-job logging
    models/    shared data models (Scene, Storyboard)
    tools/     CrewAI tools that agents can call

The web operations layer (API, jobs, database, publishing) is the content_creater_backend project.
"""

from dotenv import load_dotenv

# Load .env once, before any module reads configuration from the environment.
load_dotenv()
