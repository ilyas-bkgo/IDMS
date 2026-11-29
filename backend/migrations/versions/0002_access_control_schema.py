"""Add the access-control schema and mark existing documents as restricted."""

import sqlalchemy as sa
from alembic import op

revision = "0002_access_control_schema"
down_revision = "0001_document_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("email", sa.Text(), nullable=False, unique=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("role IN ('admin', 'manager', 'employee')", name="ck_users_role"),
    )
    op.create_table(
        "departments",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False, unique=True),
    )
    op.create_table(
        "user_departments",
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("department_id", sa.BigInteger(), sa.ForeignKey("departments.id", ondelete="CASCADE"), primary_key=True),
    )
    op.add_column("documents", sa.Column("department_id", sa.BigInteger()))
    op.add_column("documents", sa.Column("uploaded_by", sa.BigInteger()))
    op.add_column(
        "documents", sa.Column("confidentiality", sa.Text(), nullable=False, server_default="restricted"),
    )
    op.create_foreign_key("fk_documents_department", "documents", "departments", ["department_id"], ["id"])
    op.create_foreign_key("fk_documents_uploader", "documents", "users", ["uploaded_by"], ["id"])
    op.create_check_constraint(
        "ck_documents_confidentiality", "documents",
        "confidentiality IN ('company', 'department', 'restricted')",
    )
    op.create_table(
        "restricted_access",
        sa.Column("document_id", sa.Text(), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_table(
        "sessions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )

    # Restricted documents with no named users are admin-only once the
    # authorization filter is in place. Legacy uploads have no known uploader.
    op.execute("INSERT INTO departments (name) VALUES ('Legacy (admin only)')")
    op.execute("""
        UPDATE documents
        SET department_id = (SELECT id FROM departments WHERE name = 'Legacy (admin only)'),
            confidentiality = 'restricted'
    """)


def downgrade() -> None:
    op.drop_table("sessions")
    op.drop_table("restricted_access")
    op.drop_constraint("ck_documents_confidentiality", "documents", type_="check")
    op.drop_constraint("fk_documents_uploader", "documents", type_="foreignkey")
    op.drop_constraint("fk_documents_department", "documents", type_="foreignkey")
    op.drop_column("documents", "confidentiality")
    op.drop_column("documents", "uploaded_by")
    op.drop_column("documents", "department_id")
    op.drop_table("user_departments")
    op.drop_table("departments")
    op.drop_table("users")
