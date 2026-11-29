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
    op.create_index("ix_rental_booking_listing_id", "rental_booking", ["listing_id"])
    op.create_index("ix_rental_booking_buyer_company_id", "rental_booking", ["buyer_company_id"])
    op.create_index("ix_rental_booking_listing_dates_status", "rental_booking",
                    ["listing_id", "start_date", "end_date", "status"])


def downgrade():
    op.drop_index("ix_rental_booking_listing_dates_status", table_name="rental_booking")
    op.drop_index("ix_rental_booking_buyer_company_id", table_name="rental_booking")
    op.drop_index("ix_rental_booking_listing_id", table_name="rental_booking")
    op.drop_table("rental_booking")
