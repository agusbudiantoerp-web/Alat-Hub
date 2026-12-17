"""Track Midtrans provider inquiries to keep bounded reconciliation fair.

Revision ID: 0034_midtrans_reconciliation_fair_queue
Revises: 0033_payment_attempt_active_index
Create Date: 2026-12-12
"""
from alembic import op
import sqlalchemy as sa

revision = "0034_midtrans_reconciliation_fair_queue"
down_revision = "0033_payment_attempt_active_index"
branch_labels = None
depends_on = None

TABLE = "payment_record"
COLUMN = "provider_checked_at"
INDEX = "ix_payment_record_midtrans_reconcile_queue"
INDEX_COLUMNS = ["method", "status", "provider_checked_at", "created_at"]
PREDICATE = "method = 'midtrans_snap' AND status IN ('submitted', 'rejected')"


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(TABLE):
        raise RuntimeError("payment_record table is missing; cannot add reconciliation cursor.")

    columns = {item["name"] for item in inspector.get_columns(TABLE)}
    if COLUMN not in columns:
        op.add_column(TABLE, sa.Column(COLUMN, sa.DateTime(timezone=True), nullable=True))

    existing = {item["name"] for item in sa.inspect(bind).get_indexes(TABLE)}
    if INDEX not in existing:
        op.create_index(
            INDEX, TABLE, INDEX_COLUMNS,
            sqlite_where=sa.text(PREDICATE),
            postgresql_where=sa.text(PREDICATE),
        )


def downgrade():
    # provider_checked_at and its index may pre-date this revision.
    # Preserve reconciliation history and adopted schema on downgrade.
    pass
