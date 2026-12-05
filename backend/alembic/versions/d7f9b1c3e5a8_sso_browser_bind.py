"""Roadmap 22: an SSO sign-in is bound to the browser that started it (login CSRF).

sso_login_states.browser_hash   the SHA-256 of the random cookie the starting browser got

Revision ID: d7f9b1c3e5a8
Revises: c5e7a9b1d3f6
"""
import sqlalchemy as sa
from alembic import op

revision = "d7f9b1c3e5a8"
down_revision = "c5e7a9b1d3f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sso_login_states", sa.Column("browser_hash", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("sso_login_states", "browser_hash")
