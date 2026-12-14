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
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    quote_columns = {item["name"] for item in inspector.get_columns("quote_item")}
    if "listing_id" not in quote_columns:
        op.add_column("quote_item", sa.Column("listing_id", sa.Integer(), nullable=True))
    inspector = sa.inspect(bind)
    foreign_keys = {item.get("name") for item in inspector.get_foreign_keys("quote_item")}
    if "fk_quote_item_listing_id_listing" not in foreign_keys:
        # SQLite cannot ALTER TABLE to add a foreign key. Batch mode also
        # keeps this migration portable to PostgreSQL and legacy SQLite files.
        with op.batch_alter_table("quote_item") as batch_op:
            batch_op.create_foreign_key(
                "fk_quote_item_listing_id_listing", "listing", ["listing_id"], ["id"]
            )
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("quote_item")}
    if "ix_quote_item_listing_id" not in indexes:
        op.create_index("ix_quote_item_listing_id", "quote_item", ["listing_id"])
    if not sa.inspect(bind).has_table("order_inventory_reservation"):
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
        )
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("order_inventory_reservation")}
    for name, cols, unique in (
        ("ix_order_inventory_reservation_order_id", ["order_id"], False),
        ("ix_order_inventory_reservation_quote_item_id", ["quote_item_id"], True),
        ("ix_order_inventory_reservation_listing_id", ["listing_id"], False),
    ):
        if name not in indexes:
            op.create_index(name, "order_inventory_reservation", cols, unique=unique)


def downgrade():
    op.drop_index("ix_order_inventory_reservation_listing_id", table_name="order_inventory_reservation")
    op.drop_index("ix_order_inventory_reservation_quote_item_id", table_name="order_inventory_reservation")
    op.drop_index("ix_order_inventory_reservation_order_id", table_name="order_inventory_reservation")
    op.drop_table("order_inventory_reservation")
    op.drop_index("ix_quote_item_listing_id", table_name="quote_item")
    # SQLite cannot ALTER TABLE to drop a foreign key. Batch mode rebuilds
    # quote_item while preserving its remaining columns and constraints.
    with op.batch_alter_table("quote_item") as batch_op:
        batch_op.drop_constraint("fk_quote_item_listing_id_listing", type_="foreignkey")
        batch_op.drop_column("listing_id")
