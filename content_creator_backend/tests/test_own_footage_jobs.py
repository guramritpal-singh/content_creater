"""Own footage through a job and the settings page (the engine's part is in its own tests)."""


def make(folder, *names):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_bytes(b"clip-" + name.encode())
    return folder


# ---- through the job and the settings page --------------------------------------------------


def test_a_job_with_own_footage(client, wait_for, fakes, tmp_path):
    source = make(tmp_path / "mine", "scene_1.mp4")
    client.put("/settings/pipeline/visuals", json={"footage_folder": str(source)})
    job = client.post("/jobs", json={"topic": "Topic", "visuals": "own"}).json()
    done = wait_for(job["id"], "completed", "failed")
    assert done["status"] == "completed"
    assert fakes.rendered_visuals[1].provider == "own" and fakes.rendered_visuals[1].kind == "video"
    assert "visuals/scene_01.mp4" in done["files"]


def test_the_settings_page_reports_what_is_in_the_folder(client, tmp_path):
    source = make(tmp_path / "mine", "scene_1.mp4", "scene_4.mp4", "readme.txt")
    body = client.put("/settings/pipeline/visuals", json={"footage_folder": str(source)}).json()
    assert body["footage"] == {"folder": str(source), "problem": None, "scenes": [1, 4]}
    gone = client.put("/settings/pipeline/visuals", json={"footage_folder": str(tmp_path / "gone")}).json()
    assert "does not exist" in gone["footage"]["problem"] and gone["footage"]["scenes"] == []
