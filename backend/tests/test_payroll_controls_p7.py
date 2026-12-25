"""§66 phase 7: Send for Finalising, then another pay HR person finalises (I6): who computed or sent a payslip
cannot finalise it; the automatic run's payslips too; a sole pay HR person may, audited; on for new companies; the
off-cycle run follows the same rule; the controls API (full HR saves).

    pytest tests/test_payroll_controls_p7.py -v
"""
from datetime import date, datetime, time
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException

import app.models.pay_inputs  # noqa: F401
import app.models.salary  # noqa: F401
from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.models.attendance import AttendanceLog
from app.models.audit_log import AuditLog
from app.models.org import LegalEntity
from app.routers import org as org_routes
from app.routers import payroll as payroll_routes
from app.services import job_changes, location_service, offcycle, payroll_controls, payroll_run, payroll_service
from test_file_links_48 import _api
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
OCT = [date(2026, 10, d) for d in range(1, 32)]


@pytest.fixture(autouse=True)
def november(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(job_changes, "today", lambda: date(2026, 11, 10))


def company(db, on=True):
    ent = LegalEntity(name="Acme", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india",
                      is_default=True, is_active=True, rules={"finalise_checker": on})
    db.add(ent)
    db.commit()
    return ent


def team(db):
    hr = make_employee(db, "Maker", role="admin")
    hr2 = make_employee(db, "Checker", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.monthly_salary, ravi.employee_code = 30_000.0, "E1"
    for d in OCT:
        if d.weekday() != 6:
            db.add(AttendanceLog(employee_id=ravi.id, date=d, login_time=datetime.combine(d, time(10)),
                                 logout_time=datetime.combine(d, time(19))))
    db.commit()
    return SimpleNamespace(hr=hr, hr2=hr2, ravi=ravi)


def code_of(e) -> str:
    return getattr(e.value, "code", None)


def test_who_computed_or_sent_a_payslip_does_not_finalise_it(db):
    company(db)
    t = team(db)
    rec = payroll_service.compute_payroll(db, t.ravi.id, 10, 2026, computed_by=t.hr.id)
    assert rec.computed_by == t.hr.id and rec.sent_by is None
    with pytest.raises(AppError) as e:
        payroll_run.finalise(db, [rec.id], t.hr2)
    assert code_of(e) == "not_sent" and e.value.status_code == 409
    with pytest.raises(AppError) as e:
        payroll_controls.send(db, [rec.id], t.hr2)
    assert code_of(e) == "maker_sends" and "Maker computed" in e.value.detail
    payroll_controls.send(db, [rec.id], t.hr)
    assert [i["kind"] for i in payroll_controls.inbox_items(db, t.hr2)] == ["payroll_sent"]
    assert payroll_controls.inbox_items(db, t.hr) == []
    with pytest.raises(AppError) as e:
        payroll_run.finalise(db, [rec.id], t.hr)
    assert code_of(e) == "maker_cannot_approve" and e.value.status_code == 403
    rec = payroll_service.compute_payroll(db, t.ravi.id, 10, 2026, computed_by=t.hr.id)
    assert rec.sent_by is None                                            # computed again: send it again
    payroll_controls.send(db, [rec.id], t.hr)
    assert [r.id for r in payroll_run.finalise(db, [rec.id], t.hr2)] == [rec.id]
    assert rec.status == "final" and rec.finalized_by == t.hr2.id


def test_the_automatic_runs_payslips_need_two_people_too(db):
    company(db)
    t = team(db)
    rec = payroll_service.compute_payroll(db, t.ravi.id, 10, 2026)       # the monthly automatic run
    assert rec.computed_by is None
    payroll_controls.send(db, [rec.id], t.hr2)                            # anyone sends it
    with pytest.raises(AppError) as e:
        payroll_run.finalise(db, [rec.id], t.hr2)
    assert code_of(e) == "maker_cannot_approve"
    assert payroll_run.finalise(db, [rec.id], t.hr)


def test_a_sole_pay_hr_person_finalises_their_own_and_it_is_audited(db):
    company(db)
    t = team(db)
    t.hr2.is_active = False
    auditor = make_employee(db, "Audrey", role="admin")
    auditor.hr_role = "auditor"                                           # reads only: not a second approver
    db.commit()
    rec = payroll_service.compute_payroll(db, t.ravi.id, 10, 2026, computed_by=t.hr.id)
    payroll_controls.send(db, [rec.id], t.hr)
    assert payroll_run.finalise(db, [rec.id], t.hr)
    assert db.query(AuditLog).filter_by(action="payroll_finalised_sole_hr").count() == 1


def test_with_the_rule_off_one_person_finalises_as_before(db):
    company(db, on=False)
    t = team(db)
    rec = payroll_service.compute_payroll(db, t.ravi.id, 10, 2026, computed_by=t.hr.id)
    assert payroll_run.finalise(db, [rec.id], t.hr)


@pytest.mark.parametrize("on", [True, False])
def test_the_run_page_says_who_sends_and_who_finalises(db, on):
    from app.models.payroll import PayrollRun
    company(db, on=on)
    t = team(db)
    rec = payroll_service.compute_payroll(db, t.ravi.id, 10, 2026, computed_by=t.hr.id)
    run = PayrollRun(year=2026, month=10, status="done", total=1, done=1, ok=1, created_by=t.hr.id,
                     results=[{"employee_id": t.ravi.id, "name": "Ravi", "record_id": rec.id, "status": "ok"}])
    db.add(run)
    db.commit()
    who = {"u": t.hr}
    api = _api(db, payroll_routes.router)
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)

    def row():
        return c.get(f"/api/payroll/runs/{run.id}").json()["results"][0]
    assert (row()["needs_send"], row()["mine"], row()["computed_by"]) == (on, False, "Maker")
    payroll_controls.send(db, [rec.id], t.hr)
    assert (row()["needs_send"], row()["mine"], row()["sent_by"]) == (False, on, "Maker")
    who["u"] = t.hr2
    assert (row()["needs_send"], row()["mine"]) == (False, False)        # the checker finalises it


def test_the_off_cycle_run_follows_the_same_rule(db):
    company(db)
    t = team(db)
    run = offcycle.create_run(db, t.hr, {"kind": "bonus", "label": "Diwali", "pay_date": date(2026, 11, 20)})
    offcycle.add_people(db, t.hr, run, [{"employee_id": t.ravi.id, "amount": 5000}])
    with pytest.raises(AppError) as e:
        offcycle.finalise_run(db, t.hr2, run)
    assert code_of(e) == "not_sent"
    with pytest.raises(AppError):
        offcycle.send_run(db, t.hr2, run)                                  # the maker sends
    v = offcycle.send_run(db, t.hr, run)
    assert v["sent_by"] == "Maker" and v["computed_by"] == "Maker" and v["kind_label"] == "Bonus" and v["checker"]
    with pytest.raises(AppError):
        offcycle.finalise_run(db, t.hr, run)
    assert offcycle.finalise_run(db, t.hr2, run)["status"] == "final"


def test_new_companies_start_with_the_rule_on_and_full_hr_changes_it(db):
    from app.routers.org import EntityIn, make_entity
    company(db, on=False)
    t = team(db)
    ent = make_entity(db, EntityIn(name="Second Co", country="IN"))
    assert ent.rules["finalise_checker"] is True
    who = {"u": t.hr}
    api = _api(db, payroll_routes.router)
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)
    got = c.get("/api/payroll/controls").json()
    assert got["finalise_checker"] is False and got["pay_day"] == "last" and got["approvers"] == 2
    r = c.put("/api/payroll/controls", json={"finalise_checker": True, "pay_day": 1})
    assert r.status_code == 200 and r.json()["finalise_checker"] is True and r.json()["pay_day"] == 1
    assert c.put("/api/payroll/controls", json={"pay_day": 31}).status_code == 422
    t.hr2.hr_role = "payroll"
    db.commit()
    who["u"] = t.hr2
    assert c.put("/api/payroll/controls", json={"finalise_checker": False}).status_code == 403
    rec = payroll_service.compute_payroll(db, t.ravi.id, 10, 2026, computed_by=t.hr.id)
    assert c.post("/api/payroll/send-for-finalising", json={"record_ids": [rec.id]}).status_code == 403
    who["u"] = t.hr
    assert c.post("/api/payroll/send-for-finalising", json={"record_ids": [rec.id]}).json()["sent"] == 1
    who["u"] = t.hr2
    r = c.post("/api/payroll/finalise", json={"record_ids": [rec.id]})
    assert r.status_code == 200 and r.json()["finalised"] == 1
    ent2 = db.get(LegalEntity, ent.id)
    assert payroll_controls.usual_pay_date(ent2, 2026, 10) == date(2026, 10, 31)
    ent2.rules = {**ent2.rules, "pay_day": 7}
    assert payroll_controls.usual_pay_date(ent2, 2026, 12) == date(2027, 1, 7)
