"""Dossier counts come from authorized assignments without calling Ollama."""

from sqlalchemy import select

import storage
from models import Department, Dossier, DossierMember, User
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
