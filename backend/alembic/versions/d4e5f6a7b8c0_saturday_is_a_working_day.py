"""Saturday is a working day

Only Sunday is the weekly off now (WEEKEND_DAYS). Punches recorded on a Saturday
were stored with is_weekend=true, and payroll and analytics read that flag, so
those rows are re-derived: is_weekend, is_late, is_half_day and overtime_minutes.
No other data is touched.

Revision ID: d4e5f6a7b8c0
Revises: c3d4e5f6a7b9
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.services.attendance_punch import attendance_flags

revision: str = 'd4e5f6a7b8c0'
down_revision: Union[str, None] = 'c3d4e5f6a7b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None

logs = sa.table(
    "attendance_logs",
    sa.column("id", sa.Integer), sa.column("date", sa.Date),
    sa.column("login_time", sa.DateTime), sa.column("logout_time", sa.DateTime),
    sa.column("active_minutes", sa.Integer), sa.column("is_holiday", sa.Boolean),
    sa.column("is_weekend", sa.Boolean), sa.column("is_late", sa.Boolean),
    sa.column("is_half_day", sa.Boolean), sa.column("overtime_minutes", sa.Integer),
)


def _rows_on_saturdays(bind, is_weekend: bool):
    rows = bind.execute(sa.select(logs).where(logs.c.is_weekend.is_(is_weekend))).mappings().all()
    return [r for r in rows if r["date"].weekday() == 5]


def upgrade() -> None:
    bind = op.get_bind()
    for row in _rows_on_saturdays(bind, True):
        is_late, is_half_day, overtime, is_weekend = attendance_flags(
            row["date"], row["login_time"], row["logout_time"], row["active_minutes"], bool(row["is_holiday"])
        )
        bind.execute(logs.update().where(logs.c.id == row["id"]).values(
            is_weekend=is_weekend, is_late=is_late, is_half_day=is_half_day, overtime_minutes=overtime,
        ))


def downgrade() -> None:
    bind = op.get_bind()
    for row in _rows_on_saturdays(bind, False):
        bind.execute(logs.update().where(logs.c.id == row["id"]).values(
            is_weekend=True, is_late=False, is_half_day=False,
        ))
