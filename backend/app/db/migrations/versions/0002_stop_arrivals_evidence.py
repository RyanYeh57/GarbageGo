"""stop_arrivals evidence columns and stop_car_assignments

Spec: docs/specs/2026-12-06-stop-arrivals.md §6. stop_arrivals had no writer before this
revision (it is empty), so the new columns are NOT NULL without a default.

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
    op.add_column("stop_arrivals", sa.Column("evidence_at", sa.DateTime(timezone=True), nullable=False))
    op.add_column("stop_arrivals", sa.Column("min_dist_m", sa.REAL, nullable=False))
    op.add_column("stop_arrivals", sa.Column("n_passes", sa.SmallInteger, nullable=False))
    op.add_column("stop_arrivals", sa.Column("car_source", sa.Text, nullable=False))
    op.create_index("ix_stop_arrivals_service_date", "stop_arrivals", ["service_date"])

    op.create_table(
        "stop_car_assignments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("stop_id", sa.Integer, sa.ForeignKey("collection_stops.id"), nullable=False),
        sa.Column("weekday", sa.SmallInteger, nullable=False),  # ISO weekday, 1 = Monday
        sa.Column("valid_from", sa.Date, nullable=False),
        sa.Column("car", sa.Text, nullable=False),
        sa.Column("car_source", sa.Text, nullable=False),  # plate / route
        sa.Column("plate_car", sa.Text),
        sa.Column("evidence_days", sa.SmallInteger, nullable=False),
        sa.Column("window_days", sa.SmallInteger, nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("stop_id", "weekday", "valid_from"),
    )


def downgrade() -> None:
    op.drop_table("stop_car_assignments")
    op.drop_index("ix_stop_arrivals_service_date", table_name="stop_arrivals")
    for col in ("car_source", "n_passes", "min_dist_m", "evidence_at"):
        op.drop_column("stop_arrivals", col)
