"""Persist the failure windows for email and IP login limits."""

from alembic import op
import sqlalchemy as sa

revision = "0006_login_throttle"
down_revision = "0005_passage_full_text"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "login_throttle",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("login_throttle")
