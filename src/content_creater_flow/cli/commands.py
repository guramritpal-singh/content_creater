import json
import sys

from content_creater_flow.flows import ContentFlow


def kickoff() -> None:
    """Run the flow once with default inputs (`uv run kickoff`)."""
    ContentFlow().kickoff()


def plot() -> None:
    """Write an HTML diagram of the flow (`uv run plot`)."""
    ContentFlow().plot()


def run_with_trigger():
    """Run with a JSON payload, e.g. '{"topic": "...", "audience": "...", "duration_minutes": 8}'."""
    if len(sys.argv) < 2:
        raise Exception("No trigger payload provided. Please provide JSON payload as argument.")

    try:
        trigger_payload = json.loads(sys.argv[1])
    except json.JSONDecodeError:
        raise Exception("Invalid JSON payload provided as argument")

    try:
        return ContentFlow().kickoff({"crewai_trigger_payload": trigger_payload})
    except Exception as e:
        raise Exception(f"An error occurred while running the flow with trigger: {e}")
