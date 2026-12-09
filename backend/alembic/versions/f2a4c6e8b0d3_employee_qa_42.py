"""Roadmap 42: built-in casual, sick and earned leave skip holidays; "lower is better" key results (2026-12-09)

Revision ID: f2a4c6e8b0d3
Revises: e1a3c5e7f9b2
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f2a4c6e8b0d3'
down_revision: Union[str, None] = 'e1a3c5e7f9b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE leave_types SET holidays = 'skipped' "
               "WHERE builtin AND code IN ('casual', 'sick', 'earned') AND holidays = 'charged'")
    op.add_column('goals', sa.Column('lower_is_better', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('goals', sa.Column('start_value', sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column('goals', 'start_value')
    op.drop_column('goals', 'lower_is_better')
    op.execute("UPDATE leave_types SET holidays = 'charged' "
               "WHERE builtin AND code IN ('casual', 'sick', 'earned') AND holidays = 'skipped'")
