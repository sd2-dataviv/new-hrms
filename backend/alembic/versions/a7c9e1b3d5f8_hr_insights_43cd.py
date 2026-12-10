"""Roadmap 43 C+D: KPI history, leaderboards and their snapshots, team figures by month (2026-12-10)

Revision ID: a7c9e1b3d5f8
Revises: f2a4c6e8b0d3
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a7c9e1b3d5f8'
down_revision: Union[str, None] = 'f2a4c6e8b0d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('employees', sa.Column('board_hidden', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        'goal_updates',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('goal_id', sa.Integer(), sa.ForeignKey('goals.id', ondelete='CASCADE'), nullable=False),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('by_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('from_value', sa.Float(), nullable=True),
        sa.Column('to_value', sa.Float(), nullable=False),
        sa.Column('comment', sa.String(500), nullable=True),
        sa.Column('source', sa.String(12), nullable=False, server_default='progress'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_goal_updates_id', 'goal_updates', ['id'])
    op.create_index('ix_goal_updates_goal_id', 'goal_updates', ['goal_id'])
    op.create_index('ix_goal_updates_employee_id', 'goal_updates', ['employee_id'])
    op.create_index('ix_goal_updates_created_at', 'goal_updates', ['created_at'])
    op.create_table(
        'leaderboards',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('kind', sa.String(8), nullable=False, server_default='people'),
        sa.Column('team_by', sa.String(12), nullable=True),
        sa.Column('scope', sa.JSON(), nullable=False),
        sa.Column('period', sa.String(8), nullable=False, server_default='month'),
        sa.Column('measures', sa.JSON(), nullable=False),
        sa.Column('visibility', sa.String(8), nullable=False, server_default='members'),
        sa.Column('top_n', sa.Integer(), nullable=False, server_default='10'),
        sa.Column('post_to_feed', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('starter', sa.String(30), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_leaderboards_id', 'leaderboards', ['id'])
    op.create_index('ix_leaderboards_is_active', 'leaderboards', ['is_active'])
    op.create_table(
        'leaderboard_snapshots',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('leaderboard_id', sa.Integer(), sa.ForeignKey('leaderboards.id', ondelete='CASCADE'), nullable=False),
        sa.Column('period_start', sa.Date(), nullable=False),
        sa.Column('period_end', sa.Date(), nullable=False),
        sa.Column('rows', sa.JSON(), nullable=False),
        sa.Column('left_out', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('post_id', sa.Integer(), sa.ForeignKey('feed_posts.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('leaderboard_id', 'period_start', name='uq_board_snapshot'),
    )
    op.create_index('ix_leaderboard_snapshots_id', 'leaderboard_snapshots', ['id'])
    op.create_index('ix_leaderboard_snapshots_leaderboard_id', 'leaderboard_snapshots', ['leaderboard_id'])
    op.create_table(
        'team_metric_snapshots',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('kind', sa.String(12), nullable=False),
        sa.Column('key', sa.String(64), nullable=False),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('month', sa.Date(), nullable=False),
        sa.Column('measure', sa.String(30), nullable=False),
        sa.Column('value', sa.Float(), nullable=False),
        sa.Column('target', sa.Float(), nullable=True),
        sa.Column('below', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('people', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('computed_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('kind', 'key', 'month', 'measure', name='uq_team_metric_month'),
    )
    op.create_index('ix_team_metric_snapshots_id', 'team_metric_snapshots', ['id'])
    op.create_index('ix_team_metric_snapshots_month', 'team_metric_snapshots', ['month'])


def downgrade() -> None:
    op.drop_table('team_metric_snapshots')
    op.drop_table('leaderboard_snapshots')
    op.drop_table('leaderboards')
    op.drop_table('goal_updates')
    op.drop_column('employees', 'board_hidden')
