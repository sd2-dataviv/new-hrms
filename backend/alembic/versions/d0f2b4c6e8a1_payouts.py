"""Roadmap 26 A: paying the salaries: company bank accounts, bank file layouts, payment batches and lines (2026-11-27)

Revision ID: d0f2b4c6e8a1
Revises: c8e0a2b4d6f9
"""
import sqlalchemy as sa
from alembic import op

revision = "d0f2b4c6e8a1"
down_revision = "c8e0a2b4d6f9"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "bank_file_layouts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("preset", sa.String(20), nullable=True),
        sa.Column("columns", sa.JSON, nullable=False),
        sa.Column("separator", sa.String(5), nullable=False, server_default=","),
        sa.Column("header_row", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("total_row", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("date_format", sa.String(20), nullable=False, server_default="%d/%m/%Y"),
        sa.Column("file_type", sa.String(5), nullable=False, server_default="csv"),
        sa.Column("codes", sa.JSON, nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_table(
        "company_bank_accounts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True,
                  unique=True),
        sa.Column("account_number", sa.String(35), nullable=True),
        sa.Column("ifsc", sa.String(11), nullable=True),
        sa.Column("bank_name", sa.String(100), nullable=True),
        sa.Column("layout_id", sa.Integer, sa.ForeignKey("bank_file_layouts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("provider", sa.String(12), nullable=False, server_default="none"),
        sa.Column("rzp_mode", sa.String(5), nullable=False, server_default="test"),
        sa.Column("rzp_key_id", sa.String(60), nullable=True),
        sa.Column("rzp_key_secret", sa.String(400), nullable=True),
        sa.Column("rzp_webhook_secret", sa.String(400), nullable=True),
        sa.Column("rzp_account_number", sa.String(40), nullable=True),
        sa.Column("per_person_limit", sa.Float, nullable=False, server_default="500000"),
        sa.Column("per_batch_limit", sa.Float, nullable=False, server_default="10000000"),
        sa.Column("verify_accounts", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("updated_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_table(
        "payout_batches",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("year", sa.Integer, nullable=True),
        sa.Column("month", sa.Integer, nullable=True),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("location_id", sa.Integer, sa.ForeignKey("locations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("offcycle_id", sa.Integer, sa.ForeignKey("offcycle_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("released_from", sa.Date, nullable=True),
        sa.Column("released_to", sa.Date, nullable=True),
        sa.Column("mode", sa.String(10), nullable=False, server_default="file"),
        sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("label", sa.String(160), nullable=True),
        sa.Column("count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("total", sa.Float, nullable=False, server_default="0"),
        sa.Column("left_out", sa.JSON, nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("approved_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime, nullable=True),
        sa.Column("approved_method", sa.String(10), nullable=True),
        sa.Column("sent_at", sa.DateTime, nullable=True),
        sa.Column("file_name", sa.String(120), nullable=True),
        sa.Column("cancelled_at", sa.DateTime, nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
    )
    op.create_table(
        "payout_lines",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("batch_id", sa.Integer, sa.ForeignKey("payout_batches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("record_id", sa.Integer, sa.ForeignKey("payroll_records.id", ondelete="SET NULL"), nullable=True),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("amount", sa.Float, nullable=False),
        sa.Column("account_masked", sa.String(40), nullable=True),
        sa.Column("account_hash", sa.String(64), nullable=True),
        sa.Column("ifsc", sa.String(11), nullable=True),
        sa.Column("pay_mode", sa.String(5), nullable=True),
        sa.Column("flags", sa.JSON, nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="ready"),
        sa.Column("rzp_payout_id", sa.String(40), nullable=True),
        sa.Column("utr", sa.String(40), nullable=True),
        sa.Column("failure_reason", sa.String(300), nullable=True),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="0"),
        sa.Column("idempotency_key", sa.String(36), nullable=True),
        sa.Column("paid_at", sa.DateTime, nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    for col in ("batch_id", "record_id", "employee_id", "rzp_payout_id"):
        op.create_index(f"ix_payout_lines_{col}", "payout_lines", [col])
    with op.batch_alter_table("employee_statutory") as t:
        t.add_column(sa.Column("rzp_contact_id", sa.String(40), nullable=True))
        t.add_column(sa.Column("rzp_fund_account_id", sa.String(40), nullable=True))
        t.add_column(sa.Column("bank_hash", sa.String(64), nullable=True))
        t.add_column(sa.Column("bank_verified_at", sa.DateTime, nullable=True))
        t.add_column(sa.Column("bank_name_at_bank", sa.String(120), nullable=True))
    with op.batch_alter_table("payroll_records") as t:
        t.add_column(sa.Column("paid_at", sa.DateTime, nullable=True))
        t.add_column(sa.Column("payment_ref", sa.String(40), nullable=True))


def downgrade():
    with op.batch_alter_table("payroll_records") as t:
        t.drop_column("payment_ref")
        t.drop_column("paid_at")
    with op.batch_alter_table("employee_statutory") as t:
        for c in ("bank_name_at_bank", "bank_verified_at", "bank_hash", "rzp_fund_account_id", "rzp_contact_id"):
            t.drop_column(c)
    for col in ("batch_id", "record_id", "employee_id", "rzp_payout_id"):
        op.drop_index(f"ix_payout_lines_{col}", table_name="payout_lines")
    op.drop_table("payout_lines")
    op.drop_table("payout_batches")
    op.drop_table("company_bank_accounts")
    op.drop_table("bank_file_layouts")
