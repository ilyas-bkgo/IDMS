"""Build the SQLAlchemy URL from the same settings used by Compose."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL


def database_url() -> URL:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    password = os.getenv("IDMS_DB_PASSWORD")
    if not password:
        raise RuntimeError("Set IDMS_DB_PASSWORD in .env or your shell.")
    # URL.create accepts the raw password, including URL punctuation.
    return URL.create(
        "postgresql+psycopg",
        username="idms",
        password=password,
        host="127.0.0.1",
        port=int(os.getenv("IDMS_DB_PORT", "5432")),
        database=os.getenv("IDMS_DB_NAME", "idms"),
    )
