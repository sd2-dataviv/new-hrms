"""Phase 6 C: Gulf payroll (UAE and Saudi Arabia)

- employees: nationality, outdoor (the summer midday ban), ramadan_hours.
- employee_statutory: wps_person_id (MOHRE labour card no. / Iqama), iban, bank_routing_code.
- employee_allowances (housing, transport, food, other, annual air ticket), air_ticket_payouts.
- payroll_records: allowance_items, allowances_total, social_employee / social_employer / social_items,
  air_ticket_accrual.

No existing row changes: Gulf entities get their country's defaults from code
(models/org.py UAE_RULES / KSA_RULES) until HR changes them.

Revision ID: c5d6e7f8a9b1
Revises: b4c5d6e7f8a0
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c5d6e7f8a9b1'
down_revision: Union[str, None] = 'b4c5d6e7f8a0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column('employees', sa.Column('nationality', sa.String(length=2), nullable=True))
    op.add_column('employees', sa.Column('outdoor', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('employees', sa.Column('ramadan_hours', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('employee_statutory', sa.Column('wps_person_id', sa.String(length=20), nullable=True))
    op.add_column('employee_statutory', sa.Column('iban', sa.String(length=34), nullable=True))
    op.add_column('employee_statutory', sa.Column('bank_routing_code', sa.String(length=9), nullable=True))
    for name, kind in (('allowance_items', sa.JSON()), ('allowances_total', sa.Float()), ('social_employee', sa.Float()),
                       ('social_employer', sa.Float()), ('social_items', sa.JSON()), ('air_ticket_accrual', sa.Float())):
        op.add_column('payroll_records', sa.Column(name, kind, nullable=True))
    op.create_table(
        'employee_allowances',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('amount', sa.Float(), nullable=False),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('effective_to', sa.Date(), nullable=True),
        sa.Column('note', sa.String(length=200), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_employee_allowances_id', 'employee_allowances', ['id'])
    op.create_index('ix_employee_allowances_employee_id', 'employee_allowances', ['employee_id'])
    op.create_table(
        'air_ticket_payouts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('amount', sa.Float(), nullable=False),
        sa.Column('note', sa.String(length=200), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_air_ticket_payouts_id', 'air_ticket_payouts', ['id'])
    op.create_index('ix_air_ticket_payouts_employee_id', 'air_ticket_payouts', ['employee_id'])


def downgrade() -> None:
    op.drop_table('air_ticket_payouts')
    op.drop_table('employee_allowances')
    for c in ('allowance_items', 'allowances_total', 'social_employee', 'social_employer', 'social_items',
              'air_ticket_accrual'):
        op.drop_column('payroll_records', c)
    for c in ('bank_routing_code', 'iban', 'wps_person_id'):
        op.drop_column('employee_statutory', c)
    for c in ('ramadan_hours', 'outdoor', 'nationality'):
        op.drop_column('employees', c)
