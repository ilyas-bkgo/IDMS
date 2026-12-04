"""Record when assistant turns are saved."""

import sqlalchemy as sa
from alembic import op

revision = "0011_assistant_turn_dates"
down_revision = "0010_assistant_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing turns have no known timestamp.
    op.add_column("assistant_turns", sa.Column("created_at", sa.DateTime(timezone=True)))
    op.alter_column("assistant_turns", "created_at", server_default=sa.func.now())


def downgrade() -> None:
    op.drop_column("assistant_turns", "created_at")
