"""Roadmap 18: two-step sign-in choices, official accounts and verified email.

employees.email_verified_at / phone_verified_at   when a right one-time code proved the address
account_security.code_mfa_at / mfa_default        2-step by a code to the email and phone; the method asked first
login_codes.email_to / email_hash                 a code to the email as well (its own code), all channels at once

The new settings (allowed email domains, "HR must use the authenticator", codes to all channels
or the first) live in app_settings ("signin_security", "otp_settings"): no table.
Nobody is marked verified here: existing people are verified by their first right code.

Revision ID: b4d6f8a0c2e5
Revises: a3c5e7f9b1d4
"""
import sqlalchemy as sa
from alembic import op

revision = "b4d6f8a0c2e5"
down_revision = "a3c5e7f9b1d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("email_verified_at", sa.DateTime(), nullable=True))
    op.add_column("employees", sa.Column("phone_verified_at", sa.DateTime(), nullable=True))
    op.add_column("account_security", sa.Column("code_mfa_at", sa.DateTime(), nullable=True))
    op.add_column("account_security", sa.Column("mfa_default", sa.String(10), nullable=True))
    op.add_column("login_codes", sa.Column("email_to", sa.String(120), nullable=True))
    op.add_column("login_codes", sa.Column("email_hash", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("login_codes", "email_hash")
    op.drop_column("login_codes", "email_to")
    op.drop_column("account_security", "mfa_default")
    op.drop_column("account_security", "code_mfa_at")
    op.drop_column("employees", "phone_verified_at")
    op.drop_column("employees", "email_verified_at")
