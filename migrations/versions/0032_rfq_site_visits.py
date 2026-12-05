"""Add tenant-scoped RFQ site visit scheduling.

Revision ID: 0032_rfq_site_visits
Revises: 0031_rental_cancel_before_handover
Create Date: 2026-12-02
"""
from alembic import op
import sqlalchemy as sa

revision = "0032_rfq_site_visits"
down_revision = "0031_rental_cancel_before_handover"
branch_labels = None
depends_on = None

TABLE = "rfq_site_visit"
INDEXES = {
    "ix_rfq_site_visit_rfq_id": ["rfq_id"],
    "ix_rfq_site_visit_buyer_company_id": ["buyer_company_id"],
    "ix_rfq_site_visit_supplier_company_id": ["supplier_company_id"],
}
REQUIRED_COLUMNS = {
    "id", "rfq_id", "buyer_company_id", "supplier_company_id",
    "requested_by_user_id", "visit_at", "location", "agenda", "status",
    "supplier_response", "created_at",
}


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    # create_app may bootstrap a brand-new local/test database from model
    # metadata before Flask-Migrate runs. Reconcile that safe, empty-table
    # bootstrap rather than failing with DuplicateTable on the first upgrade.
    if not inspector.has_table(TABLE):
        op.create_table(
            TABLE,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("rfq_id", sa.Integer(), sa.ForeignKey("rfq.id"), nullable=False),
            sa.Column("buyer_company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
            sa.Column("supplier_company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
            sa.Column("requested_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("visit_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("location", sa.String(length=250), nullable=False),
            sa.Column("agenda", sa.Text(), nullable=False, server_default=""),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="requested"),
            sa.Column("supplier_response", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("status IN ('requested','accepted','declined','cancelled')",
                              name="ck_rfq_site_visit_status"),
            sa.CheckConstraint("buyer_company_id != supplier_company_id",
                              name="ck_rfq_site_visit_distinct_companies"),
        )
        inspector = sa.inspect(bind)
    else:
        present = {column["name"] for column in inspector.get_columns(TABLE)}
        missing = REQUIRED_COLUMNS - present
        if missing:
            raise RuntimeError(
                f"Existing {TABLE} table is not compatible with migration 0032; "
                f"missing columns: {', '.join(sorted(missing))}. Review manually; no data was changed."
            )
        checks = {item.get("name") for item in inspector.get_check_constraints(TABLE)}
        required_checks = {"ck_rfq_site_visit_status", "ck_rfq_site_visit_distinct_companies"}
        if not required_checks.issubset(checks):
            raise RuntimeError(
                f"Existing {TABLE} table lacks required integrity checks: "
                f"{', '.join(sorted(required_checks - checks))}. Review manually."
            )
    present_indexes = {item["name"] for item in sa.inspect(bind).get_indexes(TABLE)}
    for name, columns in INDEXES.items():
        if name not in present_indexes:
            op.create_index(name, TABLE, columns)


def downgrade():
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(TABLE):
        return
    present_indexes = {item["name"] for item in sa.inspect(bind).get_indexes(TABLE)}
    for name in reversed(list(INDEXES)):
        if name in present_indexes:
            op.drop_index(name, table_name=TABLE)
    op.drop_table(TABLE)
