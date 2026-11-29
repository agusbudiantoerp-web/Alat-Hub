"""Add single-use email password reset tokens.

Revision ID: 0026_password_reset_tokens
Revises: 0025_commission_receipt_reference_guard
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa


revision = "0026_password_reset_tokens"
down_revision = "0025_commission_receipt_reference_guard"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "user",
        sa.Column("auth_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.create_table(
        "password_reset_token",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_password_reset_token_user_id", "password_reset_token", ["user_id"])
    op.create_index("ix_password_reset_token_token_hash", "password_reset_token", ["token_hash"], unique=True)
    op.create_index("ix_password_reset_token_expires_at", "password_reset_token", ["expires_at"])
    op.create_index(
        "ix_password_reset_user_active",
        "password_reset_token",
        ["user_id", "used_at", "expires_at"],
    )


def downgrade():
    op.drop_index("ix_password_reset_user_active", table_name="password_reset_token")
    op.drop_index("ix_password_reset_token_expires_at", table_name="password_reset_token")
    op.drop_index("ix_password_reset_token_token_hash", table_name="password_reset_token")
    op.drop_index("ix_password_reset_token_user_id", table_name="password_reset_token")
    op.drop_table("password_reset_token")
    op.drop_column("user", "auth_version")
