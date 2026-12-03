"""Two users in the same department must get separate dossier evidence."""

import json

from sqlalchemy import select

import ollama_client
import storage
from models import Department, Document, Dossier, DossierMember
from test_access_control import library, password_hash


def test_dossiers_isolate_list_search_ask_pdf_and_model_evidence(library):
    docs, user_ids, sign_in, sent = library
    # The two employees share a department. Only dossier membership
    # distinguishes what they can see.
    assignments = {"alice": ("company", "sales"), "peer": ("finance", "restricted")}
    with storage.database() as db:
        department_id = db.scalar(select(Department.id).where(Department.name == "Sales"))
        for name, labels in assignments.items():
            dossier = Dossier(reference=f"TEST-{name}", title="Dossier fictif",
                              department_id=department_id, created_by=user_ids["admin"])
            db.add(dossier)
            db.flush()
            db.add(DossierMember(dossier_id=dossier.id, user_id=user_ids[name]))
            for label in labels:
                document = db.get(Document, docs[label])
                document.dossier_id = dossier.id
                document.department_id = department_id

    # The fixture's Finance passage is the best match for the fake query.
    # Alice must never receive it, even though it would rank first for an admin.
    question = {"question": "Find relevant evidence"}
    admin = sign_in("admin")
    assert admin.post("/api/search", json=question).json()["sources"][0]["document_id"] == docs["finance"]

    for name, labels in assignments.items():
        client = sign_in(name)
        permitted = {docs[label] for label in labels}
        forbidden = set(docs.values()) - permitted

        listing = client.get("/api/documents")
        assert listing.status_code == 200
        assert {row["id"] for row in listing.json()} == permitted

        ranked = client.post("/api/search", json=question)
        assert ranked.status_code == 200
        assert {row["document_id"] for row in ranked.json()["sources"]} == permitted

        sent["evidence"].clear()
        answer = client.post("/api/ask", json=question)
        assert answer.status_code == 200
        assert {row["document_id"] for row in answer.json()["sources"]} == permitted
        assert len(sent["evidence"]) == 1
        assert set(sent["evidence"][0]) == {f"{label} evidence" for label in labels}

        for label in labels:
            document_id = docs[label]
            assert client.get(f"/api/documents/{document_id}/pdf").status_code == 200
            scoped = client.post("/api/ask", json=question | {"document_id": document_id})
            assert scoped.status_code == 200
            assert [row["document_id"] for row in scoped.json()["sources"]] == [document_id]
            assert sent["evidence"][-1] == [f"{label} evidence"]

        sent["evidence"].clear()
        for document_id in forbidden:
            assert client.get(f"/api/documents/{document_id}/pdf").status_code == 404
            for endpoint in ("search", "ask"):
                response = client.post(f"/api/{endpoint}", json=question | {"document_id": document_id})
                assert response.status_code == 404
        assert not sent["evidence"]


def test_unverified_answer_fallback_respects_dossier_membership(library, monkeypatch):
    docs, user_ids, sign_in, _ = library
    with storage.database() as db:
        department_id = db.scalar(select(Department.id).where(Department.name == "Sales"))
        dossier = Dossier(reference="TEST-FALLBACK", title="Dossier fictif",
                          department_id=department_id, created_by=user_ids["admin"])
        db.add(dossier)
        db.flush()
        dossier_id = dossier.id
        db.add(DossierMember(dossier_id=dossier_id, user_id=user_ids["peer"]))
        document = db.get(Document, docs["finance"])
        document.dossier_id = dossier_id
        document.department_id = department_id

    model_result = {"answer": "Invented", "citations": [{"id": 1, "quote": "Invented quotation"}]}
    monkeypatch.setattr(ollama_client, "request", lambda endpoint, payload: {
        "message": {"content": json.dumps(model_result)},
    })

    question = {"question": "Find relevant evidence"}
    alice = sign_in("alice")
    permitted = alice.post("/api/search", json=question).json()["sources"]
    assert permitted and docs["finance"] not in {source["document_id"] for source in permitted}
    answer = alice.post("/api/ask", json=question)
    assert answer.status_code == 200
    assert answer.json() == {"answer": None, "sources": [], "fallback_passages": permitted}

    document_question = question | {"document_id": docs["company"]}
    scoped = alice.post("/api/ask", json=document_question)
    assert scoped.status_code == 200
    assert scoped.json()["fallback_passages"] == alice.post("/api/search", json=document_question).json()["sources"]
    assert scoped.json()["fallback_passages"]

    dossier_question = question | {"dossier_id": dossier_id}
    assert alice.post("/api/ask", json=dossier_question).status_code == 404
    assert alice.post("/api/ask", json=question | {"document_id": docs["finance"]}).status_code == 404
    peer = sign_in("peer")
    scoped = peer.post("/api/ask", json=dossier_question)
    assert scoped.status_code == 200
    assert [source["document_id"] for source in scoped.json()["fallback_passages"]] == [docs["finance"]]

    model_result.update(answer="", citations=[])
    unsupported = alice.post("/api/ask", json={"question": "Quelle est la masse de Neptune ?"})
    assert unsupported.status_code == 200
    assert unsupported.json() == {"answer": None, "sources": []}
