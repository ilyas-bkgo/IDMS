"""PostgreSQL schema for documents, passages, and access control."""

from datetime import datetime
from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Identity, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Existing EmbeddingGemma vectors have 768 components.
EMBEDDING_DIMENSIONS = 768


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint(
        "role IN ('admin', 'manager', 'employee')", name="ck_users_role",
    ),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    must_change_password: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP"))


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)


class UserDepartment(Base):
    __tablename__ = "user_departments"

    # Each employee can belong to more than one department, once per pair.
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), primary_key=True)


class Dossier(Base):
    __tablename__ = "dossiers"
    __table_args__ = (CheckConstraint("status IN ('open', 'closed')", name="ck_dossiers_status"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    reference: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(6), server_default="open")
    title: Mapped[str] = mapped_column(Text)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP"),
    )


class DossierMember(Base):
    __tablename__ = "dossier_members"

    dossier_id: Mapped[int] = mapped_column(ForeignKey("dossiers.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("confidentiality IN ('company', 'department', 'restricted')", name="ck_documents_confidentiality"),
        CheckConstraint("status IN ('processing', 'ready', 'failed')", name="ck_documents_status"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    pages: Mapped[int] = mapped_column(Integer)
    ocr_pages: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), server_default="ready")
    indexing_error: Mapped[str | None] = mapped_column(Text)
    embedding_model: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("date_trunc('second', CURRENT_TIMESTAMP)")
    )
    # SQLite used rowid to break ties between uploads in the same second.
    insertion_order: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", name="fk_documents_department"))
    # An upload without an explicit access level should remain private.
    confidentiality: Mapped[str] = mapped_column(Text, server_default=text("'restricted'"))
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", name="fk_documents_uploader"))
    dossier_id: Mapped[int | None] = mapped_column(ForeignKey("dossiers.id", name="fk_documents_dossier"))


class Passage(Base):
    __tablename__ = "passages"
    __table_args__ = (
        Index("ix_passages_fts_french", text("to_tsvector('french'::regconfig, text)"), postgresql_using="gin"),
        Index("ix_passages_fts_simple", text("to_tsvector('simple'::regconfig, text)"), postgresql_using="gin"),
    )

    # This key replaces SQLite's implicit rowid for stable passage ordering.
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"))
    page: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    vector: Mapped[list[float]] = mapped_column(VECTOR(EMBEDDING_DIMENSIONS))


class RestrictedAccess(Base):
    __tablename__ = "restricted_access"

    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    idle_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP + interval '30 minutes'"),
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP"))


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_created_at_id", "created_at", "id"),
        Index("ix_audit_log_dossier_activity", "dossier_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(40))
    # Keep historical IDs even after the corresponding document or dossier is deleted.
    document_id: Mapped[str | None] = mapped_column(Text)
    dossier_id: Mapped[int | None] = mapped_column(BigInteger)
    detail: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP"))


class LoginThrottle(Base):
    __tablename__ = "login_throttle"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AssistantTurn(Base):
    __tablename__ = "assistant_turns"
    __table_args__ = (Index("ix_assistant_turns_owner_chat_id", "user_id", "chat_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    chat_id: Mapped[UUID]
    question: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(6))
    scope: Mapped[str] = mapped_column(Text)
    result: Mapped[dict] = mapped_column(JSONB)
    access: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP"))
    feedback: Mapped[dict | None] = mapped_column(JSONB)
