"""Add private scanned evidence files to order deliveries and receipts.

Revision ID: 0021_delivery_evidence
Revises: 0020_dispute_messages
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0021_delivery_evidence"
down_revision = "0020_dispute_messages"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("delivery_evidence"):
        op.create_table(
            "delivery_evidence",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("delivery_id", sa.Integer(), sa.ForeignKey("order_delivery.id"), nullable=False),
            sa.Column("order_id", sa.Integer(), sa.ForeignKey("order.id"), nullable=False),
            sa.Column("uploaded_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("evidence_type", sa.String(length=24), nullable=False),
            sa.Column("storage_name", sa.String(length=80), nullable=False, unique=True),
            sa.Column("original_name", sa.String(length=255), nullable=False),
            sa.Column("content_type", sa.String(length=32), nullable=False),
            sa.Column("size_bytes", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("evidence_type IN ('dispatch','arrival','receipt')", name="ck_delivery_evidence_type"),
            sa.CheckConstraint("size_bytes > 0 AND size_bytes <= 10485760", name="ck_delivery_evidence_size"),
        )
        inspector = sa.inspect(bind)
    existing = {item["name"] for item in inspector.get_indexes("delivery_evidence")}
    if "ix_delivery_evidence_delivery_id" not in existing:
        op.create_index("ix_delivery_evidence_delivery_id", "delivery_evidence", ["delivery_id"])
    if "ix_delivery_evidence_order_id" not in existing:
        op.create_index("ix_delivery_evidence_order_id", "delivery_evidence", ["order_id"])


def downgrade():
    op.drop_index("ix_delivery_evidence_order_id", table_name="delivery_evidence")
    op.drop_index("ix_delivery_evidence_delivery_id", table_name="delivery_evidence")
    op.drop_table("delivery_evidence")
