"""Run migrations using the IDMS PostgreSQL connection settings."""

from alembic import context
from pgvector.sqlalchemy import VECTOR
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from db_config import database_url
from models import Base


def render_item(kind, item, autogen_context):
    if kind == "type" and isinstance(item, VECTOR):
        autogen_context.imports.add("from pgvector.sqlalchemy import VECTOR")
        return f"VECTOR({item.dim})"
    return False


def run_migrations() -> None:
    if context.is_offline_mode():
        context.configure(url=database_url(), target_metadata=Base.metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    url = context.config.attributes.get("database_url") or database_url()
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection, target_metadata=Base.metadata, render_item=render_item,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
