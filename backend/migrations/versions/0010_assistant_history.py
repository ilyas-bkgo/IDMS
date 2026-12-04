"""Store private assistant conversations."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010_assistant_history"
down_revision = "0009_dossier_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_turns",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chat_id", sa.Uuid(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("mode", sa.String(6), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("result", JSONB(), nullable=False),
        sa.Column("access", JSONB(), nullable=False),
    )
    op.create_index("ix_assistant_turns_owner_chat_id", "assistant_turns", ["user_id", "chat_id", "id"])


def downgrade() -> None:
    op.drop_table("assistant_turns")
