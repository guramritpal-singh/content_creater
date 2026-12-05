import threading

from content_creater_backend.persistence import repository
from content_creater_backend.persistence.progress import DbProgress as Progress
from content_creater_backend.jobs.steps import labelled_steps, plan_steps

REQUEST = {"topic": "a topic", "voiceover": True, "make_video": True}
STEPS = labelled_steps(["research", "script", "video"])


def make_job(job_id="abc"):
    return repository.create_job(job_id, REQUEST, STEPS)


def statuses(job_id="abc"):
    return {s["key"]: s["status"] for s in repository.get_steps(job_id)}


def test_plan_steps_depends_on_options():
    assert plan_steps(True, True, True) == [
        "plan", "research", "factcheck", "script", "storyboard", "packaging", "thumbnail", "crosscheck", "review", "voiceover", "video",
    ]
    assert plan_steps(False, True, False)[-1] == "video"
    assert "voiceover" not in plan_steps(False, True, False)
    assert "review" not in plan_steps(False, False, True)  # nothing to approve before


def test_create_and_read_job():
    job = make_job()
    assert job["status"] == "queued" and job["request"] == REQUEST
    assert job["created_at"].endswith("+00:00") and job["resume_count"] == 0
    assert [s["key"] for s in repository.get_steps("abc")] == ["research", "script", "video"]
    assert repository.get_job("missing") is None


def test_unicode_topic_round_trips():
    repository.create_job("u1", {**REQUEST, "topic": "Café – 你好 🎬"}, STEPS)
    assert repository.get_job("u1")["request"]["topic"] == "Café – 你好 🎬"


def test_step_attempts_count_each_new_run_not_each_update():
    make_job()
    progress = Progress("abc")
    progress.start("research")
    progress.start("research", "Scene 1 of 3")  # progress detail, not a new attempt
    progress.start("research", "Scene 2 of 3")
    assert repository.get_steps("abc")[0]["attempts"] == 1
    assert repository.get_steps("abc")[0]["detail"] == "Scene 2 of 3"

    progress.fail_running("boom")
    repository.reset_unfinished_steps("abc")
    progress.start("research")
    step = repository.get_steps("abc")[0]
    assert step["attempts"] == 2 and step["status"] == "running" and step["detail"] is None


def test_reset_keeps_finished_steps_and_resets_failed_ones():
    make_job()
    progress = Progress("abc")
    progress.done("research")
    progress.start("script")
    progress.fail_running("boom")
    progress.skip("video")
    repository.reset_unfinished_steps("abc")
    assert statuses() == {"research": "done", "script": "pending", "video": "skipped"}


def test_skip_pending_and_unknown_step():
    make_job()
    progress = Progress("abc")
    progress.done("research")
    progress.start("nonexistent")  # ignored
    progress.skip_pending("not needed")
    assert statuses() == {"research": "done", "script": "skipped", "video": "skipped"}


def test_transition_only_from_allowed_statuses():
    make_job()
    assert repository.transition("abc", {"failed"}, "queued") is False
    repository.update_job("abc", status="failed")
    assert repository.transition("abc", {"failed"}, "queued") is True
    assert repository.transition("abc", {"failed"}, "queued") is False  # already moved


def test_artifacts_upsert():
    make_job()
    assert repository.get_artifact("abc", "script") is None
    repository.save_artifact("abc", "script", "v1")
    repository.save_artifact("abc", "script", "v2 – ünïcode")
    assert repository.get_artifact("abc", "script") == "v2 – ünïcode"


def test_started_at_is_kept_across_resumes():
    make_job()
    repository.mark_running("abc")
    first = repository.get_job("abc")["started_at"]
    repository.update_job("abc", status="failed")
    repository.mark_running("abc")
    assert repository.get_job("abc")["started_at"] == first


def test_readers_and_writers_do_not_collide():
    make_job()
    stop = threading.Event()
    errors: list[Exception] = []

    def writer():
        progress = Progress("abc")
        while not stop.is_set():
            progress.start("research", "a")
            progress.done("research")
            repository.save_artifact("abc", "script", "x" * 2000)

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        for _ in range(300):
            try:
                assert len(repository.get_steps("abc")) == 3
                assert repository.list_jobs()[0]["id"] == "abc"
                repository.get_artifact("abc", "script")
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
    finally:
        stop.set()
        thread.join()
    assert errors == []
