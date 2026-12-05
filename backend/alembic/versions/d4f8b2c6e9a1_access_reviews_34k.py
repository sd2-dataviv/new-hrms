"""Roadmap 34 K: the quarterly access review (access_reviews, access_review_items) (2026-12-04)

Revision ID: d4f8b2c6e9a1
Revises: c8e2f6a4b1d3
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'd4f8b2c6e9a1'
down_revision: Union[str, None] = 'c8e2f6a4b1d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'access_reviews',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False, server_default='open'),
        sa.Column('started_by', sa.Integer(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('due_on', sa.Date(), nullable=False),
        sa.Column('closed_by', sa.Integer(), nullable=True),
        sa.Column('closed_at', sa.DateTime(), nullable=True),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('result_sha256', sa.String(length=64), nullable=True),
        sa.Column('signature', sa.String(length=64), nullable=True),
        sa.Column('last_reminder_on', sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(['started_by'], ['employees.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['closed_by'], ['employees.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_access_reviews_id'), 'access_reviews', ['id'], unique=False)
    op.create_index(op.f('ix_access_reviews_status'), 'access_reviews', ['status'], unique=False)
    op.create_table(
        'access_review_items',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('review_id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('email', sa.String(length=100), nullable=True),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('hr_role', sa.String(length=12), nullable=True),
        sa.Column('scope', sa.String(length=200), nullable=True),
        sa.Column('two_step', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('last_sign_in', sa.DateTime(), nullable=True),
        sa.Column('reviewer_kind', sa.String(length=10), nullable=False),
        sa.Column('reviewer_id', sa.Integer(), nullable=True),
        sa.Column('decision', sa.String(length=10), nullable=True),
        sa.Column('change', sa.String(length=20), nullable=True),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('decided_by', sa.Integer(), nullable=True),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('applied_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['review_id'], ['access_reviews.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['reviewer_id'], ['employees.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['decided_by'], ['employees.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_access_review_items_id'), 'access_review_items', ['id'], unique=False)
    op.create_index(op.f('ix_access_review_items_review_id'), 'access_review_items', ['review_id'], unique=False)
    op.create_index(op.f('ix_access_review_items_employee_id'), 'access_review_items', ['employee_id'], unique=False)
    op.create_index(op.f('ix_access_review_items_reviewer_id'), 'access_review_items', ['reviewer_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_access_review_items_reviewer_id'), table_name='access_review_items')
    op.drop_index(op.f('ix_access_review_items_employee_id'), table_name='access_review_items')
    op.drop_index(op.f('ix_access_review_items_review_id'), table_name='access_review_items')
    op.drop_index(op.f('ix_access_review_items_id'), table_name='access_review_items')
    op.drop_table('access_review_items')
    op.drop_index(op.f('ix_access_reviews_status'), table_name='access_reviews')
    op.drop_index(op.f('ix_access_reviews_id'), table_name='access_reviews')
    op.drop_table('access_reviews')
