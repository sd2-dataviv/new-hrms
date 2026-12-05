"""Phase 5 C: scheduled timesheet reports

- report_schedules: daily / weekly / monthly reports, their recipients and scope.
- report_runs: each report made, with its Excel file.

Revision ID: f2a3b4c5d6e8
Revises: e1f2a3b4c5d7
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f2a3b4c5d6e8'
down_revision: Union[str, None] = 'e1f2a3b4c5d7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        'report_schedules',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('frequency', sa.String(length=10), nullable=False),
        sa.Column('send_time', sa.Time(), nullable=False),
        sa.Column('recipients', sa.JSON(), nullable=False),
        sa.Column('scope', sa.String(length=12), nullable=False, server_default='all'),
        sa.Column('scope_id', sa.Integer(), nullable=True),
        sa.Column('scope_value', sa.String(length=100), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('last_run_on', sa.Date(), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['created_by'], ['employees.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_report_schedules_id', 'report_schedules', ['id'])
    op.create_table(
        'report_runs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('schedule_id', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('start', sa.Date(), nullable=False),
        sa.Column('end', sa.Date(), nullable=False),
        sa.Column('scope_label', sa.String(length=150), nullable=False),
        sa.Column('recipients', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('filename', sa.String(length=150), nullable=False),
        sa.Column('content', sa.LargeBinary(), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['schedule_id'], ['report_schedules.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['created_by'], ['employees.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_report_runs_id', 'report_runs', ['id'])
    op.create_index('ix_report_runs_schedule_id', 'report_runs', ['schedule_id'])


def downgrade() -> None:
    op.drop_index('ix_report_runs_schedule_id', table_name='report_runs')
    op.drop_index('ix_report_runs_id', table_name='report_runs')
    op.drop_table('report_runs')
    op.drop_index('ix_report_schedules_id', table_name='report_schedules')
    op.drop_table('report_schedules')
