"""The agentic workflow: research, script, storyboard, packaging, checkpointed step by step.

Every step saves its output (through the runtime's checkpoint store) when it finishes. Running the
flow again for the same job skips steps already done and continues from the first unfinished one,
which is how a job resumes after a failure. What happens with the result (approval, voiceover,
visuals, video) is not the flow's business: the backend runs the media app after it.
"""

import json
import logging
import time
from pathlib import Path

from pydantic import BaseModel

from crewai.flow import Flow, listen, start

from content_creater_flow import checks, settings
from content_creater_flow.crews.content_crew.content_crew import ContentCrew
from content_creater_flow.models import Storyboard
from content_creater_flow.ports import Runtime, memory_runtime
from content_creater_flow.services.progress import ENGINE_STEPS
from content_creater_flow.tools import ResearchSession, build_research_tools, sources_section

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
        s.output_dir = payload.get("output_dir", s.output_dir)
        if self._runtime is None:
            self._runtime = memory_runtime(ENGINE_STEPS)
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
            "revision_notes": "",
        }

    def _crew_step(self, key: str) -> None:
        if self._is_done(key):
            log.info("%s: skipped, already done in an earlier attempt (saved checkpoint)", key)
            return

        progress = self._runtime.progress(self.state.job_id)
        progress.start(key)
        limit = settings.max_revisions()
        inputs = self._crew_inputs()
        log.info(
            "%s: asking the %s agent (inputs: %s)",
            key, key, ", ".join(f"{k}={len(str(v))} chars" for k, v in inputs.items() if k in STEP_FIELDS.values() or k == "notes"),
        )

        session = tools = None
        if key == "research" and settings.tools_enabled():
            # Each tool call reports itself as the step's detail line (which is also where a stop request lands).
            session = ResearchSession(on_activity=lambda message: progress.start(key, message))
            tools = build_research_tools(session)

        started = time.monotonic()
        attempt = 0
        while True:
            crew = ContentCrew()
            output = crew.run_step(key, inputs, tools=tools) if tools else crew.run_step(key, inputs)
            if session and session.interrupted:
                raise session.interrupted
            if key == "storyboard":
                if output.pydantic is None:
                    raise RuntimeError("The model did not return a valid storyboard")
                result, value = output.pydantic, output.pydantic.model_dump_json(indent=2)
            else:
                result = value = output.raw

            problems = checks.check_step(key, result, script=self.state.script, minutes=self.state.duration_minutes)
            if session:
                problems += checks.check_sources(value, session.seen_urls)
            if not problems or attempt >= limit:
                break
            attempt += 1
            log.warning("%s: attempt %d did not pass (%s)", key, attempt, "; ".join(problems))
            progress.start(key, f"Revision {attempt} of {limit}: {problems[0]}")  # a stop request lands here too
            inputs = {**self._crew_inputs(), "revision_notes": checks.revision_notes(problems, value)}

        used = ""
        if session:
            used = self._record_sources(session)
            value = f"{value}\n\n{sources_section(session.sources)}".rstrip() if session.sources else value

        if key == "storyboard":
            self.state.storyboard = result
        else:
            setattr(self.state, STEP_FIELDS[key], value)
        self._runtime.checkpoints.save(self.state.job_id, key, value)  # only the accepted version is saved
        log.info("%s: agent answered with %d chars in %.1fs after %d attempt(s); saved as a checkpoint",
                 key, len(value), time.monotonic() - started, attempt + 1)
        if problems:
            log.warning("%s: accepted with %d problem(s) left: %s", key, len(problems), "; ".join(problems))
            detail = f"Accepted with {len(problems)} issue(s) left: {problems[0]}"
        else:
            detail = f"Passed after {attempt} revision(s)" if attempt else ""
        progress.done(key, "; ".join(part for part in (used, detail) if part) or None)

    def _record_sources(self, session: ResearchSession) -> str:
        """Save what the researcher looked at as sources.json, and say it in a line for the step's detail."""
        if not session.queries:
            log.warning("research: the agent did not search the web, so the brief has no sources")
            return "No web research was done"
        out = Path(self.state.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "sources.json").write_text(
            json.dumps(
                {"queries": session.queries, "sources": [{"title": s.title, "url": s.url} for s in session.sources]},
                indent=2,
            ),
            encoding="utf-8",
        )
        return f"Searched {len(session.queries)}x, read {len(session.sources)} page(s)"
