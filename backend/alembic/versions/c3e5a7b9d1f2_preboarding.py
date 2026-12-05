"""Phase 11 C: pre-boarding (records, files), offers.kind, journeys.candidate_id -> candidates

Revision ID: c3e5a7b9d1f2
Revises: e9f0a1b2c3d5
"""
import sqlalchemy as sa
from alembic import op

revision = "c3e5a7b9d1f2"
down_revision = "e9f0a1b2c3d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "preboardings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("candidate_id", sa.Integer(), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False,
                  unique=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("sections", sa.JSON(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.Column("consent_at", sa.DateTime(), nullable=True),
        sa.Column("bgv_status", sa.String(20), nullable=False, server_default="not_started"),
        sa.Column("bgv_note", sa.String(500), nullable=True),
        sa.Column("bgv_file", sa.String(200), nullable=True),
        sa.Column("bgv_override", sa.String(300), nullable=True),
        sa.Column("bgv_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("bgv_at", sa.DateTime(), nullable=True),
        sa.Column("ready_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_preboardings_id", "preboardings", ["id"])
    op.create_table(
        "candidate_files",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("candidate_id", sa.Integer(), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("slot", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("stored", sa.String(200), nullable=False),
        sa.Column("content_type", sa.String(40), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("check", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_candidate_files_id", "candidate_files", ["id"])
    op.create_index("ix_candidate_files_candidate_id", "candidate_files", ["candidate_id"])
    op.add_column("offers", sa.Column("kind", sa.String(20), nullable=False, server_default="offer"))
    if op.get_bind().dialect.name != "sqlite":
        op.create_foreign_key("fk_journeys_candidate_id", "journeys", "candidates", ["candidate_id"], ["id"],
                              ondelete="CASCADE")


def downgrade() -> None:
    if op.get_bind().dialect.name != "sqlite":
        op.drop_constraint("fk_journeys_candidate_id", "journeys", type_="foreignkey")
    op.drop_column("offers", "kind")
    op.drop_table("candidate_files")
    op.drop_table("preboardings")
    op.execute("DELETE FROM app_settings WHERE key = 'preboarding'")
