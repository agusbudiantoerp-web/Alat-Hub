"""Require handover and return records before completing a rental.

Revision ID: 0030_completed_rental_return
Revises: 0029_confirmed_rental_rate
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa

revision = "0030_completed_rental_return"
down_revision = "0029_confirmed_rental_rate"
branch_labels = None
depends_on = None

CONSTRAINT = (
    "ck_rental_booking_completed_requires_return",
    "status != 'completed' OR (handover_at IS NOT NULL AND returned_at IS NOT NULL "
    "AND length(trim(return_notes)) > 0)",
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
        "SELECT COUNT(*) FROM rental_booking WHERE status = 'completed' AND "
        "(handover_at IS NULL OR returned_at IS NULL OR length(trim(return_notes)) = 0)"
    )).scalar_one()
    if invalid:
        raise RuntimeError(
            f"Cannot add {name}: {invalid} completed rental booking(s) lack handover/return records. "
            "Reconcile the source records before migrating; do not fabricate return timestamps or notes."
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
