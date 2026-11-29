"""PostgreSQL stores document metadata, searchable passages, and vectors."""

import json
import math
import os
from contextlib import contextmanager
from functools import cache
from pathlib import Path

from sqlalchemy import create_engine, delete, func, insert, select
from sqlalchemy.orm import Session

import audit
from db_config import database_url
from models import EMBEDDING_DIMENSIONS, Department, Document, Passage
from ollama_client import EMBED_MODEL, ModelError
from permissions import can_manage_department, visible_documents

DATA = Path(os.getenv("IDMS_DATA_DIR", Path(__file__).resolve().parents[1] / "data")).resolve()
FILES = DATA / "pdfs"


@cache
def get_engine():
    return create_engine(database_url(), pool_pre_ping=True)


@contextmanager
def database():
    # Keep each write atomic, and always return the connection to the pool.
    with Session(get_engine()) as session, session.begin():
        yield session


def initialize():
    FILES.mkdir(parents=True, exist_ok=True)
    # Alembic owns the schema. Fail at startup if the migration hasn't run.
    with database() as db:
        db.execute(select(Document.id).limit(0))


def save_document(
    document_id, name, page_count, ocr_pages, passages, vectors, *, user, department_id, confidentiality,
    dossier_id=None,
):
    with database() as db:
        db.add(Document(
            id=document_id, name=name, pages=page_count,
            ocr_pages=json.dumps(ocr_pages), embedding_model=EMBED_MODEL,
            department_id=department_id, confidentiality=confidentiality, uploaded_by=user.id,
            dossier_id=dossier_id,
        ))
        db.flush()
        rows = [
            {"document_id": document_id, "page": page, "text": text, "vector": vector}
            for (page, text), vector in zip(passages, vectors, strict=True)
        ]
        if rows:
            db.execute(insert(Passage), rows)
        audit.record(db, "document_upload", user_id=user.id, document_id=document_id, dossier_id=dossier_id)


def list_documents(user, *, document_id=None):
    passage_count = (
        select(func.count(Passage.id)).where(Passage.document_id == Document.id).scalar_subquery()
    )
    statement = select(
        Document.id, Document.name, Document.pages, Document.ocr_pages,
        Document.department_id, Document.confidentiality, Document.dossier_id,
        select(Department.name).where(Department.id == Document.department_id)
        .scalar_subquery().label("department_name"),
        can_manage_department(user, Document.department_id).label("can_manage"),
        passage_count.label("passage_count"),
    ).where(Document.id.in_(visible_documents(user))).order_by(
        Document.created_at.desc(), Document.insertion_order.desc()
    )
    if document_id is not None:
        statement = statement.where(Document.id == document_id)
    with database() as db:
        return [
            dict(row) | {"ocr_pages": json.loads(row["ocr_pages"])}
            for row in db.execute(statement).mappings()
        ]


def audit_read(action, user, document_id=None, *, detail=""):
    """Log a read attempt after checking scoped document visibility in SQL."""
    with database() as db:
        dossier_id = name = None
        if document_id is not None:
            row = db.execute(select(Document.name, Document.dossier_id).where(
                Document.id == document_id, Document.id.in_(visible_documents(user)),
            )).one_or_none()
            if row is None:
                return None
            name, dossier_id = row
        audit.record(db, action, user_id=user.id, document_id=document_id, dossier_id=dossier_id, detail=detail)
        return name


def document_page_count(document_id: str, user) -> int | None:
    statement = select(Document.pages).where(Document.id == document_id, Document.id.in_(visible_documents(user)))
    with database() as db:
        return db.scalar(statement)


def _visible_passages(user, document_id):
    # Build the permitted input to either passage query. Keep this as SQL
    # so no text or vectors from hidden documents are loaded into Python.
    statement = (
        select(Passage.id, Passage.document_id, Document.name, Passage.page, Passage.text, Passage.vector)
        .join(Document)
        .where(Passage.document_id.in_(visible_documents(user)))
    )
    if document_id is not None:
        statement = statement.where(Passage.document_id == document_id)
    return statement


def short_document_passages(document_id, user, byte_budget=8_000):
    if document_id is None:
        return []
    # Sum the bytes of the visible passages before deciding whether the
    # whole document fits. The budget and the returned text share one scope.
    byte_size = func.sum(func.octet_length(Passage.text) + 40).over(partition_by=Passage.document_id)
    scope = _visible_passages(user, document_id).add_columns(byte_size.label("byte_size")).subquery()
    statement = select(scope.c.document_id, scope.c.name, scope.c.page, scope.c.text).where(
        scope.c.byte_size <= byte_budget,
    ).order_by(scope.c.page, scope.c.id)
    with database() as db:
        return [dict(row) for row in db.execute(statement).mappings()]


def rank_passages(question_vector, user, document_id=None, limit=3):
    scope = _visible_passages(user, document_id).where(Document.embedding_model == EMBED_MODEL).subquery()

    with database() as db:
        # An empty scope returned no results even if the query vector was invalid.
        if len(question_vector) != EMBEDDING_DIMENSIONS or not all(
            math.isfinite(component) for component in question_vector
        ):
            if not db.scalar(select(select(scope.c.id).exists())):
                return []
            if len(question_vector) != EMBEDDING_DIMENSIONS:
                raise ModelError("Stored vectors have incompatible dimensions. Re-index the documents.")
            raise ModelError("An embedding could not be compared.")

        # pgvector ranks only the permitted input, and LIMIT applies to it.
        # Passage IDs preserve the previous tie-breaking order.
        distance = scope.c.vector.cosine_distance(question_vector)
        statement = select(
            scope.c.document_id, scope.c.name, scope.c.page, scope.c.text, distance.label("distance"),
        ).order_by(
            # Undefined distances still raise the previous error.
            (distance == math.nan).desc(), distance, scope.c.id,
        )
        if limit >= 0:
            statement = statement.limit(max(1, limit))
        rows = db.execute(statement).mappings().all()

    if rows and not math.isfinite(rows[0]["distance"]):
        raise ModelError("An embedding could not be compared.")
    return [
        {key: row[key] for key in ("document_id", "name", "page", "text")}
        | {"score": round(1 - row["distance"], 4)}
        for row in rows[:limit]
    ]


def can_upload_to(user, department_id):
    with database() as db:
        if department_id is None:
            return db.scalar(select(can_manage_department(user, None)))
        statement = select(Department.id).where(
            Department.id == department_id, can_manage_department(user, Department.id),
        )
        return db.scalar(statement) is not None


def manageable_departments(user):
    with database() as db:
        return [dict(row) for row in db.execute(
            select(Department.id, Department.name)
            .where(can_manage_department(user, Department.id))
            .order_by(Department.name)
        ).mappings()]


def manage_document(document_id, user, *, confidentiality=None):
    """Update confidentiality, or delete when no new level was supplied."""
    with database() as db:
        document = db.scalar(select(Document).where(
            Document.id == document_id, Document.id.in_(visible_documents(user)),
        ).with_for_update())
        if document is None:
            return "missing"
        if not db.scalar(select(can_manage_department(user, document.department_id))):
            return "forbidden"
        if confidentiality is None:
            db.execute(delete(Passage).where(Passage.document_id == document_id))
            db.delete(document)
        elif confidentiality == "department" and document.department_id is None:
            return "department_required"
        else:
            document.confidentiality = confidentiality
        audit.record(
            db, "document_delete" if confidentiality is None else "confidentiality_change",
            user_id=user.id, document_id=document_id, dossier_id=document.dossier_id,
            detail=confidentiality or "",
        )
    return "ok"
