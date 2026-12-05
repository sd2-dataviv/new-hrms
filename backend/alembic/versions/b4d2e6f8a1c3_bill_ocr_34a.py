"""Roadmap 34 A: bill photo OCR for expenses; expense_lines.ocr_* (2026-12-04)

Revision ID: b4d2e6f8a1c3
Revises: a3c8e1f5d7b9
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b4d2e6f8a1c3'
down_revision: Union[str, None] = 'a3c8e1f5d7b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('expense_lines', sa.Column('ocr_status', sa.String(length=10), nullable=True))
    op.add_column('expense_lines', sa.Column('ocr_fields', sa.JSON(), nullable=True))
    op.add_column('expense_lines', sa.Column('ocr_text', sa.Text(), nullable=True))
    op.add_column('expense_lines', sa.Column('ocr_tries', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('expense_lines', sa.Column('ocr_at', sa.DateTime(), nullable=True))
    op.create_index(op.f('ix_expense_lines_ocr_status'), 'expense_lines', ['ocr_status'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_expense_lines_ocr_status'), table_name='expense_lines')
    for c in ('ocr_at', 'ocr_tries', 'ocr_text', 'ocr_fields', 'ocr_status'):
        op.drop_column('expense_lines', c)
