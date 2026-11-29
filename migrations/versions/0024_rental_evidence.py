"""Add private evidence files to rental handover, condition and return records.

Revision ID: 0024_rental_evidence
Revises: 0023_rental_cancellation_reason
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0024_rental_evidence"
down_revision = "0023_rental_cancellation_reason"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("rental_evidence"):
        op.create_table(
            "rental_evidence",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("rental_booking_id", sa.Integer(), sa.ForeignKey("rental_booking.id"), nullable=False),
            sa.Column("uploaded_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("evidence_type", sa.String(length=24), nullable=False),
            sa.Column("storage_name", sa.String(length=80), nullable=False, unique=True),
            sa.Column("original_name", sa.String(length=255), nullable=False),
            sa.Column("content_type", sa.String(length=32), nullable=False),
            sa.Column("size_bytes", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("evidence_type IN ('handover','condition','return')", name="ck_rental_evidence_type"),
            sa.CheckConstraint("size_bytes > 0 AND size_bytes <= 10485760", name="ck_rental_evidence_size"),
        )
        inspector = sa.inspect(bind)
    existing = {item["name"] for item in inspector.get_indexes("rental_evidence")}
    if "ix_rental_evidence_rental_booking_id" not in existing:
        op.create_index("ix_rental_evidence_rental_booking_id", "rental_evidence", ["rental_booking_id"])


def downgrade():
    op.drop_index("ix_rental_evidence_rental_booking_id", table_name="rental_evidence")
    op.drop_table("rental_evidence")
