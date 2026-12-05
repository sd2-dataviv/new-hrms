"""Phase 7 B: WhatsApp / SMS messages to employees

- message_logs: each message sent (or recorded in test mode).
- employees.whatsapp_opt_in, whatsapp_opt_in_at: the employee's consent.

Revision ID: a9b0c1d2e3f5
Revises: f8a9b0c1d2e4
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a9b0c1d2e3f5'
down_revision: Union[str, None] = 'f8a9b0c1d2e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column('employees', sa.Column('whatsapp_opt_in', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('employees', sa.Column('whatsapp_opt_in_at', sa.DateTime(), nullable=True))
    op.create_table(
        'message_logs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=True),
        sa.Column('channel', sa.String(length=10), nullable=False),
        sa.Column('to', sa.String(length=20), nullable=False),
        sa.Column('event', sa.String(length=30), nullable=False),
        sa.Column('language', sa.String(length=5), nullable=False),
        sa.Column('template', sa.String(length=80), nullable=True),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('provider', sa.String(length=10), nullable=False),
        sa.Column('provider_id', sa.String(length=100), nullable=True),
        sa.Column('error', sa.String(length=300), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('sent_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_message_logs_id', 'message_logs', ['id'])
    op.create_index('ix_message_logs_employee_id', 'message_logs', ['employee_id'])


def downgrade() -> None:
    op.drop_table('message_logs')
    op.drop_column('employees', 'whatsapp_opt_in_at')
    op.drop_column('employees', 'whatsapp_opt_in')
