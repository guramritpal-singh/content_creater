from content_creater_flow.services.progress import Progress, plan_steps


def steps_of(progress):
    return {s["key"]: s["status"] for s in progress.read()}


def test_plan_steps_depends_on_options():
    assert plan_steps(True, True, True) == [
        "research", "script", "storyboard", "packaging", "review", "voiceover", "video",
    ]
    assert plan_steps(False, True, False)[-1] == "video"
    assert "voiceover" not in plan_steps(False, True, False)
    # Approval only appears when there is something to approve before.
    assert "review" not in plan_steps(False, False, True)


def test_transitions(tmp_path):
    progress = Progress.create(tmp_path, plan_steps(True, True, True))
    progress.start("research", "working")
    assert progress.read()[0]["status"] == "running"
    assert progress.read()[0]["detail"] == "working"

    progress.done("research")
    progress.start("script")
    progress.fail_running("boom")
    steps = {s["key"]: s for s in progress.read()}
    assert steps["research"]["status"] == "done"
    assert steps["script"]["status"] == "failed" and steps["script"]["detail"] == "boom"

    progress.skip_pending("not needed")
    assert steps_of(progress)["video"] == "skipped"


def test_create_is_idempotent(tmp_path):
    first = Progress.create(tmp_path, ["research", "script"])
    first.done("research")
    Progress.create(tmp_path, ["research", "script", "video"])  # must not overwrite
    assert steps_of(first) == {"research": "done", "script": "pending"}


def test_unknown_step_and_missing_file_are_ignored(tmp_path):
    Progress(tmp_path).start("research")  # no progress.json yet
    assert Progress(tmp_path).read() == []
    progress = Progress.create(tmp_path, ["research"])
    progress.start("nonexistent")
    assert steps_of(progress) == {"research": "pending"}
