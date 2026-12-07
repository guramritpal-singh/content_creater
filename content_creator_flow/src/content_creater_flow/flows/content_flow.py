"""The agentic workflow: a producer plans the work, a research team and a fact-checker prepare the brief,
a scriptwriter writes, a production team (storyboard, packaging, thumbnail) works from the script, and a
reviewer checks that everything agrees.

Every step saves its output (through the runtime's checkpoint store) when it finishes. Running the
flow again for the same job skips steps already done and continues from the first unfinished one,
which is how a job resumes after a failure. What happens with the result (approval, voiceover,
visuals, video) is not the flow's business: the backend runs the media app after it.

The producer picks the researchers and gives each a focus. The research step is a team: the specialists
(the subject, the data, the myths) work at the same time, each on their own part, and their sections are put
together into one brief. The fact-check step then reads that brief, and can send claims back to the
specialist who wrote them. After the script, the storyboard, the packaging and the thumbnail are made at the
same time. The reviewer then reads all of it; the producer decides which pieces to send back, and those are
redone (the script too, if it is sent back, and then everything made from it).
"""

import contextvars
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import BaseModel, Field

from crewai.flow import Flow, listen, start

from content_creater_flow import settings
from content_creater_flow.flows import checks
from content_creater_flow.crews.content_crew.content_crew import SPECIALISTS, ContentCrew
from content_creater_flow.flows import research_team
from content_creater_flow.models import Claim, Decision, Issue, Plan, Review, Send, Storyboard
from content_creater_flow.runtime.ports import Runtime, memory_runtime
from content_creater_flow.runtime.steps import ENGINE_STEPS
from content_creater_flow.tools import ResearchSession, build_research_tools

log = logging.getLogger(__name__)

# Checkpointed step -> the ContentState field that holds its output. The fact-check's output is the
# finished research brief, so it replaces the research step's when it is there.
STEP_FIELDS = {
    "plan": "plan",
    "research": "research",
    "factcheck": "research",
    "script": "script",
    "storyboard": "storyboard",
    "packaging": "package",
    "thumbnail": "thumbnail",
    "crosscheck": "review",
}
PARSED = {"plan": Plan, "storyboard": Storyboard}  # checkpoints that are saved as JSON and restored as models

# What each kind of agent may spend on the web, for one attempt.
SPECIALIST_BUDGET = {"max_searches": 5, "max_fetches": 4}
CHECKER_BUDGET = {"max_searches": 6, "max_fetches": 5}
STRUCTURED = ("storyboard", "factcheck", "plan", "crosscheck", "decide")  # steps whose answer is a model, not text
PRODUCTION = ("storyboard", "packaging", "thumbnail")  # made from the script, at the same time
DELIVERABLE_LABELS = {"script": "Script", "storyboard": "Storyboard", "packaging": "Packaging", "thumbnail": "Thumbnail"}


class ContentState(BaseModel):
    job_id: str = ""
    output_dir: str = "output"
    topic: str = ""
    audience: str = "a general audience"
    duration_minutes: int = 5
    notes: str = ""
    research: str = ""
    sections: dict[str, str] = Field(default_factory=dict)  # each specialist's part of the research
    sources: list[dict] = Field(default_factory=list)  # pages read: {"title", "url"}
    queries: list[str] = Field(default_factory=list)  # what was searched
    script: str = ""
    storyboard: Storyboard | None = None
    package: str = ""
    thumbnail: str = ""
    plan: Plan | None = None  # the producer's plan; None means the whole team works
    review: str = ""  # the reviewer's last word, as readable text


