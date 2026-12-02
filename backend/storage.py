"""PostgreSQL stores document metadata, searchable passages, and vectors."""

import json
import math
import os
from contextlib import contextmanager
from functools import cache
from pathlib import Path

from sqlalchemy import Text, cast, create_engine, delete, func, insert, literal_column, or_, select, update
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

import audit
from db_config import database_url
from models import EMBEDDING_DIMENSIONS, Department, Document, Passage, User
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
        db.execute(update(Document).where(Document.status == "processing").values(
            status="failed", indexing_error="Indexing was interrupted. Upload the PDF again.",
        ))


def create_document(document_id, name, *, user, department_id, confidentiality, dossier_id=None):
    with database() as db:
        db.add(Document(
            id=document_id, name=name, pages=0, ocr_pages="[]", embedding_model=EMBED_MODEL,
            department_id=department_id, confidentiality=confidentiality, uploaded_by=user.id,
            dossier_id=dossier_id, status="processing",
        ))
        audit.record(db, "document_upload", user_id=user.id, document_id=document_id, dossier_id=dossier_id)


def finish_indexing(document_id, page_count, ocr_pages, passages, vectors):
    with database() as db:
        document = db.get(Document, document_id, with_for_update=True)
        # A deleted document must not be recreated by a task already in flight.
        if document is None or document.status != "processing":
            return
        if any(len(vector) != EMBEDDING_DIMENSIONS for vector in vectors):
            raise ModelError("The embedding model returned incompatible vector dimensions.")
        rows = [
            {"document_id": document_id, "page": page, "text": text, "vector": vector}
            for (page, text), vector in zip(passages, vectors, strict=True)
        ]
        if rows:
            db.execute(insert(Passage), rows)
        document.pages = page_count
        document.ocr_pages = json.dumps(ocr_pages)
        document.status = "ready"


def fail_indexing(document_id, error):
    with database() as db:
        document = db.get(Document, document_id, with_for_update=True)
        if document is not None and document.status == "processing":
            document.status = "failed"
            document.indexing_error = error


def list_documents(user, *, document_id=None, ready_only=False, dossier_id=None):
    passage_count = (
        select(func.count(Passage.id)).where(Passage.document_id == Document.id).scalar_subquery()
    )
    statement = select(
        Document.id, Document.name, Document.pages, Document.ocr_pages, Document.status, Document.indexing_error,
        Document.department_id, Document.confidentiality, Document.dossier_id, Document.created_at,
        select(User.name).where(User.id == Document.uploaded_by).scalar_subquery().label("uploader"),
        select(Department.name).where(Department.id == Document.department_id)
        .scalar_subquery().label("department_name"),
        can_manage_department(user, Document.department_id).label("can_manage"),
        passage_count.label("passage_count"),
    ).where(Document.id.in_(visible_documents(user))).order_by(
        Document.created_at.desc(), Document.insertion_order.desc()
    )
    if document_id is not None:
        statement = statement.where(Document.id == document_id)
    if ready_only:
        statement = statement.where(Document.status == "ready")
    if dossier_id is not None:
        statement = statement.where(Document.dossier_id == dossier_id)
    with database() as db:
        documents = [
            dict(row) | {"ocr_pages": json.loads(row["ocr_pages"])}
            for row in db.execute(statement).mappings()
        ]
    for document in documents:
        try:
            document["size_bytes"] = (FILES / f"{document['id']}.pdf").stat().st_size
        except FileNotFoundError:
            document["size_bytes"] = None
    return documents


def audit_read(action, user, document_id=None, *, detail="", ready_only=False, dossier_id=None):
    """Log a read attempt after checking scoped document visibility in SQL."""
    with database() as db:
        name = None
        if document_id is not None:
            statement = select(Document.name, Document.dossier_id).where(
                Document.id == document_id, Document.id.in_(visible_documents(user)),
            )
            if ready_only:
                statement = statement.where(Document.status == "ready")
            row = db.execute(statement).one_or_none()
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
        .where(Passage.document_id.in_(visible_documents(user)), Document.status == "ready")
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


def _lexical_match(text, question, language):
    config = literal_column(f"'{language}'::regconfig")
    vector = func.to_tsvector(config, text)
    # Match any query lexeme so a question can find a passage by its key terms.
    terms = cast(func.replace(cast(func.plainto_tsquery(config, question), Text), " & ", " | "), TSQUERY)
    return vector.bool_op("@@")(terms), func.ts_rank_cd(vector, terms)


