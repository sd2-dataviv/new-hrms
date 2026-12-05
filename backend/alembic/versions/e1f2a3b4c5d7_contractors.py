"""Phase 5 B: contractor agencies, pay basis

- agencies: contractor agencies (contact, GSTIN, default shift).
- employees: agency_id, pay_basis (monthly / daily / hourly; existing rows
  monthly), pay_rate.
- payroll_records: pay_basis, pay_rate, agency_id, is_contractor.

Revision ID: e1f2a3b4c5d7
Revises: d0e1f2a3b4c6
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e1f2a3b4c5d7'
down_revision: Union[str, None] = 'd0e1f2a3b4c6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        'agencies',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('contact_person', sa.String(length=100), nullable=True),
        sa.Column('email', sa.String(length=120), nullable=True),
        sa.Column('phone', sa.String(length=30), nullable=True),
        sa.Column('gstin', sa.String(length=15), nullable=True),
        sa.Column('default_shift_id', sa.Integer(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['default_shift_id'], ['shifts.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )
    op.create_index('ix_agencies_id', 'agencies', ['id'])
    with op.batch_alter_table('employees') as b:
        b.add_column(sa.Column('agency_id', sa.Integer(), nullable=True))
        b.add_column(sa.Column('pay_basis', sa.String(length=10), nullable=False, server_default='monthly'))
        b.add_column(sa.Column('pay_rate', sa.Float(), nullable=True))
        b.create_foreign_key('fk_employees_agency', 'agencies', ['agency_id'], ['id'], ondelete='SET NULL')
        b.create_index('ix_employees_agency_id', ['agency_id'])
    with op.batch_alter_table('payroll_records') as b:
        b.add_column(sa.Column('pay_basis', sa.String(length=10), nullable=True))
        b.add_column(sa.Column('pay_rate', sa.Float(), nullable=True))
        b.add_column(sa.Column('agency_id', sa.Integer(), nullable=True))
        b.add_column(sa.Column('is_contractor', sa.Boolean(), nullable=True))
        b.create_foreign_key('fk_payroll_records_agency', 'agencies', ['agency_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    with op.batch_alter_table('payroll_records') as b:
        b.drop_constraint('fk_payroll_records_agency', type_='foreignkey')
        for col in ('is_contractor', 'agency_id', 'pay_rate', 'pay_basis'):
            b.drop_column(col)
    with op.batch_alter_table('employees') as b:
        b.drop_index('ix_employees_agency_id')
        b.drop_constraint('fk_employees_agency', type_='foreignkey')
        for col in ('pay_rate', 'pay_basis', 'agency_id'):
            b.drop_column(col)
    op.drop_index('ix_agencies_id', table_name='agencies')
    op.drop_table('agencies')
