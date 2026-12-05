"""Roadmap 20: system root (super user) and "set your password" links.

system_users                      the installation's root accounts (not employees)
password_links                    "set your password" links (hash only, 2 days, once)
employees.password_pending_at     invited, no password yet: can't sign in until it is set
audit_logs.system_user_id         an action done by a system root

Revision ID: c5e7a9b1d3f6
Revises: b4d6f8a0c2e5
"""
import sqlalchemy as sa
from alembic import op

revision = "c5e7a9b1d3f6"
down_revision = "b4d6f8a0c2e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "system_users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(120), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("password_pending_at", sa.DateTime(), nullable=True),
        sa.Column("mfa_secret", sa.Text(), nullable=True),
        sa.Column("mfa_last_step", sa.Integer(), nullable=True),
        sa.Column("code_hash", sa.String(64), nullable=True),
        sa.Column("code_expires_at", sa.DateTime(), nullable=True),
        sa.Column("code_sent_at", sa.DateTime(), nullable=True),
        sa.Column("code_tries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(), nullable=True),
        sa.Column("last_login_at", sa.DateTime(), nullable=True),
        sa.Column("last_login_ip", sa.String(45), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("system_users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_system_users_id", "system_users", ["id"])
    op.create_index("ix_system_users_email", "system_users", ["email"], unique=True)
    op.create_table(
        "password_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("subject", sa.String(10), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("purpose", sa.String(10), nullable=False),
        sa.Column("sent_to", sa.String(120), nullable=True),
        sa.Column("emailed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("base_url", sa.String(200), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.Column("created_by_system", sa.Integer(), sa.ForeignKey("system_users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by_employee", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_password_links_id", "password_links", ["id"])
    op.create_index("ix_password_links_subject_id", "password_links", ["subject_id"])
    op.create_index("ix_password_links_created_at", "password_links", ["created_at"])
    op.add_column("employees", sa.Column("password_pending_at", sa.DateTime(), nullable=True))
    op.add_column("audit_logs", sa.Column("system_user_id", sa.Integer(),
                                          sa.ForeignKey("system_users.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_audit_logs_system_user_id", "audit_logs", ["system_user_id"])


def downgrade() -> None:
    op.drop_index("ix_audit_logs_system_user_id", "audit_logs")
    op.drop_column("audit_logs", "system_user_id")
    op.drop_column("employees", "password_pending_at")
    op.drop_table("password_links")
    op.drop_table("system_users")
