"""Add expiration timestamp to spare-part stock reservations.

Revision ID: 0018_spare_part_reservation_expiry
Revises: 0017_spare_part_inventory_reservations
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0018_spare_part_reservation_expiry"
down_revision = "0017_spare_part_inventory_reservations"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {item["name"] for item in sa.inspect(bind).get_columns("order_inventory_reservation")}
    if "expires_at" not in columns:
        op.add_column("order_inventory_reservation", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("order_inventory_reservation")}
    if "ix_order_inventory_reservation_expires_at" not in indexes:
        op.create_index("ix_order_inventory_reservation_expires_at", "order_inventory_reservation", ["expires_at"])

def downgrade():
    op.drop_index("ix_order_inventory_reservation_expires_at",
        table_name="order_inventory_reservation")
    op.drop_column("order_inventory_reservation", "expires_at")
