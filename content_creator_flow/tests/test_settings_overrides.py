"""Visuals settings saved from the dashboard: stored in the database, laid over pipeline.yaml."""

import pytest

from content_creater_flow.config import pipeline


@pytest.fixture
def yaml_file(tmp_path, monkeypatch):
    path = tmp_path / "pipeline.yaml"
    path.write_text("visuals:\n  provider: fal\n  style: from file\n  fal:\n    image_input: {image_size: square}\n", encoding="utf-8")
    monkeypatch.setenv("PIPELINE_CONFIG", str(path))
    return path


def test_without_overrides_the_file_applies(client, yaml_file):
    body = client.get("/settings/pipeline").json()
    assert body["visuals"]["style"] == "from file" and body["overrides"] == {}
    assert body["file"] == body["visuals"]


def test_a_saved_override_beats_the_file_and_leaves_it_alone(client, yaml_file):
    before = yaml_file.read_text(encoding="utf-8")
    r = client.put("/settings/pipeline/visuals", json={"provider": "replicate", "default": "ai_image"})
    assert r.status_code == 200
    body = r.json()
    assert body["visuals"]["provider"] == "replicate" and body["visuals"]["default"] == "ai_image"
    assert body["visuals"]["style"] == "from file"  # not overridden, so the file still decides
    assert body["file"]["provider"] == "fal" and body["overrides"] == {"provider": "replicate", "default": "ai_image"}
    assert yaml_file.read_text(encoding="utf-8") == before
    assert pipeline.load_settings().visuals.provider == "replicate"  # what jobs will use


def test_saving_again_replaces_the_earlier_overrides(client, yaml_file):
    client.put("/settings/pipeline/visuals", json={"provider": "replicate"})
    body = client.put("/settings/pipeline/visuals", json={"style": "neon"}).json()
    assert body["overrides"] == {"style": "neon"} and body["visuals"]["provider"] == "fal"


def test_model_inputs_replace_the_files_whole(client, yaml_file):
    body = client.put("/settings/pipeline/visuals", json={"fal": {"image_input": {"aspect": "16:9"}}}).json()
    assert body["visuals"]["fal"]["image_input"] == {"aspect": "16:9"}
    assert body["visuals"]["fal"]["image_model"] == "fal-ai/flux/schnell"  # sibling keys survive


def test_invalid_values_are_rejected_and_nothing_is_saved(client, yaml_file):
    r = client.put("/settings/pipeline/visuals", json={"max_ai_scenes": 0})
    assert r.status_code == 422 and "max_ai_scenes" in r.json()["detail"]
    assert client.put("/settings/pipeline/visuals", json={"nope": 1}).status_code == 422
    assert client.get("/settings/pipeline").json()["overrides"] == {}


def test_reset_goes_back_to_the_file(client, yaml_file):
    client.put("/settings/pipeline/visuals", json={"style": "neon"})
    body = client.delete("/settings/pipeline/visuals").json()
    assert body["overrides"] == {} and body["visuals"]["style"] == "from file"


def test_new_jobs_use_the_saved_default_mode(client, yaml_file, wait_for, fakes):
    client.put("/settings/pipeline/visuals", json={"default": "plain"})
    job = client.post("/jobs", json={"topic": "Topic"}).json()
    assert job["request"]["visuals"] == "plain"
    wait_for(job["id"], "completed", "failed")


def test_key_status_never_exposes_the_key(client, yaml_file, monkeypatch):
    monkeypatch.setenv("FAL_KEY", "secret-value")
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    r = client.get("/settings/pipeline")
    assert r.json()["keys"]["fal"] is True and r.json()["keys"]["replicate"] is False
    assert "secret-value" not in r.text


def test_the_pipeline_overview_reflects_overrides(client, yaml_file):
    client.put("/settings/pipeline/visuals", json={"provider": "replicate"})
    assert "replicate" in str(client.get("/pipeline").json()).lower()


def test_a_bad_file_is_reported_not_raised(client, yaml_file):
    yaml_file.write_text("visuals: {fpss: 1}\n", encoding="utf-8")
    body = client.get("/settings/pipeline").json()
    assert body["error"] and "fpss" in body["error"]


def test_an_override_that_no_longer_fits_the_file_fails_clearly(client, yaml_file):
    from content_creater_flow.persistence import repository

    repository.set_setting(pipeline.OVERRIDES_KEY, {"visuals": {"concurrency": 99}})
    with pytest.raises(pipeline.SettingsError, match="concurrency"):
        pipeline.load_settings()


def test_values_equal_to_the_file_are_not_stored(client, yaml_file):
    full = client.get("/settings/pipeline").json()["visuals"]  # what a form would send back
    full["provider"] = "replicate"
    body = client.put("/settings/pipeline/visuals", json=full).json()
    assert body["overrides"] == {"provider": "replicate"}
    # so a later edit of the file still applies to everything else
    yaml_file.write_text(yaml_file.read_text(encoding="utf-8").replace("from file", "edited"), encoding="utf-8")
    assert client.get("/settings/pipeline").json()["visuals"]["style"] == "edited"
    assert client.put("/settings/pipeline/visuals", json=client.get("/settings/pipeline").json()["file"]).json()["overrides"] == {}
