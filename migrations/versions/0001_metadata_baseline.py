"""Create missing tables from the current SQLAlchemy metadata.

Revision ID: 0001_metadata_baseline
Revises:
Create Date: 2026-11-27
"""
from alembic import op
from app import db

revision = "0001_metadata_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Safe for a fresh database and idempotent for tables already created by init-db.
    # This baseline intentionally does not mutate existing table columns.
    db.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade():
    # Baseline is non-destructive by design; dropping production tables is unsafe.
    pass
