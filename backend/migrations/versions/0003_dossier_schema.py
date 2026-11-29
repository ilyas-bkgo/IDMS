"""Add dossiers and optional document membership in a dossier."""

from alembic import op
import sqlalchemy as sa

revision = "0003_dossier_schema"
down_revision = "0002_access_control_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dossiers",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("reference", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("department_id", sa.BigInteger(), sa.ForeignKey("departments.id"), nullable=False),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_table(
        "dossier_members",
        sa.Column("dossier_id", sa.BigInteger(), sa.ForeignKey("dossiers.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    )
    # Leaving this nullable keeps all existing documents outside dossiers.
    op.add_column("documents", sa.Column("dossier_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key("fk_documents_dossier", "documents", "dossiers", ["dossier_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_documents_dossier", "documents", type_="foreignkey")
    op.drop_column("documents", "dossier_id")
    op.drop_table("dossier_members")
    op.drop_table("dossiers")
