"""Track RFQ invitation lifecycle timestamps.

Revision ID: 0007_rfq_invitation_status_timestamp
Revises: 0006_rfq_invitations
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa


revision = "0007_rfq_invitation_status_timestamp"
down_revision = "0006_rfq_invitations"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("rfq_invitation"):
        raise RuntimeError("Tabel rfq_invitation belum tersedia; jalankan migrasi 0006 terlebih dahulu.")
    columns = {item["name"] for item in inspector.get_columns("rfq_invitation")}
    if "status_changed_at" not in columns:
        op.add_column(
            "rfq_invitation",
            sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True),
        )
    op.execute(sa.text(
        "UPDATE rfq_invitation SET status_changed_at = created_at WHERE status_changed_at IS NULL"
    ))


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("rfq_invitation"):
        columns = {item["name"] for item in inspector.get_columns("rfq_invitation")}
        if "status_changed_at" in columns:
            op.drop_column("rfq_invitation", "status_changed_at")
