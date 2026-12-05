"""Phase 13: exits (exit_cases) and employees.last_working_day

Revision ID: f7b9d1e3a5c6
Revises: e6a8c0d2f4b3
"""
import sqlalchemy as sa
from alembic import op

revision = "f7b9d1e3a5c6"
down_revision = "e6a8c0d2f4b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("last_working_day", sa.Date(), nullable=True))
    op.create_table(
        "exit_cases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False, server_default="resignation"),
        sa.Column("started_by", sa.String(10), nullable=False, server_default="employee"),
        sa.Column("reason_code", sa.String(20), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="requested"),
        sa.Column("notice_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("requested_last_day", sa.Date(), nullable=True),
        sa.Column("earliest_last_day", sa.Date(), nullable=True),
        sa.Column("last_day", sa.Date(), nullable=True),
        sa.Column("shortfall_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("shortfall", sa.String(10), nullable=False, server_default="none"),
        sa.Column("manager_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("manager_note", sa.String(500), nullable=True),
        sa.Column("manager_last_day", sa.Date(), nullable=True),
        sa.Column("manager_at", sa.DateTime(), nullable=True),
        sa.Column("hr_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("hr_note", sa.String(500), nullable=True),
        sa.Column("hr_at", sa.DateTime(), nullable=True),
        sa.Column("journey_id", sa.Integer(), sa.ForeignKey("journeys.id", ondelete="SET NULL"), nullable=True),
        sa.Column("interview", sa.JSON(), nullable=True),
        sa.Column("settlement_id", sa.Integer(), sa.ForeignKey("final_settlements.id", ondelete="SET NULL"), nullable=True),
        sa.Column("settlement_override", sa.String(300), nullable=True),
        sa.Column("letters", sa.JSON(), nullable=True),
        sa.Column("access_off_at", sa.DateTime(), nullable=True),
        sa.Column("alumni_until", sa.Date(), nullable=True),
        sa.Column("closed_note", sa.String(300), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_exit_cases_id", "exit_cases", ["id"])
    op.create_index("ix_exit_cases_employee_id", "exit_cases", ["employee_id"])
    op.create_index("ix_exit_cases_status", "exit_cases", ["status"])


def downgrade() -> None:
    op.drop_table("exit_cases")
    with op.batch_alter_table("employees") as b:
        b.drop_column("last_working_day")
    op.execute("DELETE FROM app_settings WHERE key IN ('exit', 'journey_exit_template_seeded')")
