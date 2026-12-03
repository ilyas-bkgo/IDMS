# How the backend uses PostgreSQL

```mermaid
flowchart TD
    REQ([API request])
    AUTH[FastAPI checks the session or role on protected routes]
    HANDLER[Endpoint handler]
    SQL[SQLAlchemy builds and runs the query in a transaction]
    PERM[Document visibility rules]
    DB[(PostgreSQL and pgvector)]
    ROWS[Accounts sessions dossiers metadata and audit events]
    PASSAGES[Passages with page text and embedding vectors]
    MIGRATIONS[Alembic migrations]
    RESULT[API response]
    REQ --> AUTH --> HANDLER --> SQL
    PERM -->|Filters document and passage queries| SQL
    SQL <-->|SQL and results| DB
    DB --- ROWS
    DB --- PASSAGES
    MIGRATIONS -->|Creates and updates tables| DB
    SQL --> RESULT
```

`storage.py` opens a SQLAlchemy session and transaction. Successful writes commit. Failed transactions roll back. The original PDFs live in `data/pdfs/`. PostgreSQL stores their metadata and indexed passages.

For search, the backend asks Ollama for an embedding of the query and uses PostgreSQL keyword search and pgvector similarity to rank passages. It filters to documents the user can access in SQL before ranking.

[Storage queries](../../backend/storage.py) · [Database models](../../backend/models.py) · [Visibility rules](../../backend/permissions.py) · [Migrations](../../backend/migrations/versions/)
