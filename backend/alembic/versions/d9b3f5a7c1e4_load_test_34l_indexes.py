"""Indexes from the 34 L load test (5,000 people in India, UAE and KSA)

  payroll_records (year, month)   a month for everyone: bank files (NEFT, WPS SIF, Mudad), statutory files,
                                  the journal and the payroll lists; a year of payroll is ~60k rows

Plain CREATE INDEX (inside Alembic's transaction): seconds at this size; it locks writes to the table while
it is built, so run the upgrade outside a payroll run.

Revision ID: d9b3f5a7c1e4
Revises: b4d2e6f8a1c3
"""
from alembic import op

revision = "d9b3f5a7c1e4"
down_revision = "b4d2e6f8a1c3"
branch_labels = None
depends_on = None

INDEXES = (
    ("ix_payroll_records_year_month", "payroll_records", ["year", "month"]),
)


def upgrade() -> None:
    for name, table, cols in INDEXES:
        op.create_index(name, table, cols, if_not_exists=True)


def downgrade() -> None:
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table, if_exists=True)
