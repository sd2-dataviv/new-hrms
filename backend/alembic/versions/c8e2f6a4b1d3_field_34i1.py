"""Roadmap 34 I1: field staff, places, visits and the GPS trail (2026-12-04)

Revision ID: c8e2f6a4b1d3
Revises: a7d1f4b8c3e2
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c8e2f6a4b1d3'
down_revision: Union[str, None] = 'a7d1f4b8c3e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'field_staff',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('vehicle', sa.String(length=20), nullable=True),
        sa.Column('set_by', sa.Integer(), nullable=True),
        sa.Column('set_at', sa.DateTime(), nullable=False),
        sa.Column('consent_version', sa.Integer(), nullable=True),
        sa.Column('consent_at', sa.DateTime(), nullable=True),
        sa.Column('consent_lang', sa.String(length=5), nullable=True),
        sa.Column('consent_ip', sa.String(length=45), nullable=True),
        sa.Column('withdrawn_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['set_by'], ['employees.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('employee_id'),
    )
    op.create_index(op.f('ix_field_staff_id'), 'field_staff', ['id'], unique=False)

    op.create_table(
        'field_places',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('entity_id', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('address', sa.String(length=300), nullable=True),
        sa.Column('latitude', sa.Float(), nullable=False),
        sa.Column('longitude', sa.Float(), nullable=False),
        sa.Column('radius_m', sa.Integer(), nullable=False, server_default='150'),
        sa.Column('source', sa.String(length=10), nullable=False, server_default='hr'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['created_by'], ['employees.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_field_places_id'), 'field_places', ['id'], unique=False)
    op.create_index(op.f('ix_field_places_entity_id'), 'field_places', ['entity_id'], unique=False)

    op.create_table(
        'field_visits',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('place_id', sa.Integer(), nullable=True),
        sa.Column('place_name', sa.String(length=150), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False, server_default='open'),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('start_lat', sa.Float(), nullable=True),
        sa.Column('start_lng', sa.Float(), nullable=True),
        sa.Column('start_accuracy', sa.Float(), nullable=True),
        sa.Column('distance_m', sa.Float(), nullable=True),
        sa.Column('ended_at', sa.DateTime(), nullable=True),
        sa.Column('end_lat', sa.Float(), nullable=True),
        sa.Column('end_lng', sa.Float(), nullable=True),
        sa.Column('end_accuracy', sa.Float(), nullable=True),
        sa.Column('note', sa.String(length=500), nullable=True),
        sa.Column('photo_stored', sa.String(length=120), nullable=True),
        sa.Column('client_uuid', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['place_id'], ['field_places.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('client_uuid'),
    )
    op.create_index(op.f('ix_field_visits_id'), 'field_visits', ['id'], unique=False)
    op.create_index(op.f('ix_field_visits_employee_id'), 'field_visits', ['employee_id'], unique=False)
    op.create_index(op.f('ix_field_visits_place_id'), 'field_visits', ['place_id'], unique=False)
    op.create_index(op.f('ix_field_visits_day'), 'field_visits', ['day'], unique=False)
    op.create_index(op.f('ix_field_visits_status'), 'field_visits', ['status'], unique=False)

    op.create_table(
        'location_points',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('captured_at', sa.DateTime(), nullable=False),
        sa.Column('lat', sa.Float(), nullable=False),
        sa.Column('lng', sa.Float(), nullable=False),
        sa.Column('accuracy_m', sa.Float(), nullable=False),
        sa.Column('source', sa.String(length=12), nullable=False, server_default='trail'),
        sa.Column('visit_id', sa.Integer(), nullable=True),
        sa.Column('client_uuid', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['visit_id'], ['field_visits.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('client_uuid'),
    )
    op.create_index(op.f('ix_location_points_id'), 'location_points', ['id'], unique=False)
    op.create_index(op.f('ix_location_points_employee_id'), 'location_points', ['employee_id'], unique=False)
    op.create_index(op.f('ix_location_points_captured_at'), 'location_points', ['captured_at'], unique=False)
    op.create_index('ix_location_points_employee_time', 'location_points', ['employee_id', 'captured_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_location_points_employee_time', table_name='location_points')
    op.drop_index(op.f('ix_location_points_captured_at'), table_name='location_points')
    op.drop_index(op.f('ix_location_points_employee_id'), table_name='location_points')
    op.drop_index(op.f('ix_location_points_id'), table_name='location_points')
    op.drop_table('location_points')
    op.drop_index(op.f('ix_field_visits_status'), table_name='field_visits')
    op.drop_index(op.f('ix_field_visits_day'), table_name='field_visits')
    op.drop_index(op.f('ix_field_visits_place_id'), table_name='field_visits')
    op.drop_index(op.f('ix_field_visits_employee_id'), table_name='field_visits')
    op.drop_index(op.f('ix_field_visits_id'), table_name='field_visits')
    op.drop_table('field_visits')
    op.drop_index(op.f('ix_field_places_entity_id'), table_name='field_places')
    op.drop_index(op.f('ix_field_places_id'), table_name='field_places')
    op.drop_table('field_places')
    op.drop_index(op.f('ix_field_staff_id'), table_name='field_staff')
    op.drop_table('field_staff')
