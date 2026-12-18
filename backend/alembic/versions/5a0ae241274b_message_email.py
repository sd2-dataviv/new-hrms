"""49: the message log holds an email address too (a signer without a phone)

Revision ID: 5a0ae241274b
Revises: f2b4d6e8a1c3
"""
import sqlalchemy as sa
from alembic import op

revision = "5a0ae241274b"
down_revision = "f2b4d6e8a1c3"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("message_logs", "to", existing_type=sa.String(20), type_=sa.String(254), existing_nullable=False)


def downgrade():
    op.execute("update message_logs set \"to\" = left(\"to\", 20)")
    op.alter_column("message_logs", "to", existing_type=sa.String(254), type_=sa.String(20), existing_nullable=False)
