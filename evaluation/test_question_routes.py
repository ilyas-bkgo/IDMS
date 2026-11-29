"""Metadata shortcuts answer in the question's language and use visible documents."""

import pytest
from sqlalchemy import select

import storage
from models import Department, Document, Dossier
from test_access_control import library, password_hash


@pytest.mark.parametrize(
    "pages_question,pages_answer,access_question,access_start",
    [
        ("Combien de pages contient ce PDF ?", "Ce PDF contient 1 page.",
         "Qui peut accéder à ce document ?", "Service uniquement."),
        ("كَمْ صَفْحَةً في هذا الملف؟", "عدد صفحات هذا المستند: 1.",
         "مَن يستطيع الوصول إلى هذا المستند؟", "متاح للقسم فقط."),
        ("كم عدد صفحات هذه الوثيقة؟", "عدد صفحات هذا المستند: 1.",
         "من له حق الوصول إلى هذا الملف؟", "متاح للقسم فقط."),
    ],
)
def test_metadata_questions_in_french_and_arabic(library, pages_question, pages_answer, access_question, access_start):
    docs, _, sign_in, sent = library
    employee = sign_in("alice")
    for question, expected in ((pages_question, pages_answer), (access_question, access_start)):
        reply = employee.post("/api/ask", json={"question": question, "document_id": docs["sales"]})
        assert reply.status_code == 200
        assert reply.json()["answer"].startswith(expected)
        assert reply.json()["sources"] == []
        forbidden = employee.post("/api/ask", json={"question": question, "document_id": docs["finance"]})
        assert forbidden.status_code == 404
    assert not sent


def test_arabic_confidentiality_question_uses_effective_dossier_access(library):
    docs, users, sign_in, sent = library
    with storage.database() as db:
        department_id = db.scalar(select(Department.id).where(Department.name == "Sales"))
        dossier = Dossier(reference="CNT-001", title="Dossier fictif",
                          department_id=department_id, created_by=users["admin"])
        db.add(dossier)
        db.flush()
        document = db.get(Document, docs["company"])
        document.dossier_id, document.department_id = dossier.id, department_id

    reply = sign_in("admin").post("/api/ask", json={
        "question": "ما مستوى سرية هذه الوثيقة؟", "document_id": docs["company"],
    })
    assert reply.status_code == 200
    assert reply.json()["answer"].startswith("الوصول عبر ملف القضية.")
    assert reply.json()["sources"] == []
    assert not sent
