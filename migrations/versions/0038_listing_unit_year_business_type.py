"""Add unit year and explicit sale/rental business classification.

Revision ID: 0038_listing_unit_year_business_type
Revises: 0037_midtrans_provider_adjustment_ledger
Create Date: 2026-12-16
"""
from alembic import op
import sqlalchemy as sa


revision = "0038_listing_unit_year_business_type"
down_revision = "0037_midtrans_provider_adjustment_ledger"
branch_labels = None
depends_on = None


TABLE = "listing"


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(TABLE):
        raise RuntimeError("Cannot add listing metadata because the listing table is missing.")

    columns = {column["name"] for column in inspector.get_columns(TABLE)}
    if "business_type" not in columns:
        op.add_column(
            TABLE,
            sa.Column(
                "business_type",
                sa.String(length=12),
                nullable=False,
                server_default="sale",
            ),
        )
    if "unit_year" not in columns:
        op.add_column(TABLE, sa.Column("unit_year", sa.Integer(), nullable=True))

    # Backfill existing rentals without changing the legacy listing_type values
    # used by rental booking workflows. Other existing listings are sales.
    op.execute(sa.text(
        "UPDATE listing "
        "SET business_type = CASE "
        "WHEN listing_type = 'rental' THEN 'rental' ELSE 'sale' END "
        "WHERE business_type IS NULL OR business_type NOT IN ('sale', 'rental') "
        "OR (listing_type = 'rental' AND business_type = 'sale')"
    ))


def downgrade():
    # This revision conditionally adopts columns that may already exist on an
    # installation outside Alembic's recorded history. We cannot safely tell
    # whether this revision created them or whether they contain pre-existing
    # listing metadata. Retain both columns on downgrade rather than risk
    # deleting unit-year or sale/rental classification data.
    # A future explicit archival migration can remove them after review.
    pass
