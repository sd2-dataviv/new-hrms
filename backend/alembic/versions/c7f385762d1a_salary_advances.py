"""Roadmap 28 I: salary advance on request (2026-11-27)

Revision ID: c7f385762d1a
Revises: a6c8e0b2d4f7
"""
import sqlalchemy as sa
from alembic import op

revision = "c7f385762d1a"
down_revision = "a6c8e0b2d4f7"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "salary_advances",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        sa.Column("amount", sa.Float, nullable=False),
        sa.Column("approved_amount", sa.Float, nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("working", sa.JSON, nullable=True),
        sa.Column("reason", sa.String(300), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="requested"),
        sa.Column("decided_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_at", sa.DateTime, nullable=True),
        sa.Column("reject_reason", sa.String(300), nullable=True),
        sa.Column("loan_id", sa.Integer, sa.ForeignKey("employee_loans.id", ondelete="SET NULL"), nullable=True),
        sa.Column("paid_at", sa.DateTime, nullable=True),
        sa.Column("payment_ref", sa.String(40), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_salary_advances_employee_id", "salary_advances", ["employee_id"])
    with op.batch_alter_table("payout_lines") as b:
        b.add_column(sa.Column("advance_id", sa.Integer, sa.ForeignKey("salary_advances.id", ondelete="SET NULL",
                                                                       name="fk_payout_lines_advance_id"),
                               nullable=True))
    op.create_index("ix_payout_lines_advance_id", "payout_lines", ["advance_id"])


def downgrade():
    op.drop_index("ix_payout_lines_advance_id", table_name="payout_lines")
    with op.batch_alter_table("payout_lines") as b:
        b.drop_column("advance_id")
    op.drop_index("ix_salary_advances_employee_id", table_name="salary_advances")
    op.drop_table("salary_advances")
