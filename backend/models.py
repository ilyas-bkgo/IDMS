"""PostgreSQL schema for document metadata and extracted passages."""

from datetime import datetime

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, Integer, Text, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Existing EmbeddingGemma vectors have 768 components.
EMBEDDING_DIMENSIONS = 768


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    pages: Mapped[int] = mapped_column(Integer)
    ocr_pages: Mapped[str] = mapped_column(Text)
    embedding_model: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("date_trunc('second', CURRENT_TIMESTAMP)")
    )
    # SQLite used rowid to break ties between uploads in the same second.
    insertion_order: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)


class Passage(Base):
    __tablename__ = "passages"

    # This key replaces SQLite's implicit rowid for stable passage ordering.
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"))
    page: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    vector: Mapped[list[float]] = mapped_column(VECTOR(EMBEDDING_DIMENSIONS))
