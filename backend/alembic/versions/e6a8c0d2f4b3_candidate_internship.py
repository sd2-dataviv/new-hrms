"""Internships (§11): an intern / apprentice joiner's track, last day, mentor and college

Revision ID: e6a8c0d2f4b3
Revises: c1e3a5b7d9f0
"""
import sqlalchemy as sa
from alembic import op

revision = "e6a8c0d2f4b3"
down_revision = "c1e3a5b7d9f0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("candidates", sa.Column("internship_track", sa.String(20), nullable=True))
    op.add_column("candidates", sa.Column("internship_end", sa.Date(), nullable=True))
    op.add_column("candidates", sa.Column("mentor_id", sa.Integer(),
                                          sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True))
    op.add_column("candidates", sa.Column("college", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("candidates") as b:
        b.drop_column("college")
        b.drop_column("mentor_id")
        b.drop_column("internship_end")
        b.drop_column("internship_track")
