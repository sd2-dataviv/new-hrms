"""Phase 8 A: bulk registration and data import

- employees.employee_code (unique; sign in with it), employees.must_change_password.
- import_batches: each import, its refused rows, the one-time login sheet (sealed).

Revision ID: d2e3f4a5b6c8
Revises: c1d2e3f4a5b7
"""
import sqlalchemy as sa
from alembic import op

revision = "d2e3f4a5b6c8"
down_revision = "c1d2e3f4a5b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("employee_code", sa.String(30), nullable=True))
    op.create_index("ix_employees_employee_code", "employees", ["employee_code"], unique=True)
    op.add_column("employees", sa.Column("must_change_password", sa.Boolean(), nullable=False,
                                         server_default=sa.false()))
    op.create_table(
        "import_batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("file_name", sa.String(200), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="done"),
        sa.Column("mode", sa.String(20), nullable=True),
        sa.Column("created_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("errors", sa.JSON(), nullable=True),
        sa.Column("results", sa.JSON(), nullable=True),
        sa.Column("progress_done", sa.Integer(), nullable=True),
        sa.Column("progress_total", sa.Integer(), nullable=True),
        sa.Column("credentials", sa.Text(), nullable=True),
        sa.Column("credentials_downloaded_at", sa.DateTime(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_import_batches_id", "import_batches", ["id"])


def downgrade() -> None:
    op.drop_index("ix_import_batches_id", table_name="import_batches")
    op.drop_table("import_batches")
    op.drop_column("employees", "must_change_password")
    op.drop_index("ix_employees_employee_code", table_name="employees")
    op.drop_column("employees", "employee_code")
