"""Track indexing progress while keeping existing PDFs ready."""

from alembic import op
import sqlalchemy as sa

revision = "0007_document_status"
down_revision = "0006_login_throttle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("status", sa.String(10), nullable=False, server_default="ready"))
    op.add_column("documents", sa.Column("indexing_error", sa.Text()))
    op.create_check_constraint("ck_documents_status", "documents", "status IN ('processing', 'ready', 'failed')")


def downgrade() -> None:
    op.drop_constraint("ck_documents_status", "documents", type_="check")
    op.drop_column("documents", "indexing_error")
    op.drop_column("documents", "status")
