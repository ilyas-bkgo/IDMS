"""Provision a fresh PostgreSQL database for an evaluation or test."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from db_config import database_url


@contextmanager
def temporary_database() -> Iterator[URL]:
    # Generate the only database name this helper can create or drop.
    url = database_url().set(database=f"idms_test_{uuid4().hex}")
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool)
    name = admin.dialect.identifier_preparer.quote_identifier(url.database)
    try:
        try:
            with admin.connect() as connection:
                connection.exec_driver_sql(f"CREATE DATABASE {name}")
        except OperationalError:
            # Driver tracebacks can include connection arguments with the password.
            raise RuntimeError(
                f"Could not create an isolated test database on {url.host}:{url.port}. "
                "Check that PostgreSQL is reachable and the test database credentials are valid."
            ) from None
        try:
            config = Config(str(Path(__file__).with_name("alembic.ini")))
            config.attributes["database_url"] = url
            command.upgrade(config, "head")
            yield url
        finally:
            # The runner can still have idle pooled connections when it exits.
            with admin.connect() as connection:
                connection.exec_driver_sql(f"DROP DATABASE {name} WITH (FORCE)")
    finally:
        admin.dispose()
