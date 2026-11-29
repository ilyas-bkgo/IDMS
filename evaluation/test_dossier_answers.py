"""Dossier counts come from authorized assignments without calling Ollama."""

from sqlalchemy import select

import storage
from models import Department, Document, Dossier, DossierMember, User
from test_access_control import library, password_hash


def test_assignment_count_respects_roster_scope_and_counts_unique_active_employees(library):
    _, users, sign_in, sent = library
    with storage.database() as db:
        departments = dict(db.execute(select(Department.name, Department.id)).all())
        db.get(User, users["peer"]).is_active = False
        for reference, department, names in (
            ("TEST-1", "Sales", ("alice", "peer", "manager")),
            ("TEST-2", "Sales", ("alice",)),
            ("TEST-3", "Finance", ("bob",)),
        ):
            dossier = Dossier(reference=reference, title="Dossier fictif",
                              department_id=departments[department], created_by=users["admin"])
            db.add(dossier)
            db.flush()
            db.add_all(DossierMember(dossier_id=dossier.id, user_id=users[name]) for name in names)

    french = "combien d employe en un dossier affecter a eux pour le moment?"
    english = "How many employees are assigned to at least one dossier?"
    for role, question, expected in (
        ("admin", french, "Employés actifs affectés à au moins un dossier du cabinet : 2."),
        ("manager", english, "Active employees assigned to at least one dossier you manage: 1."),
        ("alice", french, "Le comptage des affectations est réservé aux personnes qui gèrent les dossiers."),
    ):
        response = sign_in(role).post("/api/ask", json={"question": question})
        assert response.status_code == 200
        assert response.json() == {"answer": expected, "sources": []}
    assert not sent


def test_dossier_questions_share_the_workspace_access_rules(library):
    docs, users, sign_in, sent = library
    with storage.database() as db:
        department_id = db.scalar(select(Department.id).where(Department.name == "Sales"))
        for reference, member, pdf in (("CNT-001", "alice", "sales"), ("CNT-002", "peer", "restricted")):
            dossier = Dossier(reference=reference, title="Dossier fictif",
                              department_id=department_id, created_by=users["admin"])
            db.add(dossier)
            db.flush()
            db.add(DossierMember(dossier_id=dossier.id, user_id=users[member]))
            db.get(Document, docs[pdf]).dossier_id = dossier.id

    employee = sign_in("alice")
    admin = sign_in("admin")

    def ask(client, question):
        response = client.post("/api/ask", json={"question": question})
        assert response.status_code == 200
        assert response.json()["sources"] == []
        return response.json()["answer"]

    assert ask(employee, "Quels dossiers puis-je consulter ?") == "• CNT-001 — Dossier fictif"
    assert ask(employee, "Combien de documents contient le dossier CNT-001 ?") == "Documents accessibles dans CNT-001 : 1."
    assert ask(employee, "Combien de documents contient le dossier CNT-002 ?") == ask(
        employee, "Combien de documents contient le dossier CNT-999 ?",
    )
    assert ask(admin, "Qui est affecté au dossier CNT-001 ?") == "alice"
    assert ask(admin, "a qui j ai affecter CNT-001") == "alice"
    assert ask(admin, "À qui j’ai affecté le dossier CNT-001 ?") == "alice"
    assert "réservée" in ask(employee, "Qui est affecté au dossier CNT-001 ?")
    assert not sent


def test_dossier_pdf_access_answer_and_named_sharing_follow_dossier_rules(library):
    docs, users, sign_in, _ = library
    with storage.database() as db:
        department_id = db.scalar(select(Department.id).where(Department.name == "Sales"))
        dossier = Dossier(reference="CNT-001", title="Dossier fictif",
                          department_id=department_id, created_by=users["admin"])
        db.add(dossier)
        db.flush()
        for label in ("company", "restricted"):
            document = db.get(Document, docs[label])
            document.dossier_id = dossier.id
            document.department_id = department_id
    admin = sign_in("admin")
    result = admin.post("/api/ask", json={
        "question": "Who can open this PDF?", "document_id": docs["company"],
    })
    assert result.status_code == 200
    assert result.json()["answer"].startswith("Dossier access.")
    sharing = f'/api/admin/documents/{docs["restricted"]}/access'
    assert admin.get(sharing).status_code == 409
    assert admin.put(f'{sharing}/{users["alice"]}').status_code == 409
