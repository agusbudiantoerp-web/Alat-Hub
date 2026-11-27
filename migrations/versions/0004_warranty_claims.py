"""Add explicit quotation warranty terms and auditable warranty claims.

Revision ID: 0004_warranty_claims
Revises: 0003_order_deliveries
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_warranty_claims"
down_revision = "0003_order_deliveries"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    quote_columns = {column["name"] for column in inspector.get_columns("quote")}
    if "warranty_terms" not in quote_columns:
        op.add_column(
            "quote",
            sa.Column(
                "warranty_terms",
                sa.String(length=500),
                nullable=False,
                server_default="Tidak dicantumkan",
            ),
        )

    if not inspector.has_table("warranty_claim"):
        op.create_table(
            "warranty_claim",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("order_id", sa.Integer(), sa.ForeignKey("order.id"), nullable=False),
            sa.Column("buyer_company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
            sa.Column("supplier_company_id", sa.Integer(), sa.ForeignKey("company.id"), nullable=False),
            sa.Column("opened_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("category", sa.String(length=24), nullable=False),
            sa.Column("description", sa.String(length=2000), nullable=False),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="open"),
            sa.Column("resolution", sa.String(length=1000), nullable=False, server_default=""),
            sa.Column("resolved_by_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "category IN ('defect','performance','missing_parts','other')",
                name="ck_warranty_claim_category",
            ),
            sa.CheckConstraint(
                "status IN ('open','under_review','approved','rejected','resolved')",
                name="ck_warranty_claim_status",
            ),
        )
    inspector = sa.inspect(bind)
    existing_indexes = {item["name"] for item in inspector.get_indexes("warranty_claim")}
    if "ix_warranty_claim_order_id" not in existing_indexes:
        op.create_index("ix_warranty_claim_order_id", "warranty_claim", ["order_id"])

    if not inspector.has_table("warranty_claim_event"):
        op.create_table(
            "warranty_claim_event",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("claim_id", sa.Integer(), sa.ForeignKey("warranty_claim.id"), nullable=False),
            sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
            sa.Column("event_type", sa.String(length=40), nullable=False),
            sa.Column("from_status", sa.String(length=24), nullable=True),
            sa.Column("to_status", sa.String(length=24), nullable=False),
            sa.Column("note", sa.String(length=1000), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    inspector = sa.inspect(bind)
    existing_indexes = {item["name"] for item in inspector.get_indexes("warranty_claim_event")}
    if "ix_warranty_claim_event_claim_id" not in existing_indexes:
        op.create_index("ix_warranty_claim_event_claim_id", "warranty_claim_event", ["claim_id"])

    if bind.dialect.name == "sqlite":
        op.execute("""
            CREATE TRIGGER IF NOT EXISTS warranty_claim_event_no_update
            BEFORE UPDATE ON warranty_claim_event
            BEGIN SELECT RAISE(ABORT, 'warranty claim events are append-only'); END;
        """)
        op.execute("""
            CREATE TRIGGER IF NOT EXISTS warranty_claim_event_no_delete
            BEFORE DELETE ON warranty_claim_event
            BEGIN SELECT RAISE(ABORT, 'warranty claim events are append-only'); END;
        """)
    elif bind.dialect.name == "postgresql":
        op.execute("""
            CREATE OR REPLACE FUNCTION alathub_reject_warranty_event_mutation()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'warranty claim events are append-only';
            END;
            $$;
        """)
        op.execute("DROP TRIGGER IF EXISTS warranty_claim_event_no_mutation ON warranty_claim_event")
        op.execute("""
            CREATE TRIGGER warranty_claim_event_no_mutation
            BEFORE UPDATE OR DELETE ON warranty_claim_event
            FOR EACH ROW EXECUTE FUNCTION alathub_reject_warranty_event_mutation();
        """)


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS warranty_claim_event_no_update")
        op.execute("DROP TRIGGER IF EXISTS warranty_claim_event_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS warranty_claim_event_no_mutation ON warranty_claim_event")
        op.execute("DROP FUNCTION IF EXISTS alathub_reject_warranty_event_mutation()")
    op.drop_index("ix_warranty_claim_event_claim_id", table_name="warranty_claim_event")
    op.drop_table("warranty_claim_event")
    op.drop_index("ix_warranty_claim_order_id", table_name="warranty_claim")
    op.drop_table("warranty_claim")
    op.drop_column("quote", "warranty_terms")
