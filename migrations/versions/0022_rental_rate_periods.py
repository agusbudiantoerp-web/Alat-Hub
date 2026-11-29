"""Add explicit daily, weekly, and monthly rental rate periods.

Revision ID: 0022_rental_rate_periods
Revises: 0021_delivery_evidence
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0022_rental_rate_periods"
down_revision = "0021_delivery_evidence"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("rental_booking")}
    if "pricing_period" not in columns:
        op.add_column(
            "rental_booking",
            sa.Column("pricing_period", sa.String(length=12), nullable=False, server_default="daily"),
        )
    inspector = sa.inspect(bind)
    checks = {item["name"] for item in inspector.get_check_constraints("rental_booking")}
    if "ck_rental_booking_pricing_period" not in checks:
        op.create_check_constraint(
            "ck_rental_booking_pricing_period",
            "rental_booking",
            "pricing_period IN ('daily','weekly','monthly')",
        )


def downgrade():
    op.drop_constraint("ck_rental_booking_pricing_period", "rental_booking", type_="check")
    op.drop_column("rental_booking", "pricing_period")
