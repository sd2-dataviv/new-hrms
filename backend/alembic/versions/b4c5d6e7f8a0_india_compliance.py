"""Phase 6 B: India factory compliance

- legal_entities.rules: factory rules (overtime 2x, hour limits, approval before overtime).
- locations.state, employees.skill_grade, agencies.licence_no / licence_expiry.
- minimum_wages, overtime_approvals, statutory_rates (PT, LWF), employee_statutory
  (UAN, ESIC IP, bank), employee_loans + loan_recoveries, pay_deductions,
  contractor_challans, final_settlements.
- payroll_records: professional_tax, lwf_*, loan_recovery, deduction_items,
  overtime_hours, unapproved_ot_hours, min_wage, below_min_wage.

Seeds Professional Tax and LWF for four states as a starting point, marked
"confirm with your compliance advisor". No existing row changes: no entity is a
factory until HR ticks it, so pay stays the same.

Revision ID: b4c5d6e7f8a0
Revises: a3b4c5d6e7f9
"""
from datetime import date, datetime
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b4c5d6e7f8a0'
down_revision: Union[str, None] = 'a3b4c5d6e7f9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None

NOTE = "Starting value (public sources, Nov 2026): confirm with your compliance advisor"
SEED = [
    ("pt", "Maharashtra", {"slabs": [{"upto": 7500, "amount": 0}, {"upto": 10000, "amount": 175},
                                     {"upto": None, "amount": 200, "february": 300}]}),
    ("pt", "Karnataka", {"slabs": [{"upto": 24999, "amount": 0}, {"upto": None, "amount": 200, "february": 300}]}),
    ("pt", "Gujarat", {"slabs": [{"upto": 11999, "amount": 0}, {"upto": None, "amount": 200}]}),
    ("pt", "West Bengal", {"slabs": [{"upto": 10000, "amount": 0}, {"upto": 15000, "amount": 110},
                                     {"upto": 25000, "amount": 130}, {"upto": 40000, "amount": 150},
                                     {"upto": None, "amount": 200}]}),
    ("lwf", "Maharashtra", {"employee": 25, "employer": 75, "months": [6, 12]}),
    ("lwf", "Karnataka", {"employee": 50, "employer": 100, "months": [12]}),
    ("lwf", "Gujarat", {"employee": 6, "employer": 12, "months": [6, 12]}),
    ("lwf", "West Bengal", {"employee": 3, "employer": 15, "months": [6, 12]}),
]


