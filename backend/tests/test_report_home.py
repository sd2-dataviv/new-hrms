"""Roadmap 35 A: the reports library, favourites, dashboard pins and people on a schedule."""
from datetime import datetime

import pytest
from fastapi import HTTPException

import app.models.report_builder  # noqa: F401
from app.models.notification import Notification
from app.models.report_builder import ReportBuilderRun
from app.services import report_builder as rb
from app.services import report_home as home

from test_punches import db, make_employee  # noqa: F401  (fixtures)
from test_report_builder import TODAY, errors_of, mail, sample  # noqa: F401

pytestmark = pytest.mark.unit


def test_the_library_lists_everything_with_categories(db):
    s = sample(db)
    lib = home.library_view(db, s.hr)
    keys = {e["key"] for e in lib["entries"]}
    assert {"template:headcount", "builtin:salary_variance", "builtin:payroll_statement"} <= keys
    assert "Payroll checks" in lib["categories"] and "People" in lib["categories"]
    for e in lib["entries"]:
        assert e["name"] and e["category"] and e["kind"] in ("template", "link", "builtin"), e
        if e["kind"] == "template":
            rb.validate(e["definition"])                       # every ready-made definition is valid
    with pytest.raises(HTTPException) as exc:
        home.library_view(db, s.boss)
    assert exc.value.status_code == 403


def test_favourites(db):
    s = sample(db)
    assert home.add_favourite(db, s.hr, "builtin:bank_vs_net") == {"builtin:bank_vs_net"}
    home.add_favourite(db, s.hr, "builtin:bank_vs_net")         # twice is once
    r = rb.create_report(db, s.hr, name="Heads", definition=rb.TEMPLATE_BY_KEY["headcount"]["definition"])
    home.add_favourite(db, s.hr, f"report:{r.id}")
    lib = home.library_view(db, s.hr)
    assert next(e for e in lib["entries"] if e["key"] == "builtin:bank_vs_net")["favourite"]
    assert set(lib["favourites"]) == {"builtin:bank_vs_net", f"report:{r.id}"}
    with pytest.raises(HTTPException):
        home.add_favourite(db, s.hr, "builtin:nope")
    with pytest.raises(HTTPException):
        home.add_favourite(db, s.boss, f"report:{r.id}")         # not shared with him
    assert home.remove_favourite(db, s.hr, "builtin:bank_vs_net") == {f"report:{r.id}"}


def test_pins_run_as_the_viewer(db):
    s = sample(db)
    d = {**rb.TEMPLATE_BY_KEY["headcount"]["definition"],
         "chart": {"type": "bar", "x": "department", "y": ["count"]}}
    r = rb.create_report(db, s.hr, name="Heads", definition=d)
    home.pin(db, s.hr, r)
    home.pin(db, s.hr, r)
    pins = home.pins_view(db, s.hr, today=TODAY)
    assert len(pins) == 1 and pins[0]["chart"]["type"] == "bar" and pins[0]["result"]["rows"]
    assert rb.report_view(db, r, s.hr)["pinned"] is True
    rb.share_report(db, s.hr, r, [s.boss.id], False)
    home.pin(db, s.boss, r)
    boss_rows = home.pins_view(db, s.boss, today=TODAY)[0]["result"]["total"]
    assert boss_rows <= pins[0]["result"]["total"]               # his team only
    home.unpin(db, s.hr, r.id)
    assert home.pins_view(db, s.hr, today=TODAY) == []


def test_people_on_a_schedule_get_it_run_as_them(db, mail):
    s = sample(db)
    r = rb.create_report(db, s.hr, name="Heads", definition=rb.TEMPLATE_BY_KEY["headcount"]["definition"])
    with pytest.raises(HTTPException) as exc:
        rb.schedule_report(db, s.hr, r, frequency="daily", at="08:00", recipient_ids=[s.boss.id])
    assert "Share the report" in errors_of(exc)["recipient_ids"]
    rb.share_report(db, s.hr, r, [s.boss.id], False)
    rb.schedule_report(db, s.hr, r, frequency="daily", at="08:00", recipient_ids=[s.boss.id],
                       now=datetime(2026, 11, 16, 7, 0))
    assert rb.report_view(db, r, s.hr)["schedule"]["people"] == [{"id": s.boss.id, "name": "Bala"}]
    rb.run_due(db, datetime(2026, 11, 16, 8, 5))
    mine = db.query(ReportBuilderRun).filter_by(report_id=r.id, run_by=s.boss.id).one()
    assert mine.content and mine.status == "ok"
    note = db.query(Notification).filter_by(employee_id=s.boss.id).one()
    assert note.title == "Report ready: Heads" and f"run={mine.id}" in note.link
    assert mail == []                                             # no e-mail addresses on it
