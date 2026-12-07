"""stop_arrivals.evidence_at: time of the GPS ping that proved the arrival

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Table is empty when this ships (no arrival detection before it), so no default needed.
    op.add_column("stop_arrivals", sa.Column("evidence_at", sa.DateTime(timezone=True), nullable=False))


def downgrade() -> None:
    op.drop_column("stop_arrivals", "evidence_at")
