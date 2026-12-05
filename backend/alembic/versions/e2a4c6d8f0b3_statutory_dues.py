"""Roadmap 26 B: the company's statutory dues and challans (2026-11-27)

Revision ID: e2a4c6d8f0b3
Revises: d0f2b4c6e8a1
"""
import sqlalchemy as sa
from alembic import op

revision = "e2a4c6d8f0b3"
down_revision = "d0f2b4c6e8a1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "statutory_dues",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True),
        sa.Column("kind", sa.String(5), nullable=False),
        sa.Column("state", sa.String(40), nullable=False, server_default=""),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        sa.Column("amount", sa.Float, nullable=False, server_default="0"),
        sa.Column("people", sa.Integer, nullable=False, server_default="0"),
        sa.Column("detail", sa.JSON, nullable=True),
        sa.Column("due_date", sa.Date, nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="due"),
        sa.Column("short_after_paid", sa.Float, nullable=True),
        sa.Column("reminded", sa.JSON, nullable=True),
        sa.Column("computed_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("entity_id", "kind", "state", "year", "month", name="uq_statutory_due"),
    )
    op.create_index("ix_statutory_dues_entity_id", "statutory_dues", ["entity_id"])
    op.create_index("ix_statutory_dues_due_date", "statutory_dues", ["due_date"])
    op.create_table(
        "statutory_challans",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("due_id", sa.Integer, sa.ForeignKey("statutory_dues.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reference", sa.String(60), nullable=False),
        sa.Column("bsr_code", sa.String(7), nullable=True),
        sa.Column("serial", sa.String(5), nullable=True),
        sa.Column("amount", sa.Float, nullable=False),
        sa.Column("paid_on", sa.Date, nullable=False),
        sa.Column("file_name", sa.String(200), nullable=True),
        sa.Column("file_path", sa.String(400), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_statutory_challans_due_id", "statutory_challans", ["due_id"])


def downgrade():
    op.drop_index("ix_statutory_challans_due_id", table_name="statutory_challans")
    op.drop_table("statutory_challans")
    op.drop_index("ix_statutory_dues_due_date", table_name="statutory_dues")
    op.drop_index("ix_statutory_dues_entity_id", table_name="statutory_dues")
    op.drop_table("statutory_dues")
