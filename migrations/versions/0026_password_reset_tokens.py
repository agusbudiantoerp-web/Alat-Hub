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
    bind = op.get_bind()
    columns = {item["name"] for item in sa.inspect(bind).get_columns("user")}
    if "auth_version" not in columns:
        op.add_column("user", sa.Column("auth_version", sa.Integer(), nullable=False, server_default="1"))
    if not sa.inspect(bind).has_table("password_reset_token"):
        op.create_table(
            "password_reset_token",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("password_reset_token")}
    for name, cols, unique in (
        ("ix_password_reset_token_user_id", ["user_id"], False),
        ("ix_password_reset_token_token_hash", ["token_hash"], True),
        ("ix_password_reset_token_expires_at", ["expires_at"], False),
        ("ix_password_reset_user_active", ["user_id", "used_at", "expires_at"], False),
    ):
        if name not in indexes:
            op.create_index(name, "password_reset_token", cols, unique=unique)

def downgrade():
    op.drop_index("ix_password_reset_user_active", table_name="password_reset_token")
    op.drop_index("ix_password_reset_token_expires_at", table_name="password_reset_token")
    op.drop_index("ix_password_reset_token_token_hash", table_name="password_reset_token")
    op.drop_index("ix_password_reset_token_user_id", table_name="password_reset_token")
    op.drop_table("password_reset_token")
    op.drop_column("user", "auth_version")
