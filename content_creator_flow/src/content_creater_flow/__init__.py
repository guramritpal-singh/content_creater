"""YouTube content pipeline: CrewAI agents, voiceover, video assembly and a job API.

Package layout:
    api/       FastAPI app: routes, schemas, auth, job store and runner
    cli/       command-line entry points (kickoff, plot, run_with_trigger)
    flows/     the CrewAI Flow that orchestrates a run
    crews/     CrewAI agents and tasks (YAML config)
    llm/       LLM selection: Anthropic API or the local Claude Code CLI
    media/     production: audio (ElevenLabs), visuals (stock, fal.ai, Replicate), video (ffmpeg)
    services/  step progress tracking
    models/    shared data models (Scene, Storyboard)
    tools/     CrewAI tools that agents can call
"""

from dotenv import load_dotenv

# Load .env once, before any module reads configuration from the environment.
load_dotenv()
