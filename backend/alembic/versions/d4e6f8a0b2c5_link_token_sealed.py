"""Phase 11 C: candidate_links.token_sealed (the link, encrypted, so HR can show it again)

Revision ID: d4e6f8a0b2c5
Revises: c3e5a7b9d1f2
"""
import sqlalchemy as sa
from alembic import op

revision = "d4e6f8a0b2c5"
down_revision = "c3e5a7b9d1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("candidate_links", sa.Column("token_sealed", sa.String(300), nullable=True))


def downgrade() -> None:
    op.drop_column("candidate_links", "token_sealed")
