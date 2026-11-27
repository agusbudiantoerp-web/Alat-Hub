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


def upgrade():
    op.create_table(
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
    op.create_index("ix_rfq_item_rfq_id", "rfq_item", ["rfq_id"])
    op.create_table(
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
    op.create_index("ix_quote_item_quote_id", "quote_item", ["quote_id"])
    op.create_index("ix_quote_item_rfq_item_id", "quote_item", ["rfq_item_id"])
    op.create_table(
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
    op.create_index("ix_order_item_order_id", "order_item", ["order_id"])

    # Preserve every existing RFQ as a one-line request.
    op.execute(sa.text("""
        INSERT INTO rfq_item (rfq_id, position, description, quantity, unit)
        SELECT id, 1, title, quantity, unit FROM rfq
    """))
    # Preserve the exact legacy supplier price against that line.
    op.execute(sa.text("""
        INSERT INTO quote_item
            (quote_id, rfq_item_id, position, description, quantity, unit, unit_price, line_total)
        SELECT q.id, ri.id, 1, ri.description, ri.quantity, ri.unit,
               q.unit_price, (q.unit_price * ri.quantity)
        FROM quote q
        JOIN rfq_item ri ON ri.rfq_id = q.rfq_id
    """))
    # Freeze the awarded commercial lines on existing orders.
    op.execute(sa.text("""
        INSERT INTO order_item
            (order_id, position, description, quantity, unit, unit_price, line_total)
        SELECT o.id, qi.position, qi.description, qi.quantity, qi.unit,
               qi.unit_price, qi.line_total
        FROM "order" o
        JOIN quote_item qi ON qi.quote_id = o.quote_id
    """))


def downgrade():
    op.drop_index("ix_order_item_order_id", table_name="order_item")
    op.drop_table("order_item")
    op.drop_index("ix_quote_item_rfq_item_id", table_name="quote_item")
    op.drop_index("ix_quote_item_quote_id", table_name="quote_item")
    op.drop_table("quote_item")
    op.drop_index("ix_rfq_item_rfq_id", table_name="rfq_item")
    op.drop_table("rfq_item")
