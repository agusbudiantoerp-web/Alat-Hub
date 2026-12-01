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
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {item["name"] for item in inspector.get_columns("payment_record")}
    for name, type_ in (
        ("provider_order_id", sa.String(length=80)),
        ("provider_redirect_url", sa.String(length=1000)),
        ("provider_mode", sa.String(length=16)),
        ("paid_at", sa.DateTime(timezone=True)),
    ):
        if name not in columns:
            op.add_column("payment_record", sa.Column(name, type_, nullable=True))
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("payment_record")}
    if "ix_payment_record_provider_order_id" not in indexes:
        op.create_index("ix_payment_record_provider_order_id", "payment_record", ["provider_order_id"], unique=True)

    if not sa.inspect(bind).has_table("payment_gateway_event"):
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
        )
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("payment_gateway_event")}
    for name, columns, unique in (
        ("ix_payment_gateway_event_event_key", ["event_key"], True),
        ("ix_payment_gateway_event_payment_id", ["payment_id"], False),
        ("ix_payment_gateway_event_provider_order_id", ["provider_order_id"], False),
    ):
        if name not in indexes:
            op.create_index(name, "payment_gateway_event", columns, unique=unique)


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("payment_gateway_event"):
        indexes = {item["name"] for item in inspector.get_indexes("payment_gateway_event")}
        for name in ("ix_payment_gateway_event_provider_order_id", "ix_payment_gateway_event_payment_id", "ix_payment_gateway_event_event_key"):
            if name in indexes:
                op.drop_index(name, table_name="payment_gateway_event")
        op.drop_table("payment_gateway_event")
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("payment_record")}
    if "ix_payment_record_provider_order_id" in indexes:
        op.drop_index("ix_payment_record_provider_order_id", table_name="payment_record")
    columns = {item["name"] for item in sa.inspect(bind).get_columns("payment_record")}
    for name in ("paid_at", "provider_mode", "provider_redirect_url", "provider_order_id"):
        if name in columns:
            op.drop_column("payment_record", name)
