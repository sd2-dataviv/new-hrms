"""AI-4: traces of the AI Assistant, feedback and evaluation cases (2026-11-26)

Revision ID: e1a3c5b7d9f2
Revises: d9f1b3c5e7a0
"""
import sqlalchemy as sa
from alembic import op

revision = "e1a3c5b7d9f2"
down_revision = "d9f1b3c5e7a0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_traces",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("kind", sa.String(8), nullable=False, server_default="ask"),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=True),
        sa.Column("client_id", sa.String(64), nullable=True),
        sa.Column("parent_id", sa.String(32), nullable=True),
        sa.Column("action_id", sa.String(32), nullable=True),
        sa.Column("question", sa.Text, nullable=True),
        sa.Column("answer", sa.Text, nullable=True),
        sa.Column("model", sa.String(120), nullable=True),
        sa.Column("offered", sa.JSON, nullable=False),
        sa.Column("routing", sa.JSON, nullable=False),
        sa.Column("steps", sa.JSON, nullable=False),
        sa.Column("outcome", sa.String(12), nullable=False, server_default="answered"),
        sa.Column("error", sa.String(300), nullable=True),
        sa.Column("input_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("ms", sa.Integer, nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime, nullable=False),
        sa.Column("rating", sa.SmallInteger, nullable=True),
        sa.Column("rating_note", sa.String(500), nullable=True),
        sa.Column("rated_at", sa.DateTime, nullable=True),
    )
    op.create_index("ix_ai_traces_employee_id", "ai_traces", ["employee_id"])
    op.create_index("ix_ai_traces_started_at", "ai_traces", ["started_at"])
    op.create_table(
        "ai_eval_cases",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("role", sa.String(20), nullable=False, server_default="admin"),
        sa.Column("expect_tools", sa.JSON, nullable=False),
        sa.Column("must_include", sa.JSON, nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("trace_id", sa.String(32), nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )


def downgrade():
    op.drop_table("ai_eval_cases")
    op.drop_index("ix_ai_traces_started_at", table_name="ai_traces")
    op.drop_index("ix_ai_traces_employee_id", table_name="ai_traces")
    op.drop_table("ai_traces")
