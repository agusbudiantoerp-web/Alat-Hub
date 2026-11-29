"""Persist buyer rental cancellation reasons.

Revision ID: 0023_rental_cancellation_reason
Revises: 0022_rental_rate_periods
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0023_rental_cancellation_reason"
down_revision = "0022_rental_rate_periods"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("rental_booking")}
    if "cancellation_reason" not in columns:
        op.add_column(
            "rental_booking",
            sa.Column("cancellation_reason", sa.String(length=1000), nullable=False, server_default=""),
        )


def downgrade():
    op.drop_column("rental_booking", "cancellation_reason")
