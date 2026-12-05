"""Run payroll: draft / final payroll records and payroll runs

- payroll_records.status (draft / final), finalized_at, finalized_by. Records that
  exist already become "final", so employees keep seeing the payslips they saw.
- payroll_runs: one row per "Run payroll" (manual or the monthly automatic run).

Revision ID: d6e7f8a9b0c2
Revises: c5d6e7f8a9b1
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'd6e7f8a9b0c2'
down_revision: Union[str, None] = 'c5d6e7f8a9b1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column('payroll_records', sa.Column('status', sa.String(length=10), nullable=False, server_default='final'))
    op.alter_column('payroll_records', 'status', server_default='draft')
    op.add_column('payroll_records', sa.Column('finalized_at', sa.DateTime(), nullable=True))
    op.add_column('payroll_records', sa.Column('finalized_by', sa.Integer(),
                                               sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True))
    op.create_table(
        'payroll_runs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('month', sa.Integer(), nullable=False),
        sa.Column('entity_id', sa.Integer(), sa.ForeignKey('legal_entities.id', ondelete='SET NULL'), nullable=True),
        sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('trigger', sa.String(length=10), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('total', sa.Integer(), nullable=False),
        sa.Column('done', sa.Integer(), nullable=False),
        sa.Column('ok', sa.Integer(), nullable=False),
        sa.Column('warned', sa.Integer(), nullable=False),
        sa.Column('failed', sa.Integer(), nullable=False),
        sa.Column('locked', sa.Integer(), nullable=False),
        sa.Column('results', sa.JSON(), nullable=False),
        sa.Column('error', sa.String(length=500), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_payroll_runs_id', 'payroll_runs', ['id'])


def downgrade() -> None:
    op.drop_table('payroll_runs')
    op.drop_column('payroll_records', 'finalized_by')
    op.drop_column('payroll_records', 'finalized_at')
    op.drop_column('payroll_records', 'status')
