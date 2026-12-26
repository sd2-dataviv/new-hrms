"""§75 (§66 phase 9): learning nudges and the outside LMS: reminder rules, the reminder log (once per step), opt-outs,
hidden recommendations, run leases; the LMS catalogue, completions and sync runs; a course's Mandatory switch, reminder
rule and Recommend For; how a pass came (2026-12-25)

Data steps: Mandatory on for the safety, induction, compliance, POSH, conduct, privacy and security courses and the
"before work" ones; the old reminder once-guard rows of open assignments copied into the log as `legacy`, so the new
engine sends no step (and no manager note) twice.

Revision ID: 85226480d5d7
Revises: 9f6c59c97811
"""
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "85226480d5d7"
down_revision = "9f6c59c97811"            # after §74 (merge into main)
branch_labels = None
depends_on = None

MANDATORY = ("safety", "induction", "compliance", "posh", "conduct", "privacy", "security")
OPEN = ("assigned", "in_progress", "failed")


def _id():
    return sa.Column("id", sa.Integer, primary_key=True, index=True)


def _fk(name, table, ondelete="SET NULL", nullable=True, index=False):
    return sa.Column(name, sa.Integer, sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=index)


def _now(name, nullable=False, index=False):
    return sa.Column(name, sa.DateTime, nullable=nullable, server_default=sa.func.now() if not nullable else None,
                     index=index)


