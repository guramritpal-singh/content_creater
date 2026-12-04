"""The content workflow, checkpointed step by step.

Every step saves its output (through the runtime's checkpoint store) when it finishes. Running the flow again for
the same job skips steps already done and continues from the first unfinished one, which
is how a job resumes after a failure (for example in the voiceover step).
"""

import logging
import time
from pathlib import Path

from pydantic import BaseModel

from crewai.flow import Flow, listen, start

from content_creater_flow.crews.content_crew.content_crew import ContentCrew
from content_creater_flow.models import Storyboard
from content_creator_media.models import Storyboard as MediaStoryboard
from content_creator_media.studio import produce
from content_creater_flow.ports import Runtime, memory_runtime
from content_creater_flow.services.progress import plan_steps

log = logging.getLogger(__name__)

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
    visuals: str = "plain"
    research: str = ""
    script: str = ""
    storyboard: Storyboard | None = None
    package: str = ""


class ContentFlow(Flow[ContentState]):
    """`runtime` says where progress and checkpoints go (the web backend passes database-backed
    ones). Without it everything is kept in memory, which is enough to run the engine alone."""

    def __init__(self, runtime: Runtime | None = None, **kwargs):
        super().__init__(**kwargs)
        self._runtime = runtime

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
        s.visuals = payload.get("visuals", s.visuals)
        s.require_approval = bool(payload.get("require_approval", False)) and (
            s.voiceover or s.make_video
        )
        if self._runtime is None:
            self._runtime = memory_runtime(
                plan_steps(s.voiceover, s.make_video, s.require_approval, bool(payload.get("require_video_approval")), s.visuals)
            )
        self._load_checkpoints()
        restored = [key for key in STEP_FIELDS if self._runtime.checkpoints.get(s.job_id, key) is not None]
        log.info(
            "Workflow planned: %r for %r, %s min; checkpoints already saved: %s",
            s.topic, s.audience, s.duration_minutes, ", ".join(restored) or "none",
        )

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
        log.info("Saved script.md, storyboard.json and youtube_package.md")

    @listen(save_content)
    def produce_media(self):
        progress = self._runtime.progress(self.state.job_id)
        if self.state.require_approval and not progress.is_done("review"):
            log.info("Draft is ready; waiting for your approval before voiceover and video")
            progress.start("review")  # the job runner sees a waiting gate and pauses the job
            return
        if not self.state.storyboard:
            log.warning("No storyboard, skipping voiceover and video")
            return
        produce(
            Path(self.state.output_dir),
            MediaStoryboard.model_validate(self.state.storyboard.model_dump()),
            self.state.voiceover,
            self.state.make_video,
            progress,
            self.state.visuals,
        )

    # ---- checkpoint helpers ---------------------------------------------------------

    def _load_checkpoints(self) -> None:
        """Restore the outputs of steps finished by an earlier attempt."""
        for key, field in STEP_FIELDS.items():
            saved = self._runtime.checkpoints.get(self.state.job_id, key)
            if saved is None:
                continue
            setattr(
                self.state,
                field,
                Storyboard.model_validate_json(saved) if key == "storyboard" else saved,
            )

    def _is_done(self, key: str) -> bool:
        progress = self._runtime.progress(self.state.job_id)
        return progress.is_done(key) and self._runtime.checkpoints.get(self.state.job_id, key) is not None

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
            log.info("%s: skipped, already done in an earlier attempt (saved checkpoint)", key)
            return

        progress = self._runtime.progress(self.state.job_id)
        progress.start(key)
        inputs = self._crew_inputs()
        log.info(
            "%s: asking the %s agent (inputs: %s)",
            key, key, ", ".join(f"{k}={len(str(v))} chars" for k, v in inputs.items() if k in STEP_FIELDS.values() or k == "notes"),
        )
        started = time.monotonic()
        output = ContentCrew().run_step(key, inputs)

        if key == "storyboard":
            if output.pydantic is None:
                raise RuntimeError("The model did not return a valid storyboard")
            self.state.storyboard = output.pydantic
            value = output.pydantic.model_dump_json(indent=2)
        else:
            value = output.raw
            setattr(self.state, STEP_FIELDS[key], value)

        self._runtime.checkpoints.save(self.state.job_id, key, value)
        log.info("%s: agent answered with %d chars in %.1fs; saved as a checkpoint", key, len(value), time.monotonic() - started)
        progress.done(key)
