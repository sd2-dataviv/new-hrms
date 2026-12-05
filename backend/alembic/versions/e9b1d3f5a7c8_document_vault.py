"""Phase 14 D: document vault (files, HR's check, versions and sharing on employee_id_documents) and
policy acknowledgements (versions on hr_policies, policy_acks)

Revision ID: e9b1d3f5a7c8
Revises: d7f9b1c3e5a6
"""
import sqlalchemy as sa
from alembic import op

revision = "e9b1d3f5a7c8"
down_revision = "d7f9b1c3e5a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    t = "employee_id_documents"
    op.add_column(t, sa.Column("status", sa.String(10), nullable=False, server_default="verified"))  # existing: HR's
    op.add_column(t, sa.Column("reject_reason", sa.String(300), nullable=True))
    op.add_column(t, sa.Column("verified_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True))
    op.add_column(t, sa.Column("verified_at", sa.DateTime(), nullable=True))
    op.add_column(t, sa.Column("source", sa.String(12), nullable=False, server_default="hr"))
    op.add_column(t, sa.Column("file_stored", sa.String(120), nullable=True))
    op.add_column(t, sa.Column("file_name", sa.String(120), nullable=True))
    op.add_column(t, sa.Column("file_type", sa.String(40), nullable=True))
    op.add_column(t, sa.Column("file_size", sa.Integer(), nullable=True))
    op.add_column(t, sa.Column("superseded", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column(t, sa.Column("shared_with", sa.JSON(), nullable=True))
    op.create_index("ix_employee_id_documents_status", t, ["status"])

    p = "hr_policies"
    op.add_column(p, sa.Column("version", sa.Integer(), nullable=False, server_default="0"))
    op.add_column(p, sa.Column("require_ack", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column(p, sa.Column("audience", sa.JSON(), nullable=True))
    op.add_column(p, sa.Column("published_at", sa.DateTime(), nullable=True))
    op.add_column(p, sa.Column("published_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True))
    op.add_column(p, sa.Column("file_stored", sa.String(120), nullable=True))
    op.add_column(p, sa.Column("file_name", sa.String(120), nullable=True))
    op.add_column(p, sa.Column("last_reminded_at", sa.DateTime(), nullable=True))
    op.create_table(
        "policy_acks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("policy_id", sa.Integer(), sa.ForeignKey("hr_policies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("ip", sa.String(64), nullable=True),
        sa.Column("device", sa.String(200), nullable=True),
        sa.UniqueConstraint("policy_id", "version", "employee_id", name="uq_policy_ack"),
    )
    op.create_index("ix_policy_acks_policy_id", "policy_acks", ["policy_id"])
    op.create_index("ix_policy_acks_employee_id", "policy_acks", ["employee_id"])


def downgrade() -> None:
    op.drop_table("policy_acks")
    for c in ("last_reminded_at", "file_name", "file_stored", "published_by", "published_at", "audience", "require_ack",
              "version"):
        op.drop_column("hr_policies", c)
    op.drop_index("ix_employee_id_documents_status", table_name="employee_id_documents")
    for c in ("shared_with", "superseded", "file_size", "file_type", "file_name", "file_stored", "source", "verified_at",
              "verified_by", "reject_reason", "status"):
        op.drop_column("employee_id_documents", c)
