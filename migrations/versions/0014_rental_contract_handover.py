"""Add commercial rental terms and equipment handover/return records.

Revision ID: 0014_rental_contract_handover
Revises: 0013_rental_bookings
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0014_rental_contract_handover"
down_revision = "0013_rental_bookings"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("rental_booking", sa.Column("daily_rate", sa.Numeric(18, 2), nullable=True))
    op.add_column("rental_booking", sa.Column("mobilization_fee", sa.Numeric(18, 2), nullable=False, server_default="0"))
    op.add_column("rental_booking", sa.Column("demobilization_fee", sa.Numeric(18, 2), nullable=False, server_default="0"))
    op.add_column("rental_booking", sa.Column("overtime_hourly_rate", sa.Numeric(18, 2), nullable=True))
    op.add_column("rental_booking", sa.Column("operator_included", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("rental_booking", sa.Column("fuel_included", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("rental_booking", sa.Column("contract_terms", sa.String(length=2000), nullable=False, server_default=""))
    op.add_column("rental_booking", sa.Column("handover_notes", sa.String(length=1500), nullable=False, server_default=""))
    op.add_column("rental_booking", sa.Column("handover_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("rental_booking", sa.Column("return_notes", sa.String(length=1500), nullable=False, server_default=""))
    op.add_column("rental_booking", sa.Column("returned_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("rental_booking", "returned_at")
    op.drop_column("rental_booking", "return_notes")
    op.drop_column("rental_booking", "handover_at")
    op.drop_column("rental_booking", "handover_notes")
    op.drop_column("rental_booking", "contract_terms")
    op.drop_column("rental_booking", "fuel_included")
    op.drop_column("rental_booking", "operator_included")
    op.drop_column("rental_booking", "overtime_hourly_rate")
    op.drop_column("rental_booking", "demobilization_fee")
    op.drop_column("rental_booking", "mobilization_fee")
    op.drop_column("rental_booking", "daily_rate")
