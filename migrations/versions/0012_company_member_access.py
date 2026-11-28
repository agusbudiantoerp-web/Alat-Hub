"""Add company-controlled member access status.

Revision ID: 0012_company_member_access
Revises: 0011_company_team_members
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa


revision = "0012_company_member_access"
down_revision = "0011_company_team_members"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("user"):
        raise RuntimeError("user table is missing; run the baseline migration first.")
    columns = {item["name"] for item in inspector.get_columns("user")}
    if "company_member_active" not in columns:
        op.add_column(
            "user",
            sa.Column(
                "company_member_active",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
        )


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("user"):
        columns = {item["name"] for item in inspector.get_columns("user")}
        if "company_member_active" in columns:
            op.drop_column("user", "company_member_active")
