import logging
import subprocess
from types import SimpleNamespace
import threading

import pytest

from content_creater_flow import logs
from content_creater_backend.jobs import JobRequest, service
from content_creater_flow.llm import claude_cli
from content_creater_flow.llm.claude_cli import ClaudeCodeLLM

log = logging.getLogger("content_creater_flow.test")


@pytest.fixture(autouse=True)
def logging_on():
    logs.configure(level="INFO")
    yield
    logs.configure(level="INFO")


def job_log(job_id: str) -> str:
    path = service.job_dir(job_id) / logs.LOG_FILE_NAME
    return path.read_text(encoding="utf-8") if path.exists() else ""


def new_job(**fields) -> str:
    return service.create_job(JobRequest(topic="Logging test", **fields), start=False)["id"]


def run_via_api(client, wait_for, body, until="completed"):
    job_id = client.post("/jobs", json=body).json()["id"]
    wait_for(job_id, until, "failed")
    return job_id


# ---- each job gets its own log ------------------------------------------------------------


def test_two_jobs_logging_at_the_same_time_never_mix(tmp_path):
    first, second = new_job(), new_job()

    def work(job_id, marker):
        with logs.job_context(job_id):
            for i in range(50):
                log.info("%s line %d", marker, i)

    threads = [
        threading.Thread(target=work, args=(first, "alpha")),
        threading.Thread(target=work, args=(second, "beta")),
    ]
    [t.start() for t in threads]
    [t.join() for t in threads]

    a, b = job_log(first), job_log(second)
    assert a.count("alpha line") == 50 and "beta" not in a
    assert b.count("beta line") == 50 and "alpha" not in b
    assert all(f"[{first}]" in line for line in a.splitlines() if "alpha" in line)


def test_lines_outside_any_job_do_not_create_files_or_crash(tmp_path):
    log.info("a line that belongs to no job")
    with logs.job_context("nosuchjob1"):
        log.info("a job with no folder")  # must not raise
    assert not (tmp_path / "jobs" / "nosuchjob1").exists()


def test_the_format_names_time_level_job_and_source(client, wait_for):
    job_id = run_via_api(client, wait_for, {"topic": "Format test"})
    first = job_log(job_id).splitlines()[0]
    assert first.startswith("20")  # a timestamp
    assert " INFO " in first and f"[{job_id}]" in first and "jobs.service:" in first


# ---- what a real run records --------------------------------------------------------------


def test_a_complete_run_tells_the_whole_story(client, wait_for):
    job_id = run_via_api(client, wait_for, {"topic": "Story test", "notes": "- be brief"})
    text = job_log(job_id)

    for expected in (
        "Job created: topic='Story test'",
        "steps: plan > research > factcheck > script > storyboard > packaging > thumbnail > crosscheck > voiceover > video",
        "Job started (attempt 1)",
        "Workflow planned:",
        "research: started (attempt 1)",
        "research: asking the research team (topic, data, myths) at the same time",
        "research: the team answered with",
        "research: done after",
        "Voiceover scene 1 of 1",
        "Voiceover finished",
        "Rendering the video: 1 scenes",
        "video: done after",
        "Job completed",
    ):
        assert expected in text, f"missing from the log: {expected}"
    # Step lines come in the order the work happened.
    order = ["research: started", "script: started", "voiceover: started", "video: started"]
    positions = [text.index(item) for item in order]
    assert positions == sorted(positions)
    for made_with_the_script in ("storyboard: started", "packaging: started", "thumbnail: started"):  # in any order
        assert text.index("script: started") < text.index(made_with_the_script) < text.index("voiceover: started")
    assert all(f"[{job_id}]" in line for line in text.splitlines())


def test_the_log_is_listed_and_downloadable_with_the_other_files(client, wait_for):
    job_id = run_via_api(client, wait_for, {"topic": "Files test"})
    assert "job.log" in client.get(f"/jobs/{job_id}").json()["files"]
    assert client.get(f"/jobs/{job_id}/files/job.log").text == job_log(job_id)


def test_a_failure_is_logged_with_its_traceback_and_the_step(client, wait_for, fakes):
    fakes.fail_steps = {"storyboard"}
    job_id = run_via_api(client, wait_for, {"topic": "Failure test"}, until="failed")
    text = job_log(job_id)
    assert "storyboard: failed" in text and "ValueError: storyboard failed" in text
    assert "Job failed after" in text and "Traceback (most recent call last)" in text
    assert "script: done" in text  # what worked before the failure is there too


