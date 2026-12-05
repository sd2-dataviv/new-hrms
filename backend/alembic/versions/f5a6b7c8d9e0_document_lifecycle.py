"""document lifecycle: status, versioning, download tracking

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f5a6b7c8d9e0'
down_revision: Union[str, None] = 'e4f5a6b7c8d9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CONFIDENTIAL_TYPES = ("payslip", "appraisal_letter", "promotion_letter")


def upgrade() -> None:
    op.add_column('documents', sa.Column('status', sa.String(length=20), nullable=False, server_default='draft'))
    op.add_column('documents', sa.Column('published_at', sa.DateTime(), nullable=True))
    op.add_column('documents', sa.Column('published_by', sa.Integer(), nullable=True))
    op.add_column('documents', sa.Column('revoked_at', sa.DateTime(), nullable=True))
    op.add_column('documents', sa.Column('revoked_by', sa.Integer(), nullable=True))
    op.add_column('documents', sa.Column('revoke_reason', sa.String(length=500), nullable=True))
    op.add_column('documents', sa.Column('version', sa.Integer(), nullable=False, server_default='1'))
    op.add_column('documents', sa.Column('supersedes', sa.Integer(), nullable=True))
    op.add_column('documents', sa.Column('download_count', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('documents', sa.Column('last_downloaded_at', sa.DateTime(), nullable=True))
    op.add_column('documents', sa.Column('is_confidential', sa.Boolean(), nullable=False, server_default=sa.false()))

    op.create_foreign_key('fk_documents_published_by', 'documents', 'employees', ['published_by'], ['id'])
    op.create_foreign_key('fk_documents_revoked_by', 'documents', 'employees', ['revoked_by'], ['id'])
    op.create_foreign_key('fk_documents_supersedes', 'documents', 'documents', ['supersedes'], ['id'])

    op.create_index('ix_documents_status', 'documents', ['status'])
    op.create_index('ix_documents_document_type', 'documents', ['document_type'])
    op.create_index('ix_documents_filename', 'documents', ['filename'])

    # Existing rows were generated under the old model, where anything created
    # was immediately downloadable. Marking them 'published' preserves that —
    # defaulting them to 'draft' would silently remove documents employees can
    # already see.
    op.execute("UPDATE documents SET status = 'published', published_at = created_at")

    types = ", ".join(f"'{t}'" for t in CONFIDENTIAL_TYPES)
    op.execute(f"UPDATE documents SET is_confidential = true WHERE document_type IN ({types})")


def downgrade() -> None:
    op.drop_index('ix_documents_filename', table_name='documents')
    op.drop_index('ix_documents_document_type', table_name='documents')
    op.drop_index('ix_documents_status', table_name='documents')
    op.drop_constraint('fk_documents_supersedes', 'documents', type_='foreignkey')
    op.drop_constraint('fk_documents_revoked_by', 'documents', type_='foreignkey')
    op.drop_constraint('fk_documents_published_by', 'documents', type_='foreignkey')
    for col in ('is_confidential', 'last_downloaded_at', 'download_count', 'supersedes',
                'version', 'revoke_reason', 'revoked_by', 'revoked_at',
                'published_by', 'published_at', 'status'):
        op.drop_column('documents', col)
