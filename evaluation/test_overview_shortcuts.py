"""Check which questions may bypass document retrieval."""

from types import SimpleNamespace

import pytest

import library_overview
from dossiers import CreateDossier

USER = SimpleNamespace(role="employee")


@pytest.mark.parametrize("question", [
    "Combien de documents parlent de fiscalité ?",
    "How many documents mention tax?",
    "How many documents summarize this year's filings?",
])
def test_topic_counts_are_not_library_totals(monkeypatch, question):
    def unexpected_inventory(*args, **kwargs):
        pytest.fail("A topic-specific question must not use the inventory shortcut.")

    monkeypatch.setattr(library_overview.storage, "list_documents", unexpected_inventory)
    assert library_overview.overview(question, None, USER) is None


def test_unqualified_inventory_uses_the_question_language(monkeypatch):
    monkeypatch.setattr(library_overview.storage, "list_documents", lambda *args, **kwargs: [])
    assert library_overview.overview("Combien de documents dans la bibliothèque ?", None, USER) == {
        "answer": "Bibliothèque : 0 documents indexés.", "sources": [],
    }


@pytest.mark.parametrize("reference", ["2026/042", "Équipe A  028", "CNT-001."])
def test_dossier_questions_support_stored_reference_formats(monkeypatch, reference):
    case = CreateDossier(reference=reference, title="Example", department_id=1)
    monkeypatch.setattr(library_overview, "list_dossiers", lambda user: [
        SimpleNamespace(reference=case.reference, id=1),
    ])
    monkeypatch.setattr(library_overview.storage, "list_documents", lambda user: [{"dossier_id": 1}])
    assert library_overview.overview(f"Combien de documents contient le dossier {reference} ?", None, USER) == {
        "answer": f"Documents accessibles dans {reference} : 1.", "sources": [],
    }
