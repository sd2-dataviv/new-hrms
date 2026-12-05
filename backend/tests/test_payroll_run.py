"""Run payroll: everyone in one go, draft -> final (locked) -> reopened, the
automatic monthly run, and what employees and the monthly files see.

    pytest tests/test_payroll_run.py -v
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from app.models.attendance import AttendanceLog
from app.models.notification import Notification
from app.models.payroll import PayrollRecord, PayrollRun
from app.services import location_service, payroll_run, payroll_service, statutory_files
from app.services.payroll_run import PayrollLocked
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
WORKDAYS = [date(2026, 10, d) for d in range(1, 32) if date(2026, 10, d).weekday() != 6]


@pytest.fixture(autouse=True)
def november(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def person(db, name, salary=30000, days=WORKDAYS, active=True):
    e = make_employee(db, name)
    e.monthly_salary, e.is_active = salary, active
    for d in days:
        db.add(AttendanceLog(employee_id=e.id, date=d, login_time=datetime.combine(d, time(10)),
                             logout_time=datetime.combine(d, time(19)), overtime_minutes=0))
    db.commit()
    return e


def run(db, **kw):
    r = PayrollRun(year=2026, month=10, trigger="manual", status="running", results=[], **kw)
    db.add(r)
    db.commit()
    return payroll_run.execute(db, r)


def test_a_run_computes_everyone_and_reports_failures(db):
    a, b = person(db, "Asha"), person(db, "Bilal")
    nobody = person(db, "Chen", days=[])                       # no attendance: fails, the others go on
    left = person(db, "Dev", days=WORKDAYS[:5], active=False)  # left in October: still paid for it
    person(db, "Old", days=[], active=False)                   # left before: not in the run
    late = person(db, "Esha", days=[])                         # joins in November: not in October's run
    late.join_date = date(2026, 11, 5)
    db.commit()
    r = run(db)
    assert r.status == "done" and r.total == 4 and r.done == 4
    by = {x["name"]: x for x in r.results}
    assert set(by) == {"Asha", "Bilal", "Chen", "Dev"}
    assert by["Chen"]["status"] == "failed" and "No attendance" in by["Chen"]["error"]
    assert by["Asha"]["status"] in ("ok", "warnings") and by["Asha"]["net"] > 0 and by["Asha"]["record_id"]
    assert r.failed == 1 and r.ok + r.warned == 3
    recs = db.query(PayrollRecord).filter_by(month=10, year=2026).all()
    assert len(recs) == 3 and all(x.status == "draft" for x in recs)


def test_final_is_locked_until_reopened(db):
    a = person(db, "Asha")
    rec = payroll_service.compute_payroll(db, a.id, 10, 2026)
    admin = make_employee(db, "HR", role="admin")
    assert [x.id for x in payroll_run.finalise(db, [rec.id], admin)] == [rec.id]
    db.refresh(rec)
    assert rec.status == "final" and rec.finalized_by == admin.id
    with pytest.raises(PayrollLocked):
        payroll_service.compute_payroll(db, a.id, 10, 2026)
    r = run(db)
    assert r.locked == 1 and r.results[0]["status"] == "final"   # a run leaves a final one alone
    payroll_run.reopen(db, rec)
    assert payroll_service.compute_payroll(db, a.id, 10, 2026).status == "draft"


def test_monthly_files_use_final_payroll_only(db):
    a, b = person(db, "Asha"), person(db, "Bilal")
    run(db)
    assert statutory_files.month_rows(db, 2026, 10) == []
    admin = make_employee(db, "HR", role="admin")
    rec = db.query(PayrollRecord).filter_by(employee_id=a.id).one()
    payroll_run.finalise(db, [rec.id], admin)
    assert [r.employee.name for r in statutory_files.month_rows(db, 2026, 10)] == ["Asha"]
    assert len(statutory_files.month_rows(db, 2026, 10, final_only=False)) == 2


def test_the_automatic_run_is_last_month_and_tells_group_hr(db):
    person(db, "Asha")
    hr = make_employee(db, "HR", role="admin")
    r = payroll_run.auto_run(db, today=date(2026, 11, 1))
    assert (r.year, r.month, r.trigger, r.status) == (2026, 10, "auto", "done")
    n = db.query(Notification).filter_by(employee_id=hr.id).all()
    assert n and "October 2026" in n[-1].title


def test_the_run_page_polls_a_light_progress_answer(db):
    """Stage 4: GET /payroll/runs/{id}/progress gives the counts without the per-person results."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import payroll as router
    hr = make_employee(db, "Hr", role="admin")
    worker = make_employee(db, "Worker")
    person(db, "Asha")
    r = run(db)
    going = PayrollRun(year=2026, month=11, trigger="manual", status="running", results=[{"employee_id": 1}], total=10, done=4)
    db.add(going)
    db.commit()
    who = {"user": hr}
    api = FastAPI()
    api.include_router(router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    client = TestClient(api)
    p = client.get(f"/api/payroll/runs/{going.id}/progress").json()
    assert p["status"] == "running" and (p["done"], p["total"]) == (4, 10) and "results" not in p
    done = client.get(f"/api/payroll/runs/{r.id}/progress").json()
    full = client.get(f"/api/payroll/runs/{r.id}").json()
    assert done["status"] == "done" and {k: v for k, v in full.items() if k != "results"} == done
    assert client.get("/api/payroll/runs/9999/progress").status_code == 404
    who["user"] = worker
    assert client.get(f"/api/payroll/runs/{r.id}/progress").status_code == 403


def test_a_month_paid_in_the_full_and_final_is_not_paid_again(db):
    from app.models.compliance import FinalSettlement
    from app.services.salary_holds import SettledMonth
    asha, left = person(db, "Asha"), person(db, "Manoj", days=WORKDAYS[:10])
    payroll_service.compute_payroll(db, left.id, 10, 2026)            # a draft made before the F&F
    db.add(FinalSettlement(employee_id=left.id, last_working_day=date(2026, 10, 15), reason="end_of_contract",
                           items=[{"code": "salary", "label": "Salary for October 2026", "amount": 9000.0}],
                           total=9000.0, status="approved"))
    db.commit()
    with pytest.raises(SettledMonth):
        payroll_service.compute_payroll(db, left.id, 10, 2026)
    assert db.query(PayrollRecord).filter_by(employee_id=left.id, month=10, year=2026).count() == 0   # the draft went
    by = {x["name"]: x for x in run(db).results}
    assert by["Manoj"]["status"] == "skipped" and "full & final" in by["Manoj"]["error"]
    assert by["Asha"]["status"] in ("ok", "warnings")
