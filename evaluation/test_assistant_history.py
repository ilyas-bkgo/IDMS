"""Saved turns belong to their author and respect current access."""

from sqlalchemy import delete, select, update

import storage
from models import AssistantTurn, Department, Document, Dossier, DossierMember, RestrictedAccess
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
    summary, = returning_alice.get(history).json()
    assert summary["id"] == chat_id
    assert summary["title"] == query["question"]
    assert summary["last_activity"]
    assert summary["dossier_reference"] is None
    turns = returning_alice.get(path).json()
    assert [turn["mode"] for turn in turns] == ["ask", "search"]
    assert turns[0]["result"]["answer"] == first.json()["answer"]
    assert turns[1]["result"]["sources"][0]["document_id"] == docs["restricted"]

    feedback = f"{path}/turns/{first.json()['turn_id']}/feedback"
    assert peer.put(feedback, json={"rating": "down"}).status_code == 404
    assert returning_alice.put(feedback, json={"rating": "down", "reason": "missing_source"}).json() == {
        "rating": "down", "reason": "missing_source",
    }
    assert sign_in("alice").get(path).json()[0]["feedback"]["reason"] == "missing_source"
    assert returning_alice.put(feedback, json={"rating": "up", "reason": "missing_source"}).json() == {
        "rating": "up", "reason": None,
    }

    with storage.database() as db:
        db.execute(delete(RestrictedAccess).where(RestrictedAccess.user_id == users["alice"]))
    assert [turn["result"] for turn in returning_alice.get(path).json()] == [None, None]


def test_history_uses_latest_activity_and_hides_lost_dossier_references(library):
    docs, users, sign_in, _ = library
    with storage.database() as db:
        department = db.scalar(select(Department.id).where(Department.name == "Sales"))
        dossier = Dossier(reference="CNT-TEST", title="Fictional case", department_id=department,
                          created_by=users["admin"])
        db.add(dossier)
        db.flush()
        dossier_id = dossier.id
        db.add(DossierMember(dossier_id=dossier_id, user_id=users["alice"]))
        db.get(Document, docs["sales"]).dossier_id = dossier_id

    alice = sign_in("alice")
    def ask(question, **target):
        response = alice.post("/api/ask", json={"question": question, "chat_id": "new", **target})
        assert response.status_code == 200
        return response.json()["chat_id"]

    first = ask("Original title", dossier_id=dossier_id)
    second = ask("Question about a PDF", document_id=docs["sales"])
    history = "/api/assistant/chats"
    assert [chat["dossier_reference"] for chat in alice.get(history).json()] == ["CNT-TEST", "CNT-TEST"]
    response = alice.post("/api/ask", json={"question": "Follow-up", "chat_id": first, "dossier_id": dossier_id})
    assert response.status_code == 200
    recent, older = alice.get(history).json()
    assert (recent["id"], recent["title"], older["id"]) == (first, "Original title", second)
    assert recent["last_activity"] >= older["last_activity"]

    with storage.database() as db:
        db.execute(delete(DossierMember).where(DossierMember.dossier_id == dossier_id))
        db.execute(update(AssistantTurn).where(AssistantTurn.question == "Question about a PDF").values(created_at=None))
    recent, older = alice.get(history).json()
    assert recent["dossier_reference"] is None and older["dossier_reference"] is None
    assert older["last_activity"] is None
