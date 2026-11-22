"""Saved planning chats."""

CHAT = {
    "messages": [
        {"role": "user", "content": "why sky is blue - for kids"},
        {"role": "assistant", "content": "Love it! 2 minutes for young kids?"},
    ],
    "brief": {"topic": "Why is the sky blue", "audience": "young kids", "notes": "- fast paced"},
    "ready": False,
}


def test_create_list_and_load(client):
    made = client.post("/chats", json=CHAT)
    assert made.status_code == 201
    chat = made.json()
    assert chat["title"] == "Why is the sky blue" and chat["messages"] == CHAT["messages"]
    assert chat["brief"]["audience"] == "young kids" and chat["job_id"] is None

    listing = client.get("/chats").json()
    assert [c["id"] for c in listing] == [chat["id"]] and "messages" not in listing[0]
    assert client.get(f"/chats/{chat['id']}").json()["messages"] == CHAT["messages"]


def test_the_title_falls_back_to_the_first_message(client):
    chat = client.post("/chats", json={"messages": CHAT["messages"], "brief": {}}).json()
    assert chat["title"] == "why sky is blue - for kids"
    assert client.post("/chats", json={}).json()["title"] == "New chat"


def test_saving_updates_in_place_and_newest_comes_first(client):
    first = client.post("/chats", json=CHAT).json()
    second = client.post("/chats", json={**CHAT, "brief": {"topic": "Another topic"}}).json()
    assert [c["id"] for c in client.get("/chats").json()] == [second["id"], first["id"]]

    more = {**CHAT, "messages": CHAT["messages"] + [{"role": "user", "content": "yes"}], "ready": True}
    saved = client.put(f"/chats/{first['id']}", json=more).json()
    assert len(saved["messages"]) == 3 and saved["ready"] is True
    assert [c["id"] for c in client.get("/chats").json()] == [first["id"], second["id"]]  # touched, so first


def test_a_chat_can_be_linked_to_its_job(client):
    chat = client.post("/chats", json=CHAT).json()
    saved = client.put(f"/chats/{chat['id']}", json={**CHAT, "job_id": "abc123def456"}).json()
    assert saved["job_id"] == "abc123def456"
    again = client.put(f"/chats/{chat['id']}", json=CHAT).json()  # a later save keeps the link
    assert again["job_id"] == "abc123def456"


def test_delete_and_unknown_ids(client):
    chat = client.post("/chats", json=CHAT).json()
    assert client.delete(f"/chats/{chat['id']}").status_code == 204
    assert client.get(f"/chats/{chat['id']}").status_code == 404
    assert client.delete(f"/chats/{chat['id']}").status_code == 404
    assert client.put("/chats/nope", json=CHAT).status_code == 404


def test_bad_messages_are_rejected(client):
    assert client.post("/chats", json={"messages": [{"role": "system", "content": "x"}]}).status_code == 422
