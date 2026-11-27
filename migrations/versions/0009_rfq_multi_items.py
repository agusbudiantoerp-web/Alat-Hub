"""Add line-item snapshots for RFQs, supplier quotes, and awarded orders.

Revision ID: 0009_rfq_multi_items
Revises: 0008_company_suspension_state
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa


revision = "0009_rfq_multi_items"
down_revision = "0008_company_suspension_state"
branch_labels = None
depends_on = None


def _ensure_table(name, *columns):
    if not sa.inspect(op.get_bind()).has_table(name):
        op.create_table(name, *columns)


def _ensure_index(name, table, columns):
    indexes = {item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)}
    if name not in indexes:
        op.create_index(name, table, columns)


def upgrade():
    # The 0001 baseline uses current metadata.create_all(). On a fresh database
    # that may already create these current-model tables and indexes. Legacy
    # databases may instead need the tables added here. Support both paths.
    _ensure_table(
        "rfq_item",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rfq_id", sa.Integer(), sa.ForeignKey("rfq.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(length=240), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 2), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_rfq_item_quantity_positive"),
        sa.UniqueConstraint("rfq_id", "position", name="uq_rfq_item_position"),
    )
    _ensure_index("ix_rfq_item_rfq_id", "rfq_item", ["rfq_id"])

    _ensure_table(
        "quote_item",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("quote_id", sa.Integer(), sa.ForeignKey("quote.id"), nullable=False),
        sa.Column("rfq_item_id", sa.Integer(), sa.ForeignKey("rfq_item.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(length=240), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 2), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 2), nullable=False),
        sa.Column("line_total", sa.Numeric(18, 2), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_quote_item_quantity_positive"),
        sa.CheckConstraint("unit_price > 0", name="ck_quote_item_price_positive"),
        sa.CheckConstraint("line_total > 0", name="ck_quote_item_total_positive"),
        sa.UniqueConstraint("quote_id", "rfq_item_id", name="uq_quote_item_rfq_item"),
        sa.UniqueConstraint("quote_id", "position", name="uq_quote_item_position"),
    )
    _ensure_index("ix_quote_item_quote_id", "quote_item", ["quote_id"])
    _ensure_index("ix_quote_item_rfq_item_id", "quote_item", ["rfq_item_id"])

    _ensure_table(
        "order_item",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("order.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(length=240), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 2), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 2), nullable=False),
        sa.Column("line_total", sa.Numeric(18, 2), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_order_item_quantity_positive"),
        sa.CheckConstraint("unit_price > 0", name="ck_order_item_price_positive"),
        sa.CheckConstraint("line_total > 0", name="ck_order_item_total_positive"),
        sa.UniqueConstraint("order_id", "position", name="uq_order_item_position"),
    )
    _ensure_index("ix_order_item_order_id", "order_item", ["order_id"])

    # Idempotent backfill: preserve legacy one-line RFQs without duplicating
    # rows when the baseline has already created the new tables.
    op.execute(sa.text("""
        INSERT INTO rfq_item (rfq_id, position, description, quantity, unit)
        SELECT r.id, 1, r.title, r.quantity, r.unit
        FROM rfq r
        WHERE NOT EXISTS (
            SELECT 1 FROM rfq_item ri WHERE ri.rfq_id = r.id
        )
    """))
    op.execute(sa.text("""
        INSERT INTO quote_item
            (quote_id, rfq_item_id, position, description, quantity, unit, unit_price, line_total)
        SELECT q.id, ri.id, 1, ri.description, ri.quantity, ri.unit,
               q.unit_price, (q.unit_price * ri.quantity)
        FROM quote q
        JOIN rfq_item ri ON ri.rfq_id = q.rfq_id
        WHERE NOT EXISTS (
            SELECT 1 FROM quote_item qi
            WHERE qi.quote_id = q.id AND qi.rfq_item_id = ri.id
        )
    """))
    op.execute(sa.text("""
        INSERT INTO order_item
            (order_id, position, description, quantity, unit, unit_price, line_total)
        SELECT o.id, qi.position, qi.description, qi.quantity, qi.unit,
               qi.unit_price, qi.line_total
        FROM "order" o
        JOIN quote_item qi ON qi.quote_id = o.quote_id
        WHERE NOT EXISTS (
            SELECT 1 FROM order_item oi WHERE oi.order_id = o.id
        )
    """))


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("order_item"):
        indexes = {item["name"] for item in inspector.get_indexes("order_item")}
        if "ix_order_item_order_id" in indexes:
            op.drop_index("ix_order_item_order_id", table_name="order_item")
        op.drop_table("order_item")
    if inspector.has_table("quote_item"):
        indexes = {item["name"] for item in inspector.get_indexes("quote_item")}
        for name in ("ix_quote_item_rfq_item_id", "ix_quote_item_quote_id"):
            if name in indexes:
                op.drop_index(name, table_name="quote_item")
        op.drop_table("quote_item")
    if inspector.has_table("rfq_item"):
        indexes = {item["name"] for item in inspector.get_indexes("rfq_item")}
        if "ix_rfq_item_rfq_id" in indexes:
            op.drop_index("ix_rfq_item_rfq_id", table_name="rfq_item")
        op.drop_table("rfq_item")
