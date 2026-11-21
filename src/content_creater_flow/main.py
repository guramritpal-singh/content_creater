import json
import sys
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

from crewai.flow import Flow, listen, start

from content_creater_flow.crews.content_crew.content_crew import ContentCrew
from content_creater_flow.models import Storyboard
from content_creater_flow.production import produce
from content_creater_flow.progress import Progress, plan_steps

load_dotenv()

# Crew tasks run in this order; each completed task starts the next step.
TASK_STEPS = {
    "research_task": "research",
    "script_task": "script",
    "scene_task": "storyboard",
    "packaging_task": "packaging",
}
STEP_ORDER = list(TASK_STEPS.values())


class ContentState(BaseModel):
    output_dir: str = "output"
    topic: str = ""
    audience: str = "a general audience"
    duration_minutes: int = 5
    voiceover: bool = True
    make_video: bool = True
    require_approval: bool = False
    script: str = ""
    storyboard: Storyboard | None = None
    package: str = ""


class ContentFlow(Flow[ContentState]):

    @start()
    def plan_content(self, crewai_trigger_payload: dict = None):
        payload = crewai_trigger_payload or {}
        s = self.state
        s.topic = payload.get("topic", "AI Agents")
        s.audience = payload.get("audience", s.audience)
        s.duration_minutes = int(payload.get("duration_minutes", s.duration_minutes))
        s.voiceover = bool(payload.get("voiceover", s.voiceover))
        s.make_video = bool(payload.get("make_video", s.make_video))
        s.output_dir = payload.get("output_dir", s.output_dir)
        # Approval only makes sense when there is something to approve before.
        s.require_approval = bool(payload.get("require_approval", False)) and (
            s.voiceover or s.make_video
        )
        Progress.create(
            s.output_dir, plan_steps(s.voiceover, s.make_video, s.require_approval)
        )
        print(f"Topic: {s.topic} | audience: {s.audience} | {s.duration_minutes} min")

    @listen(plan_content)
    def generate_content(self):
        progress = Progress(self.state.output_dir)
        crew = ContentCrew().crew()

        def on_task_done(output) -> None:
            key = TASK_STEPS.get(getattr(output, "name", None) or "")
            if not key:
                return
            progress.done(key)
            position = STEP_ORDER.index(key)
            if position + 1 < len(STEP_ORDER):
                progress.start(STEP_ORDER[position + 1])

        for t in crew.tasks:
            t.callback = on_task_done

        progress.start("research")
        result = crew.kickoff(
            inputs={
                "topic": self.state.topic,
                "audience": self.state.audience,
                "duration_minutes": self.state.duration_minutes,
            }
        )
        # Sequential process: outputs are in task order.
        outputs = result.tasks_output
        self.state.script = outputs[1].raw
        self.state.storyboard = outputs[2].pydantic
        self.state.package = outputs[3].raw

    @listen(generate_content)
    def save_content(self):
        out = Path(self.state.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "script.md").write_text(self.state.script, encoding="utf-8")
        (out / "youtube_package.md").write_text(self.state.package, encoding="utf-8")
        if self.state.storyboard:
            (out / "storyboard.json").write_text(
                self.state.storyboard.model_dump_json(indent=2), encoding="utf-8"
            )
        print(f"Saved script, storyboard and YouTube package to {out}/")

    @listen(save_content)
    def produce_media(self):
        if self.state.require_approval:
            print("Waiting for approval before voiceover and video")
            return
        if not self.state.storyboard:
            print("No storyboard, skipping voiceover and video")
            return
        produce(
            Path(self.state.output_dir),
            self.state.storyboard,
            self.state.voiceover,
            self.state.make_video,
            Progress(self.state.output_dir),
        )


def kickoff():
    ContentFlow().kickoff()


def plot():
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


if __name__ == "__main__":
    kickoff()
