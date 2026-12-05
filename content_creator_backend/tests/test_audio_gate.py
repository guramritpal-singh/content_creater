"""The audio review: a pause between the voiceover and the video, with an audio-only way out."""

from concurrent.futures import ThreadPoolExecutor

from content_creater_backend.jobs.steps import plan_steps

BOTH = {"topic": "Gate test", "require_approval": True, "require_video_approval": True}
AUDIO_ONLY_GATE = {"topic": "Gate test", "require_video_approval": True}


def statuses(job):
    return {s["key"]: s["status"] for s in job["steps"]}


def start(client, wait_for, body, *, until="awaiting_approval"):
    job_id = client.post("/jobs", json=body).json()["id"]
    return job_id, wait_for(job_id, until, "failed")


# ---- planning -----------------------------------------------------------------------------


def test_the_audio_review_sits_between_voiceover_and_video():
    steps = plan_steps(True, True, True, True)
    assert steps[-3:] == ["voiceover", "audio_review", "video"]
    assert steps.index("review") < steps.index("voiceover")


def test_it_is_independent_of_the_draft_approval():
    assert "review" not in plan_steps(True, True, False, True)
    assert "audio_review" in plan_steps(True, True, False, True)
    assert "audio_review" not in plan_steps(True, True, True, False)


def test_it_is_only_planned_when_there_is_audio_and_a_video_to_come():
    assert "audio_review" not in plan_steps(False, True, True, True)  # no voiceover
    assert "audio_review" not in plan_steps(True, False, True, True)  # no video: audio is the end
    assert "audio_review" not in plan_steps(False, False, True, True)


# ---- the full path ------------------------------------------------------------------------


def test_two_pauses_in_order_then_the_video(client, wait_for, fakes):
    job_id, job = start(client, wait_for, BOTH)
    assert job["status"] == "awaiting_approval" and job["awaiting_step"] == "review"
    assert fakes.synth_calls == []  # nothing paid for yet

    assert client.post(f"/jobs/{job_id}/approve").status_code == 200
    job = wait_for(job_id, "awaiting_approval", "failed")
    assert job["awaiting_step"] == "audio_review"
    assert statuses(job)["voiceover"] == "done"
    assert statuses(job)["audio_review"] == "running" and statuses(job)["video"] == "pending"
    assert len(fakes.synth_calls) == 1 and fakes.video_calls == 0
    assert "audio/narration.mp3" in job["files"] and "video/final.mp4" not in job["files"]

    assert client.post(f"/jobs/{job_id}/approve").status_code == 200
    job = wait_for(job_id, "completed", "failed")
    assert set(statuses(job).values()) == {"done", "skipped"}  # skipped: the fact-check, which is off in tests
    assert fakes.video_calls == 1 and "video/final.mp4" in job["files"]
    assert job["awaiting_step"] is None
    # Neither the writing nor the voiceover was repeated.
    assert fakes.in_order() == ["research", "script", "storyboard", "packaging", "thumbnail"]
    assert len(fakes.synth_calls) == 1


def test_only_the_audio_review_without_a_draft_approval(client, wait_for, fakes):
    job_id, job = start(client, wait_for, AUDIO_ONLY_GATE)
    assert job["awaiting_step"] == "audio_review"  # the draft went straight through to the audio
    assert len(fakes.synth_calls) == 1 and fakes.video_calls == 0

    client.post(f"/jobs/{job_id}/approve")
    assert wait_for(job_id, "completed", "failed")["status"] == "completed"
    assert fakes.video_calls == 1


# ---- finishing with only the audio --------------------------------------------------------


def test_finish_keeps_the_audio_and_skips_the_video(client, wait_for, fakes):
    job_id, _ = start(client, wait_for, AUDIO_ONLY_GATE)

    response = client.post(f"/jobs/{job_id}/finish")
    assert response.status_code == 200
    job = response.json()
    assert job["status"] == "completed" and job["error"] is None and job["finished_at"]
    assert job["awaiting_step"] is None and job["resumable"] is False
    assert statuses(job)["audio_review"] == "done" and statuses(job)["video"] == "skipped"
    assert "audio only" in next(s for s in job["steps"] if s["key"] == "video")["detail"]
    assert "audio/narration.mp3" in job["files"] and "video/final.mp4" not in job["files"]
    assert fakes.video_calls == 0

    assert client.post(f"/jobs/{job_id}/finish").status_code == 409  # already finished
    assert client.post(f"/jobs/{job_id}/approve").status_code == 409
    assert client.post(f"/jobs/{job_id}/resume").status_code == 409  # completed, nothing to resume


