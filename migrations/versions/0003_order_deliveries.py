"""Add order delivery tracking and buyer goods receipts.

Revision ID: 0003_order_deliveries
Revises: 0002_payment_refunds
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_order_deliveries"
down_revision = "0002_payment_refunds"
branch_labels = None
depends_on = None


def _ensure_index(inspector, name, table, columns):
    existing = {item["name"] for item in inspector.get_indexes(table)}
    if name not in existing:
        op.create_index(name, table, columns)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 0001_metadata_baseline creates current metadata tables on a fresh database.
    # Create only missing tables so this migration works for both fresh and legacy DBs.
    if not inspector.has_table("order_delivery"):
        op.create_table(
            "order_delivery",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("order_id", sa.Integer(), sa.ForeignKey("order.id"), nullable=False),
            sa.Column("carrier", sa.String(length=100), nullable=False),
            sa.Column("tracking_reference", sa.String(length=120), nullable=False, server_default=""),
            sa.Column("estimated_arrival", sa.DateTime(timezone=True), nullable=True),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="prepared"),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "status IN ('prepared','in_transit','delivered')",
                name="ck_order_delivery_status",
            ),
        )
    inspector = sa.inspect(bind)
    _ensure_index(inspector, "ix_order_delivery_order_id", "order_delivery", ["order_id"])

    if not inspector.has_table("order_delivery_event"):
        op.create_table(
            "order_delivery_event",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("delivery_id", sa.Integer(), sa.ForeignKey("order_delivery.id"), nullable=False),
            sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("event_type", sa.String(length=40), nullable=False),
            sa.Column("from_status", sa.String(length=24), nullable=True),
            sa.Column("to_status", sa.String(length=24), nullable=False),
            sa.Column("note", sa.String(length=500), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    inspector = sa.inspect(bind)
    _ensure_index(inspector, "ix_order_delivery_event_delivery_id",
        "order_delivery_event", ["delivery_id"])

    if not inspector.has_table("goods_receipt"):
        op.create_table(
            "goods_receipt",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("delivery_id", sa.Integer(), sa.ForeignKey("order_delivery.id"), nullable=False),
            sa.Column("order_id", sa.Integer(), sa.ForeignKey("order.id"), nullable=False),
            sa.Column("buyer_company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
            sa.Column("supplier_company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
            sa.Column("received_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("receipt_status", sa.String(length=20), nullable=False),
            sa.Column("notes", sa.String(length=1000), nullable=False),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "receipt_status IN ('accepted','partial','rejected')",
                name="ck_goods_receipt_status",
            ),
            sa.UniqueConstraint("delivery_id", name="uq_goods_receipt_delivery"),
        )
    inspector = sa.inspect(bind)
    _ensure_index(inspector, "ix_goods_receipt_order_id", "goods_receipt", ["order_id"])

    if bind.dialect.name == "sqlite":
        op.execute("""
            CREATE TRIGGER IF NOT EXISTS order_delivery_event_no_update
            BEFORE UPDATE ON order_delivery_event
            BEGIN SELECT RAISE(ABORT, 'delivery events are append-only'); END;
        """)
        op.execute("""
            CREATE TRIGGER IF NOT EXISTS order_delivery_event_no_delete
            BEFORE DELETE ON order_delivery_event
            BEGIN SELECT RAISE(ABORT, 'delivery events are append-only'); END;
        """)
    elif bind.dialect.name == "postgresql":
        op.execute("""
            CREATE OR REPLACE FUNCTION alathub_reject_delivery_event_mutation()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'delivery events are append-only';
            END;
            $$;
        """)
        op.execute("DROP TRIGGER IF EXISTS order_delivery_event_no_mutation ON order_delivery_event")
        op.execute("""
            CREATE TRIGGER order_delivery_event_no_mutation
            BEFORE UPDATE OR DELETE ON order_delivery_event
            FOR EACH ROW EXECUTE FUNCTION alathub_reject_delivery_event_mutation();
        """)


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS order_delivery_event_no_update")
        op.execute("DROP TRIGGER IF EXISTS order_delivery_event_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS order_delivery_event_no_mutation ON order_delivery_event")
        op.execute("DROP FUNCTION IF EXISTS alathub_reject_delivery_event_mutation()")
    inspector = sa.inspect(bind)
    if inspector.has_table("goods_receipt"):
        indexes = {item["name"] for item in inspector.get_indexes("goods_receipt")}
        if "ix_goods_receipt_order_id" in indexes:
            op.drop_index("ix_goods_receipt_order_id", table_name="goods_receipt")
        op.drop_table("goods_receipt")
    inspector = sa.inspect(bind)
    if inspector.has_table("order_delivery_event"):
        indexes = {item["name"] for item in inspector.get_indexes("order_delivery_event")}
        if "ix_order_delivery_event_delivery_id" in indexes:
            op.drop_index("ix_order_delivery_event_delivery_id", table_name="order_delivery_event")
        op.drop_table("order_delivery_event")
    inspector = sa.inspect(bind)
    if inspector.has_table("order_delivery"):
        indexes = {item["name"] for item in inspector.get_indexes("order_delivery")}
        if "ix_order_delivery_order_id" in indexes:
            op.drop_index("ix_order_delivery_order_id", table_name="order_delivery")
        op.drop_table("order_delivery")
