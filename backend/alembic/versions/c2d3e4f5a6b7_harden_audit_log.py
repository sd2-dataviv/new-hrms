"""harden audit_log: request context, status, resource

Adds the fields needed to investigate an incident: where a request came from,
whether it succeeded or was denied, and what resource it touched.

Revision ID: c2d3e4f5a6b7
Revises: b1c2d3e4f5a6
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c2d3e4f5a6b7'
down_revision: Union[str, None] = 'b1c2d3e4f5a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('audit_logs', sa.Column('ip_address', sa.String(length=45), nullable=True))
    op.add_column('audit_logs', sa.Column('user_agent', sa.String(length=400), nullable=True))
    # Existing rows predate the column; they were all successful actions, so
    # backfill with a server_default and keep it — the app always sets it now,
    # but the default means a raw INSERT can never leave status NULL.
    op.add_column(
        'audit_logs',
        sa.Column('status', sa.String(length=20), nullable=False, server_default='success'),
    )
    op.add_column('audit_logs', sa.Column('resource_type', sa.String(length=50), nullable=True))
    op.add_column('audit_logs', sa.Column('resource_id', sa.String(length=50), nullable=True))

    op.create_index('ix_audit_logs_action', 'audit_logs', ['action'])
    op.create_index('ix_audit_logs_status', 'audit_logs', ['status'])
    op.create_index('ix_audit_logs_resource_type', 'audit_logs', ['resource_type'])


def downgrade() -> None:
    op.drop_index('ix_audit_logs_resource_type', table_name='audit_logs')
    op.drop_index('ix_audit_logs_status', table_name='audit_logs')
    op.drop_index('ix_audit_logs_action', table_name='audit_logs')

    op.drop_column('audit_logs', 'resource_id')
    op.drop_column('audit_logs', 'resource_type')
    op.drop_column('audit_logs', 'status')
    op.drop_column('audit_logs', 'user_agent')
    op.drop_column('audit_logs', 'ip_address')
