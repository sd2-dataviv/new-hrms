"""Phase 16 B: the company feed (posts, reactions, comments, reads), awards and nominations;
employees.date_of_birth (filled once from the pre-boarding of people already hired), show_birthday,
show_work_anniversary

Revision ID: e0f2a4b6c8d9
Revises: d8e0f2a4b6c7
"""
import json
from datetime import date

import sqlalchemy as sa
from alembic import op

revision = "e0f2a4b6c8d9"
down_revision = "d8e0f2a4b6c7"
branch_labels = None
depends_on = None


def dob_of(data) -> str | None:
    """The date of birth in a pre-boarding's data ({"personal": {"dob": "1990-05-14"}}), as an ISO day, or None."""
    d = data if isinstance(data, dict) else json.loads(data or "{}") if isinstance(data, str) else {}
    if isinstance(d, dict) and "_enc" in d:                   # 28 O: sealed pre-boarding answers
        from app.core.fieldcrypt import open_json
        d = open_json(d)
    raw = str(((d or {}).get("personal") or {}).get("dob") or "")[:10]
    try:
        day = date.fromisoformat(raw)
    except ValueError:
        return None
    return day.isoformat() if date(1900, 1, 1) <= day < date.today() else None


def backfill(bind) -> int:
    """People hired through pre-boarding: their date of birth, once (a date HR already typed is kept)."""
    rows = bind.execute(sa.text(
        "SELECT c.employee_id, p.data FROM preboardings p JOIN candidates c ON c.id = p.candidate_id "
        "WHERE c.employee_id IS NOT NULL")).fetchall()
    n = 0
    for emp_id, data in rows:
        dob = dob_of(data)
        if dob:
            n += bind.execute(sa.text("UPDATE employees SET date_of_birth = :d WHERE id = :i AND date_of_birth IS NULL"),
                              {"d": dob, "i": emp_id}).rowcount or 0
    return n


def upgrade() -> None:
    op.add_column("employees", sa.Column("date_of_birth", sa.Date(), nullable=True))
    op.add_column("employees", sa.Column("show_birthday", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("employees", sa.Column("show_work_anniversary", sa.Boolean(), nullable=False, server_default=sa.true()))

    op.create_table(
        "feed_posts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("subject_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(160), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("image_stored", sa.String(120), nullable=True),
        sa.Column("image_type", sa.String(40), nullable=True),
        sa.Column("audience", sa.JSON(), nullable=True),
        sa.Column("ref", sa.JSON(), nullable=True),
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("whatsapp", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("hidden", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("hidden_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("hidden_at", sa.DateTime(), nullable=True),
        sa.Column("dedupe_key", sa.String(80), nullable=True, unique=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for col in ("kind", "author_id", "subject_id", "pinned", "created_at"):
        op.create_index(f"ix_feed_posts_{col}", "feed_posts", [col])

    op.create_table(
        "feed_reactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("post_id", sa.Integer(), sa.ForeignKey("feed_posts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("post_id", "employee_id", "kind", name="uq_feed_reaction"),
    )
    op.create_index("ix_feed_reactions_post_id", "feed_reactions", ["post_id"])
    op.create_index("ix_feed_reactions_employee_id", "feed_reactions", ["employee_id"])

    op.create_table(
        "feed_comments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("post_id", sa.Integer(), sa.ForeignKey("feed_posts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("reported", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reported_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reported_at", sa.DateTime(), nullable=True),
        sa.Column("report_reason", sa.String(300), nullable=True),
        sa.Column("hidden", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("hidden_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("hidden_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_feed_comments_post_id", "feed_comments", ["post_id"])
    op.create_index("ix_feed_comments_employee_id", "feed_comments", ["employee_id"])
    op.create_index("ix_feed_comments_reported", "feed_comments", ["reported"])

    op.create_table(
        "post_reads",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("post_id", sa.Integer(), sa.ForeignKey("feed_posts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("post_id", "employee_id", name="uq_post_read"),
    )
    op.create_index("ix_post_reads_post_id", "post_reads", ["post_id"])
    op.create_index("ix_post_reads_employee_id", "post_reads", ["employee_id"])

    op.create_table(
        "awards",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("location_id", sa.Integer(), sa.ForeignKey("locations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("period", sa.String(7), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("winner_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("citation", sa.Text(), nullable=True),
        sa.Column("post_id", sa.Integer(), sa.ForeignKey("feed_posts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_awards_location_id", "awards", ["location_id"])
    op.create_index("ix_awards_period", "awards", ["period"])
    op.create_index("ix_awards_status", "awards", ["status"])

    op.create_table(
        "award_nominations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("award_id", sa.Integer(), sa.ForeignKey("awards.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nominee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nominated_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("award_id", "nominee_id", "nominated_by", name="uq_award_nomination"),
    )
    op.create_index("ix_award_nominations_award_id", "award_nominations", ["award_id"])
    op.create_index("ix_award_nominations_nominee_id", "award_nominations", ["nominee_id"])
    op.create_index("ix_award_nominations_nominated_by", "award_nominations", ["nominated_by"])

    backfill(op.get_bind())


def downgrade() -> None:
    op.drop_table("award_nominations")
    op.drop_table("awards")
    op.drop_table("post_reads")
    op.drop_table("feed_comments")
    op.drop_table("feed_reactions")
    op.drop_table("feed_posts")
    op.drop_column("employees", "show_work_anniversary")
    op.drop_column("employees", "show_birthday")
    op.drop_column("employees", "date_of_birth")
