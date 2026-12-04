"""`uv run engine`: the engine run on its own from the command line."""

import json

from content_creater_flow import main


def test_the_engine_runs_from_a_json_payload_and_writes_its_files(fakes, tmp_path, monkeypatch, capsys):
    payload = {"topic": "A topic", "job_id": "cli1", "output_dir": str(tmp_path / "out")}
    monkeypatch.setattr("sys.argv", ["engine", json.dumps(payload)])
    result = main.run()

    assert fakes.crew_calls == ["research", "script", "storyboard", "packaging"]
    assert result["steps"] == {key: "done" for key in ("research", "script", "storyboard", "packaging")}
    assert (tmp_path / "out" / "script.md").exists() and (tmp_path / "out" / "storyboard.json").exists()
    shown = capsys.readouterr().out
    assert "Run cli1" in shown and "done" in shown and "packaging" in shown


def test_without_a_payload_it_uses_a_demo_topic_and_a_folder_in_the_current_directory(fakes, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["engine"])
    result = main.run()
    assert result["output_dir"].replace("\\", "/").startswith("output/engine/")
    assert fakes.crew_calls[0] == "research" and (tmp_path / result["output_dir"] / "script.md").exists()
