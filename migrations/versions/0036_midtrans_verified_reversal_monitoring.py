"""Include recently verified Midtrans receipts in the reversal monitoring queue.

Revision ID: 0036_midtrans_verified_reversal_monitoring
Revises: 0035_payment_transfer_proof_link
Create Date: 2026-12-13
"""
from alembic import op
import sqlalchemy as sa

revision = "0036_midtrans_verified_reversal_monitoring"
down_revision = "0035_payment_transfer_proof_link"
branch_labels = None
depends_on = None

TABLE = "payment_record"
INDEX = "ix_payment_record_midtrans_reconcile_queue"
INDEX_COLUMNS = ["method", "status", "provider_checked_at", "created_at"]
PREDICATE = "method = 'midtrans_snap' AND status IN ('submitted', 'rejected', 'verified')"


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(TABLE):
        raise RuntimeError("payment_record table is missing; cannot expand Midtrans reconciliation queue.")

    existing = {item["name"] for item in inspector.get_indexes(TABLE)}
    if INDEX in existing:
        op.drop_index(INDEX, table_name=TABLE)
    op.create_index(
        INDEX, TABLE, INDEX_COLUMNS,
        sqlite_where=sa.text(PREDICATE),
        postgresql_where=sa.text(PREDICATE),
    )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(TABLE):
        return
    existing = {item["name"] for item in inspector.get_indexes(TABLE)}
    if INDEX in existing:
        op.drop_index(INDEX, table_name=TABLE)
    op.create_index(
        INDEX, TABLE, INDEX_COLUMNS,
        sqlite_where=sa.text("method = 'midtrans_snap' AND status IN ('submitted', 'rejected')"),
        postgresql_where=sa.text("method = 'midtrans_snap' AND status IN ('submitted', 'rejected')"),
    )
