"""Store optional feedback alongside the assistant turn it evaluates."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0012_assistant_feedback"
down_revision = "0011_assistant_turn_dates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("assistant_turns", sa.Column("feedback", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("assistant_turns", "feedback")
