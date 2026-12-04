"""Add a server-enforced inactivity deadline to browser sessions."""

from alembic import op
import sqlalchemy as sa

revision = "0013_session_idle_deadline"
down_revision = "0012_assistant_feedback"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column(
        "idle_expires_at", sa.DateTime(timezone=True), nullable=False,
        server_default=sa.text("CURRENT_TIMESTAMP + interval '30 minutes'"),
    ))


def downgrade() -> None:
    op.drop_column("sessions", "idle_expires_at")
