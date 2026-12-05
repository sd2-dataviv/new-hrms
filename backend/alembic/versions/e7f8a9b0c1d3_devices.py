"""Phase 7 A: attendance devices (CCTV first, then biometric machines)

- face_servers, cameras, biometric_devices, device_outages, unmatched_faces, face_aliases.
- attendance_punches: camera_id, biometric_id, photo_path.
- employees: device_user_id (the number on biometric machines), multi_site.

No existing row changes. Cameras already on the face model can be imported
from Devices -> Cameras.

Revision ID: e7f8a9b0c1d3
Revises: d6e7f8a9b0c2
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e7f8a9b0c1d3'
down_revision: Union[str, None] = 'd6e7f8a9b0c2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def _id(table):
    op.create_index(f'ix_{table}_id', table, ['id'])


def upgrade() -> None:
    op.create_table(
        'face_servers',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(length=100), nullable=False, unique=True),
        sa.Column('url', sa.String(length=300), nullable=False),
        sa.Column('api_key_enc', sa.Text(), nullable=True),
        sa.Column('secret_enc', sa.Text(), nullable=False),
        sa.Column('location_ids', sa.JSON(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('online', sa.Boolean(), nullable=True),
        sa.Column('last_check_at', sa.DateTime(), nullable=True),
        sa.Column('last_error', sa.String(length=300), nullable=True),
        sa.Column('info', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    _id('face_servers')
    op.create_table(
        'cameras',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('server_id', sa.Integer(), sa.ForeignKey('face_servers.id', ondelete='SET NULL'), nullable=True),
        sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('direction', sa.String(length=6), nullable=False, server_default='both'),
        sa.Column('url_enc', sa.Text(), nullable=True),
        sa.Column('model_camera_id', sa.String(length=100), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('state', sa.String(length=14), nullable=True),
        sa.Column('last_frame_at', sa.DateTime(), nullable=True),
        sa.Column('people_now', sa.JSON(), nullable=True),
        sa.Column('last_error', sa.String(length=300), nullable=True),
        sa.Column('offline_since', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    _id('cameras')
    op.create_index('ix_cameras_location_id', 'cameras', ['location_id'])
    op.create_index('ix_cameras_model_camera_id', 'cameras', ['model_camera_id'])
    op.create_table(
        'biometric_devices',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('serial', sa.String(length=40), nullable=False, unique=True),
        sa.Column('name', sa.String(length=100), nullable=True),
        sa.Column('kind', sa.String(length=12), nullable=False, server_default='zkteco'),
        sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('direction', sa.String(length=6), nullable=False, server_default='both'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('last_seen_at', sa.DateTime(), nullable=True),
        sa.Column('last_ip', sa.String(length=60), nullable=True),
        sa.Column('attlog_stamp', sa.String(length=30), nullable=True),
        sa.Column('offline_since', sa.DateTime(), nullable=True),
        sa.Column('info', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    _id('biometric_devices')
    op.create_index('ix_biometric_devices_serial', 'biometric_devices', ['serial'])
    op.create_index('ix_biometric_devices_location_id', 'biometric_devices', ['location_id'])
    op.create_table(
        'device_outages',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('camera_id', sa.Integer(), sa.ForeignKey('cameras.id', ondelete='CASCADE'), nullable=True),
        sa.Column('biometric_id', sa.Integer(), sa.ForeignKey('biometric_devices.id', ondelete='CASCADE'),
                  nullable=True),
        sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('ended_at', sa.DateTime(), nullable=True),
        sa.Column('reason', sa.String(length=300), nullable=True),
    )
    _id('device_outages')
    for c in ('camera_id', 'biometric_id', 'location_id'):
        op.create_index(f'ix_device_outages_{c}', 'device_outages', [c])
    op.create_table(
        'unmatched_faces',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('email', sa.String(length=120), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=True),
        sa.Column('camera_id', sa.Integer(), sa.ForeignKey('cameras.id', ondelete='SET NULL'), nullable=True),
        sa.Column('seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('photo_path', sa.String(length=400), nullable=True),
        sa.Column('status', sa.String(length=8), nullable=False, server_default='open'),
        sa.Column('linked_employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('decided_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    _id('unmatched_faces')
    op.create_index('ix_unmatched_faces_email', 'unmatched_faces', ['email'])
    op.create_table(
        'face_aliases',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('email', sa.String(length=120), nullable=False, unique=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    _id('face_aliases')
    op.create_index('ix_face_aliases_email', 'face_aliases', ['email'])
    op.create_index('ix_face_aliases_employee_id', 'face_aliases', ['employee_id'])
    op.add_column('attendance_punches', sa.Column('camera_id', sa.Integer(),
                                                  sa.ForeignKey('cameras.id', ondelete='SET NULL'), nullable=True))
    op.add_column('attendance_punches', sa.Column('biometric_id', sa.Integer(),
                                                  sa.ForeignKey('biometric_devices.id', ondelete='SET NULL'),
                                                  nullable=True))
    op.add_column('attendance_punches', sa.Column('photo_path', sa.String(length=400), nullable=True))
    op.add_column('employees', sa.Column('device_user_id', sa.String(length=20), nullable=True))
    op.create_index('ix_employees_device_user_id', 'employees', ['device_user_id'], unique=True)
    op.add_column('employees', sa.Column('multi_site', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('employees', 'multi_site')
    op.drop_index('ix_employees_device_user_id', table_name='employees')
    op.drop_column('employees', 'device_user_id')
    for c in ('photo_path', 'biometric_id', 'camera_id'):
        op.drop_column('attendance_punches', c)
    for t in ('face_aliases', 'unmatched_faces', 'device_outages', 'biometric_devices', 'cameras', 'face_servers'):
        op.drop_table(t)
