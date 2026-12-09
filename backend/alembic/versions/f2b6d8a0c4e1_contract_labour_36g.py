"""Roadmap 36 G: a work order's rule over its headcount cap (warn / refuse new workers)
(2026-12-08)

Revision ID: f2b6d8a0c4e1
Revises: e4a7c9d1f3b5
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f2b6d8a0c4e1'
down_revision: Union[str, None] = 'e4a7c9d1f3b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('contract_work_orders',
                  sa.Column('over_cap', sa.String(10), nullable=False, server_default='warn'))


def downgrade() -> None:
    op.drop_column('contract_work_orders', 'over_cap')
