"""The face model's live-view camera is picked from Devices -> Cameras

Revision ID: c3e5a7b9d1f4
Revises: b7d9f1a3c5e2
"""
import sqlalchemy as sa
from alembic import op

revision = "c3e5a7b9d1f4"
down_revision = "b7d9f1a3c5e2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("face_servers", sa.Column("live_camera_id", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("face_servers", "live_camera_id")
