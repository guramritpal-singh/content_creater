"""The planning chat is saved with the job as its source."""

import pytest

CHAT = [
    {"role": "user", "content": "why sky is blue - for kids"},
    {"role": "assistant", "content": "Love it! 2 minutes for young kids?"},
]


def test_the_chat_is_stored_with_the_job_and_returned(client, wait_for):
    job = client.post("/jobs", json={"topic": "Why is the sky blue", "conversation": CHAT}).json()
    assert job["request"]["conversation"] == CHAT
    wait_for(job["id"], "completed", "failed")
    assert client.get(f"/jobs/{job['id']}").json()["request"]["conversation"] == CHAT


def test_a_rerun_keeps_the_source(client, wait_for):
    first = client.post("/jobs", json={"topic": "Why is the sky blue", "conversation": CHAT}).json()
    wait_for(first["id"], "completed", "failed")
    again = client.post("/jobs", json=client.get(f"/jobs/{first['id']}").json()["request"]).json()
    assert again["request"]["conversation"] == CHAT
    wait_for(again["id"], "completed", "failed")


def test_jobs_without_a_chat_still_work(client, wait_for):
    job = client.post("/jobs", json={"topic": "No chat here"}).json()
    assert job["request"]["conversation"] == []
    wait_for(job["id"], "completed", "failed")


@pytest.mark.parametrize("bad", [[{"role": "system", "content": "x"}], [{"role": "user"}], "text"])
def test_a_malformed_chat_is_rejected(client, bad):
    assert client.post("/jobs", json={"topic": "Bad chat", "conversation": bad}).status_code == 422
