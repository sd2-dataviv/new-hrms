"""Roadmap 26 G: the month's one-time pay inputs and paid-days corrections (2026-11-27)

Revision ID: a4c6e8f0b2d5
Revises: f3b5d7e9a1c4
"""
import sqlalchemy as sa
from alembic import op

revision = "a4c6e8f0b2d5"
down_revision = "f3b5d7e9a1c4"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pay_inputs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("label", sa.String(80), nullable=True),
        sa.Column("amount", sa.Float, nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("source", sa.String(10), nullable=False, server_default="screen"),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_pay_inputs_employee_id", "pay_inputs", ["employee_id"])
    op.create_index("ix_pay_inputs_month", "pay_inputs", ["year", "month"])
    op.create_table(
        "pay_day_adjustments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        sa.Column("days", sa.Float, nullable=False),
        sa.Column("reason", sa.String(200), nullable=False),
        sa.Column("source", sa.String(10), nullable=False, server_default="screen"),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("employee_id", "year", "month", name="uq_pay_day_adjustment"),
    )
    op.create_index("ix_pay_day_adjustments_employee_id", "pay_day_adjustments", ["employee_id"])
    with op.batch_alter_table("pay_deductions") as t:
        t.add_column(sa.Column("source", sa.String(10), nullable=False, server_default="screen"))
    with op.batch_alter_table("payroll_records") as t:
        t.add_column(sa.Column("input_items", sa.JSON, nullable=True))
        t.add_column(sa.Column("paid_days_adjustment", sa.Float, nullable=True))
        t.add_column(sa.Column("paid_days_note", sa.String(200), nullable=True))
    with op.batch_alter_table("payroll_runs") as t:
        t.add_column(sa.Column("only_ids", sa.JSON, nullable=True))


def downgrade():
    with op.batch_alter_table("payroll_runs") as t:
        t.drop_column("only_ids")
    with op.batch_alter_table("payroll_records") as t:
        for c in ("paid_days_note", "paid_days_adjustment", "input_items"):
            t.drop_column(c)
    with op.batch_alter_table("pay_deductions") as t:
        t.drop_column("source")
    op.drop_index("ix_pay_day_adjustments_employee_id", table_name="pay_day_adjustments")
    op.drop_table("pay_day_adjustments")
    op.drop_index("ix_pay_inputs_month", table_name="pay_inputs")
    op.drop_index("ix_pay_inputs_employee_id", table_name="pay_inputs")
    op.drop_table("pay_inputs")
