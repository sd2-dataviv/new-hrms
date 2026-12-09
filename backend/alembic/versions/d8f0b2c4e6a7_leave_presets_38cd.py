"""Roadmap 38 C-D: leave type eligibility (gender, service, times, days worked, event), holidays per type,
statutory presets; the request's event date, shorter entitlement and eligibility (2026-12-09)

Revision ID: d8f0b2c4e6a7
Revises: c6e8a0b2d4f5
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'd8f0b2c4e6a7'
down_revision: Union[str, None] = 'c6e8a0b2d4f5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('leave_types') as t:
        t.add_column(sa.Column('holidays', sa.String(10), nullable=False, server_default='charged'))
        t.add_column(sa.Column('gender', sa.String(10), nullable=True))
        t.add_column(sa.Column('min_service_days', sa.Integer(), nullable=True))
        t.add_column(sa.Column('times_per_service', sa.Integer(), nullable=True))
        t.add_column(sa.Column('worked_days_12m', sa.Integer(), nullable=True))
        t.add_column(sa.Column('event', sa.String(12), nullable=True))
        t.add_column(sa.Column('reduced_days', sa.Float(), nullable=True))
        t.add_column(sa.Column('preset', sa.String(30), nullable=True))
    with op.batch_alter_table('leave_requests') as t:
        t.add_column(sa.Column('event_date', sa.Date(), nullable=True))
        t.add_column(sa.Column('reduced_reason', sa.String(20), nullable=True))
        t.add_column(sa.Column('eligibility', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('leave_requests') as t:
        for c in ('eligibility', 'reduced_reason', 'event_date'):
            t.drop_column(c)
    with op.batch_alter_table('leave_types') as t:
        for c in ('preset', 'reduced_days', 'event', 'worked_days_12m', 'times_per_service', 'min_service_days',
                  'gender', 'holidays'):
            t.drop_column(c)
