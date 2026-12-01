"""Add date-based rental booking requests and capacity reservations.

Revision ID: 0013_rental_bookings
Revises: 0012_company_member_access
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0013_rental_bookings"
down_revision = "0012_company_member_access"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("rental_booking"):
        op.create_table(
            "rental_booking",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("listing_id", sa.Integer(), sa.ForeignKey("listing.id"), nullable=False),
            sa.Column("buyer_company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
            sa.Column("requested_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("start_date", sa.Date(), nullable=False),
            sa.Column("end_date", sa.Date(), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("buyer_note", sa.String(length=1000), nullable=False, server_default=""),
            sa.Column("supplier_note", sa.String(length=1000), nullable=False, server_default=""),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="requested"),
            sa.Column("reviewed_by_user_id", sa.Integer(), sa.ForeignKey("user.id")),
            sa.Column("reviewed_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("end_date >= start_date", name="ck_rental_booking_date_order"),
            sa.CheckConstraint("quantity > 0", name="ck_rental_booking_quantity_positive"),
            sa.CheckConstraint("status IN ('requested','confirmed','rejected','cancelled','completed')", name="ck_rental_booking_status"),
        )
    inspector = sa.inspect(bind)
    indexes = {item["name"] for item in inspector.get_indexes("rental_booking")}
    for name, columns in (
        ("ix_rental_booking_listing_id", ["listing_id"]),
        ("ix_rental_booking_buyer_company_id", ["buyer_company_id"]),
        ("ix_rental_booking_listing_dates_status", ["listing_id", "start_date", "end_date", "status"]),
    ):
        if name not in indexes:
            op.create_index(name, "rental_booking", columns)


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("rental_booking"):
        indexes = {item["name"] for item in inspector.get_indexes("rental_booking")}
        for name in ("ix_rental_booking_listing_dates_status", "ix_rental_booking_buyer_company_id", "ix_rental_booking_listing_id"):
            if name in indexes:
                op.drop_index(name, table_name="rental_booking")
        op.drop_table("rental_booking")
