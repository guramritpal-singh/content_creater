"""Run the engine on its own: no database, no server, no media production, nothing but this package.

    uv run engine '{"topic": "Why the sky is blue", "audience": "kids", "duration_minutes": 2}'

Progress and checkpoints are kept in memory for the run, and the files (script.md, storyboard.json,
youtube_package.md) are written under output/engine/<id>/ in the current directory. To turn the
storyboard into a voiceover and video, run `uv run media output/engine/<id>/storyboard.json`. The web
backend (content_creator_backend) is what adds the job queue, resume and approvals.
"""

import json
import sys
import uuid
from pathlib import Path

from dotenv import load_dotenv

from content_creater_flow import logs
from content_creater_flow.flows import ContentFlow

PROJECT_DIR = Path(__file__).resolve().parents[2]  # .../content_creator_flow
ENV_FILE = PROJECT_DIR / ".env"


def load_env() -> bool:
    """Read this app's own .env (next to its pyproject), and no other. Values already in the environment win."""
    return load_dotenv(ENV_FILE)


def run() -> dict:
    """Run the pipeline once from a JSON payload (default: a short demo topic)."""
    load_env()
    payload = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {"topic": "AI Agents"}
    job_id = payload.setdefault("job_id", uuid.uuid4().hex[:12])
    out = Path(payload.get("output_dir") or Path("output") / "engine" / job_id)
    payload["output_dir"] = str(out)

    logs.configure()
    flow = ContentFlow()
    with logs.job_context(job_id):
        flow.kickoff({"crewai_trigger_payload": payload})

    progress = flow._runtime.progress(job_id)
    print(f"\nRun {job_id}")
    for key, status in progress.steps.items():
        detail = progress.details.get(key)
        print(f"  {status:<8} {key}" + (f"  ({detail})" if detail else ""))
    print(f"Files: {out.resolve()}")
    return {"job_id": job_id, "steps": dict(progress.steps), "output_dir": str(out)}


def plot() -> None:
    """Write an HTML diagram of the flow (`uv run engine_plot`)."""
    load_env()
    ContentFlow().plot()


if __name__ == "__main__":
    run()
