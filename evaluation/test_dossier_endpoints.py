"""Dossier management permissions and document upload."""

from sqlalchemy import select

from models import Department, Document
import storage
from storage import database
from test_access_control import library, password_hash


def test_admin_and_manager_can_manage_dossiers_in_their_scope(library, monkeypatch):
    docs, user_ids, sign_in, _ = library
    admin, manager, employee = sign_in("admin"), sign_in("manager"), sign_in("alice")
    with database() as db:
        sales, finance = [db.scalar(select(Department.id).where(Department.name == name))
                          for name in ("Sales", "Finance")]

    def create(client, department_id, reference):
        return client.post("/api/dossiers", json={
            "department_id": department_id, "reference": reference, "title": "Fictional dossier",
        })

    assert create(employee, sales, "E").status_code == 403
    assert create(manager, finance, "M").status_code == 403
    own = create(manager, sales, "CASE-SALES")
    other = create(admin, finance, "CASE-FINANCE")
    assert own.status_code == other.status_code == 201
    assert own.json()["created_by"] == user_ids["manager"]
    assert other.json()["created_by"] == user_ids["admin"]
    own_id, other_id = own.json()["id"], other.json()["id"]
    own_member = f"/api/dossiers/{own_id}/members/{user_ids['alice']}"
    other_member = f"/api/dossiers/{other_id}/members/{user_ids['alice']}"
    assert employee.put(own_member).status_code == 404
    assert manager.put(other_member).status_code == manager.delete(other_member).status_code == 404
    for client, path in ((manager, own_member), (admin, other_member)):
        assert client.put(path).status_code == client.put(path).status_code == 204

    monkeypatch.setattr("main.extract_passages", lambda path, **_options: (1, [], [(1, "Fictional evidence")]))
    pdf = (storage.FILES / f"{docs['sales']}.pdf").read_bytes()

    def upload(client, dossier_id, **parameters):
        return client.post("/api/documents", params={"dossier_id": dossier_id, **parameters},
                           files={"file": ("fixture.pdf", pdf, "application/pdf")})

    assert upload(employee, own_id).status_code == 404
    assert upload(manager, other_id).status_code == 404
    assert upload(manager, own_id, department_id=finance).status_code == 422
    for client, dossier_id, department_id, path in (
        (manager, own_id, sales, own_member), (admin, other_id, finance, other_member),
    ):
        result = upload(client, dossier_id)
        assert result.status_code == 201, result.text
        document_id = result.json()["id"]
        with database() as db:
            document = db.get(Document, document_id)
            assert (document.dossier_id, document.department_id) == (dossier_id, department_id)
        pdf_url = f"/api/documents/{document_id}/pdf"
        assert employee.get(pdf_url).status_code == 200
        assert client.delete(path).status_code == client.delete(path).status_code == 204
        assert employee.get(pdf_url).status_code == 404


def test_dossier_picker_and_roster_respect_role_and_department(library):
    _, user_ids, sign_in, _ = library
    admin, manager, alice, bob = (sign_in(name) for name in ("admin", "manager", "alice", "bob"))
    with database() as db:
        sales, finance = [db.scalar(select(Department.id).where(Department.name == name))
                          for name in ("Sales", "Finance")]

    def create(reference, department_id):
        result = admin.post("/api/dossiers", json={
            "reference": reference, "title": "Dossier fictif", "department_id": department_id,
        })
        assert result.status_code == 201
        return result.json()["id"]

    first, second = create("CNT-001", sales), create("CNT-002", finance)
    assert admin.put(f"/api/dossiers/{first}/members/{user_ids['alice']}").status_code == 204
    for actor, expected in ((admin, {first, second}), (manager, {first}), (alice, {first}), (bob, set())):
        response = actor.get("/api/dossiers")
        assert response.status_code == 200
        assert {row["id"] for row in response.json()} == expected
        assert all(row["can_manage"] == (actor in (manager, admin)) for row in response.json())
    assert alice.get(f"/api/dossiers/{first}/people").status_code == 404
    assert manager.get(f"/api/dossiers/{second}/people").status_code == 404
    roster = manager.get(f"/api/dossiers/{first}/people")
    assert roster.status_code == 200
    assert {row["id"] for row in roster.json()} == {user_ids[name] for name in ("alice", "peer", "manager")}
    assert [row["id"] for row in roster.json() if row["is_member"]] == [user_ids["alice"]]



