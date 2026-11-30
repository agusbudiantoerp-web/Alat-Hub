"""Require positive payment and refund amounts at database level.

Revision ID: 0027_positive_payment_amounts
Revises: 0026_password_reset_tokens
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa


revision = "0027_positive_payment_amounts"
down_revision = "0026_password_reset_tokens"
branch_labels = None
depends_on = None

CONSTRAINTS = (
    ("payment_record", "ck_payment_record_amount_positive", "amount > 0"),
    ("payment_refund", "ck_payment_refund_amount_positive", "amount > 0"),
)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table, constraint_name, expression in CONSTRAINTS:
        if not inspector.has_table(table):
            raise RuntimeError(
                f"{table} is missing; run the metadata baseline before revision 0027."
            )
        existing = {
            item.get("name")
            for item in sa.inspect(bind).get_check_constraints(table)
        }
        if constraint_name in existing:
            continue
        invalid = bind.execute(
            sa.text(f"SELECT COUNT(*) FROM {table} WHERE amount <= 0")
        ).scalar_one()
        if invalid:
            raise RuntimeError(
                f"Cannot add {constraint_name}: {invalid} existing row(s) have "
                "zero or negative amounts. Reconcile the financial records first."
            )
        with op.batch_alter_table(table) as batch:
            batch.create_check_constraint(constraint_name, expression)


def downgrade():
    bind = op.get_bind()
    for table, constraint_name, _expression in reversed(CONSTRAINTS):
        if not sa.inspect(bind).has_table(table):
            continue
        existing = {
            item.get("name")
            for item in sa.inspect(bind).get_check_constraints(table)
        }
        if constraint_name in existing:
            with op.batch_alter_table(table) as batch:
                batch.drop_constraint(constraint_name, type_="check")
