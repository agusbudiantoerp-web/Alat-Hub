"""Add durable transactional email outbox.

Revision ID: 0016_transactional_email_outbox
Revises: 0015_midtrans_payment_lifecycle
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0016_transactional_email_outbox"
down_revision = "0015_midtrans_payment_lifecycle"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "email_outbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("idempotency_key", sa.String(length=64), nullable=False),
        sa.Column("recipient_email", sa.String(length=255), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('pending','retry','sent','dead')", name="ck_email_outbox_status"),
        sa.CheckConstraint("attempt_count >= 0", name="ck_email_outbox_attempts"),
    )
    op.create_index("ix_email_outbox_idempotency_key", "email_outbox", ["idempotency_key"], unique=True)
    op.create_index("ix_email_outbox_recipient_email", "email_outbox", ["recipient_email"])
    op.create_index("ix_email_outbox_status", "email_outbox", ["status"])
    op.create_index("ix_email_outbox_next_attempt_at", "email_outbox", ["next_attempt_at"])
    op.create_index("ix_email_outbox_due", "email_outbox", ["status", "next_attempt_at", "id"])


def downgrade():
    op.drop_index("ix_email_outbox_due", table_name="email_outbox")
    op.drop_index("ix_email_outbox_next_attempt_at", table_name="email_outbox")
    op.drop_index("ix_email_outbox_status", table_name="email_outbox")
    op.drop_index("ix_email_outbox_recipient_email", table_name="email_outbox")
    op.drop_index("ix_email_outbox_idempotency_key", table_name="email_outbox")
    op.drop_table("email_outbox")
