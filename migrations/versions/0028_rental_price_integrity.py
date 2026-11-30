"""Prevent negative rental fees and non-positive agreed rental rates.

Revision ID: 0028_rental_price_integrity
Revises: 0027_positive_payment_amounts
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa

revision = "0028_rental_price_integrity"
down_revision = "0027_positive_payment_amounts"
branch_labels = None
depends_on = None

CONSTRAINTS = (
    ("ck_rental_booking_mobilization_fee_nonnegative", "mobilization_fee >= 0"),
    ("ck_rental_booking_demobilization_fee_nonnegative", "demobilization_fee >= 0"),
    ("ck_rental_booking_rate_positive", "daily_rate IS NULL OR daily_rate > 0"),
    ("ck_rental_booking_overtime_nonnegative", "overtime_hourly_rate IS NULL OR overtime_hourly_rate >= 0"),
)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("rental_booking"):
        raise RuntimeError("rental_booking is missing; apply the metadata baseline first.")
    existing = {item.get("name") for item in inspector.get_check_constraints("rental_booking")}
    for name, expression in CONSTRAINTS:
        if name in existing:
            continue
        invalid = bind.execute(sa.text(
            "SELECT COUNT(*) FROM rental_booking WHERE NOT (" + expression + ")"
        )).scalar_one()
        if invalid:
            raise RuntimeError(
                f"Cannot add {name}: {invalid} existing rental row(s) violate it. "
                "Reconcile historical booking prices before migrating."
            )
        with op.batch_alter_table("rental_booking") as batch:
            batch.create_check_constraint(name, expression)


def downgrade():
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("rental_booking"):
        return
    existing = {item.get("name") for item in sa.inspect(bind).get_check_constraints("rental_booking")}
    for name, _expression in reversed(CONSTRAINTS):
        if name in existing:
            with op.batch_alter_table("rental_booking") as batch:
                batch.drop_constraint(name, type_="check")
