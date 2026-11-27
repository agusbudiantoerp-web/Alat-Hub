"""Preserve company verification state across suspension and restoration.

Revision ID: 0008_company_suspension_state
Revises: 0007_rfq_invite_status_ts
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa


revision = "0008_company_suspension_state"
down_revision = "0007_rfq_invite_status_ts"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("company"):
        raise RuntimeError("Tabel company belum tersedia; jalankan baseline migration terlebih dahulu.")
    columns = {item["name"] for item in inspector.get_columns("company")}
    if "suspended_from_status" not in columns:
        op.add_column(
            "company",
            sa.Column("suspended_from_status", sa.String(length=24), nullable=True),
        )
    # Existing suspended companies cannot be unambiguously reconstructed.
    # Use pending as a fail-safe for legacy records without a recoverable prior status.
    op.execute(sa.text(
        "UPDATE company SET suspended_from_status = 'pending' "
        "WHERE verification_status = 'suspended' AND suspended_from_status IS NULL"
    ))


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("company"):
        columns = {item["name"] for item in inspector.get_columns("company")}
        if "suspended_from_status" in columns:
            op.drop_column("company", "suspended_from_status")
