"""Office locations (per-location attendance timezone)

Adds `locations` (name + IANA timezone, one default) and the nullable
`employees.location_id`. Seeds one default location, "Head Office" in
Asia/Kolkata — the timezone that was hard-coded before — so every existing
employee (location_id NULL = default) keeps exactly the behaviour they had.
No existing row is modified: stored punch times are already IST wall-clock,
which is the default location's local time.

Revision ID: b2c3d4e5f6a8
Revises: a1b2c3d4e5f7
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b2c3d4e5f6a8'
down_revision: Union[str, None] = 'a1b2c3d4e5f7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    locations = op.create_table(
        'locations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('timezone', sa.String(length=64), nullable=False),
        sa.Column('is_default', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )
    op.create_index('ix_locations_id', 'locations', ['id'])

    op.bulk_insert(locations, [
        {'name': 'Head Office', 'timezone': 'Asia/Kolkata', 'is_default': True, 'is_active': True},
    ])

    op.add_column('employees', sa.Column('location_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_employees_location_id', 'employees', 'locations', ['location_id'], ['id'])
    op.create_index('ix_employees_location_id', 'employees', ['location_id'])


def downgrade() -> None:
    op.drop_index('ix_employees_location_id', table_name='employees')
    op.drop_constraint('fk_employees_location_id', 'employees', type_='foreignkey')
    op.drop_column('employees', 'location_id')
    op.drop_index('ix_locations_id', table_name='locations')
    op.drop_table('locations')
