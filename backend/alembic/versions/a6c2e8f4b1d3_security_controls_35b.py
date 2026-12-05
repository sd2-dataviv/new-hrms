"""Roadmap 35 B: security controls evidence and registers (control_snapshots, audit_digests, control_attestations,
sec_vendors, sec_risks, sec_actions, sec_reviews, hr_policies.resign_months, data_breaches.kind) (2026-12-05)

Revision ID: a6c2e8f4b1d3
Revises: f3b9d5a7c1e4
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a6c2e8f4b1d3'
down_revision: Union[str, None] = 'f3b9d5a7c1e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _emp(name):
    return sa.Column(name, sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True)


def upgrade() -> None:
    op.create_table(
        'control_snapshots',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('results', sa.JSON(), nullable=False),
        sa.Column('passed', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('failed', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('warned', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('manual', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('prev_hash', sa.String(64), nullable=False),
        sa.Column('hash', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_control_snapshots_day', 'control_snapshots', ['day'], unique=True)
    op.create_table(
        'audit_digests',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('rows', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('last_id', sa.Integer(), nullable=True),
        sa.Column('prev', sa.String(64), nullable=False),
        sa.Column('digest', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_audit_digests_day', 'audit_digests', ['day'], unique=True)
    op.create_table(
        'control_attestations',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('key', sa.String(40), nullable=False),
        sa.Column('note', sa.String(500), nullable=False),
        _emp('confirmed_by'),
        sa.Column('confirmed_at', sa.DateTime(), nullable=False),
        sa.Column('valid_until', sa.Date(), nullable=False),
    )
    op.create_index('ix_control_attestations_key', 'control_attestations', ['key'])
    op.create_table(
        'sec_vendors',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(150), nullable=False),
        sa.Column('service', sa.String(200), nullable=False),
        sa.Column('data_shared', sa.String(300), nullable=True),
        sa.Column('dpa_signed_on', sa.Date(), nullable=True),
        sa.Column('certificates', sa.String(200), nullable=True),
        sa.Column('cert_expires_on', sa.Date(), nullable=True),
        sa.Column('risk', sa.String(10), nullable=False, server_default='medium'),
        _emp('owner_id'),
        sa.Column('review_due', sa.Date(), nullable=True),
        sa.Column('last_reviewed_on', sa.Date(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('file_stored', sa.String(120), nullable=True),
        sa.Column('file_name', sa.String(160), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        _emp('created_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_sec_vendors_review_due', 'sec_vendors', ['review_due'])
    op.create_table(
        'sec_risks',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('ref', sa.String(20), nullable=True),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('asset', sa.String(150), nullable=True),
        sa.Column('likelihood', sa.Integer(), nullable=False, server_default='3'),
        sa.Column('impact', sa.Integer(), nullable=False, server_default='3'),
        sa.Column('treatment', sa.String(10), nullable=False, server_default='reduce'),
        sa.Column('controls', sa.Text(), nullable=True),
        _emp('owner_id'),
        sa.Column('residual_likelihood', sa.Integer(), nullable=True),
        sa.Column('residual_impact', sa.Integer(), nullable=True),
        _emp('accepted_by'),
        sa.Column('accepted_at', sa.DateTime(), nullable=True),
        sa.Column('review_due', sa.Date(), nullable=True),
        sa.Column('status', sa.String(10), nullable=False, server_default='open'),
        _emp('created_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_sec_risks_review_due', 'sec_risks', ['review_due'])
    op.create_table(
        'sec_actions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('source', sa.String(10), nullable=False, server_default='other'),
        sa.Column('source_ref', sa.String(100), nullable=True),
        _emp('owner_id'),
        sa.Column('due_on', sa.Date(), nullable=True),
        sa.Column('status', sa.String(10), nullable=False, server_default='open'),
        sa.Column('evidence', sa.Text(), nullable=True),
        _emp('closed_by'),
        sa.Column('closed_at', sa.DateTime(), nullable=True),
        _emp('created_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_sec_actions_due_on', 'sec_actions', ['due_on'])
    op.create_index('ix_sec_actions_status', 'sec_actions', ['status'])
    op.create_table(
        'sec_reviews',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('held_on', sa.Date(), nullable=False),
        sa.Column('scope', sa.String(300), nullable=True),
        sa.Column('done_by', sa.String(150), nullable=True),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('findings_open', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('file_stored', sa.String(120), nullable=True),
        sa.Column('file_name', sa.String(160), nullable=True),
        _emp('created_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_sec_reviews_kind', 'sec_reviews', ['kind'])
    op.create_index('ix_sec_reviews_held_on', 'sec_reviews', ['held_on'])
    with op.batch_alter_table('hr_policies') as b:
        b.add_column(sa.Column('resign_months', sa.Integer(), nullable=True))
    with op.batch_alter_table('data_breaches') as b:
        b.add_column(sa.Column('kind', sa.String(10), nullable=False, server_default='privacy'))


def downgrade() -> None:
    with op.batch_alter_table('data_breaches') as b:
        b.drop_column('kind')
    with op.batch_alter_table('hr_policies') as b:
        b.drop_column('resign_months')
    for t in ('sec_reviews', 'sec_actions', 'sec_risks', 'sec_vendors', 'control_attestations', 'audit_digests',
              'control_snapshots'):
        op.drop_table(t)
