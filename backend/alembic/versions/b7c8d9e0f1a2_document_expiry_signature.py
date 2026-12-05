"""document expiry and integrity signature

Revision ID: b7c8d9e0f1a2
Revises: a6b7c8d9e0f1
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b7c8d9e0f1a2'
down_revision: Union[str, None] = 'a6b7c8d9e0f1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('documents', sa.Column('expires_at', sa.DateTime(), nullable=True))
    op.add_column('documents', sa.Column('content_hash', sa.String(length=64), nullable=True))
    op.add_column('documents', sa.Column('signature', sa.String(length=64), nullable=True))
    op.add_column('documents', sa.Column('signed_at', sa.DateTime(), nullable=True))
    op.add_column('documents', sa.Column('signed_by', sa.Integer(), nullable=True))

    op.create_foreign_key('fk_documents_signed_by', 'documents', 'employees', ['signed_by'], ['id'])
    op.create_index('ix_documents_expires_at', 'documents', ['expires_at'])

    # Existing rows keep expires_at NULL (never expire) and content_hash NULL.
    # A NULL hash is reported honestly by the verifier as "generated before
    # integrity hashing existed" rather than as a verification failure —
    # back-filling hashes now would assert an integrity guarantee that was
    # never actually in force for those files.


def downgrade() -> None:
    op.drop_index('ix_documents_expires_at', table_name='documents')
    op.drop_constraint('fk_documents_signed_by', 'documents', type_='foreignkey')
    for col in ('signed_by', 'signed_at', 'signature', 'content_hash', 'expires_at'):
        op.drop_column('documents', col)
