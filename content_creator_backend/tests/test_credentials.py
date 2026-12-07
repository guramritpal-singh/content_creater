"""API keys saved from the dashboard: encrypted in the database, loaded into memory at launch."""

import os

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

from content_creater_backend.api.app import create_app
from content_creater_backend.settings import credentials
from content_creater_backend.persistence import engine

SECRET = "sk-test-very-secret-123"


@pytest.fixture(autouse=True)
def isolated_keys(monkeypatch, tmp_path):
    """A throwaway encryption key, and no real keys in the environment (restored afterwards)."""
    monkeypatch.setenv("CREDENTIALS_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("JOBS_DIR", str(tmp_path / "jobs"))
    for name in credentials.NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(credentials, "_from_env", {})


def stored(name):
    with engine.get_engine().connect() as conn:
        row = conn.execute(text("SELECT value FROM app_settings WHERE key = :k"), {"k": "credential:" + name}).first()
    return None if row is None else row[0]


def test_a_saved_key_is_encrypted_in_the_database_and_used_at_once(client):
    r = client.put("/settings/credentials/FAL_KEY", json={"value": SECRET})
    assert r.status_code == 200
    assert os.environ["FAL_KEY"] == SECRET  # in memory, ready for the next job
    raw = stored("FAL_KEY")
    assert raw and SECRET not in raw  # only ciphertext is stored
    assert Fernet(os.environ["CREDENTIALS_KEY"].encode()).decrypt(raw.encode()).decode() == SECRET


def test_values_are_never_returned_or_echoed(client):
    r = client.put("/settings/credentials/FAL_KEY", json={"value": SECRET})
    assert SECRET not in r.text and SECRET not in client.get("/settings/credentials").text
    bad = client.put("/settings/credentials/FAL_KEY", json={"value": "has spaces " + SECRET})
    assert bad.status_code == 422 and SECRET not in bad.text
    wrong = client.put("/settings/credentials/FAL_KEY", json={"value": 5})
    assert wrong.status_code == 422


def test_status_says_where_each_key_comes_from(client, monkeypatch):
    monkeypatch.setenv("PEXELS_API_KEY", "from-env")
    client.put("/settings/credentials/FAL_KEY", json={"value": SECRET})
    rows = {r["name"]: r for r in client.get("/settings/credentials").json()["keys"]}
    assert rows["FAL_KEY"]["source"] == "database" and rows["PEXELS_API_KEY"]["source"] == "env"
    assert rows["PIXABAY_API_KEY"] == {"name": "PIXABAY_API_KEY", "purpose": "Stock footage (Pixabay)", "set": False, "source": None}


def test_a_saved_key_wins_over_env_and_removing_it_restores_env(client, monkeypatch):
    monkeypatch.setenv("PEXELS_API_KEY", "from-env")
    client.put("/settings/credentials/PEXELS_API_KEY", json={"value": "from-dashboard"})
    assert os.environ["PEXELS_API_KEY"] == "from-dashboard"
    client.delete("/settings/credentials/PEXELS_API_KEY")
    assert os.environ["PEXELS_API_KEY"] == "from-env" and stored("PEXELS_API_KEY") is None


def test_removing_a_key_that_only_the_database_had_unsets_it(client):
    client.put("/settings/credentials/FAL_KEY", json={"value": SECRET})
    client.delete("/settings/credentials/FAL_KEY")
    assert "FAL_KEY" not in os.environ


def test_keys_are_loaded_into_memory_when_the_backend_starts(client, monkeypatch):
    client.put("/settings/credentials/FAL_KEY", json={"value": SECRET})
    monkeypatch.delenv("FAL_KEY")  # as if the process had just been launched
    with TestClient(create_app()):  # runs the startup hook
        assert os.environ["FAL_KEY"] == SECRET


def test_a_key_that_cannot_be_decrypted_is_ignored_not_fatal(client, monkeypatch):
    client.put("/settings/credentials/FAL_KEY", json={"value": SECRET})
    monkeypatch.delenv("FAL_KEY")
    monkeypatch.setenv("CREDENTIALS_KEY", Fernet.generate_key().decode())  # the encryption key changed
    assert credentials.load_into_environ() == 0
    assert "FAL_KEY" not in os.environ


def test_unknown_names_are_rejected(client):
    assert client.put("/settings/credentials/DATABASE_URL", json={"value": "x"}).status_code == 404
    assert client.delete("/settings/credentials/API_KEY").status_code == 404


def test_the_endpoints_need_the_api_key_when_one_is_set(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "gate")
    assert client.get("/settings/credentials").status_code == 401
    assert client.put("/settings/credentials/FAL_KEY", json={"value": SECRET}).status_code == 401
    ok = client.get("/settings/credentials", headers={"X-API-Key": "gate"}).json()
    assert ok["api_protected"] is True


def test_the_encryption_key_file_is_created_when_no_key_is_configured(monkeypatch, tmp_path):
    monkeypatch.delenv("CREDENTIALS_KEY")
    monkeypatch.setenv("JOBS_DIR", str(tmp_path / "out" / "jobs"))
    credentials.save("FAL_KEY", SECRET)
    key_file = tmp_path / "out" / "credentials.key"
    assert key_file.exists()
    monkeypatch.delitem(os.environ, "FAL_KEY")
    assert credentials.load_into_environ() == 1 and os.environ["FAL_KEY"] == SECRET


def test_saved_keys_are_redacted_from_job_logs(client):
    from content_creater_flow.logs import setup

    client.put("/settings/credentials/FAL_KEY", json={"value": SECRET})
    assert SECRET in setup._secrets()  # so SafeFormatter blanks it out of every log line
