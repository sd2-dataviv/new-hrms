"""HR access requests

Adds `employees.access_requested_at`: set while a self-service request for HR
portal access (login page "Request access") waits for an HR Head's approval.
Nullable, no backfill — existing rows are not requests.

Revision ID: f0a1b2c3d4e6
Revises: e0f1a2b3c4d5
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f0a1b2c3d4e6'
down_revision: Union[str, None] = 'e0f1a2b3c4d5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("access_requested_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("employees", "access_requested_at")
