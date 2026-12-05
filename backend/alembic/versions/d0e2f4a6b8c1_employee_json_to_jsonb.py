"""employees.address / emergency_contact: JSON → JSONB on PostgreSQL

Plain JSON has no equality operator, so any SELECT DISTINCT over employees (the payroll run's "people who
left during the month") failed on PostgreSQL once these Phase 14 F columns existed. `custom` (Phase 10 B)
is already JSONB for the same reason. SQLite (tests) is unaffected.

Revision ID: d0e2f4a6b8c1
Revises: c8d0e2f4a6b7
"""
from alembic import op

revision = "d0e2f4a6b8c1"
down_revision = "c8d0e2f4a6b7"
branch_labels = None
depends_on = None

COLUMNS = ("address", "emergency_contact")


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for col in COLUMNS:
        op.execute(f"ALTER TABLE employees ALTER COLUMN {col} TYPE JSONB USING {col}::jsonb")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for col in COLUMNS:
        op.execute(f"ALTER TABLE employees ALTER COLUMN {col} TYPE JSON USING {col}::json")
