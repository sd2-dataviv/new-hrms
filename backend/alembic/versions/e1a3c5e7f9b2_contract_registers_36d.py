"""Roadmap 36 D: a site's register format pack (HR's pick; null = from the site's rules and state) (2026-12-09)

Revision ID: e1a3c5e7f9b2
Revises: d8f0b2c4e6a7
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'e1a3c5e7f9b2'
down_revision: Union[str, None] = 'd8f0b2c4e6a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('locations', sa.Column('register_pack', sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column('locations', 'register_pack')
