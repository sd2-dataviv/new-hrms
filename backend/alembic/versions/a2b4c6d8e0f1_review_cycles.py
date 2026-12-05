"""Phase 15 B: performance review cycles: review_templates, review_cycles, review_forms, peer_requests,
calibration_changes and pips

Revision ID: a2b4c6d8e0f1
Revises: f1a3c5e7b9d2
"""
import sqlalchemy as sa
from alembic import op

revision = "a2b4c6d8e0f1"
down_revision = "f1a3c5e7b9d2"
branch_labels = None
depends_on = None


def _emp(name: str, ondelete: str = "SET NULL", nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey("employees.id", ondelete=ondelete), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "review_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False, server_default="staff"),
        sa.Column("scale", sa.JSON(), nullable=False),
        sa.Column("competencies", sa.JSON(), nullable=False),
        sa.Column("questions", sa.JSON(), nullable=False),
        sa.Column("goals_weight", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("self_review", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("peer_feedback", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        _emp("created_by"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_review_templates_id", "review_templates", ["id"])

    op.create_table(
        "review_cycles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("template_id", sa.Integer(), sa.ForeignKey("review_templates.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("worker_template_id", sa.Integer(), sa.ForeignKey("review_templates.id", ondelete="SET NULL"), nullable=True),
        sa.Column("entity_ids", sa.JSON(), nullable=False),
        sa.Column("location_ids", sa.JSON(), nullable=False),
        sa.Column("department_ids", sa.JSON(), nullable=False),
        sa.Column("worker_type", sa.String(10), nullable=False, server_default="all"),
        sa.Column("joined_before", sa.Date(), nullable=True),
        sa.Column("self_review", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("self_due", sa.Date(), nullable=True),
        sa.Column("peer_due", sa.Date(), nullable=True),
        sa.Column("manager_due", sa.Date(), nullable=False),
        sa.Column("calibration_due", sa.Date(), nullable=True),
        sa.Column("release_due", sa.Date(), nullable=True),
        sa.Column("guideline", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="draft"),
        _emp("created_by"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("launched_at", sa.DateTime(), nullable=True),
        sa.Column("released_at", sa.DateTime(), nullable=True),
        _emp("released_by"),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_review_cycles_id", "review_cycles", ["id"])
    op.create_index("ix_review_cycles_status", "review_cycles", ["status"])

    op.create_table(
        "review_forms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cycle_id", sa.Integer(), sa.ForeignKey("review_cycles.id", ondelete="CASCADE"), nullable=False),
        _emp("employee_id", "CASCADE", False),
        sa.Column("template_id", sa.Integer(), sa.ForeignKey("review_templates.id", ondelete="RESTRICT"), nullable=False),
        _emp("manager_id"),
        sa.Column("worker", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(12), nullable=False, server_default="self"),
        sa.Column("self_answers", sa.JSON(), nullable=True),
        sa.Column("self_submitted_at", sa.DateTime(), nullable=True),
        sa.Column("manager_answers", sa.JSON(), nullable=True),
        sa.Column("manager_comment", sa.Text(), nullable=True),
        sa.Column("manager_submitted_at", sa.DateTime(), nullable=True),
        _emp("manager_by"),
        sa.Column("goals_pct", sa.Float(), nullable=True),
        sa.Column("goals_score", sa.Float(), nullable=True),
        sa.Column("competency_score", sa.Float(), nullable=True),
        sa.Column("overall_score", sa.Float(), nullable=True),
        sa.Column("proposed_rating", sa.Integer(), nullable=True),
        sa.Column("potential", sa.String(10), nullable=True),
        sa.Column("calibrated_rating", sa.Integer(), nullable=True),
        sa.Column("final_rating", sa.Integer(), nullable=True),
        sa.Column("released_at", sa.DateTime(), nullable=True),
        sa.Column("ack_at", sa.DateTime(), nullable=True),
        sa.Column("ack_comment", sa.Text(), nullable=True),
        sa.Column("disagreed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ticket_id", sa.Integer(), sa.ForeignKey("help_tickets.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("cycle_id", "employee_id", name="uq_review_form_person"),
    )
    for col in ("id", "cycle_id", "employee_id", "manager_id", "status"):
        op.create_index(f"ix_review_forms_{col}", "review_forms", [col])

    op.create_table(
        "peer_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("form_id", sa.Integer(), sa.ForeignKey("review_forms.id", ondelete="CASCADE"), nullable=False),
        _emp("employee_id", "CASCADE", False),
        _emp("peer_id", "CASCADE", False),
        sa.Column("status", sa.String(10), nullable=False, server_default="nominated"),
        sa.Column("ratings", sa.JSON(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        _emp("decided_by"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("answered_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("form_id", "peer_id", name="uq_peer_request"),
    )
    for col in ("id", "form_id", "employee_id", "peer_id", "status"):
        op.create_index(f"ix_peer_requests_{col}", "peer_requests", [col])

    op.create_table(
        "calibration_changes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("form_id", sa.Integer(), sa.ForeignKey("review_forms.id", ondelete="CASCADE"), nullable=False),
        _emp("employee_id", "CASCADE", False),
        sa.Column("from_rating", sa.Integer(), nullable=True),
        sa.Column("to_rating", sa.Integer(), nullable=True),
        sa.Column("from_potential", sa.String(10), nullable=True),
        sa.Column("to_potential", sa.String(10), nullable=True),
        sa.Column("reason", sa.String(500), nullable=False),
        _emp("changed_by"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for col in ("id", "form_id", "employee_id"):
        op.create_index(f"ix_calibration_changes_{col}", "calibration_changes", [col])

    op.create_table(
        "pips",
        sa.Column("id", sa.Integer(), primary_key=True),
        _emp("employee_id", "CASCADE", False),
        sa.Column("form_id", sa.Integer(), sa.ForeignKey("review_forms.id", ondelete="SET NULL"), nullable=True),
        _emp("manager_id"),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("goals", sa.JSON(), nullable=False),
        sa.Column("support", sa.Text(), nullable=True),
        sa.Column("length_days", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("extended_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending_hr"),
        sa.Column("checkins", sa.JSON(), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=True),
        sa.Column("outcome_note", sa.Text(), nullable=True),
        sa.Column("outcome_extend_days", sa.Integer(), nullable=True),
        _emp("hr_by"),
        sa.Column("hr_at", sa.DateTime(), nullable=True),
        sa.Column("hr_note", sa.String(500), nullable=True),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("letter_document_id", sa.Integer(), nullable=True),
        _emp("created_by"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for col in ("id", "employee_id", "manager_id", "status"):
        op.create_index(f"ix_pips_{col}", "pips", [col])


def downgrade() -> None:
    for col in ("status", "manager_id", "employee_id", "id"):
        op.drop_index(f"ix_pips_{col}", table_name="pips")
    op.drop_table("pips")
    for col in ("employee_id", "form_id", "id"):
        op.drop_index(f"ix_calibration_changes_{col}", table_name="calibration_changes")
    op.drop_table("calibration_changes")
    for col in ("status", "peer_id", "employee_id", "form_id", "id"):
        op.drop_index(f"ix_peer_requests_{col}", table_name="peer_requests")
    op.drop_table("peer_requests")
    for col in ("status", "manager_id", "employee_id", "cycle_id", "id"):
        op.drop_index(f"ix_review_forms_{col}", table_name="review_forms")
    op.drop_table("review_forms")
    op.drop_index("ix_review_cycles_status", table_name="review_cycles")
    op.drop_index("ix_review_cycles_id", table_name="review_cycles")
    op.drop_table("review_cycles")
    op.drop_index("ix_review_templates_id", table_name="review_templates")
    op.drop_table("review_templates")
