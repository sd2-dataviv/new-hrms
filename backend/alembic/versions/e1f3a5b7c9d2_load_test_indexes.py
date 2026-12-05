"""Indexes found by the go-live load test (Stage 2: 5,000 people, 6 months, ~700k attendance days)

  attendance_logs (date)                every "one day / one week / one month for everyone" read: the attendance
                                        day view, the dashboards, TimeGuard, the report builder, the payroll run
  attendance_logs (employee_id, date)   one person's day or month (punches, payroll, monthly report, statuses)
  leave_requests (employee_id, status)  approved leave of a person / a team (every status read), pending lists
  overtime_approvals (employee_id, date)  the approved overtime of a person / many people over a period
  employees (reporting_manager_id)      a manager's team (Inbox, team pages, timesheets, approvals)

Plain CREATE INDEX (inside Alembic's transaction): on a database the size of the load test each takes
seconds; it locks writes to that table while it is built, so run the upgrade outside working hours.

Revision ID: e1f3a5b7c9d2
Revises: d0e2f4a6b8c1
"""
from alembic import op

revision = "e1f3a5b7c9d2"
down_revision = "d0e2f4a6b8c1"
branch_labels = None
depends_on = None

INDEXES = (
    ("ix_attendance_logs_date", "attendance_logs", ["date"]),
    ("ix_attendance_logs_employee_date", "attendance_logs", ["employee_id", "date"]),
    ("ix_leave_requests_employee_status", "leave_requests", ["employee_id", "status"]),
    ("ix_overtime_approvals_employee_date", "overtime_approvals", ["employee_id", "date"]),
    ("ix_employees_reporting_manager_id", "employees", ["reporting_manager_id"]),
)


def upgrade() -> None:
    for name, table, cols in INDEXES:
        op.create_index(name, table, cols, if_not_exists=True)


def downgrade() -> None:
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table, if_exists=True)
