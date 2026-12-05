"""Phase 5 A: short leave, comp-off, carry-forward, two-level approval, weekly-off scheduler

- leave_requests: start_time, end_time, hours (short leave); manager_approved_by,
  manager_approved_at (HR approves after the manager).
- leave_balances: carried_days (brought from last year, part of total_days).
- comp_off_credits: comp-off earned on a holiday / weekly off.
- weekly_off_overrides: one person's day made off / working (the Roster).

Revision ID: d0e1f2a3b4c6
Revises: c9d0e1f2a3b5
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'd0e1f2a3b4c6'
down_revision: Union[str, None] = 'c9d0e1f2a3b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    with op.batch_alter_table('leave_requests') as b:
        b.add_column(sa.Column('start_time', sa.Time(), nullable=True))
        b.add_column(sa.Column('end_time', sa.Time(), nullable=True))
        b.add_column(sa.Column('hours', sa.Float(), nullable=True))
        b.add_column(sa.Column('manager_approved_by', sa.Integer(), nullable=True))
        b.add_column(sa.Column('manager_approved_at', sa.DateTime(), nullable=True))
        b.create_foreign_key('fk_leave_requests_manager_approved_by', 'employees', ['manager_approved_by'], ['id'])
    with op.batch_alter_table('leave_balances') as b:
        b.add_column(sa.Column('carried_days', sa.Float(), nullable=False, server_default='0'))

    op.create_table(
        'comp_off_credits',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('worked_date', sa.Date(), nullable=False),
        sa.Column('days', sa.Float(), nullable=False),
        sa.Column('reason', sa.String(length=500), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False, server_default='pending'),
        sa.Column('decided_by', sa.Integer(), nullable=True),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('decision_note', sa.String(length=500), nullable=True),
        sa.Column('expires_on', sa.Date(), nullable=False),
        sa.Column('used_days', sa.Float(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['decided_by'], ['employees.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('employee_id', 'worked_date', name='uq_comp_off_day'),
    )
    op.create_index('ix_comp_off_credits_id', 'comp_off_credits', ['id'])
    op.create_index('ix_comp_off_credits_employee_id', 'comp_off_credits', ['employee_id'])

    op.create_table(
        'weekly_off_overrides',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('is_off', sa.Boolean(), nullable=False),
        sa.Column('set_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['set_by'], ['employees.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('employee_id', 'date', name='uq_weekly_off_day'),
    )
    op.create_index('ix_weekly_off_overrides_id', 'weekly_off_overrides', ['id'])
    op.create_index('ix_weekly_off_overrides_employee_id', 'weekly_off_overrides', ['employee_id'])


def downgrade() -> None:
    op.drop_index('ix_weekly_off_overrides_employee_id', table_name='weekly_off_overrides')
    op.drop_index('ix_weekly_off_overrides_id', table_name='weekly_off_overrides')
    op.drop_table('weekly_off_overrides')
    op.drop_index('ix_comp_off_credits_employee_id', table_name='comp_off_credits')
    op.drop_index('ix_comp_off_credits_id', table_name='comp_off_credits')
    op.drop_table('comp_off_credits')
    with op.batch_alter_table('leave_balances') as b:
        b.drop_column('carried_days')
    with op.batch_alter_table('leave_requests') as b:
        b.drop_constraint('fk_leave_requests_manager_approved_by', type_='foreignkey')
        for col in ('manager_approved_at', 'manager_approved_by', 'hours', 'end_time', 'start_time'):
            b.drop_column(col)
