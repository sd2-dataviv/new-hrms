"""departments and teams as entities

Creates the tables, links employees, and backfills departments from the
distinct strings already in employees.department so nothing is lost.

The employees.department string column is KEPT as a denormalised copy of the
name — see the comment on the model. Dropping it would require rewriting every
department-grouped analytic to join, for no behavioural gain today.

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a2b3
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'd9e0f1a2b3c4'
down_revision: Union[str, None] = 'c8d9e0f1a2b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'departments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('code', sa.String(length=20), nullable=True),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('head_id', sa.Integer(), nullable=True),
        sa.Column('parent_id', sa.Integer(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['head_id'], ['employees.id']),
        sa.ForeignKeyConstraint(['parent_id'], ['departments.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
        sa.UniqueConstraint('code'),
    )
    op.create_index('ix_departments_id', 'departments', ['id'])
    op.create_index('ix_departments_name', 'departments', ['name'])
    op.create_index('ix_departments_parent_id', 'departments', ['parent_id'])

    op.create_table(
        'teams',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('department_id', sa.Integer(), nullable=False),
        sa.Column('lead_id', sa.Integer(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['department_id'], ['departments.id']),
        sa.ForeignKeyConstraint(['lead_id'], ['employees.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_teams_id', 'teams', ['id'])
    op.create_index('ix_teams_name', 'teams', ['name'])
    op.create_index('ix_teams_department_id', 'teams', ['department_id'])

    op.add_column('employees', sa.Column('department_id', sa.Integer(), nullable=True))
    op.add_column('employees', sa.Column('team_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_employees_department_id', 'employees', 'departments', ['department_id'], ['id'])
    op.create_foreign_key('fk_employees_team_id', 'employees', 'teams', ['team_id'], ['id'])
    op.create_index('ix_employees_department_id', 'employees', ['department_id'])
    op.create_index('ix_employees_team_id', 'employees', ['team_id'])

    # Backfill: one Department per distinct non-empty name already in use.
    op.execute("""
        INSERT INTO departments (name, is_active, created_at)
        SELECT DISTINCT TRIM(department), true, NOW()
        FROM employees
        WHERE department IS NOT NULL AND TRIM(department) <> ''
    """)

    # Link employees to the row that matches their existing string.
    op.execute("""
        UPDATE employees e
        SET department_id = d.id
        FROM departments d
        WHERE TRIM(e.department) = d.name
    """)


def downgrade() -> None:
    op.drop_index('ix_employees_team_id', table_name='employees')
    op.drop_index('ix_employees_department_id', table_name='employees')
    op.drop_constraint('fk_employees_team_id', 'employees', type_='foreignkey')
    op.drop_constraint('fk_employees_department_id', 'employees', type_='foreignkey')
    op.drop_column('employees', 'team_id')
    op.drop_column('employees', 'department_id')
    op.drop_table('teams')
    op.drop_table('departments')
