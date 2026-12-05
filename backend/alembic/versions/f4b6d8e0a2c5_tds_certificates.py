"""Roadmap 26 C: salary TDS certificates from TRACES (Form 130; Form 16 before tax year 2026-27) (2026-11-27)

Revision ID: f4b6d8e0a2c5
Revises: e2a4c6d8f0b3
"""
import sqlalchemy as sa
from alembic import op

revision = "f4b6d8e0a2c5"
down_revision = "e2a4c6d8f0b3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "tds_certificates",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=True),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tax_year", sa.Integer, nullable=False),
        sa.Column("form", sa.String(4), nullable=False),
        sa.Column("file_name", sa.String(200), nullable=False),
        sa.Column("file_path", sa.String(400), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("pan_in_name", sa.String(10), nullable=True),
        sa.Column("signed", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("status", sa.String(12), nullable=False, server_default="uploaded"),
        sa.Column("uploaded_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("uploaded_at", sa.DateTime, nullable=False),
        sa.Column("published_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("published_at", sa.DateTime, nullable=True),
        sa.Column("unpublish_reason", sa.String(300), nullable=True),
        sa.Column("downloads", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_index("ix_tds_certificates_employee_id", "tds_certificates", ["employee_id"])
    op.create_index("ix_tds_certificates_tax_year", "tds_certificates", ["tax_year"])


def downgrade():
    op.drop_index("ix_tds_certificates_tax_year", table_name="tds_certificates")
    op.drop_index("ix_tds_certificates_employee_id", table_name="tds_certificates")
    op.drop_table("tds_certificates")
