"""Phase 7 C: each employee's language (en / hi / ar)

Revision ID: f8a9b0c1d2e4
Revises: e7f8a9b0c1d3
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f8a9b0c1d2e4'
down_revision: Union[str, None] = 'e7f8a9b0c1d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column('employees', sa.Column('language', sa.String(length=5), nullable=True))


def downgrade() -> None:
    op.drop_column('employees', 'language')
