"""Phase 11 B: candidates (joiners), offers, candidate links; message_logs.candidate_id

Revision ID: e9f0a1b2c3d5
Revises: d8e9f0a1b2c4
"""
import sqlalchemy as sa
from alembic import op

revision = "e9f0a1b2c3d5"
down_revision = "d8e9f0a1b2c4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "candidates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("email", sa.String(120), nullable=True),
        sa.Column("location_id", sa.Integer(), sa.ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("department", sa.String(100), nullable=True),
        sa.Column("designation", sa.String(100), nullable=False),
        sa.Column("reporting_manager_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("shift_id", sa.Integer(), sa.ForeignKey("shifts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("line_id", sa.Integer(), sa.ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True),
        sa.Column("employment_type", sa.String(20), nullable=False, server_default="full_time"),
        sa.Column("pay_basis", sa.String(10), nullable=False, server_default="monthly"),
        sa.Column("monthly_salary", sa.Float(), nullable=True),
        sa.Column("pay_rate", sa.Float(), nullable=True),
        sa.Column("joining_date", sa.Date(), nullable=False),
        sa.Column("source", sa.String(20), nullable=False, server_default="walk_in"),
        sa.Column("referred_by_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("agency_id", sa.Integer(), sa.ForeignKey("agencies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rejoin_of_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("language", sa.String(5), nullable=False, server_default="en"),
        sa.Column("status", sa.String(20), nullable=False, server_default="selected"),
        sa.Column("drop_reason", sa.String(300), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for col in ("id", "phone", "email", "location_id", "status"):
        op.create_index(f"ix_candidates_{col}", "candidates", [col])
    op.create_table(
        "offers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("candidate_id", sa.Integer(), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("terms", sa.JSON(), nullable=False),
        sa.Column("html", sa.Text(), nullable=False),
        sa.Column("html_sha256", sa.String(64), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("sent_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("decline_reason", sa.String(500), nullable=True),
        sa.Column("signature", sa.JSON(), nullable=True),
        sa.Column("pdf_file", sa.String(200), nullable=True),
        sa.Column("pdf_sha256", sa.String(64), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for col in ("id", "candidate_id", "status"):
        op.create_index(f"ix_offers_{col}", "offers", [col])
    op.create_table(
        "candidate_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("candidate_id", sa.Integer(), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("offer_id", sa.Integer(), sa.ForeignKey("offers.id", ondelete="CASCADE"), nullable=True),
        sa.Column("token_sha256", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("otp_sha256", sa.String(64), nullable=True),
        sa.Column("otp_expires_at", sa.DateTime(), nullable=True),
        sa.Column("otp_sent_at", sa.DateTime(), nullable=True),
        sa.Column("otp_sends", sa.JSON(), nullable=False),
        sa.Column("otp_fails", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(), nullable=True),
        sa.Column("verified_at", sa.DateTime(), nullable=True),
        sa.Column("opened_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_candidate_links_id", "candidate_links", ["id"])
    op.create_index("ix_candidate_links_candidate_id", "candidate_links", ["candidate_id"])
    op.create_index("ix_candidate_links_token_sha256", "candidate_links", ["token_sha256"], unique=True)
    op.add_column("message_logs", sa.Column("candidate_id", sa.Integer(),
                                            sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_message_logs_candidate_id", "message_logs", ["candidate_id"])


def downgrade() -> None:
    op.drop_index("ix_message_logs_candidate_id", table_name="message_logs")
    op.drop_column("message_logs", "candidate_id")
    op.drop_table("candidate_links")
    op.drop_table("offers")
    op.drop_table("candidates")
