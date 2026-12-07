import json
import sys

from content_creater_flow import logs
from content_creater_backend.settings import credentials
from content_creater_backend.jobs import JobRequest, service
from content_creater_backend.persistence import engine
from content_creater_backend.settings import pipeline_overrides


def _run_and_report(job_id: str) -> dict:
    """Run a job in this process (no server needed) and print how it ended."""
    logs.configure()
    pipeline_overrides.install()
    try:
        credentials.load_into_environ()
    except Exception:  # noqa: BLE001 - keys from .env still work
        pass
    service.run_job(job_id)
    job = service.get_job(job_id)
    print(f"\nJob {job_id}: {job['status']}")
    for step in job["steps"]:
        print(f"  {step['status']:<8} {step['label']}" + (f"  ({step['detail']})" if step["detail"] else ""))
    print(f"Files: {service.job_dir(job_id)}")
    if job["status"] == "failed":
        print(f"Error: {job['error']}\nContinue from the failed step with: uv run resume {job_id}")
    if job["status"] == "awaiting_approval":
        print("The draft is ready. Approve it from the dashboard or the API to continue.")
    return job


def kickoff() -> None:
    """Run the pipeline once with default inputs (`uv run kickoff`)."""
    engine.get_engine()
    job = service.create_job(JobRequest(topic="AI Agents"), start=False)
    _run_and_report(job["id"])


def run_with_trigger() -> dict:
    """Run with a JSON payload, e.g. '{"topic": "...", "audience": "...", "duration_minutes": 8}'."""
    if len(sys.argv) < 2:
        raise Exception("No trigger payload provided. Please provide JSON payload as argument.")
    try:
        payload = json.loads(sys.argv[1])
    except json.JSONDecodeError:
        raise Exception("Invalid JSON payload provided as argument")

    engine.get_engine()
    job = service.create_job(JobRequest(**payload), start=False)
    return _run_and_report(job["id"])


def resume() -> dict:
    """Continue a failed job from the step that failed: `uv run resume <job_id>`."""
    if len(sys.argv) < 2:
        raise Exception("Usage: uv run resume <job_id>")
    engine.get_engine()
    service.resume_job(sys.argv[1], start=False)
    return _run_and_report(sys.argv[1])


def plot() -> None:
    """Write an HTML diagram of the flow (`uv run plot`)."""
    from content_creater_flow.flows import ContentFlow

    ContentFlow().plot()
