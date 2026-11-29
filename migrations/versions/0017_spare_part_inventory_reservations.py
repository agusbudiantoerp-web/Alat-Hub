"""Add spare-part inventory reservations to awarded orders.

Revision ID: 0017_spare_part_inventory_reservations
Revises: 0016_transactional_email_outbox
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0017_spare_part_inventory_reservations"
down_revision = "0016_transactional_email_outbox"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("quote_item", sa.Column("listing_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_quote_item_listing_id_listing", "quote_item", "listing",
        ["listing_id"], ["id"],
    )
    op.create_index("ix_quote_item_listing_id", "quote_item", ["listing_id"])
    op.create_table(
        "order_inventory_reservation",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("order.id"), nullable=False),
        sa.Column("quote_item_id", sa.Integer(), sa.ForeignKey("quote_item.id"), nullable=False),
        sa.Column("listing_id", sa.Integer(), sa.ForeignKey("listing.id"), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="reserved"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("quantity > 0", name="ck_order_inventory_reservation_quantity"),
        sa.CheckConstraint("status IN ('reserved','released','consumed')", name="ck_order_inventory_reservation_status"),
        sa.UniqueConstraint("quote_item_id", name="uq_order_inventory_reservation_quote_item"),
    )
    op.create_index("ix_order_inventory_reservation_order_id", "order_inventory_reservation", ["order_id"])
    op.create_index("ix_order_inventory_reservation_quote_item_id", "order_inventory_reservation", ["quote_item_id"])
    op.create_index("ix_order_inventory_reservation_listing_id", "order_inventory_reservation", ["listing_id"])


def downgrade():
    op.drop_index("ix_order_inventory_reservation_listing_id", table_name="order_inventory_reservation")
    op.drop_index("ix_order_inventory_reservation_quote_item_id", table_name="order_inventory_reservation")
    op.drop_index("ix_order_inventory_reservation_order_id", table_name="order_inventory_reservation")
    op.drop_table("order_inventory_reservation")
    op.drop_index("ix_quote_item_listing_id", table_name="quote_item")
    op.drop_constraint("fk_quote_item_listing_id_listing", "quote_item", type_="foreignkey")
    op.drop_column("quote_item", "listing_id")
