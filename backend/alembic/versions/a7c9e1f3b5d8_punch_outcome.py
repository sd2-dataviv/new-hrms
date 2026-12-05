"""Punch outcome: what each punch did to the day when it came (2026-11-24)

check_in / check_out / lunch / present / break_start / break_end. Used by the live punch alerts and the
daily camera log ("Sahil checked in at the Check In camera"). Older punches keep null.

Revision ID: a7c9e1f3b5d8
Revises: e9a1c3d5f7b2
"""
import sqlalchemy as sa
from alembic import op

revision = "a7c9e1f3b5d8"
down_revision = "e9a1c3d5f7b2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("attendance_punches", sa.Column("outcome", sa.String(12), nullable=True))


def downgrade():
    op.drop_column("attendance_punches", "outcome")
