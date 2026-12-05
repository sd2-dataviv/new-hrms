"""Phase 16 A: surveys and eNPS: surveys, survey_questions, survey_invites, survey_responses, survey_answers.
An anonymous survey's responses / answers keep no employee id and no time (see app/models/survey.py).

Revision ID: d8e0f2a4b6c7
Revises: c6d8e0f2a4b5
"""
import sqlalchemy as sa
from alembic import op

revision = "d8e0f2a4b6c7"
down_revision = "c6d8e0f2a4b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "surveys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("intro", sa.JSON(), nullable=True),
        sa.Column("kind", sa.String(12), nullable=False, server_default="custom"),
        sa.Column("anonymous", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("whatsapp", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("entity_ids", sa.JSON(), nullable=False),
        sa.Column("location_ids", sa.JSON(), nullable=False),
        sa.Column("department_ids", sa.JSON(), nullable=False),
        sa.Column("worker_type", sa.String(10), nullable=False, server_default="all"),
        sa.Column("opens_on", sa.Date(), nullable=True),
        sa.Column("closes_on", sa.Date(), nullable=True),
        sa.Column("repeat", sa.String(10), nullable=False, server_default="none"),
        sa.Column("series_id", sa.Integer(), nullable=True),
        sa.Column("round_no", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("summary_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("summary_at", sa.DateTime(), nullable=True),
        sa.Column("shared_at", sa.DateTime(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("opened_at", sa.DateTime(), nullable=True),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_surveys_id", "surveys", ["id"])
    op.create_index("ix_surveys_status", "surveys", ["status"])
    op.create_index("ix_surveys_series_id", "surveys", ["series_id"])

    op.create_table(
        "survey_questions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("survey_id", sa.Integer(), sa.ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("text", sa.JSON(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_survey_questions_id", "survey_questions", ["id"])
    op.create_index("ix_survey_questions_survey_id", "survey_questions", ["survey_id"])

    # Who was asked and whether they answered: no time of answering (anonymity)
    op.create_table(
        "survey_invites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("survey_id", sa.Integer(), sa.ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("answered", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("survey_id", "employee_id", name="uq_survey_invite"),
    )
    op.create_index("ix_survey_invites_id", "survey_invites", ["id"])
    op.create_index("ix_survey_invites_survey_id", "survey_invites", ["survey_id"])
    op.create_index("ix_survey_invites_employee_id", "survey_invites", ["employee_id"])

    # A random id, no employee (unless named), no time (a named survey keeps the day)
    op.create_table(
        "survey_responses",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("survey_id", sa.Integer(), sa.ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False),
        sa.Column("respondent_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("department", sa.String(120), nullable=True),
        sa.Column("location_id", sa.Integer(), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("worker_type", sa.String(10), nullable=False, server_default="staff"),
        sa.Column("submitted_on", sa.Date(), nullable=True),
    )
    op.create_index("ix_survey_responses_survey_id", "survey_responses", ["survey_id"])

    op.create_table(
        "survey_answers",
        sa.Column("response_id", sa.String(32), sa.ForeignKey("survey_responses.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("survey_questions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("survey_id", sa.Integer(), sa.ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=True),
        sa.Column("choices", sa.JSON(), nullable=True),
        sa.Column("text", sa.Text(), nullable=True),
    )
    op.create_index("ix_survey_answers_survey_id", "survey_answers", ["survey_id"])


def downgrade() -> None:
    op.drop_index("ix_survey_answers_survey_id", table_name="survey_answers")
    op.drop_table("survey_answers")
    op.drop_index("ix_survey_responses_survey_id", table_name="survey_responses")
    op.drop_table("survey_responses")
    op.drop_index("ix_survey_invites_employee_id", table_name="survey_invites")
    op.drop_index("ix_survey_invites_survey_id", table_name="survey_invites")
    op.drop_index("ix_survey_invites_id", table_name="survey_invites")
    op.drop_table("survey_invites")
    op.drop_index("ix_survey_questions_survey_id", table_name="survey_questions")
    op.drop_index("ix_survey_questions_id", table_name="survey_questions")
    op.drop_table("survey_questions")
    op.drop_index("ix_surveys_series_id", table_name="surveys")
    op.drop_index("ix_surveys_status", table_name="surveys")
    op.drop_index("ix_surveys_id", table_name="surveys")
    op.drop_table("surveys")
