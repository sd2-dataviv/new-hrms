"""Phase 17 A: sign-in security. account_security (MFA secret, failed tries and lock, grace
start, password date), mfa_recovery_codes, trusted_devices, login_events; refresh_tokens gets
device, country, method, started_at and last_used_at for "Where you're signed in".

Revision ID: f2a4b6c8d0e1
Revises: e0f2a4b6c8d9
"""
import sqlalchemy as sa
from alembic import op

revision = "f2a4b6c8d0e1"
down_revision = "e0f2a4b6c8d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "account_security",
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("mfa_secret", sa.Text(), nullable=True),
        sa.Column("mfa_enabled_at", sa.DateTime(), nullable=True),
        sa.Column("mfa_pending_secret", sa.Text(), nullable=True),
        sa.Column("mfa_pending_at", sa.DateTime(), nullable=True),
        sa.Column("mfa_last_step", sa.Integer(), nullable=True),
        sa.Column("mfa_required_since", sa.DateTime(), nullable=True),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_failed_at", sa.DateTime(), nullable=True),
        sa.Column("locked_until", sa.DateTime(), nullable=True),
        sa.Column("password_changed_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "mfa_recovery_codes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_mfa_recovery_codes_employee_id", "mfa_recovery_codes", ["employee_id"])
    op.create_table(
        "trusted_devices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(80), nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_trusted_devices_employee_id", "trusted_devices", ["employee_id"])
    op.create_table(
        "login_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=True),
        sa.Column("login_id", sa.String(100), nullable=True),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reason", sa.String(40), nullable=True),
        sa.Column("method", sa.String(20), nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("device", sa.String(80), nullable=True),
        sa.Column("country", sa.String(2), nullable=True),
        sa.Column("unusual", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_login_events_employee_id", "login_events", ["employee_id"])
    op.create_index("ix_login_events_at", "login_events", ["at"])

    op.add_column("refresh_tokens", sa.Column("device", sa.String(80), nullable=True))
    op.add_column("refresh_tokens", sa.Column("country", sa.String(2), nullable=True))
    op.add_column("refresh_tokens", sa.Column("method", sa.String(20), nullable=True))
    op.add_column("refresh_tokens", sa.Column("started_at", sa.DateTime(), nullable=True))
    op.add_column("refresh_tokens", sa.Column("last_used_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    for col in ("last_used_at", "started_at", "method", "country", "device"):
        op.drop_column("refresh_tokens", col)
    op.drop_index("ix_login_events_at", table_name="login_events")
    op.drop_index("ix_login_events_employee_id", table_name="login_events")
    op.drop_table("login_events")
    op.drop_index("ix_trusted_devices_employee_id", table_name="trusted_devices")
    op.drop_table("trusted_devices")
    op.drop_index("ix_mfa_recovery_codes_employee_id", table_name="mfa_recovery_codes")
    op.drop_table("mfa_recovery_codes")
    op.drop_table("account_security")
