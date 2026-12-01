"""Add immutable audit ledger for supplier spare-part stock adjustments.

Revision ID: 0019_inventory_adjustment_ledger
Revises: 0018_spare_part_reservation_expiry
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0019_inventory_adjustment_ledger"
down_revision = "0018_spare_part_reservation_expiry"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("inventory_adjustment"):
        op.create_table(
            "inventory_adjustment",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("listing_id", sa.Integer(), sa.ForeignKey("listing.id"), nullable=False),
            sa.Column("company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
            sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("quantity_before", sa.Integer(), nullable=False),
            sa.Column("quantity_delta", sa.Integer(), nullable=False),
            sa.Column("quantity_after", sa.Integer(), nullable=False),
            sa.Column("reason", sa.String(length=300), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("quantity_before >= 0 AND quantity_after >= 0", name="ck_inventory_adjustment_nonnegative"),
            sa.CheckConstraint("quantity_delta <> 0", name="ck_inventory_adjustment_nonzero_delta"),
            sa.CheckConstraint("quantity_before + quantity_delta = quantity_after", name="ck_inventory_adjustment_balance"),
        )
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("inventory_adjustment")}
    for name, cols in (("ix_inventory_adjustment_listing_id", ["listing_id"]), ("ix_inventory_adjustment_company_id", ["company_id"])):
        if name not in indexes:
            op.create_index(name, "inventory_adjustment", cols)

def downgrade():
    op.drop_index("ix_inventory_adjustment_company_id", table_name="inventory_adjustment")
    op.drop_index("ix_inventory_adjustment_listing_id", table_name="inventory_adjustment")
    op.drop_table("inventory_adjustment")
