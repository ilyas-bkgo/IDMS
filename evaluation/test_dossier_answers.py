"""Dossier counts come from authorized assignments without calling Ollama."""

import os

from sqlalchemy import select

import library_overview
import ollama_client
import storage
from models import AuditLog, Department, Document, Dossier, DossierMember, User
from test_access_control import library, password_hash

LIVE_OLLAMA_REQUEST = ollama_client.request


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
    assert ask(employee, "est ce que je suis affecter a un dossier pour travailler ?") == (
        "Vos dossiers affectés\n• CNT-001 — Dossier fictif"
    )
    assert ask(employee, "Which cases am I assigned to?") == (
        "Your dossier assignments\n• CNT-001 — Dossier fictif"
    )
    assert ask(employee, "ما هي الملفات المسندة إليّ؟") == (
        "الملفات المسندة إليك\n• CNT-001 — Dossier fictif"
    )
    assert ask(admin, "Am I assigned to any dossiers?") == "You have no dossier assignments."
    records = employee.post("/api/ask", json={"question": "Which cases am I assigned to?"}).json()
    assert records["history_title"] == "My dossiers"
    dossier, = records["dossiers"]
    assert dossier["reference"] == "CNT-001" and dossier["status"] == "open"
    assert records["sources"] == []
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


def test_flexible_personal_work_questions(library, monkeypatch):
    docs, users, sign_in, _ = library
    with storage.database() as db:
        department_id = db.scalar(select(Department.id).where(Department.name == "Sales"))
        for reference, member in (("WORK-1", "alice"), ("WORK-2", "peer")):
            dossier = Dossier(reference=reference, title="Dossier fictif",
                              department_id=department_id, created_by=users["admin"])
            db.add(dossier)
            db.flush()
            db.add(DossierMember(dossier_id=dossier.id, user_id=users[member]))
            db.add(AuditLog(action="dossier_member_add", dossier_id=dossier.id,
                            detail=f"member_id={users[member]}"))
            if member == "alice":
                db.get(Document, docs["sales"]).dossier_id = dossier.id

    examples = {
        "did i have anything affected today for me to work on": (
            "today", "en", "Dossiers assigned to you today: 1.",
        ),
        "combien de dosiers jai à traiter ?": (
            "count", "fr", "Dossiers auxquels vous êtes affecté : 1.",
        ),
        "شنو تعيّن ليا اليوم؟": (
            "today", "ar", "عدد الملفات المسندة إليك اليوم: 1.",
        ),
        "شحال من دوصي عندي؟": (
            "count", "ar", "عدد الملفات المسندة إليك: 1.",
        ),
        "كم عدد الوثائق التي علي العمل عليها؟": (
            "documents", "ar", "عدد الوثائق المتاحة لك في ملفاتك المفتوحة: 1.",
        ),
    }
    if os.getenv("IDMS_TEST_LIVE_OLLAMA"):
        monkeypatch.setattr(ollama_client, "request", LIVE_OLLAMA_REQUEST)
    else:
        monkeypatch.setattr(library_overview, "_classify_personal_work", lambda question: examples[question][:2])

    client = sign_in("alice")
    for question, (_, _, expected) in examples.items():
        response = client.post("/api/ask", json={"question": question})
        assert response.status_code == 200, question
        result = response.json()
        answer = result["answer"] or ""
        assert answer.startswith(expected), (question, result)
        assert "WORK-2" not in answer
        assert result["sources"] == []


def test_greetings_and_period_briefs_use_the_signed_in_users_work(library, monkeypatch):
    from datetime import datetime, timezone

    class Monday(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 30, 12, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(library_overview, "datetime", Monday)
    docs, users, sign_in, sent = library
    with storage.database() as db:
        department = db.scalar(select(Department.id).where(Department.name == "Sales"))
        for reference, day, member in (("MONDAY", 30, "alice"), ("SUNDAY", 29, "alice"), ("OTHER", 29, "peer")):
            created = datetime(2026, 11, day, 12, tzinfo=timezone.utc)
            dossier = Dossier(reference=reference, title="Dossier fictif", department_id=department,
                              created_by=users["admin"])
            db.add(dossier)
            db.flush()
            db.add(DossierMember(dossier_id=dossier.id, user_id=users[member]))
            db.add(AuditLog(action="dossier_member_add", dossier_id=dossier.id, created_at=created,
                            detail=f"member_id={users[member]}"))
            if reference == "SUNDAY":
                doc = db.get(Document, docs["sales"])
                doc.dossier_id = dossier.id
                doc.created_at = created

    client = sign_in("alice")
    for question, opening in (("salut , cava", "Bonjour !"), ("yeah i am good what about you", "I’m doing well"),
                              ("السلام عليكم", "أهلًا!")):
        result = client.post("/api/ask", json={"question": question, "chat_id": "new"}).json()
        assert result["answer"].startswith(opening)
        assert result["sources"] == []

    examples = {
        "Give me a quick summary of my work today.": ("today", "en", "MONDAY", "SUNDAY", 0),
        "Faites-moi un point sur mes affectations du week-end.": ("weekend", "fr", "SUNDAY", "MONDAY", 1),
        "أعطني موجزًا عن الملفات المسندة إليّ في عطلة نهاية الأسبوع.": ("weekend", "ar", "SUNDAY", "MONDAY", 1),
    }
    if os.getenv("IDMS_TEST_LIVE_OLLAMA"):
        monkeypatch.setattr(ollama_client, "request", LIVE_OLLAMA_REQUEST)
    else:
        monkeypatch.setattr(library_overview, "_classify_personal_work", lambda question: examples[question][:2])
    for question, (_, _, included, excluded, uploads) in examples.items():
        result = client.post("/api/ask", json={"question": question}).json()
        answer = result["answer"] or ""
        assert included in answer and excluded not in answer and "OTHER" not in answer, (question, result)
        assert answer.endswith(f"{uploads}."), (question, result)
        assert result["sources"] == []
    assert not sent
