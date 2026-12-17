"""45 C: a site's punch method (face / button / both) and its office network (2026-12-11)

Revision ID: c9e1a3b5d7f0
Revises: b7d9f1a3c5e6
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c9e1a3b5d7f0'
down_revision: Union[str, None] = 'b7d9f1a3c5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('locations', sa.Column('punch_method', sa.String(10), nullable=False, server_default='face'))
    op.add_column('locations', sa.Column('office_ips', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('locations', 'office_ips')
    op.drop_column('locations', 'punch_method')
