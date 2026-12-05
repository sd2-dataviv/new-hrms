"""Phase 14 A: expenses and travel (travel_requests, expense_claims, expense_lines) and the
payroll reimbursement columns

Revision ID: a9c1e3f5b7d9
Revises: f7b9d1e3a5c6
"""
import sqlalchemy as sa
from alembic import op

revision = "a9c1e3f5b7d9"
down_revision = "f7b9d1e3a5c6"
branch_labels = None
depends_on = None


def _who(name):
    return sa.Column(name, sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)


def upgrade() -> None:
    op.create_table(
        "travel_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_place", sa.String(120), nullable=False),
        sa.Column("to_place", sa.String(120), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("purpose", sa.String(500), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False, server_default="train"),
        sa.Column("estimated_cost", sa.Float(), nullable=False, server_default="0"),
        sa.Column("advance_amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("status", sa.String(20), nullable=False, server_default="submitted"),
        _who("manager_id"), _who("manager_by"),
        sa.Column("manager_at", sa.DateTime(), nullable=True),
        sa.Column("manager_note", sa.String(500), nullable=True),
        _who("hr_by"),
        sa.Column("hr_at", sa.DateTime(), nullable=True),
        sa.Column("hr_note", sa.String(500), nullable=True),
        sa.Column("advance_paid", sa.Float(), nullable=False, server_default="0"),
        sa.Column("advance_paid_at", sa.DateTime(), nullable=True),
        _who("advance_paid_by"),
        sa.Column("advance_settled", sa.Float(), nullable=False, server_default="0"),
        sa.Column("advance_returned", sa.Float(), nullable=False, server_default="0"),
        sa.Column("recovery_loan_id", sa.Integer(), sa.ForeignKey("employee_loans.id", ondelete="SET NULL"), nullable=True),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("submitted_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_travel_requests_employee_id", "travel_requests", ["employee_id"])
    op.create_index("ix_travel_requests_status", "travel_requests", ["status"])

    op.create_table(
        "expense_claims",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("trip_id", sa.Integer(), sa.ForeignKey("travel_requests.id", ondelete="SET NULL"), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("total", sa.Float(), nullable=False, server_default="0"),
        sa.Column("approved_total", sa.Float(), nullable=True),
        sa.Column("advance_offset", sa.Float(), nullable=False, server_default="0"),
        sa.Column("payable", sa.Float(), nullable=True),
        sa.Column("flags", sa.JSON(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        _who("manager_id"), _who("manager_by"),
        sa.Column("manager_at", sa.DateTime(), nullable=True),
        sa.Column("manager_note", sa.String(500), nullable=True),
        _who("hr_by"),
        sa.Column("hr_at", sa.DateTime(), nullable=True),
        sa.Column("hr_note", sa.String(500), nullable=True),
        sa.Column("payroll_year", sa.Integer(), nullable=True),
        sa.Column("payroll_month", sa.Integer(), nullable=True),
        sa.Column("paid_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_expense_claims_employee_id", "expense_claims", ["employee_id"])
    op.create_index("ix_expense_claims_status", "expense_claims", ["status"])
    op.create_index("ix_expense_claims_trip_id", "expense_claims", ["trip_id"])

    op.create_table(
        "expense_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("claim_id", sa.Integer(), sa.ForeignKey("expense_claims.id", ondelete="CASCADE"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("merchant", sa.String(120), nullable=True),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("rate", sa.Float(), nullable=False, server_default="1"),
        sa.Column("base_amount", sa.Float(), nullable=False),
        sa.Column("km", sa.Float(), nullable=True),
        sa.Column("vehicle", sa.String(20), nullable=True),
        sa.Column("approved_amount", sa.Float(), nullable=True),
        sa.Column("hr_note", sa.String(300), nullable=True),
        sa.Column("receipt_stored", sa.String(120), nullable=True),
        sa.Column("receipt_name", sa.String(120), nullable=True),
        sa.Column("receipt_type", sa.String(40), nullable=True),
        sa.Column("receipt_size", sa.Integer(), nullable=True),
        sa.Column("receipt_sha256", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_expense_lines_claim_id", "expense_lines", ["claim_id"])
    op.create_index("ix_expense_lines_receipt_sha256", "expense_lines", ["receipt_sha256"])

    op.add_column("payroll_records", sa.Column("reimbursement", sa.Float(), nullable=True))
    op.add_column("payroll_records", sa.Column("reimbursement_items", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("payroll_records", "reimbursement_items")
    op.drop_column("payroll_records", "reimbursement")
    op.drop_table("expense_lines")
    op.drop_table("expense_claims")
    op.drop_table("travel_requests")
