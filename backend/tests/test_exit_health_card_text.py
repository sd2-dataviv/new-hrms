"""The exit clearance step "Health card kept or destroyed" says kept (with the date cover ends) or destroyed as soon as
the exit's checklist is made, not only after HR sets the last day again.

    pytest tests/test_exit_health_card_text.py -v
"""
from datetime import date, timedelta

import pytest

from app.services import exit_playbooks, exits
from test_offboarding_69 import quiet, team  # noqa: F401  (quiet: autouse fixture)
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


@pytest.fixture(autouse=True)
def as_the_app(db):
    """As on a running site: no autoflush, and an earlier exit made the templates, so nothing commits meanwhile."""
    db.autoflush = False
    other = make_employee(db, "Earlier Leaver")
    exits.start_by_hr(db, make_employee(db, "Hr Two", role="admin"), other, "other", "Earlier exit",
                      TODAY + timedelta(days=30))


def card(case) -> str:
    return next(t.help for t in case.journey.tasks if t.title == exits.HEALTH_CARD_STEP)


@pytest.mark.parametrize("kind, months", [("redundancy", 3), ("retirement", 6)])
def test_an_exit_hr_starts_says_kept_with_the_cover_end_at_once(db, kind, months):
    t = team(db)
    last = TODAY + timedelta(days=20)
    t.ravi.date_of_birth = last.replace(year=last.year - 65)
    db.commit()
    c = exits.start_by_hr(db, t.hr, t.ravi, kind, "Role closed", last)
    end = exit_playbooks._add_months(last, months)
    assert card(c) == f"Kept: health cover runs to {end:%d %B %Y}."


def test_an_approved_resignation_says_destroyed_at_once(db):
    t = team(db)
    c = exits.resign(db, t.ravi, None, "Moving to another city", None)
    exits.approve(db, c, t.hr, TODAY + timedelta(days=40), "waived", None)
    assert card(c) == "Destroyed: health cover ends on the last day."


def test_a_new_last_day_moves_the_cover_end(db):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", "Role closed", TODAY + timedelta(days=20))
    later = TODAY + timedelta(days=50)
    exits.change_last_day(db, c, t.hr, later, None)
    assert card(c) == f"Kept: health cover runs to {exit_playbooks._add_months(later, 3):%d %B %Y}."
