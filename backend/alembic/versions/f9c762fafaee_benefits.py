"""Roadmap 28 M: benefits and group insurance: plans, dependants, enrolments, changes, endorsements, e-cards
(2026-11-27)

Revision ID: f9c762fafaee
Revises: d4e9a1c3f5b7
"""
import sqlalchemy as sa
from alembic import op

revision = "f9c762fafaee"
down_revision = "d4e9a1c3f5b7"
branch_labels = None
depends_on = None


def _fk(table, ondelete="SET NULL"):
    return sa.ForeignKey(f"{table}.id", ondelete=ondelete)


def upgrade():
    op.create_table(
        "benefit_plans",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("entity_id", sa.Integer, _fk("legal_entities"), nullable=True),
        sa.Column("kind", sa.String(14), nullable=False, server_default="health"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("insurer", sa.String(120), nullable=True),
        sa.Column("policy_no", sa.String(60), nullable=True),
        sa.Column("tpa_name", sa.String(120), nullable=True),
        sa.Column("tpa_helpline", sa.String(60), nullable=True),
        sa.Column("claim_url", sa.String(300), nullable=True),
        sa.Column("valid_from", sa.Date, nullable=False),
        sa.Column("valid_to", sa.Date, nullable=False),
        sa.Column("cover_type", sa.String(12), nullable=False, server_default="individual"),
        sa.Column("sum_insured", sa.Float, nullable=True),
        sa.Column("ctc_multiple", sa.Float, nullable=True),
        sa.Column("mandatory", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("eligibility", sa.JSON, nullable=False),
        sa.Column("dependants", sa.JSON, nullable=False),
        sa.Column("premium", sa.JSON, nullable=False),
        sa.Column("top_ups", sa.JSON, nullable=True),
        sa.Column("recovery", sa.String(8), nullable=False, server_default="monthly"),
        sa.Column("refund_on_exit", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("join_days", sa.Integer, nullable=False, server_default="30"),
        sa.Column("window_from", sa.Date, nullable=True),
        sa.Column("window_to", sa.Date, nullable=True),
        sa.Column("life_event_days", sa.Integer, nullable=False, server_default="30"),
        sa.Column("file_layout", sa.JSON, nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("renewed_from_id", sa.Integer, _fk("benefit_plans"), nullable=True),
        sa.Column("created_by", sa.Integer, _fk("employees"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_table(
        "dependants",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, _fk("employees", "CASCADE"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("relation", sa.String(14), nullable=False),
        sa.Column("date_of_birth", sa.Date, nullable=True),
        sa.Column("gender", sa.String(10), nullable=True),
        sa.Column("document_id", sa.Integer, _fk("documents"), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_dependants_employee_id", "dependants", ["employee_id"])
    op.create_table(
        "benefit_changes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, _fk("employees", "CASCADE"), nullable=False),
        sa.Column("plan_id", sa.Integer, _fk("benefit_plans", "CASCADE"), nullable=False),
        sa.Column("action", sa.String(8), nullable=False, server_default="enrol"),
        sa.Column("reason", sa.String(10), nullable=False, server_default="window"),
        sa.Column("event", sa.String(20), nullable=True),
        sa.Column("event_date", sa.Date, nullable=True),
        sa.Column("effective", sa.Date, nullable=False),
        sa.Column("dependant_ids", sa.JSON, nullable=False),
        sa.Column("top_up", sa.String(20), nullable=True),
        sa.Column("document_id", sa.Integer, _fk("documents"), nullable=True),
        sa.Column("preview", sa.JSON, nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="requested"),
        sa.Column("decided_by", sa.Integer, _fk("employees"), nullable=True),
        sa.Column("decided_at", sa.DateTime, nullable=True),
        sa.Column("reject_reason", sa.String(300), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_benefit_changes_employee_id", "benefit_changes", ["employee_id"])
    op.create_table(
        "benefit_enrolments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, _fk("employees", "CASCADE"), nullable=False),
        sa.Column("plan_id", sa.Integer, _fk("benefit_plans", "CASCADE"), nullable=False),
        sa.Column("dependant_ids", sa.JSON, nullable=False),
        sa.Column("top_up", sa.String(20), nullable=True),
        sa.Column("from_date", sa.Date, nullable=False),
        sa.Column("to_date", sa.Date, nullable=True),
        sa.Column("status", sa.String(8), nullable=False, server_default="active"),
        sa.Column("premium", sa.JSON, nullable=True),
        sa.Column("employer_year", sa.Float, nullable=False, server_default="0"),
        sa.Column("employee_year", sa.Float, nullable=False, server_default="0"),
        sa.Column("recovered_once", sa.Float, nullable=True),
        sa.Column("member_id", sa.String(40), nullable=True),
        sa.Column("change_id", sa.Integer, _fk("benefit_changes"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_benefit_enrolments_employee_id", "benefit_enrolments", ["employee_id"])
    op.create_index("ix_benefit_enrolments_plan_id", "benefit_enrolments", ["plan_id"])
    op.create_table(
        "benefit_endorsements",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("plan_id", sa.Integer, _fk("benefit_plans", "CASCADE"), nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        sa.Column("rows", sa.JSON, nullable=False),
        sa.Column("additions", sa.Integer, nullable=False, server_default="0"),
        sa.Column("deletions", sa.Integer, nullable=False, server_default="0"),
        sa.Column("premium", sa.Float, nullable=False, server_default="0"),
        sa.Column("sent_at", sa.DateTime, nullable=True),
        sa.Column("sent_by", sa.Integer, _fk("employees"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_benefit_endorsements_plan_id", "benefit_endorsements", ["plan_id"])
    op.create_table(
        "benefit_cards",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("plan_id", sa.Integer, _fk("benefit_plans", "CASCADE"), nullable=False),
        sa.Column("employee_id", sa.Integer, _fk("employees", "CASCADE"), nullable=True),
        sa.Column("file_name", sa.String(200), nullable=False),
        sa.Column("file_path", sa.String(400), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("key_in_name", sa.String(40), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="current"),
        sa.Column("uploaded_by", sa.Integer, _fk("employees"), nullable=True),
        sa.Column("uploaded_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_benefit_cards_plan_id", "benefit_cards", ["plan_id"])
    op.create_index("ix_benefit_cards_employee_id", "benefit_cards", ["employee_id"])


def downgrade():
    for ix, t in (("ix_benefit_cards_employee_id", "benefit_cards"), ("ix_benefit_cards_plan_id", "benefit_cards")):
        op.drop_index(ix, table_name=t)
    op.drop_table("benefit_cards")
    op.drop_index("ix_benefit_endorsements_plan_id", table_name="benefit_endorsements")
    op.drop_table("benefit_endorsements")
    op.drop_index("ix_benefit_enrolments_plan_id", table_name="benefit_enrolments")
    op.drop_index("ix_benefit_enrolments_employee_id", table_name="benefit_enrolments")
    op.drop_table("benefit_enrolments")
    op.drop_index("ix_benefit_changes_employee_id", table_name="benefit_changes")
    op.drop_table("benefit_changes")
    op.drop_index("ix_dependants_employee_id", table_name="dependants")
    op.drop_table("dependants")
    op.drop_table("benefit_plans")
