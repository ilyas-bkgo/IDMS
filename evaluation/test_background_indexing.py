"""Test upload status, the SQL readiness filter, and the document-wide OCR limit."""

import subprocess
from types import SimpleNamespace

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import select

import documents
import ollama_client
import storage
from models import Document, Passage
from test_access_control import QUERY_VECTOR, library, password_hash


def test_upload_is_searchable_only_after_indexing_finishes(library, monkeypatch):
    _, _, sign_in, _ = library
    admin = sign_in("admin")
    tasks = []
    monkeypatch.setattr(BackgroundTasks, "add_task", lambda self, task, *args: tasks.append((task, args)))
    monkeypatch.setattr("main.extract_passages", lambda path, **_options: (1, [1], [(1, "New evidence")]))
    response = admin.post("/api/documents", files={"file": ("new.pdf", b"%PDF-1.7", "application/pdf")})
    assert response.status_code == 201
    document_id = response.json()["id"]
    assert response.json()["status"] == "processing"
    assert (storage.FILES / f"{document_id}.pdf").is_file()

    def current():
        return next(row for row in admin.get("/api/documents").json() if row["id"] == document_id)

    assert current()["status"] == "processing"
    # Even if a processing document has a passage, SQL must exclude it from both rankings.
    with storage.database() as db:
        premature = Passage(document_id=document_id, page=1, text="New evidence", vector=QUERY_VECTOR)
        db.add(premature)
        db.flush()
        premature_id = premature.id
    question = {"question": "Find new evidence"}
    assert not any(row["document_id"] == document_id for row in admin.post("/api/search", json=question).json()["sources"])
    assert admin.post("/api/ask", json=question | {"document_id": document_id}).status_code == 404
    with storage.database() as db:
        db.delete(db.get(Passage, premature_id))

    assert len(tasks) == 1
    task, args = tasks.pop()
    task(*args)
    document = current()
    assert (document["status"], document["ocr_pages"], document["passage_count"]) == ("ready", [1], 1)
    query = admin.post("/api/search", json=question | {"document_id": document_id})
    assert [row["text"] for row in query.json()["sources"]] == ["New evidence"]

    # Completing a queued job after deletion must not resurrect the document.
    pending = admin.post("/api/documents", files={"file": ("deleted.pdf", b"%PDF-1.7", "application/pdf")})
    pending_id = pending.raise_for_status().json()["id"]
    assert admin.delete(f"/api/documents/{pending_id}").status_code == 204
    task, args = tasks.pop()
    task(*args)
    assert not any(row["id"] == pending_id for row in admin.get("/api/documents").json())


def test_indexing_failure_keeps_pdf_but_does_not_publish_passages(library, monkeypatch):
    _, _, sign_in, _ = library
    admin = sign_in("admin")
    monkeypatch.setattr("main.extract_passages", lambda path, **_options: (1, [], [(1, "Staged evidence")]))

    def fail_embedding(_texts):
        raise ollama_client.ModelError("Underlying diagnostic")

    monkeypatch.setattr(ollama_client, "embed", fail_embedding)
    response = admin.post("/api/documents", files={"file": ("failed.pdf", b"%PDF-1.7", "application/pdf")})
    assert response.status_code == 201
    document_id = response.json()["id"]
    with storage.database() as db:
        document = db.get(Document, document_id)
        assert document.status == "failed"
        assert document.indexing_error == "The local embedding model could not index this PDF."
        assert not db.scalars(select(Passage).where(Passage.document_id == document_id)).all()
    assert admin.get(f"/api/documents/{document_id}/pdf").status_code == 200


def test_ocr_subprocesses_share_one_deadline_across_pages(tmp_path, monkeypatch):
    path = tmp_path / "scan.pdf"
    path.touch()
    page = SimpleNamespace(extract_text=lambda: "", images=[object()])
    monkeypatch.setattr(documents, "PdfReader", lambda _: SimpleNamespace(is_encrypted=False, pages=[page, page]))
    now = 0
    timeouts = []
    monkeypatch.setattr(documents, "monotonic", lambda: now)

    def slow_ocr(command, *, timeout, **_options):
        nonlocal now
        timeouts.append(timeout)
        now += min(timeout, 35)
        if timeout < 35:
            raise subprocess.TimeoutExpired(command, timeout)
        return SimpleNamespace(stdout="Scanned text")

    monkeypatch.setattr(documents.subprocess, "run", slow_ocr)
    with pytest.raises(documents.DocumentError, match="exceeded the time limit"):
        documents.extract_passages(path)
    assert timeouts == [60, 60, 50, 15]
    assert now == 120


def test_explicit_arabic_ocr_replaces_existing_text(tmp_path, monkeypatch):
    path = tmp_path / "scan.pdf"
    path.touch()
    page = SimpleNamespace(extract_text=lambda: "Incorrect existing text", images=[object()])
    monkeypatch.setattr(documents, "PdfReader", lambda _: SimpleNamespace(is_encrypted=False, pages=[page]))
    rendered = []

    def ocr(file, number, deadline, language):
        rendered.append((file, number, language))
        return "النص العربي"

    monkeypatch.setattr(documents, "ocr_page", ocr)
    assert documents.extract_passages(path) == (1, [], [(1, "Incorrect existing text")])
    assert rendered == []
    assert documents.extract_passages(path, ocr_language="ara") == (1, [1], [(1, "النص العربي")])
    assert rendered == [(path, 1, "ara")]


def test_startup_marks_interrupted_indexing_failed(library):
    docs, _, _, _ = library
    with storage.database() as db:
        db.get(Document, docs["sales"]).status = "processing"
    storage.initialize()
    with storage.database() as db:
        interrupted = db.get(Document, docs["sales"])
        assert interrupted.status == "failed"
        assert interrupted.indexing_error == "Indexing was interrupted. Upload the PDF again."
        ready = db.get(Document, docs["company"])
        assert ready.status == "ready" and ready.indexing_error is None
