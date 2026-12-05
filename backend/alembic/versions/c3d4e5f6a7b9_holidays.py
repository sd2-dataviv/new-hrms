"""Company holiday calendar

Adds `holidays` (date, name, optional location; NULL location = all offices).
New table only — no existing row is touched. The per-row
attendance_logs.is_holiday flag keeps working alongside it.

Revision ID: c3d4e5f6a7b9
Revises: b2c3d4e5f6a8
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c3d4e5f6a7b9'
down_revision: Union[str, None] = 'b2c3d4e5f6a8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        'holidays',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('location_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['location_id'], ['locations.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_holidays_id', 'holidays', ['id'])
    op.create_index('ix_holidays_date', 'holidays', ['date'])
    op.create_index('ix_holidays_location_id', 'holidays', ['location_id'])


def downgrade() -> None:
    op.drop_index('ix_holidays_location_id', table_name='holidays')
    op.drop_index('ix_holidays_date', table_name='holidays')
    op.drop_index('ix_holidays_id', table_name='holidays')
    op.drop_table('holidays')
