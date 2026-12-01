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
    inspector = sa.inspect(op.get_bind())
    columns = {item["name"] for item in inspector.get_columns("rental_booking")}
    additions = (
        ("daily_rate", sa.Numeric(18, 2), True, None),
        ("mobilization_fee", sa.Numeric(18, 2), False, "0"),
        ("demobilization_fee", sa.Numeric(18, 2), False, "0"),
        ("overtime_hourly_rate", sa.Numeric(18, 2), True, None),
        ("operator_included", sa.Boolean(), False, "false"),
        ("fuel_included", sa.Boolean(), False, "false"),
        ("contract_terms", sa.String(length=2000), False, ""),
        ("handover_notes", sa.String(length=1500), False, ""),
        ("handover_at", sa.DateTime(timezone=True), True, None),
        ("return_notes", sa.String(length=1500), False, ""),
        ("returned_at", sa.DateTime(timezone=True), True, None),
    )
    for name, type_, nullable, default in additions:
        if name not in columns:
            kwargs = {"nullable": nullable}
            if default is not None:
                kwargs["server_default"] = sa.text(repr(default)) if default in ("false", "true") else default
            op.add_column("rental_booking", sa.Column(name, type_, **kwargs))


def downgrade():
    inspector = sa.inspect(op.get_bind())
    columns = {item["name"] for item in inspector.get_columns("rental_booking")}
    for name in ("returned_at", "return_notes", "handover_at", "handover_notes", "contract_terms",
                 "fuel_included", "operator_included", "overtime_hourly_rate", "demobilization_fee",
                 "mobilization_fee", "daily_rate"):
        if name in columns:
            op.drop_column("rental_booking", name)
