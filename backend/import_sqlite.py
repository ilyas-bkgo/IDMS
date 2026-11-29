"""Copy the legacy SQLite index into an empty, migrated PostgreSQL database."""

import argparse
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import insert, select, text
from sqlalchemy.exc import SQLAlchemyError

from models import Document, Passage
from storage import DATA, FILES, database


def import_index(source: Path) -> tuple[int, int]:
    # Keep a consistent SQLite snapshot and never write to the original index.
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as sqlite:
        sqlite.row_factory = sqlite3.Row
        sqlite.execute("BEGIN")
        documents = sqlite.execute("SELECT rowid, * FROM documents ORDER BY rowid").fetchall()
        for document in documents:
            if not (FILES / f"{document['id']}.pdf").is_file():
                raise ValueError(f"Original PDF is missing for {document['name']!r} in {FILES}.")

        with database() as postgres:
            # Block concurrent writes between the empty check and the commit.
            postgres.execute(text("LOCK TABLE documents, passages IN SHARE ROW EXCLUSIVE MODE"))
            if postgres.scalar(select(select(Document.id).exists())):
                raise ValueError("The target PostgreSQL library already contains documents.")

            if documents:
                postgres.execute(insert(Document), [
                    {
                        "id": row["id"], "name": row["name"], "pages": row["pages"],
                        "ocr_pages": row["ocr_pages"], "embedding_model": row["embedding_model"],
                        "created_at": datetime.fromisoformat(row["created_at"]).replace(tzinfo=timezone.utc),
                        "insertion_order": row["rowid"],
                    }
                    for row in documents
                ])

            # Copy existing vectors in batches. Preserving rowids keeps both
            # document order and the passage tie-breaker used during search.
            passages = sqlite.execute("SELECT rowid, * FROM passages ORDER BY rowid")
            passage_count = last_passage_id = 0
            while rows := passages.fetchmany(128):
                postgres.execute(insert(Passage), [
                    {
                        "id": row["rowid"], "document_id": row["document_id"],
                        "page": row["page"], "text": row["text"], "vector": json.loads(row["vector"]),
                    }
                    for row in rows
                ])
                passage_count += len(rows)
                last_passage_id = rows[-1]["rowid"]

            # Explicit identity values don't advance the PostgreSQL sequences.
            # RESTART WITH is transactional, so these updates roll back too.
            next_document = max(0, documents[-1]["rowid"] if documents else 0) + 1
            next_passage = max(0, last_passage_id) + 1
            postgres.execute(text(f"ALTER TABLE documents ALTER COLUMN insertion_order RESTART WITH {next_document}"))
            postgres.execute(text(f"ALTER TABLE passages ALTER COLUMN id RESTART WITH {next_passage}"))

    return len(documents), passage_count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", type=Path, default=DATA / "library.sqlite3",
                        help="Legacy SQLite index (defaults to the existing IDMS data directory)")
    args = parser.parse_args()
    try:
        documents, passages = import_index(args.sqlite)
    except (sqlite3.Error, SQLAlchemyError, ValueError, RuntimeError) as error:
        # SQLAlchemy errors can include the whole bound batch, including text.
        detail = str(error.orig) if isinstance(error, SQLAlchemyError) and hasattr(error, "orig") else str(error)
        parser.exit(1, f"Import failed: {detail}\n")
    print(f"Imported {documents} documents and {passages} passages. Original PDFs are in {FILES}.")


if __name__ == "__main__":
    main()
