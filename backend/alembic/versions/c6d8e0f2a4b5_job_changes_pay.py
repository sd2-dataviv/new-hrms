"""Phase 15 D: pay grades, effective-dated job changes, pay revision cycles; employees.grade_id;
payroll_records.arrears / arrears_items (salary arrears paid with a later month)

Revision ID: c6d8e0f2a4b5
Revises: b4c6d8e0f2a3
"""
import sqlalchemy as sa
from alembic import op

revision = "c6d8e0f2a4b5"
down_revision = "b4c6d8e0f2a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pay_grades",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("min_pay", sa.Float(), nullable=False, server_default="0"),
        sa.Column("mid_pay", sa.Float(), nullable=False, server_default="0"),
        sa.Column("max_pay", sa.Float(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_pay_grades_entity_id", "pay_grades", ["entity_id"])
    op.add_column("employees", sa.Column("grade_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_employees_grade_id", "employees", "pay_grades", ["grade_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_employees_grade_id", "employees", ["grade_id"])

    op.create_table(
        "pay_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("budget_kind", sa.String(10), nullable=False, server_default="percent"),
        sa.Column("budget_value", sa.Float(), nullable=False, server_default="0"),
        sa.Column("filters", sa.JSON(), nullable=True),
        sa.Column("exclude_notice", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("review_cycle_id", sa.Integer(), nullable=True),
        sa.Column("matrix", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("applied_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_pay_revisions_status", "pay_revisions", ["status"])

    op.create_table(
        "job_changes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("before", sa.JSON(), nullable=True),
        sa.Column("after", sa.JSON(), nullable=False),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("reject_reason", sa.String(300), nullable=True),
        sa.Column("proposed_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("applied_at", sa.DateTime(), nullable=True),
        sa.Column("source", sa.String(10), nullable=False, server_default="manual"),
        sa.Column("revision_id", sa.Integer(), sa.ForeignKey("pay_revisions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("letter_document_id", sa.Integer(), nullable=True),
        sa.Column("arrears", sa.JSON(), nullable=True),
        sa.Column("arrears_total", sa.Float(), nullable=True),
        sa.Column("arrears_year", sa.Integer(), nullable=True),
        sa.Column("arrears_month", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_job_changes_employee_id", "job_changes", ["employee_id"])
    op.create_index("ix_job_changes_status", "job_changes", ["status"])
    op.create_index("ix_job_changes_effective_date", "job_changes", ["effective_date"])
    op.create_index("ix_job_changes_revision_id", "job_changes", ["revision_id"])

    op.create_table(
        "pay_revision_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("revision_id", sa.Integer(), sa.ForeignKey("pay_revisions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("pay_basis", sa.String(10), nullable=False, server_default="monthly"),
        sa.Column("current_pay", sa.Float(), nullable=False, server_default="0"),
        sa.Column("grade_id", sa.Integer(), sa.ForeignKey("pay_grades.id", ondelete="SET NULL"), nullable=True),
        sa.Column("compa_ratio", sa.Float(), nullable=True),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.Column("suggested_pct", sa.Float(), nullable=True),
        sa.Column("proposed_pct", sa.Float(), nullable=True),
        sa.Column("new_pay", sa.Float(), nullable=True),
        sa.Column("new_grade_id", sa.Integer(), sa.ForeignKey("pay_grades.id", ondelete="SET NULL"), nullable=True),
        sa.Column("new_designation", sa.String(100), nullable=True),
        sa.Column("bonus", sa.Float(), nullable=True),
        sa.Column("bonus_year", sa.Integer(), nullable=True),
        sa.Column("bonus_month", sa.Integer(), nullable=True),
        sa.Column("bonus_paid_year", sa.Integer(), nullable=True),
        sa.Column("bonus_paid_month", sa.Integer(), nullable=True),
        sa.Column("comment", sa.String(300), nullable=True),
        sa.Column("proposed_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("proposed_at", sa.DateTime(), nullable=True),
        sa.Column("job_change_id", sa.Integer(), sa.ForeignKey("job_changes.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_pay_revision_lines_revision_id", "pay_revision_lines", ["revision_id"])
    op.create_index("ix_pay_revision_lines_employee_id", "pay_revision_lines", ["employee_id"])

    op.add_column("payroll_records", sa.Column("arrears", sa.Float(), nullable=True))
    op.add_column("payroll_records", sa.Column("arrears_items", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("payroll_records", "arrears_items")
    op.drop_column("payroll_records", "arrears")
    op.drop_table("pay_revision_lines")
    op.drop_table("job_changes")
    op.drop_table("pay_revisions")
    op.drop_index("ix_employees_grade_id", table_name="employees")
    op.drop_constraint("fk_employees_grade_id", "employees", type_="foreignkey")
    op.drop_column("employees", "grade_id")
    op.drop_table("pay_grades")
