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
    # Rows stored before this column existed get arrived_at (the earliest the evidence could be);
    # rerun `python -m app.modules.eta.arrivals` for those days to get the real ping time.
    op.add_column("stop_arrivals", sa.Column("evidence_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE stop_arrivals SET evidence_at = arrived_at")
    op.alter_column("stop_arrivals", "evidence_at", nullable=False)


def downgrade() -> None:
    op.drop_column("stop_arrivals", "evidence_at")
