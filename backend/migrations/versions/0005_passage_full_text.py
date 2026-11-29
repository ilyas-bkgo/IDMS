"""Index French and language-neutral passage search."""

from alembic import op
import sqlalchemy as sa

revision = "0005_passage_full_text"
down_revision = "0004_audit_log"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for language in ("french", "simple"):
        op.create_index(
            f"ix_passages_fts_{language}", "passages",
            [sa.text(f"to_tsvector('{language}'::regconfig, text)")], postgresql_using="gin",
        )


def downgrade() -> None:
    for language in ("french", "simple"):
        op.drop_index(f"ix_passages_fts_{language}", table_name="passages")
