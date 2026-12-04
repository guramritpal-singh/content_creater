"""`uv run media`: the media app run on its own from the command line."""

import os

import pytest

from content_creator_media import main
from content_creator_media.testing import STORYBOARD


@pytest.fixture
def storyboard_file(tmp_path):
    path = tmp_path / "storyboard.json"
    path.write_text(STORYBOARD.model_dump_json(), encoding="utf-8")
    return path


def test_a_storyboard_file_becomes_a_voiceover_and_a_video(fakes, storyboard_file, tmp_path, capsys):
    out = tmp_path / "result"
    result = main.run([str(storyboard_file), "--out", str(out), "--visuals", "plain"])

    assert result["steps"] == {"voiceover": "done", "video": "done"}
    assert len(fakes.synth_calls) == 1 and fakes.video_calls == 1
    assert (out / "video" / "final.mp4").exists() and (out / "audio").is_dir()
    shown = capsys.readouterr().out
    assert "voiceover" in shown and "video" in shown and "visuals: plain" in shown


def test_files_go_next_to_the_storyboard_by_default(fakes, storyboard_file):
    result = main.run([str(storyboard_file), "--visuals", "plain"])
    assert result["output_dir"] == str(storyboard_file.resolve().parent)
    assert (storyboard_file.parent / "video" / "final.mp4").exists()


def test_the_voiceover_and_the_video_can_each_be_skipped(fakes, storyboard_file):
    only_audio = main.run([str(storyboard_file), "--no-video", "--visuals", "plain"])
    assert only_audio["steps"] == {"voiceover": "done"} and fakes.video_calls == 0
    only_video = main.run([str(storyboard_file), "--no-voiceover", "--visuals", "plain"])
    assert only_video["steps"] == {"video": "done"} and len(fakes.synth_calls) == 1  # no new voiceover


def test_ai_visuals_get_their_own_step(fakes, storyboard_file, monkeypatch):
    monkeypatch.delenv("FAL_KEY", raising=False)  # no key: every scene falls back, the job still completes
    result = main.run([str(storyboard_file), "--visuals", "ai_image"])
    assert list(result["steps"]) == ["voiceover", "visuals", "video"] and set(result["steps"].values()) == {"done"}


def test_a_missing_or_broken_storyboard_is_reported_not_a_traceback(fakes, tmp_path):
    with pytest.raises(SystemExit) as gone:
        main.run([str(tmp_path / "nope.json")])
    assert gone.value.code == 2
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(SystemExit):
        main.run([str(broken)])


# ---- this app reads its own .env, and only that ------------------------------------------


def test_the_env_file_is_the_one_in_this_projects_folder():
    assert main.ENV_FILE == main.PROJECT_DIR / ".env"
    assert 'name = "content_creator_media"' in (main.PROJECT_DIR / "pyproject.toml").read_text(encoding="utf-8")


def test_load_env_reads_that_file_and_a_value_already_set_wins(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("MEDIA_TEST_NEW=from-file\nMEDIA_TEST_SET=from-file\n", encoding="utf-8")
    monkeypatch.setattr(main, "ENV_FILE", env)
    monkeypatch.delenv("MEDIA_TEST_NEW", raising=False)
    monkeypatch.setenv("MEDIA_TEST_SET", "already-set")
    try:
        assert main.load_env() is True
        assert os.environ["MEDIA_TEST_NEW"] == "from-file"
        assert os.environ["MEDIA_TEST_SET"] == "already-set"
    finally:
        os.environ.pop("MEDIA_TEST_NEW", None)


def test_a_missing_env_file_is_fine(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "ENV_FILE", tmp_path / "no-such-file.env")
    assert main.load_env() is False
