"""47 B: agent runs and the Agent Inbox's items (2026-12-15)

Revision ID: d1f3a5c7e9b2
Revises: c9e1a3b5d7f0
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'd1f3a5c7e9b2'
down_revision: Union[str, None] = 'c9e1a3b5d7f0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'agent_runs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('agent', sa.String(40), nullable=False),
        sa.Column('trigger', sa.String(10), nullable=False, server_default='schedule'),
        sa.Column('status', sa.String(8), nullable=False, server_default='running'),
        sa.Column('started_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('ended_at', sa.DateTime(), nullable=True),
        sa.Column('summary', sa.String(300), nullable=True),
        sa.Column('items', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('error', sa.String(300), nullable=True),
    )
    op.create_index('ix_agent_runs_agent', 'agent_runs', ['agent'])
    op.create_index('ix_agent_runs_started_at', 'agent_runs', ['started_at'])
    op.create_table(
        'agent_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('run_id', sa.Integer(), sa.ForeignKey('agent_runs.id', ondelete='CASCADE'), nullable=False),
        sa.Column('agent', sa.String(40), nullable=False),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=True),
        sa.Column('day', sa.Date(), nullable=True),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('detail', sa.Text(), nullable=True),
        sa.Column('evidence', sa.JSON(), nullable=True),
        sa.Column('action', sa.String(40), nullable=True),
        sa.Column('params', sa.JSON(), nullable=True),
        sa.Column('level', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('status', sa.String(16), nullable=False, server_default='suggested'),
        sa.Column('dedupe_key', sa.String(100), nullable=True),
        sa.Column('decided_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('result', sa.String(300), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    for col in ('run_id', 'agent', 'employee_id', 'status', 'dedupe_key', 'created_at'):
        op.create_index(f'ix_agent_items_{col}', 'agent_items', [col])


def downgrade() -> None:
    op.drop_table('agent_items')
    op.drop_table('agent_runs')
