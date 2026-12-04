"""Audit events preserve permissions and keep search and question text private."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from models import AuditLog
from storage import database
from test_access_control import library, password_hash


def test_audit_endpoint_is_admin_only_and_filters_and_paginates(library):
    _, users, sign_in, _ = library
    employee = sign_in("alice")
    assert employee.get("/api/admin/audit").status_code == 403
    assert sign_in("manager").get("/api/admin/audit").status_code == 403
    admin = sign_in("admin")

    for email in ("alice@example.invalid", "unknown@example.invalid"):
        response = admin.post("/api/login", json={"email": email, "password": "wrong"})
        assert response.status_code == 401
    response = admin.get("/api/admin/audit", params={"action": "login_failure"})
    assert response.status_code == 200
    assert [row["user_id"] for row in response.json()] == [None, users["alice"]]
    assert all(row["detail"] == "" for row in response.json())

    now = datetime.now(timezone.utc)
    params = {
        "user_id": users["alice"], "date_from": (now - timedelta(minutes=5)).isoformat(),
        "date_to": (now + timedelta(minutes=5)).isoformat(), "limit": 1,
    }
    first = admin.get("/api/admin/audit", params=params).json()
    second = admin.get("/api/admin/audit", params=params | {"offset": 1}).json()
    assert [first[0]["action"], second[0]["action"]] == ["login_failure", "login_success"]
    assert first[0]["id"] != second[0]["id"]
    assert admin.get("/api/admin/audit", params=params | {"date_from": params["date_to"], "date_to": params["date_from"]}).status_code == 422
    assert admin.get("/api/admin/audit", params={"date_from": params["date_to"]}).json() == []
    assert admin.get("/api/admin/audit", params={"date_to": params["date_from"]}).json() == []


def test_audit_records_document_dossier_and_session_actions(library, monkeypatch):
    docs, users, sign_in, _ = library
    admin, employee = sign_in("admin"), sign_in("alice")
    department = admin.post("/api/admin/departments", json={"name": "Audit fixture"}).json()
    dossier = admin.post("/api/dossiers", json={
        "reference": "AUD-001", "title": "Dossier fictif", "department_id": department["id"],
    }).json()
    dossier_id = dossier["id"]
    member_path = f'/api/dossiers/{dossier_id}/members/{users["alice"]}'
    assert admin.put(member_path).status_code == 204
    assert admin.put(member_path).status_code == 204

    monkeypatch.setattr("main.extract_passages", lambda path, **_options: (1, [], [(1, "Private passage fixture")]))
    upload = admin.post("/api/documents", params={"dossier_id": dossier_id}, files={
        "file": ("fixture.pdf", b"%PDF-1.7", "application/pdf"),
    })
    assert upload.status_code == 201
    document_id = upload.json()["id"]
    path = f"/api/documents/{document_id}"
    assert employee.get(f"{path}/pdf").status_code == 200
    question = "é" * 80 + " excluded suffix"
    for action in ("search", "ask"):
        assert employee.post(f"/api/{action}", json={"question": question, "document_id": document_id}).status_code == 200
        assert employee.post(f"/api/{action}", json={"question": question, "document_id": docs["finance"]}).status_code == 404

    assert admin.patch(f"{path}/confidentiality", json={"confidentiality": "company"}).status_code == 204
    assert admin.delete(member_path).status_code == 204
    assert admin.delete(member_path).status_code == 204
    assert employee.get(f"{path}/pdf").status_code == 404
    assert admin.delete(path).status_code == 204
    assert employee.post("/api/logout").status_code == 204

    rows = admin.get("/api/admin/audit").json()
    document_rows = {row["action"]: row for row in rows if row["document_id"] == document_id}
    assert set(document_rows) == {
        "document_upload", "pdf_open", "search", "ask", "confidentiality_change", "document_delete",
    }
    assert all(row["dossier_id"] == dossier_id for row in document_rows.values())
    for action in ("search", "ask"):
        assert document_rows[action]["detail"] == ""
        assert document_rows[action]["user_id"] == users["alice"]
        assert not any(row["action"] == action and row["document_id"] == docs["finance"] for row in rows)
    assert sum(row["action"] == "pdf_open" for row in rows) == 1
    assert all("Private passage fixture" not in row["detail"] for row in rows)
    member_rows = [row for row in rows if row["action"].startswith("dossier_member_")]
    assert [row["action"] for row in member_rows] == ["dossier_member_remove", "dossier_member_add"]
    assert all(row["dossier_id"] == dossier_id and row["user_id"] == users["admin"] for row in member_rows)
    assert any(row["action"] == "logout" and row["user_id"] == users["alice"] for row in rows)
    with database() as db:
        stored = db.execute(
            select(AuditLog.action, AuditLog.detail)
            .where(AuditLog.document_id == document_id, AuditLog.action.in_(("search", "ask")))
        ).all()
    assert dict(stored) == {"search": "", "ask": ""}


def test_admin_audit_hides_legacy_query_text(library):
    _, users, sign_in, _ = library
    admin = sign_in("admin")
    private_text = "Fictional legacy query"
    with database() as db:
        for action in ("search", "ask"):
            db.add(AuditLog(action=action, user_id=users["alice"], detail=private_text))

    for action in ("search", "ask"):
        response = admin.get("/api/admin/audit", params={"action": action})
        assert response.status_code == 200
        assert private_text not in response.text
        assert [row["detail"] for row in response.json()] == [""]
