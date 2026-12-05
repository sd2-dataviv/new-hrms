"""Shifts and the shift roster

Adds `shifts` (each one a full attendance policy: hours, grace, lunch and
check-out windows, half-day / overtime thresholds, overtime multipliers, weekly
offs) and `shift_assignments` (who works which shift, from when).

Seeds one default shift, "General", with exactly the rules that were
hard-coded until now (10:00-19:00, late after 10:30, lunch 12-15, check-out
from 17:00, < 4 h half day, > 9 h overtime at 1.5x, Sunday off), so every
existing day is judged the same as before. No attendance row is touched.

Revision ID: e5f6a7b8c9d1
Revises: d4e5f6a7b8c0
"""
from datetime import time
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e5f6a7b8c9d1'
down_revision: Union[str, None] = 'd4e5f6a7b8c0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    shifts = op.create_table(
        'shifts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('start_time', sa.Time(), nullable=False),
        sa.Column('end_time', sa.Time(), nullable=False),
        sa.Column('grace_minutes', sa.Integer(), nullable=False, server_default='30'),
        sa.Column('lunch_start', sa.Time(), nullable=False),
        sa.Column('lunch_end', sa.Time(), nullable=False),
        sa.Column('checkout_from', sa.Time(), nullable=False),
        sa.Column('half_day_minutes', sa.Integer(), nullable=False, server_default='240'),
        sa.Column('overtime_after_minutes', sa.Integer(), nullable=False, server_default='540'),
        sa.Column('overtime_multiplier', sa.Float(), nullable=False, server_default='1.5'),
        sa.Column('holiday_ot_multiplier', sa.Float(), nullable=False, server_default='1.5'),
        sa.Column('weekly_offs', sa.JSON(), nullable=False),
        sa.Column('is_default', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name', name='uq_shifts_name'),
    )
    op.create_index('ix_shifts_id', 'shifts', ['id'])

    op.create_table(
        'shift_assignments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('shift_id', sa.Integer(), nullable=False),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('end_date', sa.Date(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE',
                                name='fk_shift_assignments_employee_id'),
        sa.ForeignKeyConstraint(['shift_id'], ['shifts.id'], name='fk_shift_assignments_shift_id'),
        sa.ForeignKeyConstraint(['created_by'], ['employees.id'], name='fk_shift_assignments_created_by'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_shift_assignments_id', 'shift_assignments', ['id'])
    op.create_index('ix_shift_assignments_employee_id', 'shift_assignments', ['employee_id'])
    op.create_index('ix_shift_assignments_shift_id', 'shift_assignments', ['shift_id'])

    op.bulk_insert(shifts, [{
        'name': 'General',
        'start_time': time(10, 0),
        'end_time': time(19, 0),
        'grace_minutes': 30,
        'lunch_start': time(12, 0),
        'lunch_end': time(15, 0),
        'checkout_from': time(17, 0),
        'half_day_minutes': 240,
        'overtime_after_minutes': 540,
        'overtime_multiplier': 1.5,
        'holiday_ot_multiplier': 1.5,
        'weekly_offs': [6],
        'is_default': True,
        'is_active': True,
    }])


def downgrade() -> None:
    op.drop_index('ix_shift_assignments_shift_id', table_name='shift_assignments')
    op.drop_index('ix_shift_assignments_employee_id', table_name='shift_assignments')
    op.drop_index('ix_shift_assignments_id', table_name='shift_assignments')
    op.drop_table('shift_assignments')
    op.drop_index('ix_shifts_id', table_name='shifts')
    op.drop_table('shifts')
