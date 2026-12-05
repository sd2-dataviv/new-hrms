"""Roadmap 28 L: self-service on WhatsApp: messages in, conversation steps (2026-11-28)

Revision ID: 8a4d2f6c1e93
Revises: 5c1e9b7a3d20
"""
import sqlalchemy as sa
from alembic import op

revision = "8a4d2f6c1e93"
down_revision = "5c1e9b7a3d20"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("message_logs", sa.Column("direction", sa.String(3), nullable=False, server_default="out"))
    op.create_index("ix_message_logs_provider_id", "message_logs", ["provider_id"])
    op.create_table(
        "wa_sessions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=True),
        sa.Column("step", sa.String(30), nullable=True),
        sa.Column("data", sa.JSON, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=True),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_wa_sessions_id", "wa_sessions", ["id"])
    op.create_index("ix_wa_sessions_phone", "wa_sessions", ["phone"], unique=True)
    op.create_index("ix_wa_sessions_employee_id", "wa_sessions", ["employee_id"])


def downgrade():
    op.drop_table("wa_sessions")
    op.drop_index("ix_message_logs_provider_id", table_name="message_logs")
    op.drop_column("message_logs", "direction")
