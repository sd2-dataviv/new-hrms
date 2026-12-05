"""add lunch_time punch to attendance_logs

Revision ID: b1c2d3e4f5a6
Revises: 3344c4cc5a9d
Create Date: 2026-07-20 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b1c2d3e4f5a6'
down_revision: Union[str, None] = '3344c4cc5a9d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('attendance_logs', sa.Column('lunch_time', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('attendance_logs', 'lunch_time')