def test_approval_pauses_and_decisions_are_logged(client, wait_for):
    job_id = run_via_api(
        client, wait_for, {"topic": "Gate test", "require_approval": True, "require_video_approval": True},
        until="awaiting_approval",
    )
    assert "waiting for your approval before voiceover and video" in job_log(job_id)
    assert "Paused for your approval at the review step" in job_log(job_id)

    client.post(f"/jobs/{job_id}/approve")
    wait_for(job_id, "awaiting_approval")
    text = job_log(job_id)
    assert "Approved at the review pause; continuing" in text
    assert "waiting for your approval before rendering the video" in text

    client.post(f"/jobs/{job_id}/finish")
    assert "Finished with audio only; the video step is skipped" in job_log(job_id)


def test_a_rejection_is_logged(client, wait_for):
    job_id = run_via_api(client, wait_for, {"topic": "Reject test", "require_approval": True}, until="awaiting_approval")
    client.post(f"/jobs/{job_id}/reject")
    assert "Draft rejected" in job_log(job_id)


def test_a_resume_continues_the_same_log(client, wait_for, fakes):
    fakes.fail_produce = True
    job_id = run_via_api(client, wait_for, {"topic": "Resume test"}, until="failed")
    assert "Job started (attempt 1)" in job_log(job_id)

    fakes.fail_produce = False
    client.post(f"/jobs/{job_id}/resume")
    wait_for(job_id, "completed")
    text = job_log(job_id)
    assert "Resume requested (resume #1); continuing from step voiceover" in text
    assert "Reset to pending for another try: voiceover" in text
    assert "Job started (attempt 2)" in text
    assert "research: skipped, already done in an earlier attempt" in text
    assert text.count("Job started") == 2 and text.index("attempt 1") < text.index("attempt 2")


def test_progress_details_only_appear_when_debugging(client, wait_for):
    logs.configure(level="INFO")
    quiet = run_via_api(client, wait_for, {"topic": "Quiet test"})
    assert "Scene 1 of 1" not in job_log(quiet).replace("Voiceover scene 1 of 1", "")

    logs.configure(level="DEBUG")
    loud = run_via_api(client, wait_for, {"topic": "Loud test"})
    assert "voiceover: Scene 1 of 1" in job_log(loud)


# ---- secrets ------------------------------------------------------------------------------


def test_keys_and_database_passwords_never_reach_the_log(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "sk_elevenlabs_topsecret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-anothersecret")
    monkeypatch.setenv(
        "DATABASE_URL", "jdbc:sqlserver://h:1433;databaseName=d;user=u;password=hunter2hunter2;"
    )
    job_id = new_job()
    with logs.job_context(job_id):
        log.info("header was xi-api-key=sk_elevenlabs_topsecret and %s", "sk-ant-anothersecret")
        log.error("connect string had password=hunter2hunter2 in it")
        try:
            raise RuntimeError("failed with sk_elevenlabs_topsecret")
        except RuntimeError:
            log.exception("boom")
    text = job_log(job_id)
    for secret in ("sk_elevenlabs_topsecret", "sk-ant-anothersecret", "hunter2hunter2"):
        assert secret not in text
    assert text.count("***") >= 4


# ---- limits -------------------------------------------------------------------------------


def test_a_runaway_log_stops_growing_and_says_so(monkeypatch):
    monkeypatch.setenv("LOG_MAX_BYTES", "500")
    job_id = new_job()
    with logs.job_context(job_id):
        for i in range(100):
            log.info("filler line number %d", i)
    text = job_log(job_id)
    assert text.count("further lines are not saved") == 1
    assert len(text) < 1200 and "filler line number 99" not in text


# ---- the endpoint -------------------------------------------------------------------------


def test_logs_endpoint_returns_lines_and_a_cursor(client, wait_for):
    job_id = run_via_api(client, wait_for, {"topic": "Endpoint test"})
    body = client.get(f"/jobs/{job_id}/logs").json()
    assert body["job_id"] == job_id and body["lines"] == job_log(job_id).splitlines()
    assert body["next_offset"] == body["size"] > 0


