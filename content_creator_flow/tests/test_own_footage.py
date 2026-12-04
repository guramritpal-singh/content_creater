"""Visuals from the user's own footage folder, matched to scenes by number."""

import pytest

from content_creater_flow.config.pipeline import PipelineSettings
from content_creater_flow.media.visuals import generate as gen
from content_creater_flow.media.visuals.own import OwnFootageProvider, scan
from content_creater_flow.media.visuals.types import ProviderUnavailable, VisualError
from content_creater_flow.models import Scene, Storyboard


def make(folder, *names):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_bytes(b"clip-" + name.encode())
    return folder


def settings(folder, **visuals) -> PipelineSettings:
    return PipelineSettings.model_validate({"visuals": {"footage_folder": str(folder) if folder else None, **visuals}})


def scene(n) -> Scene:
    return Scene(number=n, narration="n", visual_direction="v", duration_seconds=2)


def board(count) -> Storyboard:
    return Storyboard(scenes=[scene(i) for i in range(1, count + 1)])


@pytest.mark.parametrize(
    "name,number",
    [("scene_01.mp4", 1), ("scene_2.mov", 2), ("Scene 3.MP4", 3), ("04.webm", 4), ("5.png", 5),
     ("scene-06.jpg", 6), ("007.mkv", 7), ("scene_10.mp4", 10)],
)
def test_names_are_matched_by_scene_number(tmp_path, name, number):
    make(tmp_path, name)
    assert list(scan(tmp_path)) == [number]


def test_other_files_are_ignored(tmp_path):
    make(tmp_path, "notes.txt", "intro.mp4", "scene_x.mp4", "scene_1.txt", "scene_1.mp4.bak", "scene_2.mp4")
    (tmp_path / "scene_3.mp4").mkdir()  # a folder is not a clip
    assert sorted(scan(tmp_path)) == [2]


def test_the_clip_is_copied_into_the_job(tmp_path):
    source = make(tmp_path / "mine", "scene_02.MOV")
    job = tmp_path / "job" / "visuals"
    visual = OwnFootageProvider(settings(source)).generate(scene(2), job)
    assert (visual.kind, visual.provider, visual.path) == ("video", "own", job / "scene_02.mov")
    assert visual.path.read_bytes() == b"clip-scene_02.MOV" and visual.prompt == "scene_02.MOV"
    assert (source / "scene_02.MOV").exists()  # the original is left alone


def test_pictures_work_too(tmp_path):
    source = make(tmp_path / "mine", "3.png")
    assert OwnFootageProvider(settings(source)).generate(scene(3), tmp_path / "v").kind == "image"


def test_a_scene_without_a_clip_is_an_error(tmp_path):
    source = make(tmp_path / "mine", "scene_1.mp4")
    with pytest.raises(VisualError, match="no clip named for scene 2"):
        OwnFootageProvider(settings(source)).generate(scene(2), tmp_path / "v")


def test_no_folder_or_a_missing_folder_is_unavailable(tmp_path):
    assert "no footage folder" in OwnFootageProvider(settings(None)).unavailable_reason()
    missing = OwnFootageProvider(settings(tmp_path / "nope"))
    assert "does not exist" in missing.unavailable_reason()
    with pytest.raises(ProviderUnavailable):
        missing.generate(scene(1), tmp_path)


def test_all_scenes_get_their_clips_and_missing_ones_fall_back(tmp_path, monkeypatch):
    source = make(tmp_path / "mine", "scene_1.mp4", "scene_3.mp4")
    monkeypatch.setattr(gen, "_fallback_provider", lambda s: None)
    result = gen.generate_visuals(board(3), tmp_path / "v", settings(source), "own")
    assert [result[n].provider for n in (1, 2, 3)] == ["own", "plain", "own"]
    assert "no clip named for scene 2" in result[2].note


def test_fallback_fail_stops_when_a_clip_is_missing(tmp_path):
    source = make(tmp_path / "mine", "scene_1.mp4")
    with pytest.raises(VisualError, match="scene 2"):
        gen.generate_visuals(board(2), tmp_path / "v", settings(source, fallback="fail"), "own")


def test_an_unusable_folder_with_fail_stops_before_any_work(tmp_path):
    with pytest.raises(ProviderUnavailable, match="footage folder"):
        gen.generate_visuals(board(2), tmp_path / "v", settings(None, fallback="fail"), "own")


def test_replaced_files_are_picked_up_on_a_rerun(tmp_path, monkeypatch):
    source = make(tmp_path / "mine", "scene_1.mp4")
    gen.generate_visuals(board(1), tmp_path / "v", settings(source), "own")
    (source / "scene_1.mp4").write_bytes(b"new version")
    result = gen.generate_visuals(board(1), tmp_path / "v", settings(source), "own")
    assert result[1].path.read_bytes() == b"new version"


def test_own_has_no_separate_step_and_does_not_count_against_the_ai_cap(tmp_path):
    from content_creater_flow.services.progress import plan_steps

    assert "visuals" not in plan_steps(True, True, True, True, "own")
    source = make(tmp_path / "mine", "1.mp4", "2.mp4", "3.mp4")
    result = gen.generate_visuals(board(3), tmp_path / "v", settings(source, max_ai_scenes=1), "own")
    assert {v.provider for v in result.values()} == {"own"}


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
