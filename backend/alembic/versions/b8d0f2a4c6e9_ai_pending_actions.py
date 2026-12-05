"""AI-1: changes the AI Assistant wants to make, waiting for the person's Approve (2026-11-24)

Revision ID: b8d0f2a4c6e9
Revises: a7c9e1f3b5d8
"""
import sqlalchemy as sa
from alembic import op

revision = "b8d0f2a4c6e9"
down_revision = "a7c9e1f3b5d8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_pending_actions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tool", sa.String(80), nullable=False),
        sa.Column("args", sa.JSON, nullable=False),
        sa.Column("summary", sa.Text, nullable=True),
        sa.Column("state", sa.JSON, nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("result", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.Column("decided_at", sa.DateTime, nullable=True),
    )
    op.create_index("ix_ai_pending_actions_employee_id", "ai_pending_actions", ["employee_id"])


def downgrade():
    op.drop_index("ix_ai_pending_actions_employee_id", table_name="ai_pending_actions")
    op.drop_table("ai_pending_actions")
