"""34 B: manpower planning: headcount_plans, headcount_plan_lines; requisitions get the plan check

Revision ID: e1c4a7d9f2b6
Revises: d9b3f5a7c1e4
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'e1c4a7d9f2b6'
down_revision: Union[str, None] = 'd9b3f5a7c1e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'headcount_plans',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('entity_id', sa.Integer(), nullable=False),
        sa.Column('fy_start', sa.Integer(), nullable=False),
        sa.Column('start_month', sa.Integer(), nullable=False),
        sa.Column('granularity', sa.String(length=8), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=True),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('parent_id', sa.Integer(), nullable=True),
        sa.Column('currency', sa.String(length=3), nullable=True),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('approval', sa.JSON(), nullable=True),
        sa.Column('submitted_by', sa.Integer(), nullable=True),
        sa.Column('submitted_at', sa.DateTime(), nullable=True),
        sa.Column('approved_by', sa.Integer(), nullable=True),
        sa.Column('approved_at', sa.DateTime(), nullable=True),
        sa.Column('locked_at', sa.DateTime(), nullable=True),
        sa.Column('decision_note', sa.String(length=500), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['parent_id'], ['headcount_plans.id'], ondelete='SET NULL'),
        *[sa.ForeignKeyConstraint([c], ['employees.id'], ondelete='SET NULL')
          for c in ('submitted_by', 'approved_by', 'created_by')],
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('entity_id', 'fy_start', 'version', name='uq_headcount_plan_version'),
    )
    for c in ('id', 'entity_id', 'status'):
        op.create_index(op.f(f'ix_headcount_plans_{c}'), 'headcount_plans', [c], unique=False)
    op.create_table(
        'headcount_plan_lines',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('plan_id', sa.Integer(), nullable=False),
        sa.Column('department_id', sa.Integer(), nullable=True),
        sa.Column('location_id', sa.Integer(), nullable=True),
        sa.Column('designation', sa.String(length=100), nullable=True),
        sa.Column('headcount', sa.JSON(), nullable=False),
        sa.Column('ctc_monthly', sa.Float(), nullable=False),
        sa.Column('note', sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(['plan_id'], ['headcount_plans.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['department_id'], ['departments.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    for c in ('id', 'plan_id'):
        op.create_index(op.f(f'ix_headcount_plan_lines_{c}'), 'headcount_plan_lines', [c], unique=False)
    op.add_column('requisitions', sa.Column('plan_id', sa.Integer(), nullable=True))
    op.add_column('requisitions', sa.Column('over_plan_by', sa.Integer(), nullable=True))
    op.add_column('requisitions', sa.Column('plan_check', sa.JSON(), nullable=True))
    op.add_column('requisitions', sa.Column('first_approved_by', sa.Integer(), nullable=True))
    op.add_column('requisitions', sa.Column('first_approved_at', sa.DateTime(), nullable=True))
    op.create_foreign_key('fk_requisitions_plan', 'requisitions', 'headcount_plans', ['plan_id'], ['id'],
                          ondelete='SET NULL')
    op.create_foreign_key('fk_requisitions_first_approved_by', 'requisitions', 'employees', ['first_approved_by'],
                          ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint('fk_requisitions_first_approved_by', 'requisitions', type_='foreignkey')
    op.drop_constraint('fk_requisitions_plan', 'requisitions', type_='foreignkey')
    for c in ('first_approved_at', 'first_approved_by', 'plan_check', 'over_plan_by', 'plan_id'):
        op.drop_column('requisitions', c)
    op.drop_table('headcount_plan_lines')
    op.drop_table('headcount_plans')
