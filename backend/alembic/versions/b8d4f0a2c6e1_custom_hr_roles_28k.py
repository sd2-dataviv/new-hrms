"""Roadmap 28 K: custom HR roles (hr_access_roles, employees.hr_access_role_id,
access_review_items.hr_role_name) (2026-12-07)

Revision ID: b8d4f0a2c6e1
Revises: a6c2e8f4b1d3
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b8d4f0a2c6e1'
down_revision: Union[str, None] = 'a6c2e8f4b1d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'hr_access_roles',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(80), nullable=False, unique=True),
        sa.Column('description', sa.String(300), nullable=True),
        sa.Column('areas', sa.JSON(), nullable=False),
        sa.Column('switches', sa.JSON(), nullable=False),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_hr_access_roles_id', 'hr_access_roles', ['id'])
    op.add_column('employees', sa.Column('hr_access_role_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_employees_hr_access_role', 'employees', 'hr_access_roles',
                          ['hr_access_role_id'], ['id'], ondelete='RESTRICT')
    op.add_column('access_review_items', sa.Column('hr_role_name', sa.String(80), nullable=True))


def downgrade() -> None:
    op.drop_column('access_review_items', 'hr_role_name')
    op.drop_constraint('fk_employees_hr_access_role', 'employees', type_='foreignkey')
    op.drop_column('employees', 'hr_access_role_id')
    op.drop_index('ix_hr_access_roles_id', 'hr_access_roles')
    op.drop_table('hr_access_roles')