def rank_passages(question_vector, user, document_id=None, limit=8, *, question="", dossier_id=None):
    if limit == 0:
        return []
    scope = _visible_passages(user, document_id).where(Document.embedding_model == EMBED_MODEL)
    if dossier_id is not None:
        scope = scope.where(Document.dossier_id == dossier_id)
    pool_size = max(8, limit) if limit > 0 else None

    with database() as db:
        if len(question_vector) != EMBEDDING_DIMENSIONS or not all(
            math.isfinite(component) for component in question_vector
        ):
            if not db.scalar(select(scope.exists())):
                return []
            if len(question_vector) != EMBEDDING_DIMENSIONS:
                raise ModelError("Stored vectors have incompatible dimensions. Re-index the documents.")
            raise ModelError("An embedding could not be compared.")

        # Each branch applies the same SQL visibility predicate before assigning ranks.
        distance = Passage.vector.cosine_distance(question_vector)
        vector_order = ((distance == math.nan).desc(), distance, Passage.id)
        semantic = scope.with_only_columns(
            Passage.id, distance.label("distance"), func.row_number().over(order_by=vector_order).label("rank"),
        ).order_by(*vector_order).limit(pool_size).cte("semantic")

        french_match, french_score = _lexical_match(Passage.text, question, "french")
        simple_match, simple_score = _lexical_match(Passage.text, question, "simple")
        lexical_score = func.coalesce(func.nullif(french_score, 0), simple_score)
        lexical = scope.with_only_columns(
            Passage.id, func.rank().over(order_by=lexical_score.desc()).label("rank"),
        ).where(or_(french_match, simple_match)).order_by(
            lexical_score.desc(), Passage.id,
        ).limit(pool_size).cte("lexical")

        # RRF merges rank positions. The API score remains cosine similarity.
        fusion = (
            func.coalesce(1.0 / (60 + semantic.c.rank), 0)
            + func.coalesce(1.0 / (60 + lexical.c.rank), 0)
        )
        best_distance = select(semantic.c.distance).where(semantic.c.rank == 1).scalar_subquery()
        statement = scope.with_only_columns(
            Passage.document_id, Document.name, Passage.page, Passage.text,
            distance.label("distance"), best_distance.label("best_distance"),
        ).outerjoin(semantic, semantic.c.id == Passage.id).outerjoin(lexical, lexical.c.id == Passage.id).where(
            or_(semantic.c.id.is_not(None), lexical.c.id.is_not(None)),
        ).order_by(fusion.desc(), distance, Passage.id)
        if limit > 0:
            statement = statement.limit(limit)
        rows = db.execute(statement).mappings().all()

    if rows and not math.isfinite(rows[0]["best_distance"]):
        raise ModelError("An embedding could not be compared.")
    return [
        {key: row[key] for key in ("document_id", "name", "page", "text")}
        | {"score": round(1 - row["distance"], 4)}
        for row in (rows if limit > 0 else rows[:limit])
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


def manage_document(document_id, user, *, confidentiality=None, reprocess=False):
    """Apply an authorized document change while holding the document lock."""
    with database() as db:
        document = db.scalar(select(Document).where(
            Document.id == document_id, Document.id.in_(visible_documents(user)),
        ).with_for_update())
        if document is None:
            return "missing"
        if not db.scalar(select(can_manage_department(user, document.department_id))):
            return "forbidden"
        if reprocess:
            if document.status == "processing":
                return "processing"
            if not (FILES / f"{document_id}.pdf").is_file():
                return "file_missing"
            db.execute(delete(Passage).where(Passage.document_id == document_id))
            document.status = "processing"
            document.indexing_error = None
            document.embedding_model = EMBED_MODEL
            action = "document_reprocess"
        elif confidentiality is None:
            db.execute(delete(Passage).where(Passage.document_id == document_id))
            db.delete(document)
            action = "document_delete"
        elif confidentiality == "department" and document.department_id is None:
            return "department_required"
        else:
            document.confidentiality = confidentiality
            action = "confidentiality_change"
        audit.record(
            db, action,
            user_id=user.id, document_id=document_id, dossier_id=document.dossier_id,
            detail=confidentiality or "",
        )
    return "ok"
