import os
"""`uv run engine`: the engine run on its own from the command line."""

import json

import pytest

from content_creater_flow import main


@pytest.fixture
def no_env_file(tmp_path, monkeypatch):
    """Runs that must not depend on (or be changed by) a developer's real .env."""
    monkeypatch.setattr(main, "ENV_FILE", tmp_path / "no-such-file.env")


def test_the_engine_runs_from_a_json_payload_and_writes_its_files(no_env_file, fakes, tmp_path, monkeypatch, capsys):
    payload = {"topic": "A topic", "job_id": "cli1", "output_dir": str(tmp_path / "out")}
    monkeypatch.setattr("sys.argv", ["engine", json.dumps(payload)])
    result = main.run()

    assert fakes.crew_calls[:2] == ["research", "script"]
    assert sorted(fakes.crew_calls[2:]) == ["packaging", "storyboard", "thumbnail"]  # made at the same time
    assert result["steps"] == {
        "plan": "skipped", "research": "done", "factcheck": "skipped", "script": "done", "storyboard": "done",
        "packaging": "done", "thumbnail": "done", "crosscheck": "skipped",
    }
    assert (tmp_path / "out" / "script.md").exists() and (tmp_path / "out" / "storyboard.json").exists()
    shown = capsys.readouterr().out
    assert "Run cli1" in shown and "done" in shown and "packaging" in shown


def test_without_a_payload_it_uses_a_demo_topic_and_a_folder_in_the_current_directory(no_env_file, fakes, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["engine"])
    result = main.run()
    assert result["output_dir"].replace("\\", "/").startswith("output/engine/")
    assert fakes.crew_calls[0] == "research" and (tmp_path / result["output_dir"] / "script.md").exists()


# ---- this app reads its own .env, and only that ------------------------------------------


def test_the_env_file_is_the_one_in_this_projects_folder():
    assert main.ENV_FILE == main.PROJECT_DIR / ".env"
    assert 'name = "content_creater_flow"' in (main.PROJECT_DIR / "pyproject.toml").read_text(encoding="utf-8")


def test_load_env_reads_that_file_and_a_value_already_set_wins(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("ENGINE_TEST_NEW=from-file\nENGINE_TEST_SET=from-file\n", encoding="utf-8")
    monkeypatch.setattr(main, "ENV_FILE", env)
    monkeypatch.delenv("ENGINE_TEST_NEW", raising=False)
    monkeypatch.setenv("ENGINE_TEST_SET", "already-set")
    try:
        assert main.load_env() is True
        assert os.environ["ENGINE_TEST_NEW"] == "from-file"
        assert os.environ["ENGINE_TEST_SET"] == "already-set"
    finally:
        os.environ.pop("ENGINE_TEST_NEW", None)


def test_a_missing_env_file_is_fine(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "ENV_FILE", tmp_path / "no-such-file.env")
    assert main.load_env() is False
