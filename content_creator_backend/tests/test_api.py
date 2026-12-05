from concurrent.futures import ThreadPoolExecutor


def step_statuses(job):
    return {s["key"]: s["status"] for s in job["steps"]}


def test_health_needs_no_key(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    assert client.get("/health").json() == {"status": "ok"}


def test_api_key_is_enforced_when_set(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    assert client.post("/jobs", json={"topic": "abc"}).status_code == 401
    assert client.get("/jobs", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/jobs", headers={"X-API-Key": "secret"}).status_code == 200


def test_invalid_payload_is_rejected(client):
    assert client.post("/jobs", json={"topic": "a"}).status_code == 422
    assert client.post("/jobs", json={"topic": "valid", "duration_minutes": 31}).status_code == 422


def test_job_without_approval_runs_to_completion(client, wait_for):
    created = client.post("/jobs", json={"topic": "plain job"})
    assert created.status_code == 202
    assert [s["key"] for s in created.json()["steps"]][-2:] == ["voiceover", "video"]

    job = wait_for(created.json()["id"], "completed", "failed")
    assert job["status"] == "completed"
    assert set(step_statuses(job).values()) == {"done", "skipped"}
    assert step_statuses(job)["factcheck"] == "skipped"  # off in tests; every other step is done
    assert {"script.md", "storyboard.json", "youtube_package.md", "video/final.mp4"} <= set(job["files"])
    assert job["resumable"] is False


def test_approval_flow(client, wait_for, fakes):
    job_id = client.post("/jobs", json={"topic": "needs review", "require_approval": True}).json()["id"]

    job = wait_for(job_id, "awaiting_approval", "failed")
    assert job["status"] == "awaiting_approval"
    assert step_statuses(job)["review"] == "running"
    assert step_statuses(job)["voiceover"] == "pending"
    assert fakes.synth_calls == [] and fakes.video_calls == 0
    assert "video/final.mp4" not in job["files"]

    assert client.post(f"/jobs/{job_id}/approve").status_code == 200
    assert client.post(f"/jobs/{job_id}/approve").status_code == 409

    job = wait_for(job_id, "completed", "failed")
    assert step_statuses(job)["review"] == "done"
    assert "video/final.mp4" in job["files"]
    assert fakes.in_order() == ["research", "script", "storyboard", "packaging", "thumbnail"]  # not repeated


def test_concurrent_approvals_only_one_wins(client, wait_for):
    job_id = client.post("/jobs", json={"topic": "double click", "require_approval": True}).json()["id"]
    wait_for(job_id, "awaiting_approval")

    with ThreadPoolExecutor(max_workers=6) as pool:
        codes = list(pool.map(lambda _: client.post(f"/jobs/{job_id}/approve").status_code, range(6)))
    assert sorted(codes) == [200, 409, 409, 409, 409, 409]
    wait_for(job_id, "completed")


def test_reject_skips_paid_steps(client, wait_for, fakes):
    job_id = client.post("/jobs", json={"topic": "will reject", "require_approval": True}).json()["id"]
    wait_for(job_id, "awaiting_approval")

    rejected = client.post(f"/jobs/{job_id}/reject").json()
    assert rejected["status"] == "rejected"
    statuses = step_statuses(rejected)
    assert statuses["voiceover"] == statuses["video"] == "skipped"
    assert fakes.synth_calls == [] and fakes.video_calls == 0
    assert client.post(f"/jobs/{job_id}/approve").status_code == 409
    assert client.post(f"/jobs/{job_id}/resume").status_code == 409


def test_approval_is_ignored_when_nothing_to_produce(client, wait_for):
    body = {"topic": "draft only", "require_approval": True, "voiceover": False, "make_video": False}
    job = wait_for(client.post("/jobs", json=body).json()["id"], "completed", "awaiting_approval")
    assert job["status"] == "completed"


def test_flow_failure_marks_the_failed_step(client, wait_for, fakes):
    fakes.fail_steps = {"research"}
    job = wait_for(client.post("/jobs", json={"topic": "boom"}).json()["id"], "failed")
    assert job["error"] == "ValueError: research failed"
    assert step_statuses(job)["research"] == "failed"
    assert step_statuses(job)["script"] == "pending"
    assert job["resumable"] is True and job["resume_from"] == "research"


def test_missing_storyboard_fails_instead_of_waiting_forever(client, wait_for, fakes):
    fakes.no_storyboard = True
    job = wait_for(
        client.post("/jobs", json={"topic": "nosb", "require_approval": True}).json()["id"],
        "failed",
        "awaiting_approval",
    )
    assert job["status"] == "failed"
    assert "storyboard" in job["error"]


def test_file_download_and_path_safety(client, wait_for):
    job_id = client.post("/jobs", json={"topic": "files job"}).json()["id"]
    wait_for(job_id, "completed")

    assert client.get(f"/jobs/{job_id}/files/script.md").text == "script output for files job"
    assert client.get(f"/jobs/{job_id}/files/video/final.mp4").status_code == 200
    for bad in ("../other/x", "missing.txt", "video"):
        assert client.get(f"/jobs/{job_id}/files/{bad}").status_code == 404


def test_unknown_job_is_404(client):
    assert client.get("/jobs/doesnotexist").status_code == 404
    assert client.post("/jobs/doesnotexist/approve").status_code == 404
    assert client.post("/jobs/doesnotexist/resume").status_code == 404
    assert client.get("/jobs/..%2Fetc").status_code == 404


def test_list_returns_all_jobs_newest_first(client, wait_for):
    ids = []
    for topic in ("first job", "second job"):
        ids.append(client.post("/jobs", json={"topic": topic}).json()["id"])
        wait_for(ids[-1], "completed")
    listed = client.get("/jobs").json()
    assert [j["id"] for j in listed] == ids[::-1]
