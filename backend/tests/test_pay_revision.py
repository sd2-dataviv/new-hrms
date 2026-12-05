"""Phase 15 D: pay revision cycles: who is in one, ratings from a review cycle (15 B, tolerated when absent),
the merit matrix (rating x band position), the budget live, warnings, managers proposing for their team,
HR approving (one job change per changed line, applied from the cycle's date, letters), the one-time bonus
paid once with its month, the Excel worksheet and the Inbox.

    pytest tests/test_pay_revision.py -v
"""
import sys
import types
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import app.models.job  # noqa: F401  (the tables, until models/__init__ lists them)
import app.services
from app.models.attendance import AttendanceLog
from app.models.exit import ExitCase
from app.models.job import JobChange, PayGrade
from app.services import job_changes as jobs
from app.services import location_service, payroll_service
from app.services import pay_revision as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date(2026, 11, 10)


@pytest.fixture(autouse=True)
def november(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(jobs, "today", lambda: TODAY)
    monkeypatch.setattr(jobs, "_send", lambda db, emp, text: None)
    letters = []
    monkeypatch.setattr(jobs, "make_letter", lambda db, emp, jc, hr, request=None: letters.append((emp.id, jc.kind)) or None)
    return letters


@pytest.fixture
def rated(monkeypatch):
    """15 B's ratings, as its module will give them."""
    got = {}
    fake = types.SimpleNamespace(final_ratings=lambda db, cycle_id: dict(got),
                                 released_cycles=lambda db: [{"id": 7, "name": "FY26 reviews"}])
    monkeypatch.setitem(sys.modules, "app.services.performance", fake)
    monkeypatch.setattr(app.services, "performance", fake, raising=False)
    return got


def setup(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    g = PayGrade(name="G3", currency="INR", min_pay=24_000, mid_pay=30_000, max_pay=36_000)
    db.add(g)
    db.commit()
    low = make_employee(db, "Low", manager=boss)          # below the mid-point
    high = make_employee(db, "High", manager=boss)        # above it
    solo = make_employee(db, "Solo")                       # another team
    for e, pay in ((low, 27_000.0), (high, 33_000.0), (solo, 30_000.0)):
        e.monthly_salary, e.grade_id, e.department = pay, g.id, "Assembly"
    hr.monthly_salary, hr.department = 50_000.0, "HR"
    boss.monthly_salary, boss.department = 45_000.0, "Assembly"
    db.commit()
    return hr, boss, g, low, high, solo


def cycle(db, hr, **kw):
    data = {"name": "Annual increment 2027", "effective_date": "2026-11-01", "budget_kind": "percent",
            "budget_value": 5, "filters": {"departments": ["Assembly"]}, "review_cycle_id": 7, **kw}
    return svc.create(db, hr, data)


def line_of(rev, emp):
    return next(ln for ln in rev.lines if ln.employee_id == emp.id)


def test_who_is_in_a_cycle(db, rated):
    hr, boss, g, low, high, solo = setup(db)
    leaver = make_employee(db, "Leaver")
    piece = make_employee(db, "Piece")
    new = make_employee(db, "Newbie")
    for e in (leaver, piece, new):
        e.department, e.monthly_salary = "Assembly", 20_000.0
    piece.pay_basis = "piece"
    new.join_date = datetime(2026, 10, 20)
    db.add(ExitCase(employee_id=leaver.id, kind="resignation", status="approved"))
    db.commit()
    rev = cycle(db, hr, filters={"departments": ["Assembly"], "joined_before": "2026-10-01"})
    assert {ln.employee.name for ln in rev.lines} == {"Boss", "Low", "High", "Solo"}       # not HR (dept), notice, piece, new
    rev = cycle(db, hr, filters={"departments": ["Assembly"]}, exclude_notice=False)
    assert "Leaver" in {ln.employee.name for ln in rev.lines}


def test_merit_matrix_from_rating_and_band_position(db, rated):
    hr, boss, g, low, high, solo = setup(db)
    rated.update({low.id: 4, high.id: 4, solo.id: 3})
    rev = cycle(db, hr)
    lo, hi, so, bo = line_of(rev, low), line_of(rev, high), line_of(rev, solo), line_of(rev, boss)
    assert (lo.compa_ratio, hi.compa_ratio, so.compa_ratio) == (0.9, 1.1, 1.0)
    assert (lo.suggested_pct, hi.suggested_pct, so.suggested_pct) == (10.0, 8.0, 4.0)     # 4 below / 4 above / 3 at mid
    assert bo.rating is None and bo.suggested_pct is None
    v = svc.revision_view(db, rev, hr)
    assert any(w["code"] == "no_rating" for w in next(x for x in v["lines"] if x["employee"]["id"] == boss.id)["warnings"])
    m = {**svc.clean_matrix(None), "4": {"below_mid": 11, "at_or_above_mid": 9}}
    svc.update(db, hr, rev, {"matrix": m})                                                # editable
    assert (line_of(rev, low).suggested_pct, line_of(rev, high).suggested_pct) == (11.0, 9.0)
    with pytest.raises(HTTPException) as e:
        svc.update(db, hr, rev, {"matrix": {"3": {"below_mid": 500}}})
    assert e.value.detail[0]["loc"][-1] == "matrix.3.below_mid"


def test_ratings_missing_are_tolerated(db, monkeypatch):
    hr, boss, g, low, high, solo = setup(db)
    monkeypatch.setitem(sys.modules, "app.services.performance", None)                   # 15 B not there
    monkeypatch.delattr(app.services, "performance", raising=False)
    assert svc.ratings(db, 7) == {} and svc.released_cycles(db) == []
    rev = cycle(db, hr)
    assert all(ln.rating is None for ln in rev.lines)


def test_budget_and_warnings_live(db, rated):
    hr, boss, g, low, high, solo = setup(db)
    rated.update({low.id: 4, high.id: 4})
    rev = cycle(db, hr, filters={"departments": ["Assembly"], "grade_ids": [g.id]})   # Low, High, Solo: 90,000 a month
    s = svc.revision_view(db, rev, hr)["summary"]
    assert (s["pay_now"], s["budget"], s["used"], s["over_budget"]) == (90_000, 4_500, 0, False)
    svc.open_(db, hr, rev)
    svc.set_line(db, boss, rev, line_of(rev, low), {"proposed_pct": 12})                 # above the 10 % guideline
    svc.set_line(db, boss, rev, line_of(rev, high), {"new_pay": 36_960})                 # 12 %, over the band's max
    ln = line_of(rev, low)
    assert (ln.new_pay, ln.proposed_by) == (30_240, boss.id)
    assert line_of(rev, high).proposed_pct == 12.0
    v = svc.revision_view(db, rev, hr)
    assert v["summary"]["used"] == 3_240 + 3_960 and v["summary"]["over_budget"] is True
    codes = {x["employee"]["name"]: {w["code"] for w in x["warnings"]} for x in v["lines"]}
    assert codes["Low"] == {"above_guideline", "over_budget"}
    assert codes["High"] == {"above_guideline", "outside_band", "over_budget"}
    mv = svc.revision_view(db, rev, boss)                                                 # the manager: their team only
    assert {x["employee"]["name"] for x in mv["lines"]} == {"Low", "High"} and mv["total"] is None
    assert mv["summary"]["budget"] == 3_000                                               # 5 % of their 60,000
    svc.update(db, hr, rev, {"budget_kind": "amount", "budget_value": 9_000})
    assert svc.revision_view(db, rev, hr)["summary"]["over_budget"] is False


def test_managers_propose_for_their_team_while_open(db, rated):
    hr, boss, g, low, high, solo = setup(db)
    rev = cycle(db, hr)
    with pytest.raises(HTTPException) as e:                              # still a draft
        svc.set_line(db, boss, rev, line_of(rev, low), {"proposed_pct": 5})
    assert e.value.status_code == 403
    svc.open_(db, hr, rev)
    with pytest.raises(HTTPException):
        svc.set_line(db, boss, rev, line_of(rev, solo), {"proposed_pct": 5})              # not their report
    with pytest.raises(HTTPException) as e:
        svc.set_line(db, boss, rev, line_of(rev, boss), {"proposed_pct": 50})             # their own
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        svc.set_line(db, boss, rev, line_of(rev, low), {"bonus": 2_000, "bonus_month": "2026-09"})
    assert e.value.detail[0]["loc"][-1] == "bonus_month"
    items = [i for i in jobs.inbox_items(db, boss) if i["kind"] == "pay_revision"]
    assert items and items[0]["link"] == f"/pay-revisions/{rev.id}" and "2 of 2" in items[0]["subtitle"]
    svc.set_line(db, boss, rev, line_of(rev, low), {"proposed_pct": 5})
    svc.to_review(db, hr, rev)
    with pytest.raises(HTTPException):
        svc.set_line(db, boss, rev, line_of(rev, high), {"proposed_pct": 5})              # HR's turn now
    svc.set_line(db, hr, rev, line_of(rev, high), {"proposed_pct": 3})
    assert [i["kind"] for i in jobs.inbox_items(db, hr) if i["kind"] == "pay_revision"] == ["pay_revision"]


def test_approving_makes_job_changes_applied_from_the_cycle_date(db, rated, november):
    hr, boss, g, low, high, solo = setup(db)
    g4 = PayGrade(name="G4", currency="INR", min_pay=30_000, mid_pay=38_000, max_pay=46_000)
    db.add(g4)
    db.commit()
    rev = cycle(db, hr)
    svc.open_(db, hr, rev)
    svc.set_line(db, boss, rev, line_of(rev, low), {"proposed_pct": 10})
    svc.set_line(db, boss, rev, line_of(rev, high), {"proposed_pct": 8, "new_grade_id": g4.id,
                                                     "new_designation": "Line Lead", "comment": "Leads line 2"})
    svc.set_line(db, hr, rev, line_of(rev, solo), {"bonus": 5_000, "bonus_month": "2026-11"})   # a bonus only
    with pytest.raises(HTTPException):
        svc.approve(db, hr, rev)                                         # review first
    svc.to_review(db, hr, rev)
    svc.approve(db, hr, rev)
    changes = db.query(JobChange).filter(JobChange.revision_id == rev.id).order_by(JobChange.employee_id).all()
    assert [(c.employee_id, c.kind, c.status, c.source, c.effective_date) for c in changes] == [
        (low.id, "pay_change", "applied", "revision", date(2026, 11, 1)),
        (high.id, "promotion", "applied", "revision", date(2026, 11, 1))]
    db.refresh(low)
    db.refresh(high)
    assert low.monthly_salary == 29_700 and (high.monthly_salary, high.grade_id, high.designation) == (35_640, g4.id, "Line Lead")
    assert sorted(november) == sorted([(low.id, "pay_change"), (high.id, "promotion")])         # letters, in bulk
    assert rev.status == "applied" and line_of(rev, low).job_change_id == changes[0].id
    assert "Leads line 2" in changes[1].reason


def test_a_later_cycle_date_waits_for_the_day(db, rated):
    hr, boss, g, low, high, solo = setup(db)
    rev = cycle(db, hr, effective_date="2027-01-01")
    svc.open_(db, hr, rev)
    svc.set_line(db, hr, rev, line_of(rev, low), {"proposed_pct": 6})
    svc.to_review(db, hr, rev)
    svc.approve(db, hr, rev)
    assert rev.status == "approved" and low.monthly_salary == 27_000
    out = jobs.run_daily(db, today=date(2027, 1, 1))
    db.refresh(low)
    db.refresh(rev)
    assert out["applied"] == 1 and out["revisions"] == 1 and low.monthly_salary == 28_620 and rev.status == "applied"


def test_hr_does_not_approve_a_cycle_with_their_own_raise(db, rated):
    hr, boss, g, low, high, solo = setup(db)
    rev = cycle(db, hr, filters={})
    svc.open_(db, hr, rev)
    hr2 = make_employee(db, "Hrtwo", role="admin")
    svc.set_line(db, hr2, rev, line_of(rev, hr), {"proposed_pct": 10})
    with pytest.raises(HTTPException):
        svc.set_line(db, hr, rev, line_of(rev, hr), {"proposed_pct": 20})                 # not their own line
    svc.to_review(db, hr, rev)
    with pytest.raises(HTTPException) as e:
        svc.approve(db, hr, rev)
    assert e.value.status_code == 403
    svc.approve(db, hr2, rev)
    assert rev.status == "applied"


def test_the_one_time_bonus_is_paid_once_with_its_month(db, rated):
    hr, boss, g, low, high, solo = setup(db)
    rev = cycle(db, hr)
    svc.open_(db, hr, rev)
    svc.set_line(db, hr, rev, line_of(rev, solo), {"bonus": 5_000, "bonus_month": "2026-11"})
    assert svc.bonus_for(db, solo.id, 2026, 11) == (0, [])               # not approved yet
    svc.to_review(db, hr, rev)
    svc.approve(db, hr, rev)
    for d in range(2, 10):
        if date(2026, 11, d).weekday() != 6:
            db.add(AttendanceLog(employee_id=solo.id, date=date(2026, 11, d), login_time=datetime.combine(date(2026, 11, d), time(10)),
                                 logout_time=datetime.combine(date(2026, 11, d), time(19))))
    db.commit()
    r = payroll_service.compute_payroll(db, solo.id, 11, 2026, bonus=1_000)            # HR's own bonus too
    assert r.bonus == 6_000 and any("One-time bonus" in w for w in r.warnings)
    assert payroll_service.compute_payroll(db, solo.id, 11, 2026).bonus == 5_000        # computed again: still once
    assert svc.bonus_for(db, solo.id, 2026, 12)[0] == 0                                 # never in another month
    assert svc.revision_view(db, rev, hr)["lines"][-1]["bonus_paid"] in ("2026-11", None)
    assert line_of(rev, solo).bonus_paid_month == 11


def test_worksheet_export_and_listing(db, rated):
    hr, boss, g, low, high, solo = setup(db)
    rev = cycle(db, hr)
    data = svc.export(db, hr, rev)
    assert data[:2] == b"PK"
    from io import BytesIO

    from openpyxl import load_workbook
    wb = load_workbook(BytesIO(data))
    assert wb.sheetnames == ["Worksheet", "Budget", "Merit matrix"]
    assert wb["Worksheet"]["A3"].value == "Name"
    assert [r["id"] for r in svc.listing(db, hr)] == [rev.id]
    assert svc.listing(db, boss) == []                                   # a draft: HR's only
    svc.open_(db, hr, rev)
    assert [r["summary"]["people"] for r in svc.listing(db, boss)] == [2]
    assert svc.released_cycles(db) == [{"id": 7, "name": "FY26 reviews"}]


def test_the_endpoints_answer(db, rated):
    """The router on its own (main.py wires it): HR proposes and approves, the timeline, a cycle's worksheet."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import job_changes as router_mod
    hr, boss, g, low, high, solo = setup(db)
    who = {"user": hr}
    api = FastAPI()
    api.include_router(router_mod.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    c = TestClient(api)
    assert c.get("/api/job-changes/options").json()["kinds"]["promotion"] == "Promotion"
    r = c.post("/api/job-changes", json={"employee_id": low.id, "kind": "pay_change", "effective_date": "2026-11-05",
                                         "after": {"monthly_salary": 28_000}, "reason": "Market"})
    assert r.status_code == 201, r.text
    jid = r.json()["id"]
    bad = c.post("/api/job-changes", json={"employee_id": low.id, "kind": "pay_change", "effective_date": "2026-11-05",
                                           "after": {"monthly_salary": 27_000}})
    assert bad.status_code == 422 and bad.json()["detail"][0]["loc"][-1] == "monthly_salary"
    assert [x["id"] for x in c.get("/api/job-changes").json()] == [jid]
    assert c.post(f"/api/job-changes/{jid}/approve").json()["status"] == "applied"
    t = c.get(f"/api/job-changes/employee/{low.id}").json()
    assert t["events"][0]["changes"][0]["after_text"] == "INR 28,000.00"
    assert c.post("/api/pay-grades", json={"name": "G9", "min_pay": 1, "mid_pay": 2, "max_pay": 3}).status_code == 201
    assert c.put(f"/api/pay-grades/{g.id}", json={"mid_pay": 31_000}).json()["mid_pay"] == 31_000
    assert len(c.get("/api/pay-grades").json()) == 2
    rv = c.post("/api/pay-revisions", json={"name": "Mid-year 2027", "effective_date": "2026-11-01", "budget_kind": "percent",
                                           "budget_value": 4, "filters": {"departments": ["Assembly"]}})
    assert rv.status_code == 201, rv.text
    rid = rv.json()["id"]
    assert c.post(f"/api/pay-revisions/{rid}/open").json()["status"] == "open"
    line = next(x for x in c.get(f"/api/pay-revisions/{rid}").json()["lines"] if x["employee"]["id"] == high.id)
    who["user"] = boss
    w = c.put(f"/api/pay-revisions/{rid}/lines/{line['id']}", json={"proposed_pct": 4})
    assert w.status_code == 200, w.text
    assert next(x for x in w.json()["lines"] if x["id"] == line["id"])["new_pay"] == 34_320
    assert c.post(f"/api/pay-revisions/{rid}/review").status_code == 403                  # HR's step
    assert c.get(f"/api/pay-revisions/{rid}/export").content[:2] == b"PK"
    who["user"] = hr
    for step in ("review", "approve"):
        assert c.post(f"/api/pay-revisions/{rid}/{step}").status_code == 200
    assert c.get(f"/api/pay-revisions/{rid}").json()["status"] == "applied"
    assert c.get("/api/pay-revisions/review-cycles").json() == [{"id": 7, "name": "FY26 reviews"}]


def test_a_bonus_on_a_line_that_also_raises_pay_is_told(db, rated, monkeypatch):
    from app.models.notification import Notification
    seen = []
    monkeypatch.setattr(jobs, "make_letter", lambda db, emp, jc, hr, request=None:
                        seen.append(getattr(jc, "letter_extra", None)) or None)
    hr, boss, g, low, high, solo = setup(db)
    rev = cycle(db, hr)
    svc.open_(db, hr, rev)
    svc.set_line(db, hr, rev, line_of(rev, low), {"proposed_pct": 9, "bonus": 15_000, "bonus_month": "2026-12"})
    svc.to_review(db, hr, rev)
    svc.approve(db, hr, rev)
    assert any(x and "15,000.00" in x and "December 2026" in x for x in seen)          # in the pay letter
    assert db.query(Notification).filter(Notification.employee_id == low.id,
                                         Notification.title == "One-time bonus approved").count() == 1
