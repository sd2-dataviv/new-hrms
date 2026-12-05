"""WorkflowHub platform SSO

Adds the two things SSO needs and nothing else:

* `employees.platform_user_id` — the central auth service's `sub`, so a person
  stays linked to their row across an email change.
* `platform_sessions` — the opaque browser session issued by the handshake.

Schema-only, no backfill, and that is deliberate: existing employees are linked
LAZILY, by email match on their first SSO sign-in (see
platform_identity.resolve_employee). A backfill here would need to guess which
platform account owns which row, and guessing wrong links one person's payroll
to another's login.

`platform_user_id` is nullable for the same reason — every pre-SSO row starts
unlinked and keeps working exactly as before, which is what makes this
migration safe to run against a live deployment.

Revision ID: e0f1a2b3c4d5
Revises: d9e0f1a2b3c4
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e0f1a2b3c4d5'
down_revision: Union[str, None] = 'd9e0f1a2b3c4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "employees",
        sa.Column("platform_user_id", sa.String(length=64), nullable=True),
    )
    # Unique so two platform accounts can never claim one employee, but
    # nullable — Postgres allows any number of NULLs in a unique index, which
    # is exactly what "not linked yet" needs.
    op.create_index(
        "ix_employees_platform_user_id",
        "employees",
        ["platform_user_id"],
        unique=True,
    )

    op.create_table(
        "platform_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        # sha256 hex of the cookie value. The raw value is never stored, and
        # neither is the platform JWT it was exchanged for.
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("platform_user_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("revalidate_after", sa.DateTime(), nullable=False),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=400), nullable=True),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_platform_sessions_id", "platform_sessions", ["id"])
    op.create_index("ix_platform_sessions_employee_id", "platform_sessions", ["employee_id"])
    op.create_index("ix_platform_sessions_token_hash", "platform_sessions", ["token_hash"], unique=True)
    op.create_index("ix_platform_sessions_platform_user_id", "platform_sessions", ["platform_user_id"])
    op.create_index("ix_platform_sessions_expires_at", "platform_sessions", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_platform_sessions_expires_at", table_name="platform_sessions")
    op.drop_index("ix_platform_sessions_platform_user_id", table_name="platform_sessions")
    op.drop_index("ix_platform_sessions_token_hash", table_name="platform_sessions")
    op.drop_index("ix_platform_sessions_employee_id", table_name="platform_sessions")
    op.drop_index("ix_platform_sessions_id", table_name="platform_sessions")
    op.drop_table("platform_sessions")

    op.drop_index("ix_employees_platform_user_id", table_name="employees")
    op.drop_column("employees", "platform_user_id")