def test_case_workspace_metadata_scope_and_document_actions(library, monkeypatch):
    _, users, sign_in, sent = library
    admin, manager, alice, bob = (sign_in(name) for name in ("admin", "manager", "alice", "bob"))
    with database() as db:
        sales = db.scalar(select(Department.id).where(Department.name == "Sales"))
    case = admin.post("/api/dossiers", json={
        "department_id": sales, "reference": "2026/042", "title": "Fictional dossier",
    }).json()
    dossier_id = case["id"]
    path = f"/api/dossiers/{dossier_id}"
    assert case["status"] == "open"
    assert manager.put(f"{path}/members/{users['bob']}").status_code == 404
    assert manager.put(f"{path}/members/{users['alice']}").status_code == 204
    assert alice.patch(f"{path}/status", json={"status": "closed"}).status_code == 404
    assert manager.patch(f"{path}/status", json={"status": "closed"}).status_code == 204

    monkeypatch.setattr("main.extract_passages", lambda file, **_options: (1, [], [(1, "Dossier-only evidence")]))
    pdf = b"%PDF-synthetic"
    result = manager.post("/api/documents", params={"dossier_id": dossier_id},
                          files={"file": ("example.pdf", pdf, "application/pdf")})
    assert result.status_code == 201
    doc_id = result.json()["id"]
    doc_url = f"/api/documents/{doc_id}"
    alice_doc = next(doc for doc in alice.get("/api/documents").json() if doc["id"] == doc_id)
    assert alice_doc["size_bytes"] == len(pdf)
    assert alice_doc["uploader"] == "manager"
    assert alice_doc["created_at"]
    for client, expected in ((manager, 0), (alice, 1)):
        summary, = client.get("/api/dossiers").json()
        assert summary["status"] == "closed"
        assert summary["document_count"] == expected
        assert summary["last_activity"] >= summary["created_at"]
    assert alice.get(f"{doc_url}/pdf?download=true").headers["content-disposition"].startswith("attachment")
    assert bob.get(f"{doc_url}/pdf?download=true").status_code == 404
    assert alice.post(f"{doc_url}/reprocess", params={"ocr_language": "ara"}).status_code == 403
    assert manager.post(f"{doc_url}/reprocess", params={"ocr_language": "ara"}).status_code == 404
    assert admin.post(f"{doc_url}/reprocess", params={"ocr_language": "unknown"}).status_code == 422
    ocr_requests = []

    def reextract(file, *, ocr_language):
        ocr_requests.append(ocr_language)
        return 1, [1], [(1, "Dossier-only evidence")]

    monkeypatch.setattr("main.extract_passages", reextract)
    assert admin.post(f"{doc_url}/reprocess", params={"ocr_language": "ara"}).status_code == 202
    assert ocr_requests == ["ara"]
    assert bob.post("/api/ask", json={"question": "Show evidence", "dossier_id": dossier_id}).status_code == 404
    answer = alice.post("/api/ask", json={"question": "Show evidence", "dossier_id": dossier_id})
    assert answer.status_code == 200
    assert sent["evidence"][-1] == ["Dossier-only evidence"]
    assert [source["document_id"] for source in answer.json()["sources"]] == [doc_id]


def test_original_pdf_is_not_cached_inline_downloaded_or_partial(library):
    docs, _, sign_in, _ = library
    alice = sign_in("alice")
    original = f"/api/documents/{docs['sales']}/pdf"

    for url, disposition in ((original, "inline"), (f"{original}?download=true", "attachment")):
        result = alice.get(url)
        assert result.status_code == 200
        assert result.headers["content-disposition"].startswith(disposition)
        assert result.headers["cache-control"] == "private, no-store"

    partial = alice.get(original, headers={"Range": "bytes=0-4"})
    assert partial.status_code == 206
    assert partial.content == b"%PDF-"
    assert partial.headers["cache-control"] == "private, no-store"


def test_inline_pdf_preview_checks_document_visibility_and_page(library):
    docs, _, sign_in, _ = library
    alice = sign_in("alice")
    visible = f"/api/documents/{docs['sales']}/preview"
    hidden = f"/api/documents/{docs['finance']}/preview"
    result = alice.get(f"{visible}/1")
    assert result.status_code == 200
    assert result.headers["content-type"] == "image/png"
    assert result.headers["cache-control"] == "private, no-store"
    assert result.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert alice.get(f"{visible}/2").status_code == 404
    assert alice.get(f"{hidden}/1").status_code == 404
