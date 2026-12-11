"""1:1 cancel: who cancelled it, when and why (2026-12-10)

Revision ID: b7d9f1a3c5e6
Revises: f4a6c8e0b2d4
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b7d9f1a3c5e6'
down_revision: Union[str, None] = 'f4a6c8e0b2d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('one_on_ones', sa.Column('cancel_reason', sa.String(300), nullable=True))
    op.add_column('one_on_ones', sa.Column('cancelled_by', sa.Integer(),
                                           sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True))
    op.add_column('one_on_ones', sa.Column('cancelled_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('one_on_ones', 'cancelled_at')
    op.drop_column('one_on_ones', 'cancelled_by')
    op.drop_column('one_on_ones', 'cancel_reason')
