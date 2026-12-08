"""Roadmap 36 A-B: contract labour (work orders, contract workers, alerts; licence and site fields)
(2026-12-07)

Revision ID: c2e8a4f6b0d1
Revises: b8d4f0a2c6e1
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c2e8a4f6b0d1'
down_revision: Union[str, None] = 'b8d4f0a2c6e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_AGENCY = [('licence_from', sa.Date()), ('licence_max_workers', sa.Integer()), ('licence_state', sa.String(40)),
           ('licence_work', sa.String(200)), ('pf_code', sa.String(30)), ('esic_code', sa.String(20)),
           ('deposit_note', sa.String(200))]


def upgrade() -> None:
    for name, kind in _AGENCY:
        op.add_column('agencies', sa.Column(name, kind, nullable=True))
    op.add_column('locations', sa.Column('pe_registration_no', sa.String(60), nullable=True))
    op.add_column('locations', sa.Column('labour_rules', sa.String(10), nullable=True))
    op.create_table(
        'contract_work_orders',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('agency_id', sa.Integer(), sa.ForeignKey('agencies.id', ondelete='CASCADE'), nullable=False),
        sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('number', sa.String(40), nullable=False),
        sa.Column('nature_of_work', sa.String(200), nullable=False),
        sa.Column('starts_on', sa.Date(), nullable=False),
        sa.Column('ends_on', sa.Date(), nullable=True),
        sa.Column('max_workers', sa.Integer(), nullable=True),
        sa.Column('core', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('core_reason', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('agency_id', 'number', name='uq_contract_order_number'),
    )
    op.create_index('ix_contract_work_orders_id', 'contract_work_orders', ['id'])
    op.create_index('ix_contract_work_orders_agency_id', 'contract_work_orders', ['agency_id'])
    op.create_index('ix_contract_work_orders_location_id', 'contract_work_orders', ['location_id'])
    op.create_table(
        'contract_workers',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False,
                  unique=True),
        sa.Column('work_order_id', sa.Integer(), sa.ForeignKey('contract_work_orders.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('relative_name', sa.String(120), nullable=True),
        sa.Column('relation', sa.String(10), nullable=True),
        sa.Column('aadhaar_last4', sa.String(4), nullable=True),
        sa.Column('permanent_address', sa.Text(), nullable=True),
        sa.Column('joined_site_on', sa.Date(), nullable=True),
        sa.Column('nature_of_work', sa.String(200), nullable=True),
        sa.Column('left_site_on', sa.Date(), nullable=True),
        sa.Column('card_no', sa.String(30), nullable=True, unique=True),
        sa.Column('certificate_no', sa.String(30), nullable=True, unique=True),
        sa.Column('updated_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_contract_workers_id', 'contract_workers', ['id'])
    op.create_index('ix_contract_workers_work_order_id', 'contract_workers', ['work_order_id'])
    op.create_table(
        'contract_alerts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('ref', sa.String(60), nullable=False),
        sa.Column('agency_id', sa.Integer(), sa.ForeignKey('agencies.id', ondelete='CASCADE'), nullable=True),
        sa.Column('work_order_id', sa.Integer(), sa.ForeignKey('contract_work_orders.id', ondelete='CASCADE'),
                  nullable=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=True),
        sa.Column('on_day', sa.Date(), nullable=True),
        sa.Column('message', sa.String(300), nullable=False),
        sa.Column('link', sa.String(120), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('resolved_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('kind', 'ref', name='uq_contract_alert'),
    )
    op.create_index('ix_contract_alerts_id', 'contract_alerts', ['id'])
    op.create_index('ix_contract_alerts_kind', 'contract_alerts', ['kind'])
    op.create_index('ix_contract_alerts_agency_id', 'contract_alerts', ['agency_id'])
    op.create_index('ix_contract_alerts_resolved_at', 'contract_alerts', ['resolved_at'])


def downgrade() -> None:
    op.drop_table('contract_alerts')
    op.drop_table('contract_workers')
    op.drop_table('contract_work_orders')
    op.drop_column('locations', 'labour_rules')
    op.drop_column('locations', 'pe_registration_no')
    for name, _ in reversed(_AGENCY):
        op.drop_column('agencies', name)
