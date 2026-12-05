"""Stage 7 fixes: an agency's service charge (the bill check); the days an expense line covers (2026-12-01)

Revision ID: d7f4b0e3c5a2
Revises: c6e3a9d2b4f1
"""
import sqlalchemy as sa
from alembic import op

revision = "d7f4b0e3c5a2"
down_revision = "c6e3a9d2b4f1"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("agencies", sa.Column("service_charge_pct", sa.Float, nullable=True))
    op.add_column("expense_lines", sa.Column("days", sa.Integer, nullable=True))


def downgrade():
    op.drop_column("expense_lines", "days")
    op.drop_column("agencies", "service_charge_pct")
