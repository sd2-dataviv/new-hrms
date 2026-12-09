"""Pre-tester sweep after 42: the lists and lookups outside the three sweep areas.
Short leave whose day is over leaves every approval list; staff with no site get the default site's holidays.
"""
from datetime import date, datetime

import pytest

from app.models.holiday import Holiday
from app.models.location import Location
from app.routers import team
from app.services import expenses, wa_selfservice, workflow
from test_sweep42_time import ask
from test_timesheets import admin, alice, boss, clock, db, no_llm  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def _short_then_next_day(db, alice, clock):
    clock(datetime(2026, 11, 16, 9, 0))
    r = ask(db, alice, kind="short", start=date(2026, 11, 16), start_time="10:00", end_time="12:00")
    return r


def test_team_lists_drop_a_short_leave_whose_day_is_over(db, alice, boss, clock):
    r = _short_then_next_day(db, alice, clock)
    assert [x["id"] for x in team.team_pending_leaves(page=None, size=50, db=db, current_user=boss)["pending"]] == [r.id]
    assert team.team_summary(request=None, db=db, current_user=boss)["pending_leave_requests"] == 1
    clock(datetime(2026, 11, 17, 9, 0))
    assert team.team_pending_leaves(page=None, size=50, db=db, current_user=boss)["pending"] == []
    assert team.team_summary(request=None, db=db, current_user=boss)["pending_leave_requests"] == 0


def test_whatsapp_approvals_drop_a_short_leave_whose_day_is_over(db, alice, boss, clock):
    r = _short_then_next_day(db, alice, clock)
    assert [x.id for x in wa_selfservice._pending_for(db, boss)] == [r.id]
    clock(datetime(2026, 11, 17, 9, 0))
    assert wa_selfservice._pending_for(db, boss) == []


def test_reminders_skip_a_short_leave_whose_day_is_over(db, alice, clock):
    r = _short_then_next_day(db, alice, clock)
    assert ("leave", r.id) in [(k, i) for k, i, *_ in workflow._pending(db)]
    clock(datetime(2026, 11, 17, 9, 0))
    assert ("leave", r.id) not in [(k, i) for k, i, *_ in workflow._pending(db)]


def test_no_site_gets_the_default_sites_holidays_on_whatsapp_and_expenses(db, alice, clock):
    ho = db.query(Location).filter_by(is_default=True).one()
    db.add(Holiday(date=date(2026, 12, 15), name="Founders Day", location_id=ho.id))
    db.commit()
    assert alice.location_id is None
    out = wa_selfservice._f_holidays(db, alice, None, "en", "")
    assert "Founders Day" in str(out)
    assert expenses._holiday(db, alice, date(2026, 12, 15)) == "Founders Day"
