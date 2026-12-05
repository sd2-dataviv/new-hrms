"""Phase 14 B: helpdesk (categories with the default set, tickets, messages, articles, committee,
deflections)

Revision ID: c5e7a9b1d3f4
Revises: b3d5f7a9c1e2
"""
import sqlalchemy as sa
from alembic import op

revision = "c5e7a9b1d3f4"
down_revision = "b3d5f7a9c1e2"
branch_labels = None
depends_on = None

H = 60                       # minutes in an hour
DAY = 9 * H                  # a working day (09:30-18:30)
DEFAULTS = [  # name, icon, description, confidential, response, resolution, sort
    ("HR", "users", "Policies, letters, leave rules, your records", False, 8 * H, 3 * DAY, 1),
    ("Payroll", "wallet", "Salary, payslips, deductions, tax", False, 8 * H, 3 * DAY, 2),
    ("Attendance", "clock", "Punches, shifts, corrections", False, 8 * H, 3 * DAY, 3),
    ("IT", "laptop", "Laptop, phone, email, the app, access", False, 4 * H, 2 * DAY, 4),
    ("Admin / facilities", "building", "Canteen, transport, uniforms, the building", False, 4 * H, 2 * DAY, 5),
    ("Other", "help", "Anything else", False, 8 * H, 3 * DAY, 6),
    ("Grievance (confidential)", "shield", "Harassment, unfair treatment, safety: only the committee sees it",
     True, 2 * DAY, 15 * DAY, 7),
]


def upgrade() -> None:
    cats = op.create_table(
        "help_categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("icon", sa.String(30), nullable=True),
        sa.Column("description", sa.String(200), nullable=True),
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True),
        sa.Column("confidential", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("owners", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("response_minutes", sa.Integer(), nullable=False, server_default="480"),
        sa.Column("resolution_minutes", sa.Integer(), nullable=False, server_default="1620"),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.bulk_insert(cats, [{"name": n, "icon": i, "description": d, "confidential": c, "owners": {},
                           "response_minutes": r, "resolution_minutes": z, "sort": s, "is_active": True}
                          for n, i, d, c, r, z, s in DEFAULTS])
    op.create_table(
        "help_tickets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("number", sa.String(20), nullable=False, unique=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("help_categories.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("location_id", sa.Integer(), sa.ForeignKey("locations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("subject", sa.String(150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(10), nullable=False, server_default="normal"),
        sa.Column("status", sa.String(15), nullable=False, server_default="open"),
        sa.Column("assignee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("anonymous", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("first_response_at", sa.DateTime(), nullable=True),
        sa.Column("response_due", sa.DateTime(), nullable=True),
        sa.Column("response_remind_at", sa.DateTime(), nullable=True),
        sa.Column("resolution_due", sa.DateTime(), nullable=True),
        sa.Column("resolution_remind_at", sa.DateTime(), nullable=True),
        sa.Column("paused_at", sa.DateTime(), nullable=True),
        sa.Column("response_breached", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("resolution_breached", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("reopened", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.Column("rating_comment", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for col in ("employee_id", "category_id", "status", "assignee_id"):
        op.create_index(f"ix_help_tickets_{col}", "help_tickets", [col])
    op.create_table(
        "help_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", sa.Integer(), sa.ForeignKey("help_tickets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(10), nullable=False, server_default="message"),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("files", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_help_messages_ticket_id", "help_messages", ["ticket_id"])
    op.create_table(
        "help_articles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("help_categories.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("views", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("helpful", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("not_helpful", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "help_committee",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("member_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("added_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "help_deflections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("person_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("query", sa.String(200), nullable=False),
        sa.Column("articles", sa.JSON(), nullable=True),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("help_categories.id", ondelete="SET NULL"), nullable=True),
        sa.Column("helped", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("help_deflections")
    op.drop_table("help_committee")
    op.drop_table("help_articles")
    op.drop_table("help_messages")
    op.drop_table("help_tickets")
    op.drop_table("help_categories")
