"""Phase 5 (onboarding hand-offs): Payroll's check of new-hire data, restricted documents, the joiner's documents
with due dates, the onboarding template's document set, forms the signer fills in, the joiner's grade, outside vendor
owners and their task links, HelpDesk tickets for a joiner

Revision ID: b8d0f2a4c6e8
Revises: f3a5c7e9b1d4

The branch merged later re-points down_revision at the head it lands on (Phase 3 and Phase 4 add migrations too).
"""
import sqlalchemy as sa
from alembic import op

revision = "b8d0f2a4c6e8"
down_revision = "f3a5c7e9b1d4"            # after Phase 3 (§69)
branch_labels = None
depends_on = None


def _id():
    return sa.Column("id", sa.Integer, primary_key=True)


def _fk(name, table, ondelete="SET NULL", nullable=True):
    return sa.Column(name, sa.Integer, sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def upgrade():
    op.create_table(
        "payroll_checks", _id(),
        _fk("employee_id", "employees", "CASCADE", False),
        _fk("candidate_id", "candidates"),
        _fk("entity_id", "legal_entities"),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("makers", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("snapshot", sa.JSON, nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        _fk("decided_by", "employees"),
        sa.Column("decided_at", sa.DateTime, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_payroll_checks_id", "payroll_checks", ["id"])
    op.create_index("ix_payroll_checks_employee_id", "payroll_checks", ["employee_id"])
    op.create_index("ix_payroll_checks_entity_id", "payroll_checks", ["entity_id"])
    op.create_index("ix_payroll_checks_status", "payroll_checks", ["status"])

    for table in ("candidate_files", "employee_id_documents", "sign_requests"):
        op.add_column(table, sa.Column("restricted", sa.Boolean, nullable=False, server_default=sa.false()))

    op.create_table(
        "joiner_documents", _id(),
        _fk("candidate_id", "candidates", "CASCADE", False),
        _fk("employee_id", "employees"),
        sa.Column("key", sa.String(20), nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("required", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("due_date", sa.Date, nullable=False),
        sa.Column("restricted", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(10), nullable=False, server_default="missing"),
        sa.Column("vault_kind", sa.String(20), nullable=True),
        _fk("candidate_file_id", "candidate_files"),
        _fk("vault_document_id", "employee_id_documents"),
        _fk("sign_request_id", "sign_requests"),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("waive_reason", sa.String(300), nullable=True),
        _fk("waived_by", "employees"),
        sa.Column("waived_at", sa.DateTime, nullable=True),
        sa.Column("reminded_at", sa.DateTime, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("candidate_id", "key", name="uq_joiner_document_key"),
    )
    op.create_index("ix_joiner_documents_id", "joiner_documents", ["id"])
    op.create_index("ix_joiner_documents_candidate_id", "joiner_documents", ["candidate_id"])
    op.create_index("ix_joiner_documents_employee_id", "joiner_documents", ["employee_id"])

    op.add_column("journey_templates", sa.Column("documents", sa.JSON, nullable=False, server_default="[]"))
    op.add_column("sign_templates", sa.Column("signer_fields", sa.JSON, nullable=True))
    op.add_column("sign_requests", sa.Column("signer_fields", sa.JSON, nullable=True))
    op.add_column("sign_signers", sa.Column("answers", sa.JSON, nullable=True))

    op.add_column("candidates", sa.Column("grade_id", sa.Integer, sa.ForeignKey("pay_grades.id", ondelete="SET NULL"),
                                          nullable=True))
    op.alter_column("journey_owners", "person_id", existing_type=sa.Integer, nullable=True)
    op.add_column("journey_owners", sa.Column("contact_name", sa.String(120), nullable=True))
    op.add_column("journey_owners", sa.Column("contact_email", sa.String(120), nullable=True))
    op.create_table(
        "task_links", _id(),
        _fk("task_id", "journey_tasks", "CASCADE", False),
        sa.Column("token_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("token_sealed", sa.Text, nullable=True),
        sa.Column("email", sa.String(120), nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.Column("opened_at", sa.DateTime, nullable=True),
        sa.Column("used_at", sa.DateTime, nullable=True),
        sa.Column("revoked_at", sa.DateTime, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_task_links_id", "task_links", ["id"])
    op.create_index("ix_task_links_task_id", "task_links", ["task_id"])
    op.add_column("help_tickets", sa.Column("candidate_id", sa.Integer,
                                            sa.ForeignKey("candidates.id", ondelete="SET NULL"), nullable=True))


def downgrade():
    op.drop_column("help_tickets", "candidate_id")
    op.drop_table("task_links")
    op.execute("DELETE FROM journey_owners WHERE person_id IS NULL")   # vendor contacts go with the columns
    op.drop_column("journey_owners", "contact_email")
    op.drop_column("journey_owners", "contact_name")
    op.alter_column("journey_owners", "person_id", existing_type=sa.Integer, nullable=False)
    op.drop_column("candidates", "grade_id")
    op.drop_column("sign_signers", "answers")
    op.drop_column("sign_requests", "signer_fields")
    op.drop_column("sign_templates", "signer_fields")
    op.drop_column("journey_templates", "documents")
    op.drop_table("joiner_documents")
    for table in ("candidate_files", "employee_id_documents", "sign_requests"):
        op.drop_column(table, "restricted")
    op.drop_table("payroll_checks")
