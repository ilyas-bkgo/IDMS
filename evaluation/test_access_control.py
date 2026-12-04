"""HTTP authorization checks against real PostgreSQL, with no Ollama calls."""

import json
from collections import defaultdict
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import create_engine, update

import ollama_client
import storage
from auth import SESSION_COOKIE, CurrentUser, hash_password, token_hash
from main import app
from models import Department, Document, RestrictedAccess, Session, User, UserDepartment
from temporary_database import temporary_database

PASSWORD = "test-only-password"
QUERY_VECTOR = [1.0] + [0.0] * 767
OTHER_VECTOR = [0.0, 1.0] + [0.0] * 766


@pytest.fixture(scope="module")
def password_hash():
    return hash_password(PASSWORD)


@pytest.fixture
def library(monkeypatch, tmp_path, password_hash):
    with temporary_database() as url:
        engine = create_engine(url)
        try:
            monkeypatch.setattr(storage, "get_engine", lambda: engine)
            monkeypatch.setattr(storage, "FILES", tmp_path / "pdfs")
            storage.initialize()
            with storage.database() as db:
                sales, finance = Department(name="Sales"), Department(name="Finance")
                db.add_all((sales, finance))
                users = {
                    name: User(email=f"{name}@example.invalid", name=name,
                               role=role, password_hash=password_hash)
                    for name, role in (("admin", "admin"), ("alice", "employee"),
                                       ("peer", "employee"), ("bob", "employee"), ("manager", "manager"))
                }
                db.add_all(users.values())
                db.flush()
                sales_id, finance_id = sales.id, finance.id
                for name, department in (("alice", sales), ("peer", sales),
                                          ("manager", sales), ("bob", finance)):
                    db.add(UserDepartment(user_id=users[name].id, department_id=department.id))
                actor = CurrentUser.model_validate(users["admin"], from_attributes=True)
                user_ids = {name: user.id for name, user in users.items()}

            docs = {}
            for name, department_id, level in (
                ("company", None, "company"),
                ("sales", sales_id, "department"),
                ("finance", finance_id, "department"),
                ("restricted", sales_id, "restricted"),
            ):
                document_id = docs[name] = uuid4().hex
                # Finance is deliberately closer to the query than every allowed passage.
                vector = QUERY_VECTOR if name == "finance" else OTHER_VECTOR
                storage.create_document(
                    document_id, f"{name}.pdf",
                    user=actor, department_id=department_id, confidentiality=level,
                )
                storage.finish_indexing(document_id, 1, [], [(1, f"{name} evidence")], [vector])
                writer = PdfWriter()
                writer.add_blank_page(width=612, height=792)
                writer.write(storage.FILES / f"{document_id}.pdf")
            with storage.database() as db:
                db.add(RestrictedAccess(document_id=docs["restricted"], user_id=user_ids["alice"]))

            sent = defaultdict(list)

            def fake_embed(texts):
                sent["embedding"].extend(texts)
                return [QUERY_VECTOR for _ in texts]

            def fake_ollama(endpoint, payload):
                assert endpoint == "chat", "The tests use fake embeddings and Q&A."
                if "intent" in payload["format"]["properties"]:
                    return {"message": {"content": '{"intent":"other","language":"en"}'}}
                evidence = json.loads(payload["messages"][-1]["content"])["passages"]
                sent["evidence"].append([passage["text"] for passage in evidence])
                return {"message": {"content": json.dumps({
                    "answer": "Answer from the supplied evidence.",
                    "citations": [{"id": passage["id"], "quote": passage["text"]} for passage in evidence],
                })}}

            monkeypatch.setattr(ollama_client, "embed", fake_embed)
            monkeypatch.setattr(ollama_client, "request", fake_ollama)

            with ExitStack() as stack:
                def sign_in(name):
                    client = stack.enter_context(TestClient(app))
                    result = client.post("/api/login", json={
                        "email": f"{name}@example.invalid", "password": PASSWORD,
                    })
                    assert result.status_code == 200, result.text
                    return client

                yield docs, user_ids, sign_in, sent
        finally:
            engine.dispose()


def test_finance_document_is_absent_from_sales_list_and_search(library):
    docs, _, sign_in, _ = library
    alice = sign_in("alice")
    permitted = {docs[key] for key in ("company", "sales", "restricted")}
    assert {row["id"] for row in alice.get("/api/documents").json()} == permitted

    result = alice.post("/api/search", json={"question": "Find relevant evidence"})
    assert result.status_code == 200
    assert {row["document_id"] for row in result.json()["sources"]} == permitted


