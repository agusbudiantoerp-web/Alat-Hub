"""Add company team roles and secure invitation records.

Revision ID: 0011_company_team_members
Revises: 0010_refund_reference_guard
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa


revision = "0011_company_team_members"
down_revision = "0010_refund_reference_guard"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("user"):
        raise RuntimeError("user table is missing; run the baseline migration first.")

    user_columns = {item["name"] for item in inspector.get_columns("user")}
    if "company_role" not in user_columns:
        op.add_column(
            "user",
            sa.Column("company_role", sa.String(length=20), nullable=False, server_default="owner"),
        )

    inspector = sa.inspect(bind)
    if not inspector.has_table("company_invitation"):
        op.create_table(
            "company_invitation",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
            sa.Column("invited_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("company_role", sa.String(length=20), nullable=False),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("accepted_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("token_hash", name="uq_company_invitation_token_hash"),
        )

    inspector = sa.inspect(bind)
    indexes = {item["name"] for item in inspector.get_indexes("company_invitation")}
    unique_constraints = {
        item["name"]
        for item in inspector.get_unique_constraints("company_invitation")
        if item.get("name")
    }
    # The metadata baseline may have created this table without carrying over
    # the named uniqueness rule from this historical migration. Ensure the
    # invariant exists regardless of whether it is represented as a constraint
    # or as a standalone unique index.
    if (
        "uq_company_invitation_token_hash" not in indexes
        and "uq_company_invitation_token_hash" not in unique_constraints
    ):
        op.create_index(
            "uq_company_invitation_token_hash",
            "company_invitation",
            ["token_hash"],
            unique=True,
        )
        indexes.add("uq_company_invitation_token_hash")

    for name, column in (
        ("ix_company_invitation_company_id", "company_id"),
        ("ix_company_invitation_email", "email"),
    ):
        if name not in indexes:
            op.create_index(name, "company_invitation", [column])
    if "uq_company_invitation_pending_email" not in indexes:
        op.create_index(
            "uq_company_invitation_pending_email",
            "company_invitation",
            ["company_id", "email"],
            unique=True,
            sqlite_where=sa.text("status = 'pending'"),
            postgresql_where=sa.text("status = 'pending'"),
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("company_invitation"):
        indexes = {item["name"] for item in inspector.get_indexes("company_invitation")}
        for name in (
            "uq_company_invitation_pending_email",
            "ix_company_invitation_email",
            "ix_company_invitation_company_id",
        ):
            if name in indexes:
                op.drop_index(name, table_name="company_invitation")
        op.drop_table("company_invitation")
    inspector = sa.inspect(bind)
    if inspector.has_table("user"):
        columns = {item["name"] for item in inspector.get_columns("user")}
        if "company_role" in columns:
            op.drop_column("user", "company_role")
