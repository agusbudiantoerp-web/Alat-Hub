"""Add buyer-to-supplier RFQ invitations.

Revision ID: 0006_rfq_invitations
Revises: 0005_unique_payment_reference
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa


revision = "0006_rfq_invitations"
down_revision = "0005_unique_payment_reference"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("rfq_invitation"):
        op.create_table(
            "rfq_invitation",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("rfq_id", sa.Integer(), sa.ForeignKey("rfq.id"), nullable=False),
            sa.Column("supplier_company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
            sa.Column("invited_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="invited"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("rfq_id", "supplier_company_id", name="uq_rfq_invitation_supplier"),
        )
    inspector = sa.inspect(bind)
    indexes = {item["name"] for item in inspector.get_indexes("rfq_invitation")}
    if "ix_rfq_invitation_rfq_id" not in indexes:
        op.create_index("ix_rfq_invitation_rfq_id", "rfq_invitation", ["rfq_id"])
    if "ix_rfq_invitation_supplier_company_id" not in indexes:
        op.create_index("ix_rfq_invitation_supplier_company_id", "rfq_invitation", ["supplier_company_id"])


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("rfq_invitation"):
        indexes = {item["name"] for item in inspector.get_indexes("rfq_invitation")}
        for name in ("ix_rfq_invitation_supplier_company_id", "ix_rfq_invitation_rfq_id"):
            if name in indexes:
                op.drop_index(name, table_name="rfq_invitation")
        op.drop_table("rfq_invitation")