def test_library_wide_answer_filters_out_the_best_forbidden_match(library):
    docs, _, sign_in, sent = library
    query = {"question": "Find relevant evidence"}
    admin = sign_in("admin")
    top = admin.post("/api/search", json=query).json()["sources"][0]
    assert top["document_id"] == docs["finance"] and top["score"] == 1.0

    alice = sign_in("alice")
    result = alice.post("/api/ask", json=query)
    assert result.status_code == 200
    assert {row["document_id"] for row in result.json()["sources"]} == {
        docs[key] for key in ("company", "sales", "restricted")
    }
    assert len(sent["evidence"]) == 1
    assert set(sent["evidence"][0]) == {"company evidence", "sales evidence", "restricted evidence"}


def test_only_named_users_and_admin_can_read_a_restricted_document(library):
    docs, _, sign_in, _ = library
    target = docs["restricted"]
    for name, expected in (("alice", 200), ("admin", 200), ("peer", 404), ("manager", 404), ("bob", 404)):
        client = sign_in(name)
        listed = {row["id"] for row in client.get("/api/documents").json()}
        assert (target in listed) == (expected == 200)
        assert client.get(f"/api/documents/{target}/pdf").status_code == expected


@pytest.mark.parametrize("reason", ["disabled", "expired"])
def test_invalid_session_is_rejected(library, reason):
    _, user_ids, sign_in, _ = library
    alice = sign_in("alice")
    with storage.database() as db:
        if reason == "disabled":
            db.execute(update(User).where(User.id == user_ids["alice"]).values(is_active=False))
        else:
            digest = token_hash(alice.cookies[SESSION_COOKIE])
            db.execute(update(Session).where(Session.token_hash == digest).values(
                expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            ))
    assert alice.get("/api/me").status_code == 401
    assert alice.get("/api/documents").status_code == 401
    if reason == "disabled":
        assert alice.post("/api/login", json={"email": "alice@example.invalid",
                                             "password": PASSWORD}).status_code == 401


def test_overview_counts_depend_on_visible_documents(library):
    docs, _, sign_in, sent = library
    for name, expected in (("alice", {"company", "sales", "restricted"}),
                           ("bob", {"company", "finance"})):
        client = sign_in(name)
        sent["evidence"].clear()
        overview = client.post("/api/ask", json={
            "question": "How many documents are in the system and what are they about?",
        })
        assert overview.status_code == 200
        assert overview.json()["answer"].startswith(f"There are {len(expected)} indexed documents")
        assert {row["document_id"] for row in overview.json()["sources"]} == {docs[key] for key in expected}
        assert {text for batch in sent["evidence"] for text in batch} == {f"{key} evidence" for key in expected}


def test_hidden_document_ids_are_indistinguishable_from_missing_ids(library):
    docs, _, sign_in, sent = library
    alice = sign_in("alice")

    def responses(identifier):
        return [
            alice.get(f"/api/documents/{identifier}/pdf"),
            alice.delete(f"/api/documents/{identifier}"),
            alice.patch(f"/api/documents/{identifier}/confidentiality", json={"confidentiality": "company"}),
            alice.post("/api/search", json={"document_id": identifier, "question": "Find evidence"}),
            *(alice.post("/api/ask", json={"document_id": identifier, "question": question})
              for question in ("Find evidence", "How many pages are in this PDF?",
                               "How many questions are in this PDF?", "What is this PDF about and how many questions?")),
        ]

    for hidden, missing in zip(responses(docs["finance"]), responses(uuid4().hex), strict=True):
        assert hidden.status_code == missing.status_code == 404
        assert hidden.json() == missing.json()

    assert not sent["embedding"] and not sent["evidence"]
    # The allowed short-document path does send evidence for that PDF alone.
    response = alice.post("/api/ask", json={"document_id": docs["sales"], "question": "Find evidence"})
    assert response.status_code == 200
    assert sent["evidence"] == [["sales evidence"]]


def upload_to_same_department(client, document_id):
    with storage.database() as db:
        department_id = db.get(Document, document_id).department_id
    pdf = (storage.FILES / f"{document_id}.pdf").read_bytes()
    return client.post(
        "/api/documents",
        params={"department_id": department_id, "confidentiality": "department"},
        files={"file": ("new.pdf", pdf, "application/pdf")},
    )


def test_employee_cannot_upload_delete_or_change_confidentiality_for_visible_document(library):
    docs, _, sign_in, _ = library
    employee = sign_in("alice")
    document_id = docs["sales"]
    path = f"/api/documents/{document_id}"
    assert employee.get(f"{path}/pdf").status_code == 200

    assert upload_to_same_department(employee, document_id).status_code == 403
    assert employee.delete(path).status_code == 403
    assert employee.patch(f"{path}/confidentiality", json={"confidentiality": "company"}).status_code == 403
    with storage.database() as db:
        assert db.get(Document, document_id).confidentiality == "department"


