"""Pay by day, half-day leave

- leave_requests: days_requested and lop_days become decimal (0.5 for a half
  day); half_day = "first" / "second" for a half-day leave.
- leave_balances: total_days, used_days, lop_days become decimal.
- payroll_records: lop_days decimal; paid_days, days_in_month, late_days,
  late_deduction (pay by day).

Existing values are kept (3 -> 3.0).

Revision ID: c9d0e1f2a3b5
Revises: b8c9d0e1f2a4
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c9d0e1f2a3b5'
down_revision: Union[str, None] = 'b8c9d0e1f2a4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None

TO_FLOAT = {
    'leave_requests': ('days_requested', 'lop_days'),
    'leave_balances': ('total_days', 'used_days', 'lop_days'),
    'payroll_records': ('lop_days',),
}


def upgrade() -> None:
    for table, cols in TO_FLOAT.items():
        with op.batch_alter_table(table) as b:
            for col in cols:
                b.alter_column(col, type_=sa.Float(), existing_type=sa.Integer(),
                               postgresql_using=f'{col}::double precision')
    with op.batch_alter_table('leave_requests') as b:
        b.add_column(sa.Column('half_day', sa.String(length=6), nullable=True))
    with op.batch_alter_table('payroll_records') as b:
        b.add_column(sa.Column('paid_days', sa.Float(), nullable=True))
        b.add_column(sa.Column('days_in_month', sa.Integer(), nullable=True))
        b.add_column(sa.Column('late_days', sa.Integer(), nullable=True))
        b.add_column(sa.Column('late_deduction', sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('payroll_records') as b:
        for col in ('late_deduction', 'late_days', 'days_in_month', 'paid_days'):
            b.drop_column(col)
    with op.batch_alter_table('leave_requests') as b:
        b.drop_column('half_day')
    for table, cols in TO_FLOAT.items():
        with op.batch_alter_table(table) as b:
            for col in cols:
                b.alter_column(col, type_=sa.Integer(), existing_type=sa.Float(),
                               postgresql_using=f'round({col})::integer')