def upgrade():
    op.create_table(
        "learning_nudge_rules", _id(),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("before_days", sa.JSON, nullable=False),
        sa.Column("on_due", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("overdue_every", sa.Integer, nullable=False, server_default="7"),
        sa.Column("overdue_max", sa.Integer, nullable=True),
        sa.Column("channels", sa.JSON, nullable=False),
        sa.Column("escalations", sa.JSON, nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("send_hour", sa.Integer, nullable=False, server_default="9"),
        sa.Column("is_default", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        _fk("created_by", "employees"),
        _now("created_at"), _now("updated_at"))

    op.add_column("courses", sa.Column("mandatory", sa.Boolean, nullable=False, server_default=sa.true()))
    op.add_column("courses", sa.Column("nudge_rule_id", sa.Integer,
                                       sa.ForeignKey("learning_nudge_rules.id", ondelete="SET NULL"), nullable=True))
    op.add_column("courses", sa.Column("recommend", sa.JSON, nullable=False, server_default="{}"))
    op.add_column("course_assignments", sa.Column("completed_via", sa.String(10), nullable=True))

    op.create_table(
        "learning_nudges", _id(),
        _fk("assignment_id", "course_assignments", "CASCADE", False, True),
        _fk("employee_id", "employees", "CASCADE", False, True),
        _fk("course_id", "courses", "CASCADE", False, True),
        _fk("rule_id", "learning_nudge_rules"),
        sa.Column("step", sa.String(20), nullable=False),
        _fk("recipient_id", "employees", "CASCADE", False, True),
        sa.Column("channel", sa.String(10), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, index=True),
        sa.Column("reason", sa.String(200), nullable=True),
        _fk("notification_id", "notifications"),
        _fk("message_log_id", "message_logs"),
        sa.Column("token", sa.String(32), nullable=True, unique=True),
        _now("claimed_at", index=True),
        sa.Column("sent_at", sa.DateTime, nullable=True),
        sa.Column("opened_at", sa.DateTime, nullable=True),
        sa.UniqueConstraint("assignment_id", "step", "recipient_id", "channel", name="uq_learning_nudge_step"))
    for table, name in (("learning_optouts", "uq_learning_optout"), ("learning_rec_hides", "uq_learning_rec_hide")):
        op.create_table(
            table, _id(),
            _fk("employee_id", "employees", "CASCADE", False, True),
            _fk("course_id", "courses", "CASCADE", False, True),
            _now("created_at"),
            sa.UniqueConstraint("employee_id", "course_id", name=name))
    op.create_table(
        "learning_leases",
        sa.Column("name", sa.String(20), primary_key=True),
        sa.Column("holder", sa.String(40), nullable=True),
        sa.Column("lease_until", sa.DateTime, nullable=True),
        sa.Column("state", sa.JSON, nullable=False))

    op.create_table(
        "lms_courses", _id(),
        sa.Column("external_id", sa.String(120), nullable=False, unique=True),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("url", sa.String(500), nullable=True),
        sa.Column("category", sa.String(100), nullable=True),
        sa.Column("minutes", sa.Integer, nullable=True),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("remote_updated_at", sa.DateTime, nullable=True),
        _now("first_seen_at"), _now("last_seen_at"),
        sa.Column("changed", sa.JSON, nullable=False),
        sa.Column("course_id", sa.Integer, sa.ForeignKey("courses.id", ondelete="SET NULL"), nullable=True,
                  unique=True))
    op.create_table(
        "lms_sync_runs", _id(),
        sa.Column("trigger", sa.String(10), nullable=False, server_default="schedule"),
        _now("started_at"),
        sa.Column("finished_at", sa.DateTime, nullable=True),
        sa.Column("ok", sa.Boolean, nullable=True),
        sa.Column("error", sa.String(300), nullable=True),
        sa.Column("cursor_before", sa.String(40), nullable=True),
        sa.Column("cursor_after", sa.String(40), nullable=True),
        sa.Column("pages", sa.Integer, nullable=False, server_default="0"),
        sa.Column("counts", sa.JSON, nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        _fk("by_id", "employees"))
    op.create_table(
        "lms_completions", _id(),
        sa.Column("external_key", sa.String(120), nullable=False, unique=True),
        sa.Column("external_user", sa.String(254), nullable=True),
        sa.Column("external_course_id", sa.String(120), nullable=True),
        _fk("lms_course_id", "lms_courses", index=True),
        _fk("employee_id", "employees", index=True),
        _fk("assignment_id", "course_assignments"),
        sa.Column("completed_at", sa.DateTime, nullable=False),
        sa.Column("score", sa.Float, nullable=True),
        sa.Column("status", sa.String(15), nullable=False, index=True),
        sa.Column("reason", sa.String(200), nullable=True),
        sa.Column("source", sa.String(5), nullable=False, server_default="api"),
        _fk("sync_run_id", "lms_sync_runs"),
        _now("received_at"),
        sa.Column("applied_at", sa.DateTime, nullable=True),
        _fk("applied_by", "employees"))

    conn = op.get_bind()
    listed = ", ".join(f"'{c}'" for c in MANDATORY)
    conn.execute(sa.text(f"UPDATE courses SET mandatory = :off WHERE category NOT IN ({listed}) "
                         "AND required_before_work = :off"), {"off": False})
    _copy_old_reminders(conn)


def _step(level: int) -> str | None:
    if level == 1:
        return "before:3"
    if level == 2:
        return "due"
    if level >= 10:
        return f"overdue:{level - 9}"
    return None


def _copy_old_reminders(conn) -> None:
    """The old once-guard ("course", assignment, level) as legacy log rows; level 10 also told the manager (esc:0)."""
    open_list = ", ".join(f"'{s}'" for s in OPEN)
    rows = conn.execute(sa.text(
        "SELECT r.item_id, r.level, r.sent_at, a.employee_id, a.course_id, e.reporting_manager_id "
        "FROM approval_reminders r JOIN course_assignments a ON a.id = r.item_id "
        f"JOIN employees e ON e.id = a.employee_id WHERE r.kind = 'course' AND a.status IN ({open_list})")).fetchall()
    nudges = sa.table("learning_nudges", sa.column("assignment_id"), sa.column("employee_id"), sa.column("course_id"),
                      sa.column("step"), sa.column("recipient_id"), sa.column("channel"), sa.column("status"),
                      sa.column("claimed_at"), sa.column("sent_at"))
    out, seen = [], set()
    for aid, level, sent_at, emp, course, manager in rows:
        when = sent_at or datetime.utcnow()
        steps = [(_step(level), emp)]
        if level == 10:
            steps.append(("esc:0", manager or emp))
        for step, who in steps:
            if step and (aid, step, who) not in seen:
                seen.add((aid, step, who))
                out.append({"assignment_id": aid, "employee_id": emp, "course_id": course, "step": step,
                            "recipient_id": who, "channel": "app", "status": "legacy", "claimed_at": when,
                            "sent_at": when})
    if out:
        op.bulk_insert(nudges, out)


def downgrade():
    op.drop_table("lms_completions")
    op.drop_table("lms_sync_runs")
    op.drop_table("lms_courses")
    op.drop_table("learning_leases")
    op.drop_table("learning_rec_hides")
    op.drop_table("learning_optouts")
    op.drop_table("learning_nudges")
    op.drop_column("course_assignments", "completed_via")
    op.drop_column("courses", "recommend")
    op.drop_column("courses", "nudge_rule_id")
    op.drop_column("courses", "mandatory")
    op.drop_table("learning_nudge_rules")
