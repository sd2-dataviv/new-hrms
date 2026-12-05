"""Phase 15 C: OKRs (objectives, key results as goals.objective_id, check-ins), 1:1s and feedback

Revision ID: b4c6d8e0f2a3
Revises: a2b4c6d8e0f1
"""
import sqlalchemy as sa
from alembic import op

revision = "b4c6d8e0f2a3"
down_revision = "a2b4c6d8e0f1"
branch_labels = None
depends_on = None


def _emp(name: str, nullable: bool = True, ondelete: str = "SET NULL") -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey("employees.id", ondelete=ondelete), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "objectives",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("level", sa.String(12), nullable=False, server_default="personal"),
        _emp("owner_id", nullable=False, ondelete="CASCADE"),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("department", sa.String(100), nullable=True),
        sa.Column("parent_id", sa.Integer(), sa.ForeignKey("objectives.id", ondelete="SET NULL"), nullable=True),
        sa.Column("period", sa.String(20), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="active"),
        sa.Column("confidence", sa.String(10), nullable=True),
        sa.Column("last_checkin_at", sa.DateTime(), nullable=True),
        _emp("created_by"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    for col in ("level", "owner_id", "department_id", "parent_id", "period", "status"):
        op.create_index(f"ix_objectives_{col}", "objectives", [col])

    op.create_table(
        "okr_checkins",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("objective_id", sa.Integer(), sa.ForeignKey("objectives.id", ondelete="CASCADE"), nullable=False),
        _emp("by_id"),
        sa.Column("confidence", sa.String(10), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("updates", sa.JSON(), nullable=True),
        sa.Column("progress", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_okr_checkins_objective_id", "okr_checkins", ["objective_id"])
    op.create_index("ix_okr_checkins_created_at", "okr_checkins", ["created_at"])

    op.create_table(
        "one_on_ones",
        sa.Column("id", sa.Integer(), primary_key=True),
        _emp("manager_id", nullable=False, ondelete="CASCADE"),
        _emp("report_id", nullable=False, ondelete="CASCADE"),
        sa.Column("scheduled_at", sa.DateTime(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("cadence", sa.String(12), nullable=False, server_default="none"),
        sa.Column("status", sa.String(10), nullable=False, server_default="scheduled"),
        sa.Column("shared_notes", sa.Text(), nullable=True),
        sa.Column("private_notes", sa.Text(), nullable=True),
        sa.Column("previous_id", sa.Integer(), sa.ForeignKey("one_on_ones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        _emp("created_by"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for col in ("manager_id", "report_id", "scheduled_at", "status"):
        op.create_index(f"ix_one_on_ones_{col}", "one_on_ones", [col])

    op.create_table(
        "one_on_one_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("one_on_one_id", sa.Integer(), sa.ForeignKey("one_on_ones.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False, server_default="agenda"),
        sa.Column("text", sa.String(300), nullable=False),
        _emp("owner_id"),
        sa.Column("done", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("done_at", sa.DateTime(), nullable=True),
        _emp("added_by"),
        sa.Column("carried", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_one_on_one_items_one_on_one_id", "one_on_one_items", ["one_on_one_id"])

    op.create_table(
        "feedback_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        _emp("requester_id", nullable=False, ondelete="CASCADE"),
        _emp("asked_id", nullable=False, ondelete="CASCADE"),
        sa.Column("objective_id", sa.Integer(), sa.ForeignKey("objectives.id", ondelete="SET NULL"), nullable=True),
        sa.Column("message", sa.String(300), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("feedback_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("answered_at", sa.DateTime(), nullable=True),
    )
    for col in ("requester_id", "asked_id", "status"):
        op.create_index(f"ix_feedback_requests_{col}", "feedback_requests", [col])

    op.create_table(
        "feedback",
        sa.Column("id", sa.Integer(), primary_key=True),
        _emp("from_id", nullable=False, ondelete="CASCADE"),
        _emp("to_id", nullable=False, ondelete="CASCADE"),
        sa.Column("kind", sa.String(12), nullable=False, server_default="praise"),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("value_tag", sa.String(40), nullable=True),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("objective_id", sa.Integer(), sa.ForeignKey("objectives.id", ondelete="SET NULL"), nullable=True),
        sa.Column("request_id", sa.Integer(), sa.ForeignKey("feedback_requests.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for col in ("from_id", "to_id", "kind", "is_public", "created_at"):
        op.create_index(f"ix_feedback_{col}", "feedback", [col])

    # Key results are goals
    op.add_column("goals", sa.Column("objective_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_goals_objective_id", "goals", "objectives", ["objective_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_goals_objective_id", "goals", ["objective_id"])


def downgrade() -> None:
    op.drop_index("ix_goals_objective_id", table_name="goals")
    op.drop_constraint("fk_goals_objective_id", "goals", type_="foreignkey")
    op.drop_column("goals", "objective_id")
    op.drop_table("feedback")
    op.drop_table("feedback_requests")
    op.drop_table("one_on_one_items")
    op.drop_table("one_on_ones")
    op.drop_table("okr_checkins")
    op.drop_table("objectives")
