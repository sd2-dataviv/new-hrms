"""Geofences, individual punches and breaks

- locations: a geofence (centre + radius, or a polygon) and how it is enforced
  (geofence_mode off / lenient / strict, applied to in / out / both punches).
  Every existing location starts with geofence_mode "off": nothing changes
  until HR draws one.
- attendance_punches: every punch as it happened (in / out / breaks / face
  sightings) with GPS, distance from the site and a flag.
- attendance_logs.worked_minutes: time worked from in/out pairs minus breaks.
  Null on every existing row, so they keep check-out minus check-in.
- shifts.auto_break_minutes: unpaid break taken off when none was punched.
  0 on every existing shift.

No existing attendance row is rewritten.

Revision ID: f6a7b8c9d0e2
Revises: e5f6a7b8c9d1
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f6a7b8c9d0e2'
down_revision: Union[str, None] = 'e5f6a7b8c9d1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column('locations', sa.Column('latitude', sa.Float(), nullable=True))
    op.add_column('locations', sa.Column('longitude', sa.Float(), nullable=True))
    op.add_column('locations', sa.Column('radius_m', sa.Integer(), nullable=False, server_default='200'))
    op.add_column('locations', sa.Column('polygon', sa.JSON(), nullable=True))
    op.add_column('locations', sa.Column('geofence_mode', sa.String(length=10), nullable=False, server_default='off'))
    op.add_column('locations', sa.Column('geofence_applies_to', sa.String(length=5), nullable=False, server_default='both'))

    op.add_column('shifts', sa.Column('auto_break_minutes', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('attendance_logs', sa.Column('worked_minutes', sa.Integer(), nullable=True))

    op.create_table(
        'attendance_punches',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('log_id', sa.Integer(), nullable=False),
        sa.Column('punched_at', sa.DateTime(), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('source', sa.String(length=10), nullable=False),
        sa.Column('location_id', sa.Integer(), nullable=True),
        sa.Column('lat', sa.Float(), nullable=True),
        sa.Column('lng', sa.Float(), nullable=True),
        sa.Column('accuracy_m', sa.Float(), nullable=True),
        sa.Column('distance_m', sa.Float(), nullable=True),
        sa.Column('inside_geofence', sa.Boolean(), nullable=True),
        sa.Column('face_score', sa.Float(), nullable=True),
        sa.Column('flagged', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('flag_reason', sa.String(length=200), nullable=True),
        sa.Column('device_id', sa.String(length=100), nullable=True),
        sa.Column('client_uuid', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE',
                                name='fk_attendance_punches_employee_id_employees'),
        sa.ForeignKeyConstraint(['log_id'], ['attendance_logs.id'], ondelete='CASCADE',
                                name='fk_attendance_punches_log_id_attendance_logs'),
        sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='SET NULL',
                                name='fk_attendance_punches_location_id_locations'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('client_uuid', name='uq_attendance_punches_client_uuid'),
    )
    op.create_index('ix_attendance_punches_id', 'attendance_punches', ['id'])
    op.create_index('ix_attendance_punches_employee_id', 'attendance_punches', ['employee_id'])
    op.create_index('ix_attendance_punches_log_id', 'attendance_punches', ['log_id'])


def downgrade() -> None:
    op.drop_index('ix_attendance_punches_log_id', table_name='attendance_punches')
    op.drop_index('ix_attendance_punches_employee_id', table_name='attendance_punches')
    op.drop_index('ix_attendance_punches_id', table_name='attendance_punches')
    op.drop_table('attendance_punches')
    op.drop_column('attendance_logs', 'worked_minutes')
    op.drop_column('shifts', 'auto_break_minutes')
    for col in ('geofence_applies_to', 'geofence_mode', 'polygon', 'radius_m', 'longitude', 'latitude'):
        op.drop_column('locations', col)
