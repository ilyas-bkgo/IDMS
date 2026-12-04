"""Saved turns belong to their author and respect current access."""

from sqlalchemy import delete

import storage
from models import RestrictedAccess
from test_access_control import library, password_hash


def test_history_replays_turns_only_for_their_owner_and_with_current_access(library):
    docs, users, sign_in, _ = library
    alice = sign_in("alice")
    peer = sign_in("peer")
    history = "/api/assistant/chats"
    query = {"question": "What does the restricted PDF say?", "document_id": docs["restricted"]}
    first = alice.post("/api/ask", json={**query, "chat_id": "new"})
    assert first.status_code == 200
    chat_id = first.json()["chat_id"]
    path = f"{history}/{chat_id}"
    second = alice.post("/api/search", json={**query, "question": "Find evidence", "chat_id": chat_id})
    assert second.status_code == 200

    assert peer.get(history).json() == []
    assert peer.get(path).status_code == 404
    assert peer.post("/api/ask", json={"question": "A new question", "chat_id": chat_id}).status_code == 404

    returning_alice = sign_in("alice")
    assert returning_alice.get(history).json() == [{"id": chat_id, "title": query["question"]}]
    turns = returning_alice.get(path).json()
    assert [turn["mode"] for turn in turns] == ["ask", "search"]
    assert turns[0]["result"]["answer"] == first.json()["answer"]
    assert turns[1]["result"]["sources"][0]["document_id"] == docs["restricted"]

    with storage.database() as db:
        db.execute(delete(RestrictedAccess).where(RestrictedAccess.user_id == users["alice"]))
    assert [turn["result"] for turn in returning_alice.get(path).json()] == [None, None]