class ContentFlow(Flow[ContentState]):
    """`runtime` says where progress and checkpoints go (the web backend passes database-backed
    ones). Without it everything is kept in memory, which is enough to run the engine alone."""

    def __init__(self, runtime: Runtime | None = None, **kwargs):
        super().__init__(**kwargs)
        self._runtime = runtime
        self._lock = threading.Lock()  # the specialists add their sources at the same time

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
    def producer_step(self):
        """The producer picks the researchers the video needs and gives each a focus."""
        if self._is_done("plan"):
            log.info("plan: skipped, already done in an earlier attempt (saved checkpoint)")
            return
        progress = self._progress()
        if not settings.producer_enabled():
            progress.skip("plan", "The producer is off; the whole research team works")
            return
        progress.start("plan")
        started = time.monotonic()

        def needs_a_researcher(result, value):
            return [] if result is not None and result.researchers else ["Choose at least one researcher."]

        result, value, problems, _ = self._run_attempts(
            progress, "plan", "plan", self._crew_inputs(), session=None, tools=None, label="", check=needs_a_researcher
        )
        if result is None or not result.researchers:
            log.warning("plan: the producer's plan could not be used, so the whole research team works")
            progress.done("plan", "The plan could not be read; the whole research team works")
            return
        self.state.plan = result
        self._runtime.checkpoints.save(self.state.job_id, "plan", value)
        team = self._team()
        log.info("plan: researchers %s, fact-check %s, in %.1fs; saved as a checkpoint",
                 ", ".join(team), "on" if result.factcheck else "off", time.monotonic() - started)
        detail = f"Researchers: {', '.join(research_team.LABELS[n] for n in team)}"
        progress.done("plan", detail if result.factcheck else detail + "; no fact-check needed")

    @listen(producer_step)
    def research_step(self):
        """The researchers the producer chose work at the same time; their sections become one brief."""
        if self._is_done("research"):
            log.info("research: skipped, already done in an earlier attempt (saved checkpoint)")
            return
        progress = self._progress()
        progress.start("research")
        team = self._team()
        log.info("research: asking the research team (%s) at the same time", ", ".join(team))
        started = time.monotonic()

        results = self._run_specialists(progress, {name: "" for name in team})
        left = [problem for _, problems, _ in results.values() for problem in problems]
        for name, (value, _, _) in results.items():
            self.state.sections[name] = value
            self._runtime.checkpoints.save(self.state.job_id, f"research_{name}", value)

        brief = research_team.compose(self.state.sections, self.state.sources)
        self.state.research = brief
        self._runtime.checkpoints.save(self.state.job_id, "research", brief)
        self._write_sources()
        log.info(
            "research: the team answered with %d chars in %.1fs; saved as a checkpoint",
            len(brief), time.monotonic() - started,
        )
        if left:
            log.warning("research: accepted with %d problem(s) left: %s", len(left), "; ".join(left))
        progress.done("research", self._research_detail())

    @listen(research_step)
    def factcheck_step(self):
        """The fact-checker reads the brief and sends doubtful claims back to whoever wrote them."""
        if self._is_done("factcheck"):
            log.info("factcheck: skipped, already done in an earlier attempt (saved checkpoint)")
            return
        progress = self._progress()
        rounds = settings.factcheck_rounds()
        if rounds == 0:
            progress.skip("factcheck", "Fact-checking is turned off")
            return
        if self.state.plan is not None and not self.state.plan.factcheck:
            progress.skip("factcheck", "The producer decided there is nothing to fact-check")
            return
        if not self.state.sections:
            progress.skip("factcheck", "The research parts were not saved, so there is nothing to check")
            return

        progress.start("factcheck")
        started = time.monotonic()
        sent_back: list[str] = []
        flagged: list[Claim] = []
        checked, unreadable = 0, False
        for round_no in range(rounds + 1):
            session, tools = self._web("factcheck", progress, "Fact-check", **CHECKER_BUDGET)
            inputs = {**self._crew_inputs(), "research": self._brief()}
            log.info("factcheck: asking the fact-checker (round %d of %d)", round_no + 1, rounds + 1)
            result, _, _, _ = self._run_attempts(
                progress, "factcheck", "factcheck", inputs, session=session, tools=tools,
                label="Fact-check",
                # A first look that lists no claims means it did not really check (a real brief has numbers and causes).
                check=lambda result, value: (
                    ["You listed no claims. Pick the claims that matter most in the brief and give a verdict for each."]
                    if round_no == 0 and result is not None and not result.claims else []
                ),
            )
            if session:
                self._absorb(session)
            if result is None:
                log.warning("factcheck: the answer could not be read, so the research was not checked")
                unreadable, flagged = True, []
                break
            checked = max(checked, len(result.claims))  # the most any round looked at
            flagged = [c for c in result.claims if c.verdict != "supported"]
            log.info("factcheck: %d claim(s) checked, %d not supported", checked, len(flagged))
            grouped = {n: c for n, c in research_team.by_section(flagged).items() if n in self.state.sections}
            if not flagged or round_no == rounds or not grouped:
                break
            names = list(grouped)
            progress.start("factcheck", f"Sending {len(flagged)} claim(s) back to: {', '.join(research_team.LABELS[n] for n in names)}")
            notes = {
                name: checks.revision_notes([research_team.claim_problem(c) for c in claims], self.state.sections[name])
                for name, claims in grouped.items()
            }
            for name, (value, _, _) in self._run_specialists(progress, notes, progress_key="factcheck").items():
                self.state.sections[name] = value
                self._runtime.checkpoints.save(self.state.job_id, f"research_{name}", value)
            sent_back += names
            self._write_sources()
            progress.start("factcheck")

        final = research_team.compose(self.state.sections, self.state.sources, flagged)
        self.state.research = final
        self._runtime.checkpoints.save(self.state.job_id, "factcheck", final)
        self._write_sources()
        log.info("factcheck: done in %.1fs; %d claim(s) left unverified", time.monotonic() - started, len(flagged))
        if unreadable:
            detail = "The fact-check could not be read, so the research was not checked"
        elif checked == 0:
            detail = "The fact-checker listed no claims, so the research was not checked"
        else:
            detail = f"Checked {checked} claim(s)"
            if sent_back:
                detail += f"; sent back to {', '.join(research_team.LABELS[n] for n in dict.fromkeys(sent_back))}"
            detail += f"; {len(flagged)} left unverified" if flagged else ("; all supported now" if sent_back else "; all supported")
        progress.done("factcheck", detail)

    @listen(factcheck_step)
    def script_step(self):
        self._crew_step("script")

    @listen(script_step)
    def produce_step(self):
        """The storyboard, the packaging and the thumbnail all come from the script, so they are made at the same time."""
        self._make(list(PRODUCTION))

    @listen(produce_step)
    def crosscheck_step(self):
        """The reviewer reads everything; the producer decides what to send back; those pieces are redone."""
        if self._is_done("crosscheck"):
            log.info("crosscheck: skipped, already done in an earlier attempt (saved checkpoint)")
            return
        progress = self._progress()
        rounds = settings.review_rounds()
        if rounds == 0:
            progress.skip("crosscheck", "The review is turned off")
            return

        progress.start("crosscheck")
        started = time.monotonic()
        redone: list[str] = []
        issues: list[Issue] = []
        found, unreadable, shipped = None, False, False
        for round_no in range(rounds + 1):
            log.info("crosscheck: asking the reviewer (round %d of %d)", round_no + 1, rounds + 1)
            result, _, _, _ = self._run_attempts(
                progress, "crosscheck", "crosscheck", self._crew_inputs(), session=None, tools=None,
                label="Review", check=lambda result, value: [],
            )
            if result is None:
                log.warning("crosscheck: the answer could not be read, so the package was not cross-checked")
                unreadable, issues = True, []
                break
            issues = result.issues
            found = len(issues) if found is None else found
            log.info("crosscheck: %d problem(s) found", len(issues))
            if not issues or round_no == rounds:
                break
            sends = self._decide(progress, issues)
            if not sends:
                shipped = True
                log.info("crosscheck: the producer is shipping the work as it is")
                break
            redone += self._send_back(progress, sends)

        text = self._review_text(issues, redone, shipped)
        self.state.review = text
        self._runtime.checkpoints.save(self.state.job_id, "crosscheck", text)
        log.info("crosscheck: done in %.1fs; %d problem(s) left", time.monotonic() - started, len(issues))
        if unreadable:
            detail = "The review could not be read, so the package was not cross-checked"
        elif not found:
            detail = "No problems found"
        else:
            detail = f"Found {found} problem(s)"
            if redone:
                detail += f"; sent back: {', '.join(DELIVERABLE_LABELS[n] for n in dict.fromkeys(redone))}"
            detail += f"; {len(issues)} left" if issues else "; all resolved"
        progress.done("crosscheck", detail)

    @listen(crosscheck_step)
    def save_content(self):
        out = Path(self.state.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "script.md").write_text(self.state.script, encoding="utf-8")
        (out / "youtube_package.md").write_text(self.state.package, encoding="utf-8")
        if self.state.thumbnail:
            (out / "thumbnail_concept.md").write_text(self.state.thumbnail, encoding="utf-8")
        if self.state.review:
            (out / "review.md").write_text(self.state.review, encoding="utf-8")
        if self.state.storyboard:
            (out / "storyboard.json").write_text(
                self.state.storyboard.model_dump_json(indent=2), encoding="utf-8"
            )
        log.info("Saved script.md, storyboard.json, youtube_package.md and thumbnail_concept.md")

    # ---- the review ------------------------------------------------------------------

    def _decide(self, progress, issues: list[Issue]) -> list[Send]:
        """What to send back. The producer decides when it is on; otherwise every problem is sent to its piece."""
        listed = "\n".join(f"- [{i.target}] {i.problem}" for i in issues)
        if settings.producer_enabled():
            progress.start("crosscheck", "The producer is deciding what to send back")
            result, _, _, _ = self._run_attempts(
                progress, "crosscheck", "decide", {**self._crew_inputs(), "review": listed}, session=None, tools=None,
                label="Producer", check=lambda result, value: [],
            )
            if result is not None:
                return [s for s in result.sends if s.instruction.strip()]
            log.warning("crosscheck: the producer's decision could not be read, so every problem is sent back")
        grouped: dict[str, list[str]] = {}
        for issue in issues:
            grouped.setdefault(issue.target, []).append(issue.problem)
        return [Send(agent=target, instruction=" ".join(problems)) for target, problems in grouped.items()]

    def _send_back(self, progress, sends: list[Send]) -> list[str]:
        """Have the pieces redone. A new script means the storyboard, packaging and thumbnail are made again too."""
        instructions: dict[str, list[str]] = {}
        for send in sends:
            instructions.setdefault(send.agent, []).append(send.instruction.strip())
        notes = {name: checks.revision_notes(texts, self._previous(name)) for name, texts in instructions.items()}
        names = list(notes)
        progress.start("crosscheck", f"Sending back: {', '.join(DELIVERABLE_LABELS[n] for n in names)}")
        log.info("crosscheck: sending back %s", ", ".join(names))
        if "script" in notes:
            self._crew_step("script", notes.pop("script"), redo=True)
            self._make(list(PRODUCTION), notes, redo=True)  # everything made from the script is made again
            names = ["script", *PRODUCTION]
        else:
            self._make(names, notes, redo=True)
        progress.start("crosscheck")
        return names

    def _previous(self, key: str) -> str:
        s = self.state
        if key == "storyboard":
            return s.storyboard.model_dump_json(indent=2) if s.storyboard else ""
        return {"script": s.script, "packaging": s.package, "thumbnail": s.thumbnail}[key]

    @staticmethod
    def _review_text(issues: list[Issue], redone: list[str], shipped: bool) -> str:
        lines = ["# Review", ""]
        if redone:
            lines.append("Sent back and redone: " + ", ".join(DELIVERABLE_LABELS[n] for n in dict.fromkeys(redone)) + ".")
        if issues:
            lines.append("Left as they are" + (" (the producer decided to ship)" if shipped else "") + ":")
            lines += [f"- {DELIVERABLE_LABELS[i.target]}: {i.problem}" for i in issues]
        else:
            lines.append("No problems left.")
        return "\n".join(lines)

    def _team(self) -> list[str]:
        """The researchers who work on this video: the producer's choice, or all of them."""
        if self.state.plan is None:
            return list(SPECIALISTS)
        chosen = [d.agent for d in self.state.plan.researchers if d.agent in SPECIALISTS]
        return list(dict.fromkeys(chosen)) or list(SPECIALISTS)

    def _direction(self, name: str) -> str:
        """What the producer asked this researcher to focus on."""
        if self.state.plan is not None:
            for d in self.state.plan.researchers:
                if d.agent == name and d.instruction.strip():
                    return d.instruction.strip()
        return "None"

    def _make(self, keys: list[str], notes: dict[str, str] | None = None, redo: bool = False) -> None:
        """Run these steps at the same time. `notes` maps a step to what it must fix (when it is sent back)."""
        notes = notes or {}

        def work(key: str):
            self._crew_step(key, notes.get(key, ""), redo)

        with ThreadPoolExecutor(max_workers=len(keys)) as pool:
            futures = [pool.submit(contextvars.copy_context().run, work, key) for key in keys]
            for future in futures:
                future.result()

    # ---- checkpoint helpers ---------------------------------------------------------

    def _load_checkpoints(self) -> None:
        """Restore the outputs of steps finished by an earlier attempt."""
        for key, field in STEP_FIELDS.items():
            saved = self._runtime.checkpoints.get(self.state.job_id, key)
            if saved is None:
                continue
            model = PARSED.get(key)
            setattr(self.state, field, model.model_validate_json(saved) if model else saved)
        for name in SPECIALISTS:  # each specialist's part, so a claim can still be sent back after a resume
            saved = self._runtime.checkpoints.get(self.state.job_id, f"research_{name}")
            if saved is not None:
                self.state.sections[name] = saved
        record = Path(self.state.output_dir) / "sources.json"
        if record.exists():
            try:
                data = json.loads(record.read_text(encoding="utf-8"))
                self.state.sources = list(data.get("sources", []))
                self.state.queries = list(data.get("queries", []))
            except (OSError, ValueError):
                log.warning("sources.json could not be read; the sources of an earlier attempt are not restored")

    def _is_done(self, key: str) -> bool:
        progress = self._runtime.progress(self.state.job_id)
        return progress.is_done(key) and self._runtime.checkpoints.get(self.state.job_id, key) is not None

    def _progress(self):
        return self._runtime.progress(self.state.job_id)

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
            "package": s.package,
            "thumbnail": s.thumbnail,
            "review": "",
            "direction": "None",
            "revision_notes": "",
        }

    # ---- running agents -------------------------------------------------------------

    def _web(self, progress_key: str, progress, label: str, max_searches: int, max_fetches: int):
        """A research session and its tools when web tools are on, else (None, None). Each tool call
        becomes the step's detail line, which is also where a stop request lands."""
        if not settings.tools_enabled():
            return None, None
        session = ResearchSession(
            max_searches=max_searches, max_fetches=max_fetches,
            on_activity=lambda message: progress.start(progress_key, f"{label}: {message}"),
        )
        return session, build_research_tools(session)

    def _absorb(self, session: ResearchSession) -> None:
        """Remember what a session looked at (the specialists do this at the same time)."""
        with self._lock:
            self.state.sources = research_team.merge_sources(self.state.sources, session.sources)
            self.state.queries += [q for q in session.queries if q not in self.state.queries]

    def _write_sources(self) -> None:
        """sources.json: what the team searched and read."""
        if not (self.state.queries or self.state.sources):
            return
        out = Path(self.state.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "sources.json").write_text(
            json.dumps({"queries": self.state.queries, "sources": self.state.sources}, indent=2), encoding="utf-8"
        )

    def _research_detail(self) -> str | None:
        if not settings.tools_enabled():
            return None
        if not self.state.queries:
            return "No web research was done"
        return f"Searched {len(self.state.queries)}x, read {len(self.state.sources)} page(s)"

    def _brief(self) -> str:
        return research_team.compose(self.state.sections, self.state.sources)

    def _run_specialists(
        self, progress, jobs: dict[str, str], progress_key: str = "research"
    ) -> dict[str, tuple[str, list[str], int]]:
        """Run the named specialists at the same time. `jobs` maps each name to the revision notes to give
        them ('' for a first attempt). Their progress lines go to the step `progress_key`: the research step,
        or the fact-check step when it sends claims back (the research step is finished by then).
        Returns name -> (their section, problems left, revisions)."""

        def work(name: str):
            session, tools = self._web(progress_key, progress, research_team.LABELS[name], **SPECIALIST_BUDGET)
            inputs = {**self._crew_inputs(), "revision_notes": jobs[name], "direction": self._direction(name)}
            # When a section is sent back, its earlier text may cite pages found in the earlier attempt, which this new
            # session has not seen. They were checked then, so they are fine to keep.
            earlier = checks.urls_in(self.state.sections.get(name, "")) | {s["url"] for s in self.state.sources}
            _, value, problems, attempts = self._run_attempts(
                progress, progress_key, f"research_{name}", inputs, session=session, tools=tools,
                label=research_team.LABELS[name],
                check=lambda result, value: checks.check_sources(value, session.seen_urls | earlier) if session else [],
            )
            if session:
                self._absorb(session)
            return name, (value, problems, attempts)

        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            # Each worker runs in a copy of this thread's context, so its log lines belong to the job.
            futures = [pool.submit(contextvars.copy_context().run, work, name) for name in jobs]
            return dict(future.result() for future in futures)

    def _run_attempts(self, progress, progress_key: str, crew_key: str, inputs: dict, *, session, tools, label: str, check):
        """Run one agent, check what it wrote, and have it revise a few times if the check finds problems.
        Returns (result, text, problems left, revisions made). `result` is the answer as a model for the
        structured steps."""
        limit = settings.max_revisions()
        prefix = f"{label}: " if label else ""
        attempt = 0
        while True:
            crew = ContentCrew()
            output = crew.run_step(crew_key, inputs, tools=tools) if tools else crew.run_step(crew_key, inputs)
            if session and session.interrupted:
                raise session.interrupted
            if crew_key in STRUCTURED:
                result = output.pydantic
                if result is None and crew_key == "storyboard":
                    raise RuntimeError("The model did not return a valid storyboard")
                value = result.model_dump_json(indent=2) if result is not None else (output.raw or "")
            else:
                result = value = output.raw

            problems = check(result, value)
            if not problems or attempt >= limit:
                return result, value, problems, attempt
            attempt += 1
            log.warning("%s: attempt %d did not pass (%s)", crew_key, attempt, "; ".join(problems))
            progress.start(progress_key, f"{prefix}Revision {attempt} of {limit}: {problems[0]}")  # a stop lands here too
            inputs = {**inputs, "revision_notes": checks.revision_notes(problems, value)}

    def _crew_step(self, key: str, notes: str = "", redo: bool = False) -> None:
        """script, storyboard, packaging or thumbnail: one agent, checked and revised.
        `redo` is when the review sent the piece back: it runs again even though it is done, `notes` says what to
        fix, and progress is reported under the crosscheck step (this step is already finished)."""
        if not redo and self._is_done(key):
            log.info("%s: skipped, already done in an earlier attempt (saved checkpoint)", key)
            return

        progress = self._progress()
        shown = "crosscheck" if redo else key  # the step whose progress line this work updates
        if not redo:
            progress.start(key)
        inputs = {**self._crew_inputs(), "revision_notes": notes}
        log.info(
            "%s: asking the %s agent (inputs: %s)",
            key, key, ", ".join(f"{k}={len(str(v))} chars" for k, v in inputs.items() if k in STEP_FIELDS.values() or k == "notes"),
        )

        started = time.monotonic()
        result, value, problems, attempt = self._run_attempts(
            progress, shown, key, inputs, session=None, tools=None, label=DELIVERABLE_LABELS[key] if redo else "",
            check=lambda result, value: checks.check_step(
                key, result, script=self.state.script, minutes=self.state.duration_minutes
            ),
        )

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
            detail = f"Passed after {attempt} revision(s)" if attempt else None
        if not redo:
            progress.done(key, detail)
