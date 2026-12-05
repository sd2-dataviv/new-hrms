"""Roadmap 25: why a camera won't open (the model's error code) and when it tries again.

Revision ID: e9a1c3d5f7b2
Revises: d7f9b1c3e5a8
"""
import sqlalchemy as sa
from alembic import op

revision = "e9a1c3d5f7b2"
down_revision = "d7f9b1c3e5a8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cameras", sa.Column("last_error_code", sa.String(20), nullable=True))
    op.add_column("cameras", sa.Column("next_try_at", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("cameras", "next_try_at")
    op.drop_column("cameras", "last_error_code")
