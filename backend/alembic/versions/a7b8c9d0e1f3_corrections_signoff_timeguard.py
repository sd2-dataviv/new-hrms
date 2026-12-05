"""Attendance corrections, timesheet sign-off and TimeGuard reviews

- attendance_corrections: an employee's request to change a day's times, and
  the manager's / HR's decision.
- timesheet_signoffs: one row per signed-off employee-month; while present,
  that month refuses edits and corrections.
- timeguard_reviews: HR's / the manager's verdict on one TimeGuard exception.

New tables only; nothing existing is touched.

Revision ID: a7b8c9d0e1f3
Revises: f6a7b8c9d0e2
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a7b8c9d0e1f3'
down_revision: Union[str, None] = 'f6a7b8c9d0e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        'attendance_corrections',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('login_time', sa.Time(), nullable=True),
        sa.Column('lunch_time', sa.Time(), nullable=True),
        sa.Column('logout_time', sa.Time(), nullable=True),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('original', sa.JSON(), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False, server_default='pending'),
        sa.Column('decided_by', sa.Integer(), nullable=True),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('decision_note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE',
                                name='fk_attendance_corrections_employee_id_employees'),
        sa.ForeignKeyConstraint(['decided_by'], ['employees.id'], ondelete='SET NULL',
                                name='fk_attendance_corrections_decided_by_employees'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_attendance_corrections_id', 'attendance_corrections', ['id'])
    op.create_index('ix_attendance_corrections_employee_id', 'attendance_corrections', ['employee_id'])
    op.create_index('ix_attendance_corrections_status', 'attendance_corrections', ['status'])

    op.create_table(
        'timesheet_signoffs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('month', sa.Integer(), nullable=False),
        sa.Column('signed_by', sa.Integer(), nullable=True),
        sa.Column('signed_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('note', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE',
                                name='fk_timesheet_signoffs_employee_id_employees'),
        sa.ForeignKeyConstraint(['signed_by'], ['employees.id'], ondelete='SET NULL',
                                name='fk_timesheet_signoffs_signed_by_employees'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('employee_id', 'year', 'month', name='uq_timesheet_signoffs_emp_month'),
    )
    op.create_index('ix_timesheet_signoffs_id', 'timesheet_signoffs', ['id'])
    op.create_index('ix_timesheet_signoffs_employee_id', 'timesheet_signoffs', ['employee_id'])

    op.create_table(
        'timeguard_reviews',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('key', sa.String(length=120), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('reviewed_by', sa.Integer(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE',
                                name='fk_timeguard_reviews_employee_id_employees'),
        sa.ForeignKeyConstraint(['reviewed_by'], ['employees.id'], ondelete='SET NULL',
                                name='fk_timeguard_reviews_reviewed_by_employees'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('key', name='uq_timeguard_reviews_key'),
    )
    op.create_index('ix_timeguard_reviews_id', 'timeguard_reviews', ['id'])
    op.create_index('ix_timeguard_reviews_employee_id', 'timeguard_reviews', ['employee_id'])


def downgrade() -> None:
    op.drop_table('timeguard_reviews')
    op.drop_table('timesheet_signoffs')
    op.drop_table('attendance_corrections')
