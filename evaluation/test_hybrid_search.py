"""Hybrid search ranks permitted passages and bounds evidence sent to Ollama."""

from sqlalchemy import update

import storage
from models import Passage
from test_access_control import QUERY_VECTOR, library, password_hash


def test_hybrid_search_promotes_keyword_matches_and_filters_before_rank(library):
    docs, _, sign_in, _ = library
    with storage.database() as db:
        db.execute(update(Passage).where(Passage.document_id == docs["finance"]).values(text="procédure confidentielle"))
        db.execute(update(Passage).where(Passage.document_id == docs["sales"]).values(text="Avec plusieurs procédures"))
    question = {"question": "procédure"}
    admin_result = sign_in("admin").post("/api/search", json=question).raise_for_status().json()["sources"]
    employee_result = sign_in("alice").post("/api/search", json=question).raise_for_status().json()["sources"]

    assert admin_result[0]["document_id"] == docs["finance"]
    assert employee_result[0]["document_id"] == docs["sales"]
    assert employee_result[0]["score"] == 0.0  # The API still reports cosine similarity.
    assert {row["document_id"] for row in employee_result} == {docs[key] for key in ("company", "sales", "restricted")}
    # French drops “avec” as a stop word. The simple configuration can still find it.
    fallback = sign_in("alice").post("/api/search", json={"question": "avec"}).raise_for_status().json()
    assert fallback["sources"][0]["document_id"] == docs["sales"]


def test_search_returns_eight_but_ask_only_sends_bounded_evidence(library):
    docs, _, sign_in, sent = library
    with storage.database() as db:
        db.add_all(Passage(document_id=docs["company"], page=index, text=f"مرجع {index} " + "أ" * 900,
                           vector=QUERY_VECTOR) for index in range(1, 11))
    employee = sign_in("alice")
    question = {"question": "Find relevant evidence"}
    search = employee.post("/api/search", json=question).raise_for_status().json()["sources"]
    assert len(search) == 8
    assert len(search[0]["text"].encode("utf-8")) > 1_800

    reply = employee.post("/api/ask", json=question).raise_for_status().json()
    evidence = sent["evidence"][-1]
    assert 0 < len(evidence) <= 5
    assert sum(len(text.encode("utf-8")) + 40 for text in evidence) <= 6_000
    assert [row["text"] for row in reply["sources"]] == evidence
    assert all(text == source["text"][:len(text)] for text, source in zip(evidence, search))
