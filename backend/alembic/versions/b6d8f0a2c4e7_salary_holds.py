"""Roadmap 26 F: skip or hold a salary; held / released payroll records (2026-11-27)

Revision ID: b6d8f0a2c4e7
Revises: a4c6e8f0b2d5
"""
import sqlalchemy as sa
from alembic import op

revision = "b6d8f0a2c4e7"
down_revision = "a4c6e8f0b2d5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "salary_holds",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(5), nullable=False),
        sa.Column("from_year", sa.Integer, nullable=False),
        sa.Column("from_month", sa.Integer, nullable=False),
        sa.Column("to_year", sa.Integer, nullable=True),
        sa.Column("to_month", sa.Integer, nullable=True),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("source", sa.String(10), nullable=False, server_default="screen"),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("released_at", sa.DateTime, nullable=True),
        sa.Column("released_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("release_note", sa.String(300), nullable=True),
        sa.Column("reminded_at", sa.DateTime, nullable=True),
    )
    op.create_index("ix_salary_holds_employee_id", "salary_holds", ["employee_id"])
    with op.batch_alter_table("payroll_records") as t:
        t.add_column(sa.Column("payment_status", sa.String(10), nullable=True))
        t.add_column(sa.Column("released_at", sa.DateTime, nullable=True))


def downgrade():
    with op.batch_alter_table("payroll_records") as t:
        t.drop_column("released_at")
        t.drop_column("payment_status")
    op.drop_index("ix_salary_holds_employee_id", table_name="salary_holds")
    op.drop_table("salary_holds")
