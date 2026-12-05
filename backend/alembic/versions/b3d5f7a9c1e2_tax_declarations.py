"""Phase 14 E: India income tax declarations (tax_declarations, tax_proofs)

Revision ID: b3d5f7a9c1e2
Revises: a9c1e3f5b7d9
"""
import sqlalchemy as sa
from alembic import op

revision = "b3d5f7a9c1e2"
down_revision = "a9c1e3f5b7d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tax_declarations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fy", sa.String(7), nullable=False),
        sa.Column("regime", sa.String(3), nullable=False, server_default="new"),
        sa.Column("regime_unlocked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("items", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("senior_self", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("senior_parents", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("rent", sa.JSON(), nullable=True),
        sa.Column("prev_employer", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("employee_id", "fy", name="uq_tax_declaration"),
    )
    op.create_index("ix_tax_declarations_employee_id", "tax_declarations", ["employee_id"])
    op.create_table(
        "tax_proofs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("declaration_id", sa.Integer(), sa.ForeignKey("tax_declarations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item", sa.String(20), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("accepted_amount", sa.Float(), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("reviewed_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("stored", sa.String(120), nullable=False),
        sa.Column("name", sa.String(120), nullable=True),
        sa.Column("content_type", sa.String(40), nullable=True),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_tax_proofs_declaration_id", "tax_proofs", ["declaration_id"])


def downgrade() -> None:
    op.drop_table("tax_proofs")
    op.drop_table("tax_declarations")
