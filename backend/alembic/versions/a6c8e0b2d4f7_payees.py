"""Roadmap 28 H: contractors and freelancers: payees, bills, TDS rates and lower-deduction certificates (2026-11-27)

Revision ID: a6c8e0b2d4f7
Revises: f4b6d8e0a2c5
"""
import sqlalchemy as sa
from alembic import op

revision = "a6c8e0b2d4f7"
down_revision = "f4b6d8e0a2c5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "payees",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(10), nullable=False, server_default="freelancer"),
        sa.Column("agency_id", sa.Integer, sa.ForeignKey("agencies.id", ondelete="CASCADE"), nullable=True,
                  unique=True),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("pan", sa.String(10), nullable=True),
        sa.Column("payee_type", sa.String(10), nullable=False, server_default="individual"),
        sa.Column("category", sa.String(12), nullable=False, server_default="contractor"),
        sa.Column("email", sa.String(120), nullable=True),
        sa.Column("phone", sa.String(30), nullable=True),
        sa.Column("gstin", sa.String(15), nullable=True),
        sa.Column("bank_name", sa.String(100), nullable=True),
        sa.Column("bank_account", sa.String(35), nullable=True),
        sa.Column("bank_ifsc", sa.String(11), nullable=True),
        sa.Column("bank_changed_at", sa.DateTime, nullable=True),
        sa.Column("rzp_contact_id", sa.String(40), nullable=True),
        sa.Column("rzp_fund_account_id", sa.String(40), nullable=True),
        sa.Column("bank_hash", sa.String(64), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("notes", sa.String(300), nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_payees_pan", "payees", ["pan"])
    op.create_table(
        "lower_deduction_certificates",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("payee_id", sa.Integer, sa.ForeignKey("payees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.String(15), nullable=False),
        sa.Column("rate", sa.Float, nullable=False),
        sa.Column("limit", sa.Float, nullable=False),
        sa.Column("valid_from", sa.Date, nullable=False),
        sa.Column("valid_to", sa.Date, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_lower_deduction_certificates_payee_id", "lower_deduction_certificates", ["payee_id"])
    op.create_table(
        "tds_rates",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("tax_year", sa.Integer, nullable=False),
        sa.Column("category", sa.String(12), nullable=False),
        sa.Column("payee_type", sa.String(10), nullable=False),
        sa.Column("rate", sa.Float, nullable=False),
        sa.Column("single_limit", sa.Float, nullable=True),
        sa.Column("yearly_limit", sa.Float, nullable=True),
        sa.Column("no_pan_rate", sa.Float, nullable=False, server_default="20"),
        sa.Column("section_code", sa.String(4), nullable=False),
        sa.Column("note", sa.String(200), nullable=True),
    )
    op.create_table(
        "payee_bills",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("payee_id", sa.Integer, sa.ForeignKey("payees.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("number", sa.String(40), nullable=False),
        sa.Column("bill_date", sa.Date, nullable=False),
        sa.Column("category", sa.String(12), nullable=False),
        sa.Column("amount", sa.Float, nullable=False),
        sa.Column("gst", sa.Float, nullable=False, server_default="0"),
        sa.Column("tds_rate", sa.Float, nullable=False, server_default="0"),
        sa.Column("tds", sa.Float, nullable=False, server_default="0"),
        sa.Column("tds_working", sa.JSON, nullable=True),
        sa.Column("override_reason", sa.String(300), nullable=True),
        sa.Column("net", sa.Float, nullable=False, server_default="0"),
        sa.Column("department", sa.String(100), nullable=True),
        sa.Column("location_id", sa.Integer, sa.ForeignKey("locations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("agency_check", sa.JSON, nullable=True),
        sa.Column("file_name", sa.String(200), nullable=True),
        sa.Column("file_path", sa.String(400), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("approved_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime, nullable=True),
        sa.Column("paid_at", sa.DateTime, nullable=True),
        sa.Column("payment_ref", sa.String(40), nullable=True),
    )
    op.create_index("ix_payee_bills_payee_id", "payee_bills", ["payee_id"])
    with op.batch_alter_table("payout_lines") as b:
        b.alter_column("employee_id", existing_type=sa.Integer(), nullable=True)
        b.add_column(sa.Column("payee_id", sa.Integer, sa.ForeignKey("payees.id", ondelete="SET NULL",
                                                                     name="fk_payout_lines_payee_id"), nullable=True))
        b.add_column(sa.Column("bill_id", sa.Integer, sa.ForeignKey("payee_bills.id", ondelete="SET NULL",
                                                                    name="fk_payout_lines_bill_id"), nullable=True))
    op.create_index("ix_payout_lines_bill_id", "payout_lines", ["bill_id"])
    with op.batch_alter_table("tds_certificates") as b:
        b.add_column(sa.Column("payee_id", sa.Integer, sa.ForeignKey("payees.id", ondelete="CASCADE",
                                                                     name="fk_tds_certificates_payee_id"), nullable=True))
        b.add_column(sa.Column("quarter", sa.Integer, nullable=True))
    op.create_index("ix_tds_certificates_payee_id", "tds_certificates", ["payee_id"])
    with op.batch_alter_table("statutory_dues") as b:
        b.alter_column("kind", existing_type=sa.String(5), type_=sa.String(6), existing_nullable=False)


def downgrade():
    op.execute("DELETE FROM statutory_challans WHERE due_id IN (SELECT id FROM statutory_dues WHERE kind = 'tds_ns')")
    op.execute("DELETE FROM statutory_dues WHERE kind = 'tds_ns'")
    with op.batch_alter_table("statutory_dues") as b:
        b.alter_column("kind", existing_type=sa.String(6), type_=sa.String(5), existing_nullable=False)
    op.drop_index("ix_tds_certificates_payee_id", table_name="tds_certificates")
    op.execute("DELETE FROM tds_certificates WHERE quarter IS NOT NULL OR payee_id IS NOT NULL")
    with op.batch_alter_table("tds_certificates") as b:
        b.drop_column("quarter")
        b.drop_column("payee_id")
    op.drop_index("ix_payout_lines_bill_id", table_name="payout_lines")
    op.execute("DELETE FROM payout_lines WHERE employee_id IS NULL")
    with op.batch_alter_table("payout_lines") as b:
        b.drop_column("bill_id")
        b.drop_column("payee_id")
        b.alter_column("employee_id", existing_type=sa.Integer(), nullable=False)
    op.drop_index("ix_payee_bills_payee_id", table_name="payee_bills")
    op.drop_table("payee_bills")
    op.drop_table("tds_rates")
    op.drop_index("ix_lower_deduction_certificates_payee_id", table_name="lower_deduction_certificates")
    op.drop_table("lower_deduction_certificates")
    op.drop_index("ix_payees_pan", table_name="payees")
    op.drop_table("payees")
