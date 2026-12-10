"""Roadmap 43 B: disciplinary cases, their timeline and penalties (2026-12-10)

Revision ID: e3b5d7f9a1c2
Revises: a7c9e1b3d5f8
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'e3b5d7f9a1c2'
down_revision: Union[str, None] = 'a7c9e1b3d5f8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _emp(name, cascade=False):
    return sa.Column(name, sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE' if cascade else 'SET NULL'),
                     nullable=not cascade)


def upgrade() -> None:
    op.create_table(
        'discipline_cases',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('number', sa.String(20), nullable=False, unique=True),
        _emp('employee_id', cascade=True),
        _emp('raised_by_id'),
        sa.Column('raised_as', sa.String(10), nullable=False, server_default='hr'),
        sa.Column('ticket_id', sa.Integer(), sa.ForeignKey('help_tickets.id', ondelete='SET NULL'), nullable=True),
        sa.Column('category', sa.String(20), nullable=False),
        sa.Column('incident_date', sa.Date(), nullable=False),
        sa.Column('place', sa.String(200), nullable=True),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('witnesses', sa.JSON(), nullable=False),
        sa.Column('files', sa.JSON(), nullable=False),
        sa.Column('policy_id', sa.Integer(), sa.ForeignKey('hr_policies.id', ondelete='SET NULL'), nullable=True),
        sa.Column('policy_version', sa.String(20), nullable=True),
        sa.Column('clause', sa.Text(), nullable=True),
        sa.Column('country', sa.String(2), nullable=False, server_default='IN'),
        sa.Column('stage', sa.String(12), nullable=False, server_default='review'),
        sa.Column('outcome', sa.String(16), nullable=True),
        sa.Column('reply_due', sa.Date(), nullable=True),
        _emp('inquiry_officer_id'),
        sa.Column('co_worker', sa.String(120), nullable=True),
        _emp('appeal_authority_id'),
        sa.Column('appeal_due', sa.Date(), nullable=True),
        sa.Column('suspended_from', sa.Date(), nullable=True),
        sa.Column('suspended_to', sa.Date(), nullable=True),
        _emp('suspension_approved_by'),
        sa.Column('worker_delay_days', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('closed_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_discipline_cases_id', 'discipline_cases', ['id'])
    op.create_index('ix_discipline_cases_employee_id', 'discipline_cases', ['employee_id'])
    op.create_index('ix_discipline_cases_stage', 'discipline_cases', ['stage'])
    op.create_table(
        'discipline_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('case_id', sa.Integer(), sa.ForeignKey('discipline_cases.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False),
        _emp('by_id'),
        sa.Column('at', sa.DateTime(), nullable=False),
        sa.Column('text', sa.Text(), nullable=True),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('files', sa.JSON(), nullable=False),
        sa.Column('document_id', sa.Integer(), sa.ForeignKey('documents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('lang', sa.String(5), nullable=True),
        sa.Column('hearing_at', sa.DateTime(), nullable=True),
        sa.Column('acknowledged_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_discipline_events_id', 'discipline_events', ['id'])
    op.create_index('ix_discipline_events_case_id', 'discipline_events', ['case_id'])
    op.create_table(
        'discipline_penalties',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('case_id', sa.Integer(), sa.ForeignKey('discipline_cases.id', ondelete='CASCADE'), nullable=False),
        _emp('employee_id', cascade=True),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('amount', sa.Float(), nullable=True),
        sa.Column('days', sa.Float(), nullable=True),
        sa.Column('year', sa.Integer(), nullable=True),
        sa.Column('month', sa.Integer(), nullable=True),
        sa.Column('starts_on', sa.Date(), nullable=True),
        sa.Column('ends_on', sa.Date(), nullable=True),
        sa.Column('expires_on', sa.Date(), nullable=True),
        sa.Column('status', sa.String(10), nullable=False, server_default='given'),
        sa.Column('note', sa.String(500), nullable=True),
        _emp('proposed_by'),
        _emp('approved_by'),
        sa.Column('approved_at', sa.DateTime(), nullable=True),
        sa.Column('pay_ref', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_discipline_penalties_id', 'discipline_penalties', ['id'])
    op.create_index('ix_discipline_penalties_case_id', 'discipline_penalties', ['case_id'])
    op.create_index('ix_discipline_penalties_employee_id', 'discipline_penalties', ['employee_id'])


def downgrade() -> None:
    op.drop_table('discipline_penalties')
    op.drop_table('discipline_events')
    op.drop_table('discipline_cases')