def test_manager_cannot_upload_delete_or_change_confidentiality_in_another_department(library):
    docs, _, sign_in, _ = library
    manager = sign_in("manager")
    document_id = docs["finance"]
    path = f"/api/documents/{document_id}"

    assert upload_to_same_department(manager, document_id).status_code == 403
    assert manager.delete(path).status_code == 404
    assert manager.patch(f"{path}/confidentiality", json={"confidentiality": "company"}).status_code == 404

    # Company-wide visibility still doesn't give this manager write access in Finance.
    with storage.database() as db:
        db.get(Document, document_id).confidentiality = "company"
    assert manager.get(f"{path}/pdf").status_code == 200
    assert manager.delete(path).status_code == 403
    assert manager.patch(f"{path}/confidentiality", json={"confidentiality": "restricted"}).status_code == 403


def test_manager_can_upload_delete_and_change_confidentiality_in_own_department(library, monkeypatch):
    docs, _, sign_in, _ = library
    manager = sign_in("manager")
    monkeypatch.setattr("main.extract_passages", lambda path, **_options: (1, [], [(1, "Uploaded evidence")]))

    upload = upload_to_same_department(manager, docs["sales"])
    assert upload.status_code == 201
    document_id = upload.json()["id"]
    path = f"/api/documents/{document_id}"
    assert manager.patch(f"{path}/confidentiality", json={"confidentiality": "company"}).status_code == 204
    with storage.database() as db:
        assert db.get(Document, document_id).confidentiality == "company"

    assert manager.delete(path).status_code == 204
    assert manager.get(f"{path}/pdf").status_code == 404
    assert not (storage.FILES / f"{document_id}.pdf").exists()


def test_admin_can_grant_and_revoke_restricted_document_access(library):
    docs, user_ids, sign_in, sent = library
    admin, employee = sign_in("admin"), sign_in("peer")
    document_id = docs["restricted"]
    access = f"/api/admin/documents/{document_id}/access"
    grant = f"{access}/{user_ids['peer']}"
    pdf = f"/api/documents/{document_id}/pdf"
    scoped_query = {"question": "Find evidence", "document_id": document_id}

    def visible():
        listed = employee.get("/api/documents").json()
        ranked = employee.post("/api/search", json={"question": "Find evidence"}).json()["sources"]
        return (
            document_id in {row["id"] for row in listed},
            document_id in {row["document_id"] for row in ranked},
        )

    assert employee.get(access).status_code == 403
    assert employee.put(grant).status_code == 403
    assert employee.delete(grant).status_code == 403
    assert admin.put(f"/api/admin/documents/{docs['company']}/access/{user_ids['peer']}").status_code == 409
    assert visible() == (False, False)
    assert employee.get(pdf).status_code == 404
    assert employee.post("/api/ask", json=scoped_query).status_code == 404
    assert not sent["evidence"]

    assert admin.put(grant).status_code == 204
    assert admin.put(grant).status_code == 204
    assert {row["id"] for row in admin.get(access).json()} == {user_ids["alice"], user_ids["peer"]}
    assert visible() == (True, True)
    assert employee.get(pdf).status_code == 200
    answer = employee.post("/api/ask", json=scoped_query)
    assert answer.status_code == 200
    assert [row["document_id"] for row in answer.json()["sources"]] == [document_id]
    assert sent["evidence"] == [["restricted evidence"]]

    assert admin.delete(grant).status_code == 204
    assert [row["id"] for row in admin.get(access).json()] == [user_ids["alice"]]
    assert visible() == (False, False)
    assert employee.get(pdf).status_code == 404
    assert employee.post("/api/ask", json=scoped_query).status_code == 404
    assert sent["evidence"] == [["restricted evidence"]]


def test_confidentiality_question_uses_visible_document_metadata(library):
    docs, _, sign_in, sent = library
    employee = sign_in("alice")
    question = "is this document accessible to the whole company or department or restricted"

    for name, label in (("company", "Company-wide"), ("sales", "Department only"), ("restricted", "Restricted")):
        response = employee.post("/api/ask", json={"question": question, "document_id": docs[name]})
        assert response.status_code == 200
        assert response.json()["answer"].startswith(label)
        assert response.json()["sources"] == []

    forbidden = employee.post("/api/ask", json={"question": question, "document_id": docs["finance"]})
    assert forbidden.status_code == 404
    assert not sent["embedding"] and not sent["evidence"]
