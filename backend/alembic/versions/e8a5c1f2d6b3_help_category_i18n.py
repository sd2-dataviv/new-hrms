"""29 A: help desk categories in Hindi / Arabic (2026-12-02)

Revision ID: e8a5c1f2d6b3
Revises: d7f4b0e3c5a2
"""
import sqlalchemy as sa
from alembic import op

revision = "e8a5c1f2d6b3"
down_revision = "d7f4b0e3c5a2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("help_categories", sa.Column("i18n", sa.JSON, nullable=True))


def downgrade():
    op.drop_column("help_categories", "i18n")
