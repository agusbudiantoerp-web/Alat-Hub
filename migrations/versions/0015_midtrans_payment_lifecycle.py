"""Add Midtrans payment references and idempotent webhook event ledger.

Revision ID: 0015_midtrans_payment_lifecycle
Revises: 0014_rental_contract_handover
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0015_midtrans_payment_lifecycle"
down_revision = "0014_rental_contract_handover"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("payment_record", sa.Column("provider_order_id", sa.String(length=80), nullable=True))
    op.add_column("payment_record", sa.Column("provider_redirect_url", sa.String(length=1000), nullable=True))
    op.add_column("payment_record", sa.Column("provider_mode", sa.String(length=16), nullable=True))
    op.add_column("payment_record", sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_payment_record_provider_order_id", "payment_record", ["provider_order_id"], unique=True)
    op.create_table(
        "payment_gateway_event",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_key", sa.String(length=64), nullable=False),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payment_record.id"), nullable=True),
        sa.Column("provider_order_id", sa.String(length=80), nullable=False),
        sa.Column("provider_status", sa.String(length=40), nullable=False, server_default="unknown"),
        sa.Column("processing_result", sa.String(length=40), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("event_key", name="uq_payment_gateway_event_key"),
    )
    op.create_index("ix_payment_gateway_event_event_key", "payment_gateway_event", ["event_key"], unique=True)
    op.create_index("ix_payment_gateway_event_payment_id", "payment_gateway_event", ["payment_id"])
    op.create_index("ix_payment_gateway_event_provider_order_id", "payment_gateway_event", ["provider_order_id"])


def downgrade():
    op.drop_index("ix_payment_gateway_event_provider_order_id", table_name="payment_gateway_event")
    op.drop_index("ix_payment_gateway_event_payment_id", table_name="payment_gateway_event")
    op.drop_index("ix_payment_gateway_event_event_key", table_name="payment_gateway_event")
    op.drop_table("payment_gateway_event")
    op.drop_index("ix_payment_record_provider_order_id", table_name="payment_record")
    op.drop_column("payment_record", "paid_at")
    op.drop_column("payment_record", "provider_mode")
    op.drop_column("payment_record", "provider_redirect_url")
    op.drop_column("payment_record", "provider_order_id")
