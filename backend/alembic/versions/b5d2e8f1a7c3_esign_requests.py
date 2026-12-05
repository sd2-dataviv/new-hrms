"""Roadmap 28 R: e-sign for any document: templates, requests, signers, links, events (2026-11-28)

Revision ID: b5d2e8f1a7c3
Revises: 8a4d2f6c1e93
"""
import sqlalchemy as sa
from alembic import op

revision = "b5d2e8f1a7c3"
down_revision = "8a4d2f6c1e93"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "sign_templates",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False, server_default="other"),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("html", sa.Text, nullable=False),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("starter", sa.String(40), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_sign_templates_id", "sign_templates", ["id"])
    op.create_table(
        "sign_requests",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False, server_default="other"),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source", sa.String(10), nullable=False, server_default="template"),
        sa.Column("template_id", sa.Integer, sa.ForeignKey("sign_templates.id", ondelete="SET NULL"), nullable=True),
        sa.Column("template_version", sa.Integer, nullable=True),
        sa.Column("starter", sa.String(40), nullable=True),
        sa.Column("html", sa.Text, nullable=True),
        sa.Column("fields", sa.JSON, nullable=False),
        sa.Column("original_file", sa.String(200), nullable=True),
        sa.Column("original_name", sa.String(200), nullable=True),
        sa.Column("estamp_file", sa.String(200), nullable=True),
        sa.Column("doc_file", sa.String(200), nullable=True),
        sa.Column("doc_sha256", sa.String(64), nullable=True),
        sa.Column("pages", sa.Integer, nullable=True),
        sa.Column("order", sa.String(10), nullable=False, server_default="sequential"),
        sa.Column("status", sa.String(15), nullable=False, server_default="draft"),
        sa.Column("message", sa.String(500), nullable=True),
        sa.Column("expires_at", sa.DateTime, nullable=True),
        sa.Column("expires_days", sa.Integer, nullable=False, server_default="14"),
        sa.Column("signer_download", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("final_file", sa.String(200), nullable=True),
        sa.Column("final_sha256", sa.String(64), nullable=True),
        sa.Column("sealed", sa.Boolean, nullable=True),
        sa.Column("batch", sa.String(20), nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("sent_at", sa.DateTime, nullable=True),
        sa.Column("completed_at", sa.DateTime, nullable=True),
        sa.Column("cancelled_at", sa.DateTime, nullable=True),
        sa.Column("cancel_reason", sa.String(300), nullable=True),
    )
    for col in ("id", "kind", "status", "final_sha256", "batch"):
        op.create_index(f"ix_sign_requests_{col}", "sign_requests", [col])
    op.create_table(
        "sign_signers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("request_id", sa.Integer, sa.ForeignKey("sign_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer, nullable=False, server_default="1"),
        sa.Column("role", sa.String(10), nullable=False, server_default="signer"),
        sa.Column("party", sa.String(10), nullable=False, server_default="outside"),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("candidate_id", sa.Integer, sa.ForeignKey("candidates.id", ondelete="SET NULL"), nullable=True),
        sa.Column("payee_id", sa.Integer, sa.ForeignKey("payees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("phone", sa.String(20), nullable=True),
        sa.Column("email", sa.String(120), nullable=True),
        sa.Column("language", sa.String(5), nullable=False, server_default="en"),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("boxes", sa.JSON, nullable=False),
        sa.Column("typed_name", sa.String(120), nullable=True),
        sa.Column("drawing_file", sa.String(200), nullable=True),
        sa.Column("verified_by", sa.String(20), nullable=True),
        sa.Column("verified_at", sa.DateTime, nullable=True),
        sa.Column("ip", sa.String(64), nullable=True),
        sa.Column("agent", sa.String(300), nullable=True),
        sa.Column("signed_at", sa.DateTime, nullable=True),
        sa.Column("decline_reason", sa.String(500), nullable=True),
        sa.Column("notified_at", sa.DateTime, nullable=True),
        sa.Column("reminded_at", sa.DateTime, nullable=True),
    )
    for col in ("id", "request_id", "employee_id", "candidate_id", "payee_id"):
        op.create_index(f"ix_sign_signers_{col}", "sign_signers", [col])
    op.create_table(
        "sign_links",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("signer_id", sa.Integer, sa.ForeignKey("sign_signers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("token_sealed", sa.Text, nullable=True),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.Column("revoked_at", sa.DateTime, nullable=True),
        sa.Column("opened_at", sa.DateTime, nullable=True),
        sa.Column("otp_sha256", sa.String(64), nullable=True),
        sa.Column("otp_expires_at", sa.DateTime, nullable=True),
        sa.Column("otp_sent_at", sa.DateTime, nullable=True),
        sa.Column("otp_sends", sa.JSON, nullable=False),
        sa.Column("otp_fails", sa.Integer, nullable=False, server_default="0"),
        sa.Column("otp_channel", sa.String(10), nullable=True),
        sa.Column("locked_until", sa.DateTime, nullable=True),
        sa.Column("verified_at", sa.DateTime, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_sign_links_id", "sign_links", ["id"])
    op.create_index("ix_sign_links_signer_id", "sign_links", ["signer_id"])
    op.create_table(
        "sign_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("request_id", sa.Integer, sa.ForeignKey("sign_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("signer_id", sa.Integer, sa.ForeignKey("sign_signers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("at", sa.DateTime, nullable=False),
        sa.Column("by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("ip", sa.String(64), nullable=True),
        sa.Column("agent", sa.String(300), nullable=True),
        sa.Column("detail", sa.String(500), nullable=True),
    )
    op.create_index("ix_sign_events_id", "sign_events", ["id"])
    op.create_index("ix_sign_events_request_id", "sign_events", ["request_id"])


def downgrade():
    op.drop_table("sign_events")
    op.drop_table("sign_links")
    op.drop_table("sign_signers")
    op.drop_table("sign_requests")
    op.drop_table("sign_templates")
