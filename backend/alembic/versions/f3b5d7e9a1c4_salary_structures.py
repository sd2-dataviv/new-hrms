"""Roadmap 26 D: salary structures, who is on which, structure lines on payroll records, offers by CTC (2026-11-27)

Revision ID: f3b5d7e9a1c4
Revises: e1a3c5b7d9f2
"""
import sqlalchemy as sa
from alembic import op

revision = "f3b5d7e9a1c4"
down_revision = "e1a3c5b7d9f2"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "salary_structures",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("description", sa.String(300), nullable=True),
        sa.Column("components", sa.JSON, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_salary_structures_entity_id", "salary_structures", ["entity_id"])
    op.create_table(
        "employee_salary_structures",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("structure_id", sa.Integer, sa.ForeignKey("salary_structures.id", ondelete="SET NULL"), nullable=True),
        sa.Column("from_year", sa.Integer, nullable=False),
        sa.Column("from_month", sa.Integer, nullable=False),
        sa.Column("overrides", sa.JSON, nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("employee_id", "from_year", "from_month", name="uq_employee_structure_month"),
    )
    op.create_index("ix_employee_salary_structures_employee_id", "employee_salary_structures", ["employee_id"])
    with op.batch_alter_table("payroll_records") as t:
        t.add_column(sa.Column("structure_id", sa.Integer,
                               sa.ForeignKey("salary_structures.id", ondelete="SET NULL",
                                             name="fk_payroll_records_structure_id"), nullable=True))
        t.add_column(sa.Column("earning_items", sa.JSON, nullable=True))
        t.add_column(sa.Column("employer_items", sa.JSON, nullable=True))
        t.add_column(sa.Column("employer_esi", sa.Float, nullable=True))
        t.add_column(sa.Column("pf_wages", sa.Float, nullable=True))
        t.add_column(sa.Column("esi_wages", sa.Float, nullable=True))
    with op.batch_alter_table("candidates") as t:
        t.add_column(sa.Column("salary_structure_id", sa.Integer,
                               sa.ForeignKey("salary_structures.id", ondelete="SET NULL",
                                             name="fk_candidates_salary_structure_id"), nullable=True))
        t.add_column(sa.Column("ctc_annual", sa.Float, nullable=True))


def downgrade():
    with op.batch_alter_table("candidates") as t:
        t.drop_constraint("fk_candidates_salary_structure_id", type_="foreignkey")
        t.drop_column("ctc_annual")
        t.drop_column("salary_structure_id")
    with op.batch_alter_table("payroll_records") as t:
        t.drop_constraint("fk_payroll_records_structure_id", type_="foreignkey")
        for c in ("esi_wages", "pf_wages", "employer_esi", "employer_items", "earning_items", "structure_id"):
            t.drop_column(c)
    op.drop_index("ix_employee_salary_structures_employee_id", table_name="employee_salary_structures")
    op.drop_table("employee_salary_structures")
    op.drop_index("ix_salary_structures_entity_id", table_name="salary_structures")
    op.drop_table("salary_structures")
