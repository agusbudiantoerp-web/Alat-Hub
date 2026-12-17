"""Allow a settled historical attempt alongside one newer submitted attempt.

Revision ID: 0033_payment_attempt_active_index
Revises: 0032_rfq_site_visits
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa

revision = "0033_payment_attempt_active_index"
down_revision = "0032_rfq_site_visits"
branch_labels = None
depends_on = None

INDEX_NAME = "uq_payment_record_active_order"


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("payment_record"):
        raise RuntimeError("payment_record table is missing.")

    duplicates = bind.execute(sa.text("""
        SELECT order_id, count(*) AS row_count
        FROM payment_record
        WHERE status = 'submitted'
        GROUP BY order_id
        HAVING count(*) > 1
        LIMIT 10
    """)).fetchall()
    if duplicates:
        examples = ", ".join(str(row[0]) for row in duplicates)
        raise RuntimeError(
            "Cannot enforce one submitted payment attempt per order: duplicate rows "
            "exist for order IDs " + examples + ". Reconcile manually before retrying."
        )

    existing = {item["name"] for item in inspector.get_indexes("payment_record")}
    if INDEX_NAME in existing:
        op.drop_index(INDEX_NAME, table_name="payment_record")
    op.create_index(
        INDEX_NAME,
        "payment_record",
        ["order_id"],
        unique=True,
        sqlite_where=sa.text("status = 'submitted'"),
        postgresql_where=sa.text("status = 'submitted'"),
    )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("payment_record"):
        return

    # Revision 0033 deliberately permits multiple verified receipts per order.
    # The previous index cannot be restored safely while such receipts exist.
    # Fail before dropping the current guard so rollback is non-destructive and
    # the operator can reconcile the ledger explicitly before retrying.
    duplicates = bind.execute(sa.text("""
        SELECT order_id, count(*) AS row_count
        FROM payment_record
        WHERE status IN ('submitted', 'verified')
        GROUP BY order_id
        HAVING count(*) > 1
        LIMIT 10
    """)).fetchall()
    if duplicates:
        examples = ", ".join(str(row[0]) for row in duplicates)
        raise RuntimeError(
            "Cannot downgrade payment-attempt index: multiple submitted/verified "
            "receipts exist for order IDs " + examples +
            ". Reconcile the payment ledger before retrying; the current index was preserved."
        )

    existing = {item["name"] for item in inspector.get_indexes("payment_record")}
    if INDEX_NAME in existing:
        op.drop_index(INDEX_NAME, table_name="payment_record")
    op.create_index(
        INDEX_NAME,
        "payment_record",
        ["order_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('submitted', 'verified')"),
        postgresql_where=sa.text("status IN ('submitted', 'verified')"),
    )
