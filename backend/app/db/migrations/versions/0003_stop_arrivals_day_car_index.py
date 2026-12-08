"""stop_arrivals index on (service_date, car): today's arrivals of given trucks, and per-day rewrites

Revision ID: 0003
Revises: 0002
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_stop_arrivals_service_date_car", "stop_arrivals", ["service_date", "car"])


def downgrade() -> None:
    op.drop_index("ix_stop_arrivals_service_date_car", table_name="stop_arrivals")
