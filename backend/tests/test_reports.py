"""Phase 5 C: scheduled timesheet reports (Excel) and broadcasts to a site.
On test_timesheets' fixtures (clock at 18 Nov 2026, Wednesday).

    pytest tests/test_reports.py -v
"""
from datetime import date, datetime, time
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.models.location import Location
from app.models.notification import Notification
from app.models.report import ReportRun, ReportSchedule
from app.services import alert_service, notification_service, timesheet_report
from test_timesheets import admin, alice, bob, boss, clock, day_log, db, no_llm  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def test_each_frequency_covers_the_right_days():
    wed = date(2026, 11, 18)
    assert timesheet_report.period_for("daily", wed) == (date(2026, 11, 17), date(2026, 11, 17))
    assert timesheet_report.period_for("weekly", date(2026, 11, 16)) == (date(2026, 11, 9), date(2026, 11, 15))
    assert timesheet_report.period_for("monthly", date(2026, 12, 1)) == (date(2026, 11, 1), date(2026, 11, 30))
    assert timesheet_report.period_for("monthly", date(2026, 1, 1)) == (date(2025, 12, 1), date(2025, 12, 31))


@pytest.mark.parametrize("freq, when, due", [
    ("daily", datetime(2026, 11, 18, 8, 5), True),
    ("daily", datetime(2026, 11, 18, 7, 55), False),          # before its time
    ("weekly", datetime(2026, 11, 18, 9, 0), False),          # Wednesday
    ("weekly", datetime(2026, 11, 16, 9, 0), True),           # Monday
    ("monthly", datetime(2026, 11, 2, 9, 0), False),
    ("monthly", datetime(2026, 12, 1, 9, 0), True),
])
def test_a_schedule_is_due_at_its_time_on_its_day(freq, when, due):
    s = ReportSchedule(name="x", frequency=freq, send_time=time(8, 0), recipients=[], is_active=True)
    assert timesheet_report.is_due(s, when) is due
    s.last_run_on = when.date()
    assert timesheet_report.is_due(s, when) is False          # once a day at most


def test_the_report_has_summary_daily_and_exceptions(db, alice, bob):
    day_log(db, alice, date(2026, 11, 16), login="10:45", logout="19:30")   # late
    day_log(db, alice, date(2026, 11, 17), login="10:00")                    # no check-out
    day_log(db, bob, date(2026, 11, 16), login="10:00", logout="19:00")
    people, label = timesheet_report.scope_people(db, "all", None, None)
    wb = load_workbook(BytesIO(timesheet_report.build(db, people, date(2026, 11, 16), date(2026, 11, 17), label)))
    assert wb.sheetnames == ["Summary", "Daily", "Exceptions"]
    rows = {r[0]: r for r in wb["Summary"].iter_rows(min_row=4, values_only=True)}
    assert rows["Alice"][3:9] == (1, 1, 0, 0, 0, 8.75)         # present 1, late 1, half 0, absent 0, leave 0, 8.75 h
    daily = [r for r in wb["Daily"].iter_rows(min_row=2, values_only=True) if r[0] == "Alice"]
    assert [(r[1], r[3], r[4], r[5]) for r in daily] == [("2026-11-16", "late", "10:45", "19:30"),
                                                          ("2026-11-17", "present", "10:00", None)]
    assert any(r[3] == "Missing check-out" for r in wb["Exceptions"].iter_rows(min_row=2, values_only=True))


def test_scopes_pick_the_right_people(db, alice, bob):
    pune = Location(name="Pune", timezone="Asia/Kolkata", is_active=True)
    db.add(pune)
    db.commit()
    bob.location_id, alice.department = pune.id, "Sales"
    db.commit()
    names = lambda *a: [e.name for e in timesheet_report.scope_people(db, *a)[0]]  # noqa: E731
    assert names("location", pune.id, None) == ["Bob"]
    head = db.query(Location).filter_by(is_default=True).one()
    assert "Bob" not in names("location", head.id, None) and "Alice" in names("location", head.id, None)
    assert names("department", None, "Sales") == ["Alice"]
    with pytest.raises(ValueError):
        timesheet_report.scope_people(db, "agency", None, None)


def ours(db):
    """Reports go only to employees or the company's own domains (2026-12-08); these are ours here."""
    from app.services import login_security
    login_security.save_policy(db, {"allowed_domains": ["company.com", "x.com"]})


def test_a_run_without_smtp_is_kept_to_download(db, alice, monkeypatch):
    ours(db)
    monkeypatch.setattr(timesheet_report.settings, "SMTP_USER", "")
    r = timesheet_report.run(db, name="Daily HQ", start=date(2026, 11, 17), end=date(2026, 11, 17),
                             recipients=["hr@company.com"])
    assert r.status == "not_emailed" and "SMTP" in r.error and r.size == len(r.content) > 1000
    assert r.filename == "Daily_HQ_2026-11-17.xlsx"


def test_a_run_is_emailed_with_the_file_attached(db, alice, monkeypatch):
    ours(db)
    monkeypatch.setattr(timesheet_report.settings, "SMTP_USER", "hrms@company.com")
    monkeypatch.setattr(timesheet_report.settings, "SMTP_PASSWORD", "x")
    sent = []
    monkeypatch.setattr(alert_service, "_send_email",
                        lambda to, subject, body, attachments=None: sent.append((to, subject, attachments)) or True)
    s = ReportSchedule(name="Weekly", frequency="weekly", send_time=time(8), recipients=["a@x.com", "b@x.com"])
    db.add(s)
    db.commit()
    r = timesheet_report.run(db, name=s.name, start=date(2026, 11, 9), end=date(2026, 11, 15),
                             recipients=s.recipients, schedule=s)
    assert r.status == "emailed" and r.error is None and [t for t, _, _ in sent] == ["a@x.com", "b@x.com"]
    filename, data, mime = sent[0][2][0]
    assert filename.endswith(".xlsx") and data[:2] == b"PK" and "spreadsheetml" in mime
    assert "09 Nov - 15 Nov 2026" in sent[0][1]
    assert s.last_run_on == date(2026, 11, 18)


def test_due_schedules_run_once(db, alice, monkeypatch):
    monkeypatch.setattr(timesheet_report.settings, "SMTP_USER", "")
    db.add_all([ReportSchedule(name="Daily", frequency="daily", send_time=time(8), recipients=[], is_active=True),
                ReportSchedule(name="Weekly", frequency="weekly", send_time=time(8), recipients=[], is_active=True)])
    db.commit()
    assert timesheet_report.run_due(db) == 1                   # Wednesday 12:00: only the daily one
    assert timesheet_report.run_due(db) == 0                   # not twice the same day
    assert db.query(ReportRun).one().name == "Daily"


def test_a_broadcast_can_go_to_one_site(db, admin, alice, bob):
    pune = Location(name="Pune", timezone="Asia/Kolkata", is_active=True)
    db.add(pune)
    db.commit()
    bob.location_id = pune.id
    db.commit()
    assert notification_service.broadcast(db, "Pune office closed Friday", location_id=pune.id) == 1
    assert db.query(Notification).one().employee_id == bob.id
    head = db.query(Location).filter_by(is_default=True).one()
    assert notification_service.broadcast(db, "HQ drill", location_id=head.id) == 3   # admin, boss, alice
