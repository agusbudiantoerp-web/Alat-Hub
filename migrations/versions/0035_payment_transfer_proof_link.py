"""Bind manual payment attempts to their exact transfer proof.

Revision ID: 0035_payment_transfer_proof_link
Revises: 0034_midtrans_reconciliation_fair_queue
Create Date: 2026-12-13
"""
from alembic import op
import sqlalchemy as sa

revision = "0035_payment_transfer_proof_link"
down_revision = "0034_midtrans_reconciliation_fair_queue"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {item["name"] for item in sa.inspect(bind).get_columns("payment_record")}
    if "proof_document_id" not in columns:
        op.add_column(
            "payment_record",
            sa.Column(
                "proof_document_id",
                sa.Integer(),
                sa.ForeignKey("order_document.id", name="fk_payment_record_proof_document"),
                nullable=True,
            ),
        )


def downgrade():
    bind = op.get_bind()
    columns = {item["name"] for item in sa.inspect(bind).get_columns("payment_record")}
    if "proof_document_id" in columns:
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table("payment_record") as batch_op:
                batch_op.drop_column("proof_document_id")
        else:
            op.drop_column("payment_record", "proof_document_id")
