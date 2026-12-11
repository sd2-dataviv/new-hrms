"""Profile photo: the person's own picture, shown wherever their avatar is (2026-12-10)

Revision ID: f4a6c8e0b2d4
Revises: e3b5d7f9a1c2
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f4a6c8e0b2d4'
down_revision: Union[str, None] = 'e3b5d7f9a1c2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('employees', sa.Column('photo_path', sa.String(80), nullable=True))
    op.add_column('employees', sa.Column('photo_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('employees', 'photo_at')
    op.drop_column('employees', 'photo_path')
