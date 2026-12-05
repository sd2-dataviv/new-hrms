"""Phase 17 C: HR sub-roles (employees.hr_role), consent notices and records, legal holds,
retention marks and the data breach log

Revision ID: b6c8d0e2f4a5
Revises: a4b6c8d0e2f3
"""
import sqlalchemy as sa
from alembic import op

revision = "b6c8d0e2f4a5"
down_revision = "a4b6c8d0e2f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("hr_role", sa.String(12), nullable=True))

    op.create_table(
        "consent_notices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False, unique=True),
        sa.Column("title", sa.JSON(), nullable=False),
        sa.Column("body", sa.JSON(), nullable=False),
        sa.Column("purposes", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("published_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("archived_at", sa.DateTime(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_consent_notices_status", "consent_notices", ["status"])

    op.create_table(
        "consent_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("notice_id", sa.Integer(), sa.ForeignKey("consent_notices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("language", sa.String(5), nullable=True),
        sa.Column("purposes", sa.JSON(), nullable=False),
        sa.Column("withdrawn", sa.JSON(), nullable=True),
        sa.Column("accepted_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("withdrawn_at", sa.DateTime(), nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.UniqueConstraint("employee_id", "notice_id", name="uq_consent_record"),
    )
    op.create_index("ix_consent_records_employee_id", "consent_records", ["employee_id"])
    op.create_index("ix_consent_records_notice_id", "consent_records", ["notice_id"])

    op.create_table(
        "legal_holds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("placed_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("placed_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("released_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("released_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_legal_holds_employee_id", "legal_holds", ["employee_id"])
    op.create_index("ix_legal_holds_active", "legal_holds", ["active"])

    op.create_table(
        "retention_marks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("counts", sa.JSON(), nullable=True),
        sa.Column("done_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("employee_id", "kind", name="uq_retention_mark"),
    )
    op.create_index("ix_retention_marks_employee_id", "retention_marks", ["employee_id"])

    op.create_table(
        "data_breaches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("found_at", sa.DateTime(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("data_affected", sa.JSON(), nullable=False),
        sa.Column("people_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("people_ids", sa.JSON(), nullable=True),
        sa.Column("severity", sa.String(10), nullable=False, server_default="medium"),
        sa.Column("reported_to_board_at", sa.DateTime(), nullable=True),
        sa.Column("people_told_at", sa.DateTime(), nullable=True),
        sa.Column("actions", sa.Text(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("data_breaches")
    op.drop_index("ix_retention_marks_employee_id", table_name="retention_marks")
    op.drop_table("retention_marks")
    op.drop_index("ix_legal_holds_active", table_name="legal_holds")
    op.drop_index("ix_legal_holds_employee_id", table_name="legal_holds")
    op.drop_table("legal_holds")
    op.drop_index("ix_consent_records_notice_id", table_name="consent_records")
    op.drop_index("ix_consent_records_employee_id", table_name="consent_records")
    op.drop_table("consent_records")
    op.drop_index("ix_consent_notices_status", table_name="consent_notices")
    op.drop_table("consent_notices")
    op.drop_column("employees", "hr_role")
