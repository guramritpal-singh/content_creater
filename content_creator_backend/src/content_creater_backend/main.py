"""Entry-point shim.

CrewAI tooling (`crewai run`, deployment) expects `kickoff` in `<package>/main.py`.
The implementations live in `content_creater_backend.cli.commands`.
"""

from content_creater_backend.cli.commands import kickoff, plot, resume, run_with_trigger

__all__ = ["kickoff", "plot", "resume", "run_with_trigger"]

if __name__ == "__main__":
    kickoff()
