"""Roadmap 38 A-B: leave types (the six built-ins as they work today, and HR's own)
(2026-12-08)

Revision ID: a5c9e3f7b1d2
Revises: f2b6d8a0c4e1
"""
from datetime import datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a5c9e3f7b1d2'
down_revision: Union[str, None] = 'f2b6d8a0c4e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# names {}: the app's own words in each language; carry_cap null: LEAVE_CARRY_FORWARD
BUILTINS = [
    # code, kind, days, over_balance, half_day_allowed, encashable, muster_code, sort
    ('casual', 'yearly', 12.0, 'lop', True, False, 'CL', 10),
    ('sick', 'yearly', 6.0, 'lop', True, False, 'SL', 20),
    ('earned', 'yearly', 15.0, 'lop', True, True, 'EL', 30),
    ('comp_off', 'comp_off', None, 'refuse', True, False, 'CO', 40),
    ('short', 'short', None, 'refuse', False, False, None, 50),
    ('wfh', 'wfh', None, 'lop', True, False, 'P(WFH)', 60),
]


def upgrade() -> None:
    table = op.create_table(
        'leave_types',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('code', sa.String(20), nullable=False, unique=True),
        sa.Column('names', sa.JSON(), nullable=False),
        sa.Column('entity_id', sa.Integer(), sa.ForeignKey('legal_entities.id'), nullable=True),
        sa.Column('kind', sa.String(10), nullable=False),
        sa.Column('days', sa.Float(), nullable=True),
        sa.Column('day_basis', sa.String(10), nullable=False, server_default='working'),
        sa.Column('pay', sa.String(10), nullable=False, server_default='full'),
        sa.Column('pay_tiers', sa.JSON(), nullable=True),
        sa.Column('over_balance', sa.String(10), nullable=False, server_default='lop'),
        sa.Column('half_day_allowed', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('carry_cap', sa.Float(), nullable=True),
        sa.Column('encashable', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('needs_hr', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('muster_code', sa.String(8), nullable=True),
        sa.Column('hide_from_team', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('builtin', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('sort', sa.Integer(), nullable=False, server_default='100'),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_leave_types_id', 'leave_types', ['id'])
    op.create_index('ix_leave_types_entity_id', 'leave_types', ['entity_id'])
    now = datetime.utcnow()
    op.bulk_insert(table, [
        {'code': code, 'names': {}, 'entity_id': None, 'kind': kind, 'days': days, 'day_basis': 'working',
         'pay': 'full', 'pay_tiers': None, 'over_balance': over, 'half_day_allowed': half, 'carry_cap': None,
         'encashable': cash, 'needs_hr': False, 'muster_code': muster, 'hide_from_team': False, 'builtin': True,
         'active': True, 'sort': sort, 'created_by': None, 'created_at': now, 'updated_at': now}
        for code, kind, days, over, half, cash, muster, sort in BUILTINS])


def downgrade() -> None:
    op.drop_index('ix_leave_types_entity_id', table_name='leave_types')
    op.drop_index('ix_leave_types_id', table_name='leave_types')
    op.drop_table('leave_types')
