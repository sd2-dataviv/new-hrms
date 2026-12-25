"""§70 (gap analysis phase 4): recruitment manager and panel steps

Requisition JD, advert approval, channel run dates, shortlist requests to the hiring manager, coded rejection
reasons and regret letters, the application form, reception and panel replies, the joint rating sheet and ranked
reserves. Additive only.

Revision ID: a7c2e4f6b8d1
Revises: f3a5c7e9b1d4
"""
import sqlalchemy as sa
from alembic import op

revision = "a7c2e4f6b8d1"
down_revision = "f3a5c7e9b1d4"
branch_labels = None
depends_on = None


def _fk(name):
    return sa.ForeignKey(f"{name}.id", ondelete="SET NULL")


def upgrade():
    op.add_column("requisitions", sa.Column("job_description", sa.Text(), nullable=True))

    op.add_column("vacancies", sa.Column("advert_status", sa.String(10), nullable=False, server_default="none"))
    op.add_column("vacancies", sa.Column("advert_sha256", sa.String(64), nullable=True))
    op.add_column("vacancies", sa.Column("advert_asked_at", sa.DateTime(), nullable=True))
    op.add_column("vacancies", sa.Column("advert_decided_by", sa.Integer(), _fk("employees"), nullable=True))
    op.add_column("vacancies", sa.Column("advert_decided_at", sa.DateTime(), nullable=True))
    op.add_column("vacancies", sa.Column("advert_note", sa.String(500), nullable=True))
    op.add_column("vacancies", sa.Column("date_changes", sa.JSON(), nullable=True))
    op.add_column("vacancies", sa.Column("instant_booking", sa.Boolean(), nullable=False, server_default=sa.false()))

    op.add_column("channel_posts", sa.Column("runs_from", sa.Date(), nullable=True))
    op.add_column("channel_posts", sa.Column("runs_to", sa.Date(), nullable=True))

    op.add_column("applications", sa.Column("reason_code", sa.String(30), nullable=True))
    op.add_column("applications", sa.Column("prescreen", sa.JSON(), nullable=True))
    op.add_column("applications", sa.Column("regret_due_at", sa.DateTime(), nullable=True))
    op.add_column("applications", sa.Column("regret_sent_at", sa.DateTime(), nullable=True))
    op.add_column("applications", sa.Column("form", sa.JSON(), nullable=True))
    op.add_column("applications", sa.Column("form_submitted_at", sa.DateTime(), nullable=True))
    op.add_column("applications", sa.Column("reserve_rank", sa.SmallInteger(), nullable=True))
    op.create_index("uq_application_reserve", "applications", ["vacancy_id", "reserve_rank"], unique=True,
                    postgresql_where=sa.text("reserve_rank IS NOT NULL"),
                    sqlite_where=sa.text("reserve_rank IS NOT NULL"))

    op.add_column("interviews", sa.Column("reception_ids", sa.JSON(), nullable=True))
    op.add_column("interviews", sa.Column("panel_replies", sa.JSON(), nullable=True))
    op.add_column("interviews", sa.Column("confirmed_at", sa.DateTime(), nullable=True))

    op.create_table(
        "shortlist_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("vacancy_id", sa.Integer(), sa.ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("manager_id", sa.Integer(), _fk("employees"), nullable=True),
        sa.Column("sent_by", sa.Integer(), _fk("employees"), nullable=True),
        sa.Column("sent_at", sa.DateTime(), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("decision", sa.String(10), nullable=True),
        sa.Column("decided_by", sa.Integer(), _fk("employees"), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("reason_code", sa.String(30), nullable=True),
        sa.Column("decision_note", sa.String(500), nullable=True),
    )
    for col in ("id", "application_id", "vacancy_id", "entity_id", "due_on"):
        op.create_index(f"ix_shortlist_requests_{col}", "shortlist_requests", [col])

    op.create_table(
        "panel_sheets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("interview_id", sa.Integer(), sa.ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False,
                  unique=True),
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("traits", sa.JSON(), nullable=False),
        sa.Column("ratings", sa.JSON(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=True),
        sa.Column("max_total", sa.Integer(), nullable=True),
        sa.Column("band", sa.String(40), nullable=True),
        sa.Column("comments", sa.Text(), nullable=True),
        sa.Column("recommendation", sa.String(10), nullable=True),
        sa.Column("signatures", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False, server_default="draft"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_by", sa.Integer(), _fk("employees"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("finalised_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_panel_sheets_id", "panel_sheets", ["id"])
    op.create_index("ix_panel_sheets_entity_id", "panel_sheets", ["entity_id"])


def downgrade():
    op.drop_table("panel_sheets")
    op.drop_table("shortlist_requests")
    for col in ("confirmed_at", "panel_replies", "reception_ids"):
        op.drop_column("interviews", col)
    op.drop_index("uq_application_reserve", table_name="applications")
    for col in ("reserve_rank", "form_submitted_at", "form", "regret_sent_at", "regret_due_at", "prescreen",
                "reason_code"):
        op.drop_column("applications", col)
    for col in ("runs_to", "runs_from"):
        op.drop_column("channel_posts", col)
    for col in ("instant_booking", "date_changes", "advert_note", "advert_decided_at", "advert_decided_by",
                "advert_asked_at", "advert_sha256", "advert_status"):
        op.drop_column("vacancies", col)
    op.drop_column("requisitions", "job_description")
