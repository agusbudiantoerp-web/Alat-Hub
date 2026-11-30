"""Prevent cancellation after a rental unit has been handed over.

Revision ID: 0031_rental_cancel_before_handover
Revises: 0030_completed_rental_return
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa

revision = "0031_rental_cancel_before_handover"
down_revision = "0030_completed_rental_return"
branch_labels = None
depends_on = None

CONSTRAINT = (
    "ck_rental_booking_cancelled_before_handover",
    "status != 'cancelled' OR (handover_at IS NULL AND returned_at IS NULL)",
)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("rental_booking"):
        raise RuntimeError("rental_booking is missing; apply the metadata baseline first.")
    name, expression = CONSTRAINT
    existing = {item.get("name") for item in inspector.get_check_constraints("rental_booking")}
    if name in existing:
        return
    invalid = bind.execute(sa.text(
        "SELECT COUNT(*) FROM rental_booking WHERE status = 'cancelled' "
        "AND (handover_at IS NOT NULL OR returned_at IS NOT NULL)"
    )).scalar_one()
    if invalid:
        raise RuntimeError(
            f"Cannot add {name}: {invalid} cancelled rental booking(s) already contain handover/return timestamps. "
            "Reconcile the source records before migrating; do not fabricate or erase fulfillment history."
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
