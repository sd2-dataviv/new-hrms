"""Roadmap 35 A: report favourites, dashboard pins, people told about a scheduled report (2026-12-05)

Revision ID: e7a3c9d1f5b2
Revises: d4f8b2c6e9a1
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'e7a3c9d1f5b2'
down_revision: Union[str, None] = 'd4f8b2c6e9a1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('saved_reports', sa.Column('recipient_ids', sa.JSON(), nullable=True))
    op.create_table(
        'report_favourites',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('key', sa.String(length=60), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['employees.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'key', name='uq_report_favourite'),
    )
    op.create_index(op.f('ix_report_favourites_id'), 'report_favourites', ['id'], unique=False)
    op.create_index(op.f('ix_report_favourites_user_id'), 'report_favourites', ['user_id'], unique=False)
    op.create_table(
        'report_pins',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('report_id', sa.Integer(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['report_id'], ['saved_reports.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'report_id', name='uq_report_pin'),
    )
    op.create_index(op.f('ix_report_pins_id'), 'report_pins', ['id'], unique=False)
    op.create_index(op.f('ix_report_pins_user_id'), 'report_pins', ['user_id'], unique=False)
    op.create_index(op.f('ix_report_pins_report_id'), 'report_pins', ['report_id'], unique=False)


def downgrade() -> None:
    op.drop_table('report_pins')
    op.drop_table('report_favourites')
    op.drop_column('saved_reports', 'recipient_ids')
