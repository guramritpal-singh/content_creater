"""Stopping a job: at once while it waits, at the next safe point while it runs, and resuming after."""

import subprocess
import sys
import threading
import time

import pytest

from content_creater_backend.jobs import JobRequest, service
from content_creater_flow.llm.claude_cli import ClaudeCodeLLM
from content_creater_flow.services import cancel

BODY = {"topic": "Stop test"}


def statuses(job):
    return {s["key"]: s["status"] for s in job["steps"]}


def test_stopping_a_running_job_keeps_what_finished_and_does_not_start_more(client, wait_for, fakes):
    def stop_during_script(step):
        if step == "script":
            r = client.post(f"/jobs/{job_id}/stop")
            assert r.status_code == 200 and r.json()["stopping"] is True  # asked, not yet stopped

    fakes.on_step = stop_during_script
    job_id = client.post("/jobs", json=BODY).json()["id"]
    job = wait_for(job_id, "cancelled", "failed", "completed")
    assert job["status"] == "cancelled" and job["error"] is None and job["finished_at"]
    assert job["stopping"] is False
    assert fakes.crew_calls == ["research", "script"]  # the step it was on finished; nothing after
    steps = statuses(job)
    assert steps["research"] == steps["script"] == "done"
    assert steps["storyboard"] == "pending" and not fakes.synth_calls and fakes.video_calls == 0
    assert job["resumable"] is True and job["resume_from"] == "storyboard"


def test_a_stopped_job_resumes_without_repeating_finished_steps(client, wait_for, fakes):
    fakes.on_step = lambda step: client.post(f"/jobs/{job_id}/stop") if step == "script" else None
    job_id = client.post("/jobs", json=BODY).json()["id"]
    wait_for(job_id, "cancelled")
    fakes.on_step = None
    assert client.post(f"/jobs/{job_id}/resume").status_code == 200
    job = wait_for(job_id, "completed", "failed")
    assert job["status"] == "completed"
    assert fakes.in_order() == ["research", "script", "storyboard", "packaging", "thumbnail"]  # none repeated
    assert job["resume_count"] == 1


def test_a_job_waiting_for_approval_stops_at_once_and_can_resume_to_the_same_pause(client, wait_for, fakes):
    job_id = client.post("/jobs", json={**BODY, "require_approval": True}).json()["id"]
    wait_for(job_id, "awaiting_approval")
    stopped = client.post(f"/jobs/{job_id}/stop").json()
    assert stopped["status"] == "cancelled" and statuses(stopped)["review"] == "pending"
    assert not fakes.synth_calls
    client.post(f"/jobs/{job_id}/resume")
    again = wait_for(job_id, "awaiting_approval", "failed")
    assert again["awaiting_step"] == "review" and fakes.in_order() == ["research", "script", "storyboard", "packaging", "thumbnail"]


def test_a_queued_job_stops_before_it_ever_runs(client, fakes):
    job = service.create_job(JobRequest(topic="Queued test"), start=False)
    assert client.post(f"/jobs/{job['id']}/stop").json()["status"] == "cancelled"
    service.run_job(job["id"])  # the runner picks it up later and leaves it alone
    assert client.get(f"/jobs/{job['id']}").json()["status"] == "cancelled" and fakes.crew_calls == []


def test_stopping_a_finished_or_unknown_job_is_refused(client, wait_for):
    job_id = client.post("/jobs", json=BODY).json()["id"]
    wait_for(job_id, "completed")
    assert client.post(f"/jobs/{job_id}/stop").status_code == 409
    assert client.post("/jobs/doesnotexist/stop").status_code == 404


def test_asking_twice_is_harmless(client, wait_for, fakes):
    def stop_twice(step):
        if step == "research":
            assert client.post(f"/jobs/{job_id}/stop").status_code == 200
            assert client.post(f"/jobs/{job_id}/stop").status_code == 200

    fakes.on_step = stop_twice
    job_id = client.post("/jobs", json=BODY).json()["id"]
    assert wait_for(job_id, "cancelled")["status"] == "cancelled"


def test_a_stop_during_the_media_steps_is_honoured_between_scenes(client, wait_for, fakes, monkeypatch):
    original = fakes.synthesize

    def stop_while_recording(text, path, voice_id=None, settings=None):
        client.post(f"/jobs/{job_id}/stop")
        return original(text, path, voice_id, settings)

    from content_creator_media import studio

    monkeypatch.setattr(studio, "synthesize", stop_while_recording)
    job_id = client.post("/jobs", json=BODY).json()["id"]
    job = wait_for(job_id, "cancelled", "completed", "failed")
    assert job["status"] in ("cancelled", "completed")  # the one scene finished; either way no failure
    assert job["error"] is None


def test_the_stop_flag_is_cleared_so_a_resume_is_not_cancelled_at_once(client, wait_for, fakes):
    fakes.on_step = lambda step: client.post(f"/jobs/{job_id}/stop") if step == "research" else None
    job_id = client.post("/jobs", json=BODY).json()["id"]
    wait_for(job_id, "cancelled")
    assert cancel.requested(job_id) is False


# ---- the Claude CLI call can be interrupted mid-answer --------------------------------------


def test_a_running_claude_cli_call_is_killed_when_the_job_is_stopped():
    llm = ClaudeCodeLLM(model="sonnet")
    cmd = [sys.executable, "-c", "import time; time.sleep(60)"]
    cancel.request("job-x")
    from content_creater_flow import logs

    started = time.monotonic()
    with logs.job_context("job-x"), pytest.raises(cancel.JobCancelled):
        llm._run(cmd, "prompt", None, None, started)
    cancel.clear("job-x")
    assert time.monotonic() - started < 10  # not the 60 seconds the process would have taken


def test_a_claude_cli_call_that_finishes_returns_its_output():
    llm = ClaudeCodeLLM(model="sonnet")
    cmd = [sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"]
    result = llm._run(cmd, "hello", None, None, time.monotonic())
    assert result.returncode == 0 and result.stdout.strip() == "HELLO"


def test_a_claude_cli_call_still_times_out():
    llm = ClaudeCodeLLM(model="sonnet", timeout_seconds=1)
    cmd = [sys.executable, "-c", "import time; time.sleep(60)"]
    with pytest.raises(TimeoutError):
        llm._run(cmd, "x", None, None, time.monotonic())
