"""Phase 12: probation and confirmation.

probation_policies (one per entity, seeded from the country), probation_reviews,
probation_decisions, and on employees: employment_status, probation_end, confirmed_on,
probation_extended_days. Existing people become "confirmed", or "probation" when their
joining day is within their entity's probation length (probation_end = joining + length;
their check-ins and the decision are made by the app on its next daily run).

Revision ID: b9d1f3a5c7e9
Revises: a7c9e1f3b5d7
"""
from datetime import date, timedelta

import sqlalchemy as sa
from alembic import op

revision = "b9d1f3a5c7e9"
down_revision = "a7c9e1f3b5d7"
branch_labels = None
depends_on = None

DEFAULTS = {"IN": (180, 90, 15), "AE": (180, 0, 14), "SA": (90, 90, 0), "QA": (180, 0, 3),
            "KW": (100, 0, 0), "OM": (90, 0, 7), "BH": (90, 90, 1)}


def upgrade() -> None:
    op.add_column("employees", sa.Column("employment_status", sa.String(20), nullable=False, server_default="confirmed"))
    op.add_column("employees", sa.Column("probation_end", sa.Date(), nullable=True))
    op.add_column("employees", sa.Column("confirmed_on", sa.Date(), nullable=True))
    op.add_column("employees", sa.Column("probation_extended_days", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "probation_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True),
        sa.Column("employment_type", sa.String(20), nullable=True),
        sa.Column("length_days", sa.Integer(), nullable=False, server_default="180"),
        sa.Column("checkin_days", sa.JSON(), nullable=False),
        sa.Column("max_extension_days", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("notice_days", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("decision_lead_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("leave_after_confirmation", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("loans_after_confirmation", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_probation_policies_entity_id", "probation_policies", ["entity_id"])
    op.create_table(
        "probation_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("day_no", sa.Integer(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="open"),
        sa.Column("ratings", sa.JSON(), nullable=True),
        sa.Column("answers", sa.JSON(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("attendance", sa.JSON(), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("submitted_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.Column("reminded", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for col in ("employee_id", "due_date", "status"):
        op.create_index(f"ix_probation_reviews_{col}", "probation_reviews", [col])
    op.create_table(
        "probation_decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("review_id", sa.Integer(), sa.ForeignKey("probation_reviews.id", ondelete="SET NULL"), nullable=True),
        sa.Column("outcome", sa.String(15), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=True),
        sa.Column("extend_days", sa.Integer(), nullable=True),
        sa.Column("old_end", sa.Date(), nullable=True),
        sa.Column("new_end", sa.Date(), nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending_hr"),
        sa.Column("recommended_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("recommended_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("hr_note", sa.String(500), nullable=True),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
    )
    for col in ("employee_id", "status"):
        op.create_index(f"ix_probation_decisions_{col}", "probation_decisions", [col])

    # seed one policy per entity from its country; put recent joiners on probation
    bind = op.get_bind()
    pol = sa.table("probation_policies", sa.column("entity_id"), sa.column("length_days"), sa.column("checkin_days", sa.JSON),
                   sa.column("max_extension_days"), sa.column("notice_days"), sa.column("decision_lead_days"))
    length_of = {}
    default_entity = None
    for eid, country, is_default in bind.execute(sa.text("SELECT id, country, is_default FROM legal_entities")):
        length, ext, notice = DEFAULTS.get((country or "IN").upper(), (180, 90, 15))
        op.bulk_insert(pol, [{"entity_id": eid, "length_days": length, "checkin_days": [30, 60, 90],
                              "max_extension_days": ext, "notice_days": notice, "decision_lead_days": 7}])
        length_of[eid] = length
        if is_default:
            default_entity = eid
    today = date.today()
    rows = bind.execute(sa.text(
        "SELECT e.id, e.join_date, l.entity_id FROM employees e LEFT JOIN locations l ON l.id = e.location_id "
        "WHERE e.is_active AND e.join_date IS NOT NULL")).fetchall()
    for emp_id, joined, ent in rows:
        length = length_of.get(ent or default_entity, 180)
        start = joined.date() if hasattr(joined, "date") else joined
        end = start + timedelta(days=length)
        if end > today:
            bind.execute(sa.text("UPDATE employees SET employment_status = 'probation', probation_end = :end WHERE id = :id"),
                         {"end": end, "id": emp_id})


def downgrade() -> None:
    op.drop_table("probation_decisions")
    op.drop_table("probation_reviews")
    op.drop_index("ix_probation_policies_entity_id", table_name="probation_policies")
    op.drop_table("probation_policies")
    for col in ("probation_extended_days", "confirmed_on", "probation_end", "employment_status"):
        op.drop_column("employees", col)
