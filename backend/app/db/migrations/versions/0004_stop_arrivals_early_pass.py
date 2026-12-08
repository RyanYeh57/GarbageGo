"""stop_arrivals.early_pass_at: an earlier counted pass a live worker saw habit_gap_min before arrived_at

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing rows stay NULL; rerun `python -m app.modules.eta.arrivals` to fill them.
    op.add_column("stop_arrivals", sa.Column("early_pass_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("stop_arrivals", "early_pass_at")
