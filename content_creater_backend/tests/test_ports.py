"""The engine's runtime interfaces: it runs and resumes with in-memory progress and no database."""

import pytest

from content_creater_flow.flows import ContentFlow
from content_creater_backend.persistence import repository
from content_creater_flow.ports import MemoryCheckpoints, memory_runtime
from content_creater_flow.services import cancel
from content_creater_flow.services.progress import plan_steps


def test_planned_steps_start_pending_and_unplanned_ones_are_unknown():
    progress = memory_runtime(["research", "video"]).progress("j1")
    assert progress.status("research") == "pending" and progress.status("voiceover") is None
    progress.start("research", "going")
    assert progress.status("research") == "running" and not progress.is_done("research")
    progress.done("research")
    assert progress.is_done("research")
    progress.skip("video", "no thanks")
    assert progress.status("video") == "skipped"


def test_each_job_gets_its_own_progress():
    runtime = memory_runtime(["research"])
    runtime.progress("a").done("research")
    assert runtime.progress("a").is_done("research") and not runtime.progress("b").is_done("research")


def test_a_stop_request_lands_when_a_step_starts():
    progress = memory_runtime(["research"]).progress("stop-me")
    cancel.request("stop-me")
    try:
        with pytest.raises(cancel.JobCancelled):
            progress.start("research")
        assert progress.status("research") == "pending"  # it never started
    finally:
        cancel.clear("stop-me")


def test_checkpoints_are_kept_per_job_and_key():
    store = MemoryCheckpoints()
    store.save("a", "script", "text")
    assert store.get("a", "script") == "text" and store.get("b", "script") is None and store.get("a", "research") is None


PAYLOAD = {"job_id": "solo1", "topic": "A topic", "voiceover": True, "make_video": True}


def run_alone(tmp_path, runtime=None):
    flow = ContentFlow(runtime=runtime)
    flow.kickoff({"crewai_trigger_payload": {**PAYLOAD, "output_dir": str(tmp_path)}})
    return flow


def test_the_flow_runs_on_its_own_without_a_database(fakes, tmp_path):
    run_alone(tmp_path)
    assert fakes.crew_calls == ["research", "script", "storyboard", "packaging"]
    assert (tmp_path / "script.md").exists() and (tmp_path / "storyboard.json").exists()
    assert fakes.video_calls == 1 and len(fakes.synth_calls) == 1
    # nothing was written to the job database
    assert repository.get_artifact("solo1", "research") is None and repository.get_steps("solo1") == []


def test_running_again_with_the_same_runtime_skips_finished_steps(fakes, tmp_path):
    runtime = memory_runtime(plan_steps(True, True, False, False, "plain"))
    run_alone(tmp_path, runtime)
    first_calls = list(fakes.crew_calls)
    run_alone(tmp_path, runtime)
    assert fakes.crew_calls == first_calls  # no new agent calls: every step was already done
    assert fakes.video_calls == 1 and len(fakes.synth_calls) == 1


def test_a_draft_approval_pauses_the_standalone_flow(fakes, tmp_path):
    flow = ContentFlow()
    flow.kickoff({"crewai_trigger_payload": {**PAYLOAD, "output_dir": str(tmp_path), "require_approval": True}})
    assert flow._runtime.progress("solo1").status("review") == "running"  # waiting at the gate
    assert fakes.video_calls == 0 and not fakes.synth_calls
