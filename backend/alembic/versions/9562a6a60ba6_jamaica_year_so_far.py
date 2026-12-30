"""§83: a Jamaican company's year so far from the old payroll. ytd_figures.social_items holds an imported month's
NIS, NHT, Education Tax, PAYE, HEART and pension lines (both sides), as a payslip does. Additive.

Revision ID: 9562a6a60ba6
Revises: 70edb1219965
Create Date: 2026-12-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '9562a6a60ba6'
down_revision: Union[str, None] = '70edb1219965'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('ytd_figures', sa.Column('social_items', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('ytd_figures', 'social_items')
