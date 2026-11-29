"""Require a new password for provisioned or reset accounts."""

from alembic import op
import sqlalchemy as sa

revision = "0008_must_change_password"
down_revision = "0007_document_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("users", "must_change_password")
