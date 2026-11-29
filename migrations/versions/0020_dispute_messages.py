"""Add participant/admin discussion messages to order disputes.

Revision ID: 0020_dispute_messages
Revises: 0019_inventory_adjustment_ledger
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0020_dispute_messages"
down_revision = "0019_inventory_adjustment_ledger"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("dispute_message"):
        op.create_table(
            "dispute_message",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("dispute_id", sa.Integer(), sa.ForeignKey("dispute.id"), nullable=False),
            sa.Column("author_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("author_company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=True),
            sa.Column("body", sa.String(length=3000), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("length(trim(body)) > 0", name="ck_dispute_message_body_nonempty"),
        )
        inspector = sa.inspect(bind)
    existing = {item["name"] for item in inspector.get_indexes("dispute_message")}
    if "ix_dispute_message_dispute_id" not in existing:
        op.create_index("ix_dispute_message_dispute_id", "dispute_message", ["dispute_id"])
    if "ix_dispute_message_author_company_id" not in existing:
        op.create_index("ix_dispute_message_author_company_id", "dispute_message", ["author_company_id"])


def downgrade():
    op.drop_index("ix_dispute_message_author_company_id", table_name="dispute_message")
    op.drop_index("ix_dispute_message_dispute_id", table_name="dispute_message")
    op.drop_table("dispute_message")
