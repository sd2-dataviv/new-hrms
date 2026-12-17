"""48: authorised signatories, PF / ESIC exceptions, leave and background check decisions, requisition comments (2026-12-17)

Revision ID: f2b4d6e8a1c3
Revises: d1f3a5c7e9b2
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f2b4d6e8a1c3'
down_revision: Union[str, None] = 'd1f3a5c7e9b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _who(name: str, rule: str = 'SET NULL', nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey('employees.id', ondelete=rule), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        'authorised_signatories',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('entity_id', sa.Integer(), sa.ForeignKey('legal_entities.id', ondelete='CASCADE'), nullable=False),
        _who('person_id', 'CASCADE', False),
        sa.Column('designation', sa.String(100), nullable=False),
        sa.Column('authority', sa.String(200), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        _who('added_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        _who('removed_by'),
        sa.Column('removed_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_authorised_signatories_id', 'authorised_signatories', ['id'])
    op.create_index('ix_authorised_signatories_entity_id', 'authorised_signatories', ['entity_id'])
    op.create_index('ix_authorised_signatories_person_id', 'authorised_signatories', ['person_id'])
    op.create_table(
        'statutory_exceptions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('file', sa.String(10), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('month', sa.Integer(), nullable=False),
        _who('employee_id', 'CASCADE', False),
        sa.Column('amount', sa.Float(), nullable=False, server_default='0'),
        sa.Column('reason', sa.String(300), nullable=False),
        _who('created_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('resolved_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('file', 'year', 'month', 'employee_id', name='uq_statutory_exception'),
    )
    op.create_index('ix_statutory_exceptions_id', 'statutory_exceptions', ['id'])
    op.create_index('ix_statutory_exceptions_employee_id', 'statutory_exceptions', ['employee_id'])
    op.create_table(
        'requisition_comments',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('requisition_id', sa.Integer(), sa.ForeignKey('requisitions.id', ondelete='CASCADE'), nullable=False),
        _who('person_id'),
        sa.Column('person_name', sa.String(150), nullable=True),
        sa.Column('kind', sa.String(15), nullable=False, server_default='comment'),
        sa.Column('text', sa.String(500), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_requisition_comments_id', 'requisition_comments', ['id'])
    op.create_index('ix_requisition_comments_requisition_id', 'requisition_comments', ['requisition_id'])
    op.add_column('final_settlements', sa.Column('leave_decision', sa.JSON(), nullable=True))
    op.add_column('preboardings', sa.Column('bgv_override_info', sa.JSON(), nullable=True))
    op.add_column('requisitions', sa.Column('head_approved_by', sa.Integer(), nullable=True))
    op.add_column('requisitions', sa.Column('head_approved_at', sa.DateTime(), nullable=True))
    op.create_foreign_key('fk_requisitions_head_approved_by', 'requisitions', 'employees', ['head_approved_by'], ['id'],
                          ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint('fk_requisitions_head_approved_by', 'requisitions', type_='foreignkey')
    op.drop_column('requisitions', 'head_approved_at')
    op.drop_column('requisitions', 'head_approved_by')
    op.drop_column('preboardings', 'bgv_override_info')
    op.drop_column('final_settlements', 'leave_decision')
    op.drop_table('requisition_comments')
    op.drop_table('statutory_exceptions')
    op.drop_table('authorised_signatories')
