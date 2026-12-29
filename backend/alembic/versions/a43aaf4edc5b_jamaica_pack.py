"""§79 (Phase 13): the Jamaica country pack. A person's TRN and NIS number (sealed like PAN and UAN). Additive.

Revision ID: a43aaf4edc5b
Revises: f9e35230ae45
Create Date: 2026-12-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a43aaf4edc5b'
down_revision: Union[str, None] = 'f9e35230ae45'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('employee_statutory') as b:
        b.add_column(sa.Column('trn', sa.String(length=200), nullable=True))
        b.add_column(sa.Column('nis_number', sa.String(length=200), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('employee_statutory') as b:
        b.drop_column('nis_number')
        b.drop_column('trn')
