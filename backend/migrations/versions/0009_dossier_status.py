"""Add dossier status and index dossier activity lookups."""

import sqlalchemy as sa
from alembic import op

revision = "0009_dossier_status"
down_revision = "0008_must_change_password"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("dossiers", sa.Column("status", sa.String(6), nullable=False, server_default="open"))
    op.create_check_constraint("ck_dossiers_status", "dossiers", "status IN ('open', 'closed')")
    op.create_index("ix_audit_log_dossier_activity", "audit_log", ["dossier_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_audit_log_dossier_activity", table_name="audit_log")
    op.drop_constraint("ck_dossiers_status", "dossiers", type_="check")
    op.drop_column("dossiers", "status")