def test_following_a_log_returns_only_what_is_new(client, wait_for):
    job_id = run_via_api(client, wait_for, {"topic": "Follow test", "require_approval": True}, until="awaiting_approval")
    first = client.get(f"/jobs/{job_id}/logs").json()
    assert client.get(f"/jobs/{job_id}/logs", params={"offset": first["next_offset"]}).json()["lines"] == []

    client.post(f"/jobs/{job_id}/approve")
    wait_for(job_id, "completed")
    more = client.get(f"/jobs/{job_id}/logs", params={"offset": first["next_offset"]}).json()
    assert more["lines"] and more["lines"][0] not in first["lines"]
    assert first["lines"] + more["lines"] == job_log(job_id).splitlines()


def test_tail_returns_the_last_lines(client, wait_for):
    job_id = run_via_api(client, wait_for, {"topic": "Tail test"})
    everything = job_log(job_id).splitlines()
    tail = client.get(f"/jobs/{job_id}/logs", params={"tail": 3}).json()
    assert tail["lines"] == everything[-3:] and tail["next_offset"] == tail["size"]


def test_a_half_written_line_is_not_returned_until_it_is_finished(client):
    job_id = new_job()
    path = service.job_dir(job_id) / logs.LOG_FILE_NAME
    path.write_bytes(b"complete line\npartial li")
    body = client.get(f"/jobs/{job_id}/logs").json()
    assert body["lines"] == ["complete line"] and body["next_offset"] == len("complete line\n")

    with path.open("ab") as f:
        f.write(b"ne done\n")
    rest = client.get(f"/jobs/{job_id}/logs", params={"offset": body["next_offset"]}).json()
    assert rest["lines"] == ["partial line done"]


def test_a_job_with_no_log_file_returns_nothing_not_an_error(client):
    job_id = new_job()
    (service.job_dir(job_id) / logs.LOG_FILE_NAME).unlink()  # creating a job already logs a line
    body = client.get(f"/jobs/{job_id}/logs").json()
    assert body["lines"] == [] and body["next_offset"] == 0


def test_logs_endpoint_validates_and_protects(client, monkeypatch):
    job_id = new_job()
    assert client.get("/jobs/doesnotexist/logs").status_code == 404
    assert client.get(f"/jobs/{job_id}/logs", params={"offset": -1}).status_code == 422
    assert client.get(f"/jobs/{job_id}/logs", params={"tail": 0}).status_code == 422
    assert client.get(f"/jobs/{job_id}/logs", params={"tail": 99999}).status_code == 422
    monkeypatch.setenv("API_KEY", "secret")
    assert client.get(f"/jobs/{job_id}/logs").status_code == 401
    assert client.get(f"/jobs/{job_id}/logs", headers={"X-API-Key": "secret"}).status_code == 200


# ---- other modules ------------------------------------------------------------------------


def test_the_claude_cli_calls_are_logged_with_sizes_and_timing(monkeypatch):
    monkeypatch.setattr(claude_cli, "find_claude_cli", lambda: "claude")
    monkeypatch.setattr(
        ClaudeCodeLLM, "_run",
        lambda *a, **k: SimpleNamespace(stdout='{"result": "hello there", "usage": {}}', stderr="", returncode=0),
    )
    job_id = new_job()
    with logs.job_context(job_id):
        assert ClaudeCodeLLM(model="sonnet").call("say hello") == "hello there"
    text = job_log(job_id)
    assert "Claude CLI call: model sonnet, prompt 9 chars" in text
    assert "Claude CLI answered: 11 chars" in text
    assert "say hello" not in text  # sizes are logged, never the prompt text


def test_a_failing_claude_call_is_logged_as_an_error(monkeypatch):
    monkeypatch.setattr(claude_cli, "find_claude_cli", lambda: "claude")
    monkeypatch.setattr(
        ClaudeCodeLLM, "_run",
        lambda *a, **k: SimpleNamespace(stdout='{"is_error": true, "result": "rate limited"}', stderr="", returncode=1),
    )
    job_id = new_job()
    with logs.job_context(job_id), pytest.raises(RuntimeError):
        ClaudeCodeLLM(model="sonnet").call("hi")
    assert "ERROR" in job_log(job_id) and "rate limited" in job_log(job_id)


def test_configuring_twice_does_not_duplicate_lines():
    logs.configure()
    logs.configure()
    job_id = new_job()
    with logs.job_context(job_id):
        log.info("only once please")
    assert job_log(job_id).count("only once please") == 1
