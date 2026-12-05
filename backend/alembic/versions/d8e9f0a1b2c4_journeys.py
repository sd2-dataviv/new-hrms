"""Phase 11 A: journeys (templates, steps, owners, journeys, tasks)

Revision ID: d8e9f0a1b2c4
Revises: c7d8e9f0a1b3

The starter templates are not inserted here: services/journeys.seed_defaults adds them
the first time HR opens Journeys (so a later code change can improve them).
"""
import sqlalchemy as sa
from alembic import op

revision = "d8e9f0a1b2c4"
down_revision = "c7d8e9f0a1b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Phase 10 B fix-up: a database made before employees.custom became JSONB
    if op.get_bind().dialect.name == "postgresql":
        op.execute("""DO $$ BEGIN
            IF (SELECT data_type FROM information_schema.columns
                WHERE table_name = 'employees' AND column_name = 'custom') = 'json' THEN
                ALTER TABLE employees ALTER COLUMN custom TYPE JSONB USING custom::jsonb;
            END IF; END $$;""")
    op.create_table(
        "journey_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("conditions", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_journey_templates_id", "journey_templates", ["id"])
    op.create_index("ix_journey_templates_kind", "journey_templates", ["kind"])
    op.create_table(
        "journey_steps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("template_id", sa.Integer(), sa.ForeignKey("journey_templates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("owner", sa.String(20), nullable=False),
        sa.Column("offset_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("required", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("help", sa.String(500), nullable=True),
        sa.Column("config", sa.JSON(), nullable=False),
    )
    op.create_index("ix_journey_steps_id", "journey_steps", ["id"])
    op.create_index("ix_journey_steps_template_id", "journey_steps", ["template_id"])
    op.create_table(
        "journey_owners",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner", sa.String(20), nullable=False),
        sa.Column("location_id", sa.Integer(), sa.ForeignKey("locations.id", ondelete="CASCADE"), nullable=True),
        sa.Column("person_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
    )
    op.create_index("ix_journey_owners_id", "journey_owners", ["id"])
    op.create_table(
        "journeys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("template_id", sa.Integer(), sa.ForeignKey("journey_templates.id", ondelete="SET NULL"), nullable=True),
        sa.Column("template_name", sa.String(120), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=True),
        sa.Column("candidate_id", sa.Integer(), nullable=True),
        sa.Column("buddy_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("anchor_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_journeys_id", "journeys", ["id"])
    op.create_index("ix_journeys_kind", "journeys", ["kind"])
    op.create_index("ix_journeys_employee_id", "journeys", ["employee_id"])
    op.create_index("ix_journeys_candidate_id", "journeys", ["candidate_id"])
    op.create_table(
        "journey_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("journey_id", sa.Integer(), sa.ForeignKey("journeys.id", ondelete="CASCADE"), nullable=False),
        sa.Column("step_id", sa.Integer(), sa.ForeignKey("journey_steps.id", ondelete="SET NULL"), nullable=True),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("owner", sa.String(20), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("help", sa.String(500), nullable=True),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("offset_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("assignee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("evidence", sa.JSON(), nullable=True),
        sa.Column("done_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("done_at", sa.DateTime(), nullable=True),
        sa.Column("reminded", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_journey_tasks_id", "journey_tasks", ["id"])
    op.create_index("ix_journey_tasks_journey_id", "journey_tasks", ["journey_id"])
    op.create_index("ix_journey_tasks_due_date", "journey_tasks", ["due_date"])
    op.create_index("ix_journey_tasks_assignee_id", "journey_tasks", ["assignee_id"])
    op.create_index("ix_journey_tasks_status", "journey_tasks", ["status"])


def downgrade() -> None:
    op.drop_table("journey_tasks")
    op.drop_table("journeys")
    op.drop_table("journey_owners")
    op.drop_table("journey_steps")
    op.drop_table("journey_templates")
    op.execute("DELETE FROM app_settings WHERE key = 'journey_templates_seeded'")
