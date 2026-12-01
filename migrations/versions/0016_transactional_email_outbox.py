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
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("email_outbox"):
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
    inspector = sa.inspect(bind)
    indexes = {item["name"] for item in inspector.get_indexes("email_outbox")}
    for name, columns, unique in (
        ("ix_email_outbox_idempotency_key", ["idempotency_key"], True),
        ("ix_email_outbox_recipient_email", ["recipient_email"], False),
        ("ix_email_outbox_status", ["status"], False),
        ("ix_email_outbox_next_attempt_at", ["next_attempt_at"], False),
        ("ix_email_outbox_due", ["status", "next_attempt_at", "id"], False),
    ):
        if name not in indexes:
            op.create_index(name, "email_outbox", columns, unique=unique)

def downgrade():
    op.drop_index("ix_email_outbox_due", table_name="email_outbox")
    op.drop_index("ix_email_outbox_next_attempt_at", table_name="email_outbox")
    op.drop_index("ix_email_outbox_status", table_name="email_outbox")
    op.drop_index("ix_email_outbox_recipient_email", table_name="email_outbox")
    op.drop_index("ix_email_outbox_idempotency_key", table_name="email_outbox")
    op.drop_table("email_outbox")