def upgrade() -> None:
    op.add_column('legal_entities', sa.Column('rules', sa.JSON(), nullable=False, server_default='{}'))
    op.add_column('locations', sa.Column('state', sa.String(length=40), nullable=True))
    op.add_column('employees', sa.Column('skill_grade', sa.String(length=20), nullable=True))
    op.add_column('agencies', sa.Column('licence_no', sa.String(length=60), nullable=True))
    op.add_column('agencies', sa.Column('licence_expiry', sa.Date(), nullable=True))
    for name, kind in (('professional_tax', sa.Float()), ('lwf_employee', sa.Float()), ('lwf_employer', sa.Float()),
                       ('loan_recovery', sa.Float()), ('deduction_items', sa.JSON()), ('overtime_hours', sa.Float()),
                       ('unapproved_ot_hours', sa.Float()), ('min_wage', sa.Float()),
                       ('below_min_wage', sa.Boolean())):
        op.add_column('payroll_records', sa.Column(name, kind, nullable=True))

    op.create_table(
        'minimum_wages',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('state', sa.String(length=40), nullable=False),
        sa.Column('skill_grade', sa.String(length=20), nullable=False),
        sa.Column('monthly', sa.Float(), nullable=True),
        sa.Column('daily', sa.Float(), nullable=True),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('notes', sa.String(length=200), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('state', 'skill_grade', 'effective_from', name='uq_min_wage'),
    )
    op.create_index('ix_minimum_wages_id', 'minimum_wages', ['id'])

    op.create_table(
        'overtime_approvals',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('hours', sa.Float(), nullable=False),
        sa.Column('reason', sa.String(length=300), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('requested_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('decided_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_overtime_approvals_id', 'overtime_approvals', ['id'])
    op.create_index('ix_overtime_approvals_employee_id', 'overtime_approvals', ['employee_id'])
    op.create_index('ix_overtime_approvals_date', 'overtime_approvals', ['date'])

    rates = op.create_table(
        'statutory_rates',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('state', sa.String(length=40), nullable=False),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('notes', sa.String(length=300), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('kind', 'state', 'effective_from', name='uq_statutory_rate'),
    )
    op.create_index('ix_statutory_rates_id', 'statutory_rates', ['id'])

    op.create_table(
        'employee_statutory',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False,
                  unique=True),
        sa.Column('uan', sa.String(length=12), nullable=True),
        sa.Column('pf_number', sa.String(length=30), nullable=True),
        sa.Column('esic_ip', sa.String(length=10), nullable=True),
        sa.Column('pan', sa.String(length=10), nullable=True),
        sa.Column('bank_name', sa.String(length=100), nullable=True),
        sa.Column('bank_account', sa.String(length=20), nullable=True),
        sa.Column('bank_ifsc', sa.String(length=11), nullable=True),
        sa.Column('payment_mode', sa.String(length=10), nullable=False, server_default='bank'),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_employee_statutory_id', 'employee_statutory', ['id'])

    op.create_table(
        'employee_loans',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('amount', sa.Float(), nullable=False),
        sa.Column('instalment', sa.Float(), nullable=False),
        sa.Column('start_year', sa.Integer(), nullable=False),
        sa.Column('start_month', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('reason', sa.String(length=300), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_employee_loans_id', 'employee_loans', ['id'])
    op.create_index('ix_employee_loans_employee_id', 'employee_loans', ['employee_id'])

    op.create_table(
        'loan_recoveries',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('loan_id', sa.Integer(), sa.ForeignKey('employee_loans.id', ondelete='CASCADE'), nullable=False),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('month', sa.Integer(), nullable=False),
        sa.Column('amount', sa.Float(), nullable=False),
        sa.Column('source', sa.String(length=12), nullable=False, server_default='payroll'),
        sa.UniqueConstraint('loan_id', 'year', 'month', 'source', name='uq_loan_recovery'),
    )
    op.create_index('ix_loan_recoveries_id', 'loan_recoveries', ['id'])
    op.create_index('ix_loan_recoveries_loan_id', 'loan_recoveries', ['loan_id'])
    op.create_index('ix_loan_recoveries_employee_id', 'loan_recoveries', ['employee_id'])

    op.create_table(
        'pay_deductions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('month', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('amount', sa.Float(), nullable=False),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_pay_deductions_id', 'pay_deductions', ['id'])
    op.create_index('ix_pay_deductions_employee_id', 'pay_deductions', ['employee_id'])

    op.create_table(
        'contractor_challans',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('agency_id', sa.Integer(), sa.ForeignKey('agencies.id', ondelete='CASCADE'), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('month', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=5), nullable=False),
        sa.Column('challan_no', sa.String(length=40), nullable=True),
        sa.Column('amount', sa.Float(), nullable=True),
        sa.Column('paid_on', sa.Date(), nullable=True),
        sa.Column('file_name', sa.String(length=200), nullable=True),
        sa.Column('file_path', sa.String(length=400), nullable=True),
        sa.Column('uploaded_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('agency_id', 'year', 'month', 'kind', name='uq_contractor_challan'),
    )
    op.create_index('ix_contractor_challans_id', 'contractor_challans', ['id'])
    op.create_index('ix_contractor_challans_agency_id', 'contractor_challans', ['agency_id'])

    op.create_table(
        'final_settlements',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('last_working_day', sa.Date(), nullable=False),
        sa.Column('reason', sa.String(length=20), nullable=False),
        sa.Column('items', sa.JSON(), nullable=False),
        sa.Column('total', sa.Float(), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('notes', sa.String(length=500), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('approved_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('approved_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_final_settlements_id', 'final_settlements', ['id'])
    op.create_index('ix_final_settlements_employee_id', 'final_settlements', ['employee_id'])

    now = datetime.utcnow()
    op.bulk_insert(rates, [{"kind": k, "state": s, "effective_from": date(2024, 4, 1), "data": d, "notes": NOTE,
                            "created_at": now} for k, s, d in SEED])


def downgrade() -> None:
    for t in ('final_settlements', 'contractor_challans', 'pay_deductions', 'loan_recoveries', 'employee_loans',
              'employee_statutory', 'statutory_rates', 'overtime_approvals', 'minimum_wages'):
        op.drop_table(t)
    for c in ('professional_tax', 'lwf_employee', 'lwf_employer', 'loan_recovery', 'deduction_items',
              'overtime_hours', 'unapproved_ot_hours', 'min_wage', 'below_min_wage'):
        op.drop_column('payroll_records', c)
    op.drop_column('agencies', 'licence_expiry')
    op.drop_column('agencies', 'licence_no')
    op.drop_column('employees', 'skill_grade')
    op.drop_column('locations', 'state')
    op.drop_column('legal_entities', 'rules')
