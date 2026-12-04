"""The content creator engine: the CrewAI agents that write the script, storyboard and title package.

Package layout:
    flows/     the CrewAI Flow that orchestrates a run (research, script, storyboard, packaging)
    crews/     CrewAI agents and tasks (YAML config)
    llm/       LLM selection: Anthropic API or the local Claude Code CLI
    services/  step labels and stop requests
    ports.py   what the engine needs from whoever runs it (progress, checkpoints)
    logs/      per-job logging
    models/    shared data models (Scene, Storyboard)
    tools/     CrewAI tools that agents can call

No web server, no database, no media production: the backend runs this engine and then the
content_creator_media app, which makes the voiceover, visuals and video from the storyboard.
"""

from dotenv import load_dotenv

# Load .env once, before any module reads configuration from the environment.
load_dotenv()
