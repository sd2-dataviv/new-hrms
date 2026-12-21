"""One list of face models: the default one is a face_servers row too

Revision ID: b7d9f1a3c5e2
Revises: 5a0ae241274b
"""
import sqlalchemy as sa
from alembic import op

revision = "b7d9f1a3c5e2"
down_revision = "5a0ae241274b"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("face_servers", sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("face_servers", sa.Column("camera_url_enc", sa.Text(), nullable=True))
    op.add_column("face_servers", sa.Column("aie_project_id", sa.String(100), nullable=True))


def downgrade():
    op.drop_column("face_servers", "aie_project_id")
    op.drop_column("face_servers", "camera_url_enc")
    op.drop_column("face_servers", "is_default")
