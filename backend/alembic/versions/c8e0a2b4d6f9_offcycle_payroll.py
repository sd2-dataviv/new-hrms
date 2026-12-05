"""Roadmap 26 E: off-cycle payroll runs, off-cycle payslips, record-level stamps (2026-11-27)

Revision ID: c8e0a2b4d6f9
Revises: b6d8f0a2c4e7
"""
import sqlalchemy as sa
from alembic import op

revision = "c8e0a2b4d6f9"
down_revision = "b6d8f0a2c4e7"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "offcycle_runs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(15), nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        sa.Column("pay_date", sa.Date, nullable=False),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("finalized_at", sa.DateTime, nullable=True),
        sa.Column("finalized_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
    )
    with op.batch_alter_table("payroll_records") as t:
        t.add_column(sa.Column("run_kind", sa.String(10), nullable=False, server_default="regular"))
        t.add_column(sa.Column("offcycle_id", sa.Integer,
                               sa.ForeignKey("offcycle_runs.id", ondelete="CASCADE", name="fk_payroll_records_offcycle_id"),
                               nullable=True))
        t.add_column(sa.Column("label", sa.String(120), nullable=True))
        t.add_column(sa.Column("pay_date", sa.Date, nullable=True))
    op.create_index("ix_payroll_records_offcycle_id", "payroll_records", ["offcycle_id"])
    with op.batch_alter_table("expense_claims") as t:
        t.add_column(sa.Column("offcycle_record_id", sa.Integer, nullable=True))
    with op.batch_alter_table("job_changes") as t:
        t.add_column(sa.Column("arrears_record_id", sa.Integer, nullable=True))


def downgrade():
    with op.batch_alter_table("job_changes") as t:
        t.drop_column("arrears_record_id")
    with op.batch_alter_table("expense_claims") as t:
        t.drop_column("offcycle_record_id")
    op.drop_index("ix_payroll_records_offcycle_id", table_name="payroll_records")
    with op.batch_alter_table("payroll_records") as t:
        t.drop_constraint("fk_payroll_records_offcycle_id", type_="foreignkey")
        for c in ("pay_date", "label", "offcycle_id", "run_kind"):
            t.drop_column(c)
    op.drop_table("offcycle_runs")