def test_finish_after_the_draft_approval(client, wait_for, fakes):
    job_id, _ = start(client, wait_for, BOTH)
    client.post(f"/jobs/{job_id}/approve")
    wait_for(job_id, "awaiting_approval")
    job = client.post(f"/jobs/{job_id}/finish").json()
    assert job["status"] == "completed"
    assert statuses(job)["review"] == "done" and statuses(job)["video"] == "skipped"


# ---- requests that do not fit the state ---------------------------------------------------


def test_reject_is_not_how_you_stop_at_the_audio(client, wait_for):
    job_id, _ = start(client, wait_for, AUDIO_ONLY_GATE)
    response = client.post(f"/jobs/{job_id}/reject")
    assert response.status_code == 409 and "audio only" in response.json()["detail"]
    assert client.get(f"/jobs/{job_id}").json()["awaiting_step"] == "audio_review"  # still waiting


def test_finish_is_not_available_at_the_draft_review(client, wait_for):
    job_id, job = start(client, wait_for, BOTH)
    assert job["awaiting_step"] == "review"
    response = client.post(f"/jobs/{job_id}/finish")
    assert response.status_code == 409 and "audio review" in response.json()["detail"]
    assert client.post(f"/jobs/{job_id}/reject").status_code == 200  # reject still works here


def test_finish_on_a_job_that_is_not_waiting_is_409(client, wait_for):
    job_id = client.post("/jobs", json={"topic": "Plain job"}).json()["id"]
    wait_for(job_id, "completed")
    assert client.post(f"/jobs/{job_id}/finish").status_code == 409
    assert client.post("/jobs/doesnotexist/finish").status_code == 404


def test_double_clicking_finish_only_wins_once(client, wait_for):
    job_id, _ = start(client, wait_for, AUDIO_ONLY_GATE)
    with ThreadPoolExecutor(max_workers=5) as pool:
        codes = list(pool.map(lambda _: client.post(f"/jobs/{job_id}/finish").status_code, range(5)))
    assert sorted(codes) == [200, 409, 409, 409, 409]


# ---- cases where the pause is not needed --------------------------------------------------


def test_no_audio_means_nothing_to_review_so_the_video_goes_ahead(client, wait_for, fakes, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY")  # the voiceover step is skipped
    job_id, job = start(client, wait_for, AUDIO_ONLY_GATE, until="completed")
    assert job["status"] == "completed"
    assert statuses(job)["voiceover"] == "skipped" and statuses(job)["audio_review"] == "skipped"
    assert fakes.video_calls == 1 and "video/final.mp4" in job["files"]


def test_the_option_does_nothing_without_a_voiceover(client, wait_for, fakes):
    body = {**AUDIO_ONLY_GATE, "voiceover": False}
    job_id = client.post("/jobs", json=body).json()["id"]
    job = wait_for(job_id, "completed")
    assert "audio_review" not in statuses(job)
    assert fakes.synth_calls == [] and fakes.video_calls == 1


def test_the_option_does_nothing_for_an_audio_only_job(client, wait_for, fakes):
    body = {**AUDIO_ONLY_GATE, "make_video": False}
    job = wait_for(client.post("/jobs", json=body).json()["id"], "completed", "awaiting_approval")
    assert job["status"] == "completed" and "audio_review" not in statuses(job)
    assert len(fakes.synth_calls) == 1 and fakes.video_calls == 0


# ---- after approval -----------------------------------------------------------------------


def test_a_video_failure_after_approval_resumes_without_asking_again(client, wait_for, fakes):
    job_id, _ = start(client, wait_for, AUDIO_ONLY_GATE)
    fakes.fail_video = True
    client.post(f"/jobs/{job_id}/approve")
    failed = wait_for(job_id, "failed", "awaiting_approval")
    assert failed["status"] == "failed" and failed["resume_from"] == "video"
    assert statuses(failed)["audio_review"] == "done"

    fakes.fail_video = False
    client.post(f"/jobs/{job_id}/resume")
    job = wait_for(job_id, "completed", "awaiting_approval", "failed")
    assert job["status"] == "completed" and "video/final.mp4" in job["files"]
    assert len(fakes.synth_calls) == 1  # the voiceover was not redone
