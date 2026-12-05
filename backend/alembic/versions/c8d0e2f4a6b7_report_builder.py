"""Phase 17 D: the report builder: saved_reports, report_builder_runs.

Revision ID: c8d0e2f4a6b7
Revises: b6c8d0e2f4a5
"""
import sqlalchemy as sa
from alembic import op

revision = "c8d0e2f4a6b7"
down_revision = "b6c8d0e2f4a5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "saved_reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("shared_with", sa.JSON(), nullable=False),
        sa.Column("share_all_hr", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("template_key", sa.String(40), nullable=True),
        sa.Column("schedule", sa.String(10), nullable=False, server_default="none"),
        sa.Column("schedule_time", sa.String(5), nullable=True),
        sa.Column("schedule_format", sa.String(4), nullable=False, server_default="xlsx"),
        sa.Column("recipients", sa.JSON(), nullable=False),
        sa.Column("schedule_last_at", sa.DateTime(), nullable=True),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_saved_reports_id", "saved_reports", ["id"])
    op.create_index("ix_saved_reports_owner_id", "saved_reports", ["owner_id"])

    op.create_table(
        "report_builder_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("report_id", sa.Integer(), sa.ForeignKey("saved_reports.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("dataset", sa.String(30), nullable=False),
        sa.Column("run_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("format", sa.String(4), nullable=False),
        sa.Column("scheduled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("capped", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(12), nullable=False, server_default="ok"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("recipients", sa.JSON(), nullable=True),
        sa.Column("filename", sa.String(150), nullable=True),
        sa.Column("content", sa.LargeBinary(), nullable=True),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_report_builder_runs_id", "report_builder_runs", ["id"])
    op.create_index("ix_report_builder_runs_report_id", "report_builder_runs", ["report_id"])
    op.create_index("ix_report_builder_runs_run_by", "report_builder_runs", ["run_by"])
    op.create_index("ix_report_builder_runs_created_at", "report_builder_runs", ["created_at"])


def downgrade() -> None:
    op.drop_table("report_builder_runs")
    op.drop_table("saved_reports")
