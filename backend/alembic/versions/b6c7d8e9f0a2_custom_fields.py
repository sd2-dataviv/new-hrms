"""Phase 10 B: custom fields (definitions) and employees.custom (the values)

Revision ID: b6c7d8e9f0a2
Revises: a5b6c7d8e9f1
"""
import sqlalchemy as sa
from alembic import op

revision = "b6c7d8e9f0a2"
down_revision = "a5b6c7d8e9f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "custom_fields",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("entity", sa.String(20), nullable=False, server_default="employee"),
        sa.Column("key", sa.String(40), nullable=False),
        sa.Column("label", sa.String(80), nullable=False),
        sa.Column("type", sa.String(10), nullable=False),
        sa.Column("options", sa.JSON(), nullable=True),
        sa.Column("required", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("help", sa.String(200), nullable=True),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("show_in_list", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("employee_editable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("entity", "key", name="uq_custom_field_key"),
    )
    op.create_index("ix_custom_fields_id", "custom_fields", ["id"])
    # JSONB on Postgres: plain JSON has no "=" and breaks SELECT DISTINCT over employees
    from sqlalchemy.dialects.postgresql import JSONB
    op.add_column("employees", sa.Column("custom", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=True))


def downgrade() -> None:
    op.drop_column("employees", "custom")
    op.drop_index("ix_custom_fields_id", table_name="custom_fields")
    op.drop_table("custom_fields")
