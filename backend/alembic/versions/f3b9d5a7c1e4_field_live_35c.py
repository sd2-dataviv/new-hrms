"""Roadmap 35 C: GPS live tracking (field_zones, field_alerts, field_days, the tracking key, mock / provider) (2026-12-05)

Revision ID: f3b9d5a7c1e4
Revises: e7a3c9d1f5b2
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f3b9d5a7c1e4'
down_revision: Union[str, None] = 'e7a3c9d1f5b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'field_zones',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('latitude', sa.Float(), nullable=False),
        sa.Column('longitude', sa.Float(), nullable=False),
        sa.Column('radius_m', sa.Integer(), nullable=False),
        sa.Column('entity_id', sa.Integer(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['created_by'], ['employees.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_field_zones_id'), 'field_zones', ['id'], unique=False)
    op.add_column('field_staff', sa.Column('zone_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_field_staff_zone', 'field_staff', 'field_zones', ['zone_id'], ['id'], ondelete='SET NULL')
    op.add_column('field_staff', sa.Column('track_key_hash', sa.String(length=64), nullable=True))
    op.add_column('field_staff', sa.Column('track_key_until', sa.DateTime(), nullable=True))
    op.create_index(op.f('ix_field_staff_track_key_hash'), 'field_staff', ['track_key_hash'], unique=False)
    op.add_column('location_points', sa.Column('mock', sa.Boolean(), nullable=True))
    op.add_column('location_points', sa.Column('provider', sa.String(length=8), nullable=True))
    op.create_table(
        'field_alerts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('at', sa.DateTime(), nullable=False),
        sa.Column('ended_at', sa.DateTime(), nullable=True),
        sa.Column('place_id', sa.Integer(), nullable=True),
        sa.Column('place_name', sa.String(length=150), nullable=True),
        sa.Column('lat', sa.Float(), nullable=True),
        sa.Column('lng', sa.Float(), nullable=True),
        sa.Column('minutes', sa.Integer(), nullable=True),
        sa.Column('detail', sa.String(length=300), nullable=True),
        sa.Column('seen_by', sa.Integer(), nullable=True),
        sa.Column('seen_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['place_id'], ['field_places.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['seen_by'], ['employees.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_field_alerts_id'), 'field_alerts', ['id'], unique=False)
    op.create_index(op.f('ix_field_alerts_kind'), 'field_alerts', ['kind'], unique=False)
    op.create_index('ix_field_alerts_emp_at', 'field_alerts', ['employee_id', 'at'], unique=False)
    op.create_table(
        'field_days',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('km', sa.Float(), nullable=False, server_default='0'),
        sa.Column('points', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('first_at', sa.DateTime(), nullable=True),
        sa.Column('last_at', sa.DateTime(), nullable=True),
        sa.Column('no_location_min', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('visits', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('alerts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('mock_points', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('employee_id', 'day', name='uq_field_day'),
    )
    op.create_index(op.f('ix_field_days_id'), 'field_days', ['id'], unique=False)
    op.create_index(op.f('ix_field_days_employee_id'), 'field_days', ['employee_id'], unique=False)
    op.create_index(op.f('ix_field_days_day'), 'field_days', ['day'], unique=False)


def downgrade() -> None:
    op.drop_table('field_days')
    op.drop_table('field_alerts')
    op.drop_column('location_points', 'provider')
    op.drop_column('location_points', 'mock')
    op.drop_index(op.f('ix_field_staff_track_key_hash'), table_name='field_staff')
    op.drop_column('field_staff', 'track_key_until')
    op.drop_column('field_staff', 'track_key_hash')
    op.drop_constraint('fk_field_staff_zone', 'field_staff', type_='foreignkey')
    op.drop_column('field_staff', 'zone_id')
    op.drop_table('field_zones')
