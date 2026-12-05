"""Internships and apprenticeships (roadmap §11): internships, internship_goals,
internship_reviews, apprentice_sites. Existing active people whose employment type is
"intern" get an open internship from their joining day (no end yet: HR sets it); their
pay is left as it is until HR changes it to a stipend.

Revision ID: c1e3a5b7d9f0
Revises: b9d1f3a5c7e9
"""
from datetime import date

import sqlalchemy as sa
from alembic import op

revision = "c1e3a5b7d9f0"
down_revision = "b9d1f3a5c7e9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "internships",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("track", sa.String(12), nullable=False, server_default="intern"),
        sa.Column("status", sa.String(12), nullable=False, server_default="active"),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("actual_end", sa.Date(), nullable=True),
        sa.Column("mentor_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("college", sa.JSON(), nullable=True),
        sa.Column("college_reports", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("stipend", sa.Float(), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("trade", sa.String(80), nullable=True),
        sa.Column("contract_no", sa.String(60), nullable=True),
        sa.Column("contract_registered_on", sa.Date(), nullable=True),
        sa.Column("history", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("end_reason", sa.String(500), nullable=True),
        sa.Column("certificate_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("converted_candidate_id", sa.Integer(), sa.ForeignKey("candidates.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for col in ("employee_id", "status", "end_date", "mentor_id"):
        op.create_index(f"ix_internships_{col}", "internships", [col])
    op.create_table(
        "internship_goals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("internship_id", sa.Integer(), sa.ForeignKey("internships.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("outcome", sa.String(14), nullable=True),
    )
    op.create_index("ix_internship_goals_internship_id", "internship_goals", ["internship_id"])
    op.create_table(
        "internship_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("internship_id", sa.Integer(), sa.ForeignKey("internships.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="open"),
        sa.Column("ratings", sa.JSON(), nullable=True),
        sa.Column("goals", sa.JSON(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("attendance", sa.JSON(), nullable=True),
        sa.Column("submitted_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.Column("reminded", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for col in ("internship_id", "due_date", "status"):
        op.create_index(f"ix_internship_reviews_{col}", "internship_reviews", [col])
    op.create_table(
        "apprentice_sites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("location_id", sa.Integer(), sa.ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("quota_percent", sa.Float(), nullable=False, server_default="2.5"),
        sa.Column("stipend_floors", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )

    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, join_date FROM employees WHERE is_active AND employment_type = 'intern'")).fetchall()
    for emp_id, joined in rows:
        start = (joined.date() if hasattr(joined, "date") else joined) if joined else date.today()
        bind.execute(sa.text("INSERT INTO internships (employee_id, track, status, start_date, history) "
                             "VALUES (:e, 'intern', 'active', :s, '[]')"), {"e": emp_id, "s": start})


def downgrade() -> None:
    op.drop_table("apprentice_sites")
    op.drop_table("internship_reviews")
    op.drop_table("internship_goals")
    for col in ("employee_id", "status", "end_date", "mentor_id"):
        op.drop_index(f"ix_internships_{col}", table_name="internships")
    op.drop_table("internships")
