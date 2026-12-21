"""The AI Assistant's saved chats and the files attached to them

Revision ID: d5f7a9c1e3b6
Revises: c3e5a7b9d1f4
"""
import sqlalchemy as sa
from alembic import op

revision = "d5f7a9c1e3b6"
down_revision = "c3e5a7b9d1f4"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_conversations",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_ai_conversations_employee_id", "ai_conversations", ["employee_id"])
    op.create_index("ix_ai_conversations_updated_at", "ai_conversations", ["updated_at"])
    op.create_table(
        "ai_messages",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("conversation_id", sa.String(32), sa.ForeignKey("ai_conversations.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("role", sa.String(12), nullable=False),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("data", sa.JSON(), nullable=True),
        sa.Column("trace_id", sa.String(32), nullable=True),
        sa.Column("action_id", sa.String(32), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_ai_messages_conversation_id", "ai_messages", ["conversation_id"])
    op.create_table(
        "ai_attachments",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", sa.String(32), sa.ForeignKey("ai_conversations.id", ondelete="CASCADE"),
                  nullable=True),
        sa.Column("message_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("mime", sa.String(100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("stored", sa.String(80), nullable=False),
        sa.Column("status", sa.String(8), nullable=False, server_default="ready"),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_ai_attachments_employee_id", "ai_attachments", ["employee_id"])
    op.create_index("ix_ai_attachments_conversation_id", "ai_attachments", ["conversation_id"])
    op.create_index("ix_ai_attachments_created_at", "ai_attachments", ["created_at"])


def downgrade():
    op.drop_table("ai_attachments")
    op.drop_table("ai_messages")
    op.drop_table("ai_conversations")
