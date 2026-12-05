"""Phase 7 D: the shop floor

- piece_rates, production_entries, production_lines (employees.line_id).
- skills, employee_skills.
- canteen_meals, ppe_issues, safety_incidents.
- payroll_records: production_pay, production_items.

Revision ID: b0c1d2e3f4a6
Revises: a9b0c1d2e3f5
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b0c1d2e3f4a6'
down_revision: Union[str, None] = 'a9b0c1d2e3f5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def _id(t):
    op.create_index(f'ix_{t}_id', t, ['id'])


def upgrade() -> None:
    op.create_table(
        'piece_rates',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('code', sa.String(length=30), nullable=False, unique=True),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('unit', sa.String(length=20), nullable=False, server_default='piece'),
        sa.Column('rate', sa.Float(), nullable=False),
        sa.Column('target_per_day', sa.Float(), nullable=True),
        sa.Column('incentive_rate', sa.Float(), nullable=True),
        sa.Column('entity_id', sa.Integer(), sa.ForeignKey('legal_entities.id', ondelete='SET NULL'), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    _id('piece_rates')
    op.create_table(
        'production_lines',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('headcount', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('requirements', sa.JSON(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    _id('production_lines')
    op.create_index('ix_production_lines_location_id', 'production_lines', ['location_id'])
    op.add_column('employees', sa.Column('line_id', sa.Integer(),
                                         sa.ForeignKey('production_lines.id', ondelete='SET NULL'), nullable=True))
    op.create_index('ix_employees_line_id', 'employees', ['line_id'])
    op.create_table(
        'production_entries',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('piece_rate_id', sa.Integer(), sa.ForeignKey('piece_rates.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('quantity', sa.Float(), nullable=False),
        sa.Column('rejected', sa.Float(), nullable=False, server_default='0'),
        sa.Column('line_id', sa.Integer(), sa.ForeignKey('production_lines.id', ondelete='SET NULL'), nullable=True),
        sa.Column('entered_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('employee_id', 'date', 'piece_rate_id', name='uq_production_entry'),
    )
    _id('production_entries')
    op.create_index('ix_production_entries_employee_id', 'production_entries', ['employee_id'])
    op.create_index('ix_production_entries_date', 'production_entries', ['date'])
    op.create_table(
        'skills',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(length=100), nullable=False, unique=True),
        sa.Column('category', sa.String(length=60), nullable=True),
        sa.Column('needs_certificate', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    _id('skills')
    op.create_table(
        'employee_skills',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('skill_id', sa.Integer(), sa.ForeignKey('skills.id', ondelete='CASCADE'), nullable=False),
        sa.Column('level', sa.Integer(), nullable=False),
        sa.Column('certified_until', sa.Date(), nullable=True),
        sa.Column('verified_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('employee_id', 'skill_id', name='uq_employee_skill'),
    )
    _id('employee_skills')
    op.create_index('ix_employee_skills_employee_id', 'employee_skills', ['employee_id'])
    op.create_table(
        'canteen_meals',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('meal', sa.String(length=10), nullable=False),
        sa.Column('price', sa.Float(), nullable=False),
        sa.Column('entered_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('employee_id', 'date', 'meal', name='uq_canteen_meal'),
    )
    _id('canteen_meals')
    op.create_index('ix_canteen_meals_employee_id', 'canteen_meals', ['employee_id'])
    op.create_index('ix_canteen_meals_date', 'canteen_meals', ['date'])
    op.create_table(
        'ppe_issues',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('item', sa.String(length=60), nullable=False),
        sa.Column('size', sa.String(length=20), nullable=True),
        sa.Column('quantity', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('issued_on', sa.Date(), nullable=False),
        sa.Column('replace_by', sa.Date(), nullable=True),
        sa.Column('notes', sa.String(length=200), nullable=True),
        sa.Column('issued_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    _id('ppe_issues')
    op.create_index('ix_ppe_issues_employee_id', 'ppe_issues', ['employee_id'])
    op.create_table(
        'safety_incidents',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('line_id', sa.Integer(), sa.ForeignKey('production_lines.id', ondelete='SET NULL'), nullable=True),
        sa.Column('occurred_at', sa.DateTime(), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('actions', sa.Text(), nullable=True),
        sa.Column('people', sa.JSON(), nullable=False),
        sa.Column('days_lost', sa.Float(), nullable=False, server_default='0'),
        sa.Column('status', sa.String(length=8), nullable=False, server_default='open'),
        sa.Column('reported_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('closed_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    _id('safety_incidents')
    op.create_index('ix_safety_incidents_location_id', 'safety_incidents', ['location_id'])
    op.add_column('payroll_records', sa.Column('production_pay', sa.Float(), nullable=True))
    op.add_column('payroll_records', sa.Column('production_items', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('payroll_records', 'production_items')
    op.drop_column('payroll_records', 'production_pay')
    for t in ('safety_incidents', 'ppe_issues', 'canteen_meals', 'employee_skills', 'skills', 'production_entries'):
        op.drop_table(t)
    op.drop_index('ix_employees_line_id', table_name='employees')
    op.drop_column('employees', 'line_id')
    op.drop_table('production_lines')
    op.drop_table('piece_rates')
