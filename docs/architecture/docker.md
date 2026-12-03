# How Docker runs IDMS

```mermaid
flowchart LR
    B([Browser])
    subgraph H[Your machine]
        C[Docker Compose]
        subgraph A[app container]
            F[FastAPI on port 8000]
            W[HTML CSS and JavaScript files]
            F -->|Serves| W
        end
        subgraph D[db container]
            P[(PostgreSQL and pgvector)]
        end
        V[(postgres_data volume)]
        U[(Host folder data/pdfs)]
        O[Ollama on the host]
        C -->|Starts and health-checks| P
        C -->|Starts after database is healthy| F
        F -->|SQL on the configured database port| P
        P -->|Persists records| V
        F -->|Reads and writes PDFs| U
        F -->|Embeddings and answers| O
    end
    B <-->|HTTP on port 8000| F
```

The **app** container includes FastAPI and the frontend files. The browser downloads and runs the JavaScript. The **db** container runs PostgreSQL on port `5432` internally. The host port comes from `IDMS_DB_PORT` in `.env` and defaults to `5432`. Ollama runs separately on the host, on port `11434` by default.

From the project root, `docker compose up -d app` starts both services. The app applies Alembic migrations on startup. `docker compose stop` stops the services while keeping the database volume and uploaded PDFs. After changing code, use `docker compose up -d --build app`.

[Compose configuration](../../docker-compose.yml) · [App image](../../Dockerfile) · [Frontend and backend](frontend-backend.md)
