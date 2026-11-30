"""Require an agreed positive rate before a rental booking is confirmed.

Revision ID: 0029_confirmed_rental_rate
Revises: 0028_rental_price_integrity
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa

revision = "0029_confirmed_rental_rate"
down_revision = "0028_rental_price_integrity"
branch_labels = None
depends_on = None

CONSTRAINT = (
    "ck_rental_booking_confirmed_rate_required",
    "status != 'confirmed' OR (daily_rate IS NOT NULL AND daily_rate > 0)",
)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("rental_booking"):
        raise RuntimeError("rental_booking is missing; apply the metadata baseline first.")
    existing = {item.get("name") for item in inspector.get_check_constraints("rental_booking")}
    name, expression = CONSTRAINT
    if name in existing:
        return
    invalid = bind.execute(sa.text(
        "SELECT COUNT(*) FROM rental_booking WHERE status = 'confirmed' "
        "AND (daily_rate IS NULL OR daily_rate <= 0)"
    )).scalar_one()
    if invalid:
        raise RuntimeError(
            f"Cannot add {name}: {invalid} confirmed rental booking(s) have no valid agreed rate. "
            "Reconcile booking prices before migrating; do not infer or overwrite historical prices."
        )
    with op.batch_alter_table("rental_booking") as batch:
        batch.create_check_constraint(name, expression)


def downgrade():
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("rental_booking"):
        return
    existing = {item.get("name") for item in sa.inspect(bind).get_check_constraints("rental_booking")}
    if CONSTRAINT[0] in existing:
        with op.batch_alter_table("rental_booking") as batch:
            batch.drop_constraint(CONSTRAINT[0], type_="check")
