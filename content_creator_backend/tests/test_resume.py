"""Checkpoints: a failed job resumes from the failed step without repeating finished work."""

import pytest
from fastapi.testclient import TestClient

from content_creater_backend.api.app import create_app
from conftest import signed_in
from content_creater_backend.persistence import engine
from content_creater_backend.persistence.repositories import artifacts as artifact_repo, jobs as job_repo, steps as step_repo

DRAFT = ["research", "script", "storyboard", "packaging", "thumbnail"]


def steps_by_key(job):
    return {s["key"]: s for s in job["steps"]}


def test_voiceover_failure_resumes_at_voiceover(client, wait_for, fakes):
    fakes.fail_produce = True
    job_id = client.post("/jobs", json={"topic": "resume me"}).json()["id"]

    failed = wait_for(job_id, "failed")
    steps = steps_by_key(failed)
    assert all(steps[k]["status"] == "done" for k in DRAFT)
    assert steps["voiceover"]["status"] == "failed"
    assert steps["video"]["status"] == "pending"
    assert failed["error"] == "RuntimeError: elevenlabs down"
    assert failed["resumable"] is True and failed["resume_from"] == "voiceover"
    assert fakes.in_order() == DRAFT

    fakes.fail_produce = False
    assert client.post(f"/jobs/{job_id}/resume").status_code == 200
    done = wait_for(job_id, "completed", "failed")

    assert done["status"] == "completed" and done["error"] is None
    assert done["resume_count"] == 1 and done["resumable"] is False
    assert fakes.in_order() == DRAFT, "the LLM steps must not run again"
    steps = steps_by_key(done)
    assert steps["voiceover"]["attempts"] == 2
    assert all(steps[k]["attempts"] == 1 for k in DRAFT)
    assert "video/final.mp4" in done["files"]


def test_mid_draft_failure_resumes_with_saved_outputs(client, wait_for, fakes):
    fakes.fail_steps = {"storyboard"}
    job_id = client.post("/jobs", json={"topic": "midway"}).json()["id"]
    failed = wait_for(job_id, "failed")
    assert failed["resume_from"] == "storyboard"
    assert fakes.crew_calls[:2] == ["research", "script"]
    assert sorted(fakes.crew_calls[2:]) == ["packaging", "storyboard", "thumbnail"]  # the others finished while it failed

    fakes.fail_steps = set()
    client.post(f"/jobs/{job_id}/resume")
    wait_for(job_id, "completed", "failed")

    assert fakes.crew_calls.count("storyboard") == 2  # only the failed one was run again
    assert fakes.crew_calls.count("packaging") == fakes.crew_calls.count("thumbnail") == 1
    # The retried step received the script saved by the first attempt.
    assert fakes.crew_inputs["storyboard"]["script"] == "script output for midway"


def test_resume_can_fail_again_and_be_resumed_again(client, wait_for, fakes):
    fakes.fail_produce = True
    job_id = client.post("/jobs", json={"topic": "stubborn"}).json()["id"]
    wait_for(job_id, "failed")

    client.post(f"/jobs/{job_id}/resume")
    again = wait_for(job_id, "failed")
    assert again["resume_count"] == 1
    assert steps_by_key(again)["voiceover"]["attempts"] == 2

    fakes.fail_produce = False
    client.post(f"/jobs/{job_id}/resume")
    final = wait_for(job_id, "completed")
    assert final["resume_count"] == 2
    assert fakes.in_order() == DRAFT


def test_resume_after_approval_does_not_ask_again(client, wait_for, fakes):
    fakes.fail_produce = True
    job_id = client.post("/jobs", json={"topic": "approved", "require_approval": True}).json()["id"]
    wait_for(job_id, "awaiting_approval")
    client.post(f"/jobs/{job_id}/approve")
    failed = wait_for(job_id, "failed")
    assert steps_by_key(failed)["review"]["status"] == "done"

    fakes.fail_produce = False
    client.post(f"/jobs/{job_id}/resume")
    final = wait_for(job_id, "completed", "awaiting_approval")
    assert final["status"] == "completed"
    assert fakes.in_order() == DRAFT


@pytest.mark.parametrize("topic_status", ["completed", "awaiting_approval"])
def test_only_failed_jobs_can_be_resumed(client, wait_for, topic_status):
    body = {"topic": "not failed", "require_approval": topic_status == "awaiting_approval"}
    job_id = client.post("/jobs", json=body).json()["id"]
    wait_for(job_id, topic_status)
    response = client.post(f"/jobs/{job_id}/resume")
    assert response.status_code == 409
    assert topic_status in response.json()["detail"]


def test_checkpoints_are_stored_in_the_database(client, wait_for):
    job_id = client.post("/jobs", json={"topic": "persisted"}).json()["id"]
    wait_for(job_id, "completed")
    brief = artifact_repo.get_artifact(job_id, "research")
    assert "## Subject research" in brief and "research output for persisted" in brief  # the three parts, put together
    assert artifact_repo.get_artifact(job_id, "research_data") == "research output for persisted"  # and each part on its own
    assert artifact_repo.get_artifact(job_id, "script") == "script output for persisted"
    assert '"scenes"' in artifact_repo.get_artifact(job_id, "storyboard")
    assert artifact_repo.get_artifact(job_id, "packaging") == "packaging output for persisted"


def test_jobs_survive_a_restart(client, wait_for, database):
    job_id = client.post("/jobs", json={"topic": "survivor"}).json()["id"]
    wait_for(job_id, "completed")

    engine.configure(f"sqlite:///{database.as_posix()}")  # new engine on the same database
    assert job_repo.get_job(job_id)["status"] == "completed"
    assert len(step_repo.get_steps(job_id)) == 10  # no review step without require_approval


def test_restart_fails_interrupted_jobs_but_they_can_be_resumed(fakes, wait_for):
    steps = [("research", "Researching"), ("script", "Writing")]
    for job_id, status in (("aaa", "running"), ("bbb", "queued"), ("ccc", "awaiting_approval")):
        job_repo.create_job(job_id, {"topic": "x" * 5, "voiceover": False, "make_video": False}, steps)
        job_repo.update_job(job_id, status=status)
    step_repo.set_step("aaa", "research", "running")

    with TestClient(create_app(), headers=signed_in()) as restarted:
        statuses = {j["id"]: j["status"] for j in restarted.get("/jobs").json()}
        assert statuses == {"aaa": "failed", "bbb": "failed", "ccc": "awaiting_approval"}
        interrupted = restarted.get("/jobs/aaa").json()
        assert interrupted["resumable"] is True
        assert interrupted["steps"][0]["status"] == "failed"
        assert restarted.post("/jobs/aaa/resume").status_code == 200
        wait_for("aaa", "completed", "failed")
