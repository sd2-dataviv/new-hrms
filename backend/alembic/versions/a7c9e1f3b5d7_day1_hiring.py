"""Phase 11 D: Day-1 hiring. Employee code series per entity, leave_requests.decision_note,
and joining dates that were only the record's creation time are cleared.

employees.join_date used to default to the moment the row was created, so for most
people it is not their real joining day. Payroll now pays nothing before the joining
day; trusting those dates would cut pay for anyone created mid-month. A date that HR
typed (the form, the import sheet, the API) is always saved at midnight, so a time of
day other than 00:00:00 means "set by the default": those are cleared (blank = no pro
rata; HR can enter the real day on the Employees page).

Revision ID: a7c9e1f3b5d7
Revises: d4e6f8a0b2c5
"""
import sqlalchemy as sa
from alembic import op

revision = "a7c9e1f3b5d7"
down_revision = "d4e6f8a0b2c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "employee_code_series",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("legal_entities.id", ondelete="CASCADE"),
                  nullable=False, unique=True),
        sa.Column("prefix", sa.String(12), nullable=False),
        sa.Column("with_year", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("digits", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("next_seq", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_employee_code_series_id", "employee_code_series", ["id"])
    op.add_column("leave_requests", sa.Column("decision_note", sa.String(500), nullable=True))
    # the default-made joining dates (not midnight) -> blank
    op.execute("UPDATE employees SET join_date = NULL "
               "WHERE join_date IS NOT NULL AND CAST(join_date AS time) <> TIME '00:00:00'")


def downgrade() -> None:
    # cleared joining dates are not restored (they were creation times, not joining days)
    op.drop_column("leave_requests", "decision_note")
    op.drop_index("ix_employee_code_series_id", table_name="employee_code_series")
    op.drop_table("employee_code_series")
