"""Add transaction reviews and review-report moderation.

Revision ID: 0033_order_reviews
Revises: 0032_rfq_site_visits
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa

revision = "0033_order_reviews"
down_revision = "0032_rfq_site_visits"
branch_labels = None
depends_on = None

REVIEW = "order_review"
REPORT = "order_review_report"
REVIEW_COLUMNS = {
    "id", "order_id", "reviewer_company_id", "target_company_id",
    "reviewer_user_id", "rating", "body", "status", "submitted_at",
    "moderated_by_user_id", "moderated_at", "moderation_reason",
}
REPORT_COLUMNS = {
    "id", "review_id", "reporter_user_id", "reporter_company_id",
    "reason", "status", "created_at",
}
REVIEW_CHECKS = {
    "ck_order_review_rating_range",
    "ck_order_review_distinct_companies",
    "ck_order_review_status",
    "ck_order_review_body_length",
}
REPORT_CHECKS = {
    "ck_order_review_report_status",
    "ck_order_review_report_reason_nonempty",
}
INDEXES = {
    REVIEW: {
        "ix_order_review_order_id": ["order_id"],
        "ix_order_review_reviewer_company_id": ["reviewer_company_id"],
        "ix_order_review_target_company_id": ["target_company_id"],
        "ix_order_review_order_status": ["order_id", "status"],
        "ix_order_review_target_status": ["target_company_id", "status"],
    },
    REPORT: {
        "ix_order_review_report_review_id": ["review_id"],
        "ix_order_review_report_reporter_company_id": ["reporter_company_id"],
        "ix_order_review_report_status": ["status"],
    },
}


def _create_review():
    op.create_table(
        REVIEW,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("order.id"), nullable=False),
        sa.Column("reviewer_company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
        sa.Column("target_company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
        sa.Column("reviewer_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("body", sa.String(length=1500), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="submitted"),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("moderated_by_user_id", sa.Integer(), sa.ForeignKey("user.id")),
        sa.Column("moderated_at", sa.DateTime(timezone=True)),
        sa.Column("moderation_reason", sa.String(length=500), nullable=False, server_default=""),
        sa.UniqueConstraint("order_id", "reviewer_company_id", name="uq_order_review_reviewer_company"),
        sa.CheckConstraint("rating >= 1 AND rating <= 5", name="ck_order_review_rating_range"),
        sa.CheckConstraint("reviewer_company_id != target_company_id", name="ck_order_review_distinct_companies"),
        sa.CheckConstraint("status IN ('submitted','published','hidden','removed')", name="ck_order_review_status"),
        sa.CheckConstraint("length(body) <= 1500", name="ck_order_review_body_length"),
    )


def _create_report():
    op.create_table(
        REPORT,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("review_id", sa.Integer(), sa.ForeignKey("order_review.id"), nullable=False),
        sa.Column("reporter_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
        sa.Column("reporter_company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("review_id", "reporter_company_id", name="uq_order_review_report_company"),
        sa.CheckConstraint("status IN ('open','resolved','dismissed')", name="ck_order_review_report_status"),
        sa.CheckConstraint("length(trim(reason)) > 0", name="ck_order_review_report_reason_nonempty"),
    )


def _reconcile_table(table, required_columns, required_checks):
    inspector = sa.inspect(op.get_bind())
    present = {column["name"] for column in inspector.get_columns(table)}
    missing = required_columns - present
    if missing:
        raise RuntimeError(
            f"Existing {table} metadata is incompatible with revision 0033; "
            f"missing columns: {', '.join(sorted(missing))}. No data was changed."
        )
    checks = {item.get("name") for item in inspector.get_check_constraints(table)}
    if not required_checks.issubset(checks):
        raise RuntimeError(
            f"Existing {table} metadata lacks checks: "
            f"{', '.join(sorted(required_checks - checks))}. No data was changed."
        )


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(REVIEW):
        _create_review()
    else:
        _reconcile_table(REVIEW, REVIEW_COLUMNS, REVIEW_CHECKS)
    inspector = sa.inspect(bind)
    if not inspector.has_table(REPORT):
        _create_report()
    else:
        _reconcile_table(REPORT, REPORT_COLUMNS, REPORT_CHECKS)
    for table, indexes in INDEXES.items():
        present = {item["name"] for item in sa.inspect(bind).get_indexes(table)}
        for name, columns in indexes.items():
            if name not in present:
                op.create_index(name, table, columns)
    # Metadata bootstrap may have created these tables before Alembic; ensure
    # the unique constraints are present as well as the check constraints.
    for table, constraint in (
        (REVIEW, "uq_order_review_reviewer_company"),
        (REPORT, "uq_order_review_report_company"),
    ):
        unique_names = {item.get("name") for item in sa.inspect(bind).get_unique_constraints(table)}
        if constraint not in unique_names:
            raise RuntimeError(f"Existing {table} metadata lacks required unique constraint {constraint}.")


def downgrade():
    bind = op.get_bind()
    for table, indexes in reversed(list(INDEXES.items())):
        if not sa.inspect(bind).has_table(table):
            continue
        present = {item["name"] for item in sa.inspect(bind).get_indexes(table)}
        for name in reversed(list(indexes)):
            if name in present:
                op.drop_index(name, table_name=table)
    if sa.inspect(bind).has_table(REPORT):
        op.drop_table(REPORT)
    if sa.inspect(bind).has_table(REVIEW):
        op.drop_table(REVIEW)
