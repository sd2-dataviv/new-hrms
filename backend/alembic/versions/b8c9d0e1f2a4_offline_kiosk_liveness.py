"""Offline punches, tablet kiosks and liveness

- kiosk_devices: shared tablets paired to a site (hashed pairing code / token).
- attendance_punches: offline, captured_at, clock_skew_s (offline punches),
  liveness_score (anti-spoof), kiosk_id, flag_codes (why it is flagged).

Existing punches are untouched: offline = false, the rest null.

Revision ID: b8c9d0e1f2a4
Revises: a7b8c9d0e1f3
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b8c9d0e1f2a4'
down_revision: Union[str, None] = 'a7b8c9d0e1f3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        'kiosk_devices',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=60), nullable=False),
        sa.Column('location_id', sa.Integer(), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=True),
        sa.Column('pair_code_hash', sa.String(length=64), nullable=True),
        sa.Column('pair_expires_at', sa.DateTime(), nullable=True),
        sa.Column('paired_at', sa.DateTime(), nullable=True),
        sa.Column('last_seen_at', sa.DateTime(), nullable=True),
        sa.Column('last_lat', sa.Float(), nullable=True),
        sa.Column('last_lng', sa.Float(), nullable=True),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by'], ['employees.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    op.create_index('ix_kiosk_devices_id', 'kiosk_devices', ['id'])

    with op.batch_alter_table('attendance_punches') as b:
        b.add_column(sa.Column('flag_codes', sa.String(length=60), nullable=True))
        b.add_column(sa.Column('offline', sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column('captured_at', sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column('clock_skew_s', sa.Integer(), nullable=True))
        b.add_column(sa.Column('liveness_score', sa.Float(), nullable=True))
        b.add_column(sa.Column('kiosk_id', sa.Integer(), nullable=True))
        b.create_foreign_key('fk_attendance_punches_kiosk', 'kiosk_devices', ['kiosk_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    with op.batch_alter_table('attendance_punches') as b:
        b.drop_constraint('fk_attendance_punches_kiosk', type_='foreignkey')
        for col in ('kiosk_id', 'liveness_score', 'clock_skew_s', 'captured_at', 'offline', 'flag_codes'):
            b.drop_column(col)
    op.drop_index('ix_kiosk_devices_id', table_name='kiosk_devices')
    op.drop_table('kiosk_devices')
