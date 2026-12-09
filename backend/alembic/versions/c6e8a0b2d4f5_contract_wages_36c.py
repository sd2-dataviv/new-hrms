"""Roadmap 36 C: a contractor's monthly wage check per site, the ECR / ESI files, the bill's compliance override
(2026-12-09)

Revision ID: c6e8a0b2d4f5
Revises: b3d5f7a9c1e4
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c6e8a0b2d4f5'
down_revision: Union[str, None] = 'b3d5f7a9c1e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _who(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True)


def upgrade() -> None:
    op.create_table(
        'contract_wage_checks',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('agency_id', sa.Integer(), sa.ForeignKey('agencies.id', ondelete='CASCADE'), nullable=False),
        sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('month', sa.Integer(), nullable=False),
        sa.Column('source', sa.String(10), nullable=False, server_default='attendance'),
        sa.Column('rows', sa.JSON(), nullable=False),
        sa.Column('summary', sa.JSON(), nullable=True),
        sa.Column('sheet_name', sa.String(200), nullable=True),
        sa.Column('paid_on', sa.Date(), nullable=True),
        sa.Column('proof_kind', sa.String(14), nullable=True),
        sa.Column('proof_name', sa.String(200), nullable=True),
        sa.Column('proof_path', sa.String(400), nullable=True),
        _who('proof_by'),
        sa.Column('proof_at', sa.DateTime(), nullable=True),
        _who('certified_by'),
        sa.Column('certified_name', sa.String(120), nullable=True),
        sa.Column('certified_role', sa.String(120), nullable=True),
        sa.Column('certified_at', sa.DateTime(), nullable=True),
        sa.Column('signature_path', sa.String(400), nullable=True),
        _who('created_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('agency_id', 'location_id', 'year', 'month', name='uq_contract_wage_check'),
    )
    op.create_index('ix_contract_wage_checks_id', 'contract_wage_checks', ['id'])
    op.create_index('ix_contract_wage_checks_agency_id', 'contract_wage_checks', ['agency_id'])
    op.create_index('ix_contract_wage_checks_location_id', 'contract_wage_checks', ['location_id'])
    op.create_table(
        'contract_statutory_files',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('agency_id', sa.Integer(), sa.ForeignKey('agencies.id', ondelete='CASCADE'), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('month', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(5), nullable=False),
        sa.Column('file_name', sa.String(200), nullable=True),
        sa.Column('file_path', sa.String(400), nullable=True),
        sa.Column('rows', sa.JSON(), nullable=False),
        sa.Column('errors', sa.JSON(), nullable=True),
        _who('uploaded_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('agency_id', 'year', 'month', 'kind', name='uq_contract_statutory_file'),
    )
    op.create_index('ix_contract_statutory_files_id', 'contract_statutory_files', ['id'])
    op.create_index('ix_contract_statutory_files_agency_id', 'contract_statutory_files', ['agency_id'])
    op.add_column('payee_bills', sa.Column('compliance_override', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('payee_bills', 'compliance_override')
    op.drop_index('ix_contract_statutory_files_agency_id', table_name='contract_statutory_files')
    op.drop_index('ix_contract_statutory_files_id', table_name='contract_statutory_files')
    op.drop_table('contract_statutory_files')
    op.drop_index('ix_contract_wage_checks_location_id', table_name='contract_wage_checks')
    op.drop_index('ix_contract_wage_checks_agency_id', table_name='contract_wage_checks')
    op.drop_index('ix_contract_wage_checks_id', table_name='contract_wage_checks')
    op.drop_table('contract_wage_checks')
