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

    monkeypatch.setattr("main.extract_passages", lambda path: (1, [], [(1, "Fictional evidence")]))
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
