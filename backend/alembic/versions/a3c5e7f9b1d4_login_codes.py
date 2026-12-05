"""OTP sign-in and "Forgot password" (roadmap §17): login_codes, one row per one-time code
asked for (hashed code, who it may sign in, where it went, tries, expiry, use). The settings live
in app_settings ("otp_settings"), no table.

Revision ID: a3c5e7f9b1d4
Revises: e1f3a5b7c9d2
"""
import sqlalchemy as sa
from alembic import op

revision = "a3c5e7f9b1d4"
down_revision = "e1f3a5b7c9d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "login_codes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("purpose", sa.String(10), nullable=False),
        sa.Column("login_key", sa.String(120), nullable=False),
        sa.Column("employee_ids", sa.String(400), nullable=False, server_default=""),
        sa.Column("target", sa.String(120), nullable=True),
        sa.Column("channel", sa.String(10), nullable=True),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("tries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_login_codes_created_at", "login_codes", ["created_at"])
    op.create_index("ix_login_codes_key_created", "login_codes", ["login_key", "created_at"])
    op.create_index("ix_login_codes_ip_created", "login_codes", ["ip_address", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_login_codes_ip_created", table_name="login_codes")
    op.drop_index("ix_login_codes_key_created", table_name="login_codes")
    op.drop_index("ix_login_codes_created_at", table_name="login_codes")
    op.drop_table("login_codes")
