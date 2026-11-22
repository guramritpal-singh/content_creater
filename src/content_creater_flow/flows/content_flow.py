"""The content workflow, checkpointed step by step.

Every step saves its output to the database when it finishes. Running the flow again for
the same job skips steps already done and continues from the first unfinished one, which
is how a job resumes after a failure (for example in the voiceover step).
"""

from pathlib import Path

from pydantic import BaseModel

from crewai.flow import Flow, listen, start

from content_creater_flow.crews.content_crew.content_crew import ContentCrew
from content_creater_flow.models import Storyboard
from content_creater_flow.persistence import repository
from content_creater_flow.services.production import produce
from content_creater_flow.services.progress import Progress

# Checkpointed step -> the ContentState field that holds its output.
STEP_FIELDS = {
    "research": "research",
    "script": "script",
    "storyboard": "storyboard",
    "packaging": "package",
}


class ContentState(BaseModel):
    job_id: str = ""
    output_dir: str = "output"
    topic: str = ""
    audience: str = "a general audience"
    duration_minutes: int = 5
    notes: str = ""
    voiceover: bool = True
    make_video: bool = True
    require_approval: bool = False
    research: str = ""
    script: str = ""
    storyboard: Storyboard | None = None
    package: str = ""


class ContentFlow(Flow[ContentState]):

    @start()
    def plan_content(self, crewai_trigger_payload: dict = None):
        payload = crewai_trigger_payload or {}
        s = self.state
        s.job_id = payload["job_id"]
        s.topic = payload.get("topic", "AI Agents")
        s.audience = payload.get("audience", s.audience)
        s.duration_minutes = int(payload.get("duration_minutes", s.duration_minutes))
        s.notes = payload.get("notes", s.notes)
        s.voiceover = bool(payload.get("voiceover", s.voiceover))
        s.make_video = bool(payload.get("make_video", s.make_video))
        s.output_dir = payload.get("output_dir", s.output_dir)
        s.require_approval = bool(payload.get("require_approval", False)) and (
            s.voiceover or s.make_video
        )
        self._load_checkpoints()
        print(f"Job {s.job_id}: {s.topic} | audience: {s.audience} | {s.duration_minutes} min")

    @listen(plan_content)
    def research_step(self):
        self._crew_step("research")

    @listen(research_step)
    def script_step(self):
        self._crew_step("script")

    @listen(script_step)
    def storyboard_step(self):
        self._crew_step("storyboard")

    @listen(storyboard_step)
    def packaging_step(self):
        self._crew_step("packaging")

    @listen(packaging_step)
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
        progress = Progress(self.state.job_id)
        if self.state.require_approval and not progress.is_done("review"):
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
            progress,
        )

    # ---- checkpoint helpers ---------------------------------------------------------

    def _load_checkpoints(self) -> None:
        """Restore the outputs of steps finished by an earlier attempt."""
        for key, field in STEP_FIELDS.items():
            saved = repository.get_artifact(self.state.job_id, key)
            if saved is None:
                continue
            setattr(
                self.state,
                field,
                Storyboard.model_validate_json(saved) if key == "storyboard" else saved,
            )

    def _is_done(self, key: str) -> bool:
        progress = Progress(self.state.job_id)
        return progress.is_done(key) and repository.get_artifact(self.state.job_id, key) is not None

    def _crew_inputs(self) -> dict:
        s = self.state
        return {
            "topic": s.topic,
            "audience": s.audience,
            "duration_minutes": s.duration_minutes,
            "notes": s.notes.strip() or "None",
            "research": s.research,
            "script": s.script,
            "storyboard": s.storyboard.model_dump_json(indent=2) if s.storyboard else "",
        }

    def _crew_step(self, key: str) -> None:
        if self._is_done(key):
            print(f"Skipping {key}: already done in an earlier attempt")
            return

        progress = Progress(self.state.job_id)
        progress.start(key)
        output = ContentCrew().run_step(key, self._crew_inputs())

        if key == "storyboard":
            if output.pydantic is None:
                raise RuntimeError("The model did not return a valid storyboard")
            self.state.storyboard = output.pydantic
            value = output.pydantic.model_dump_json(indent=2)
        else:
            value = output.raw
            setattr(self.state, STEP_FIELDS[key], value)

        repository.save_artifact(self.state.job_id, key, value)
        progress.done(key)
