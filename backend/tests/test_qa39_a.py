"""Roadmap 39 A: QA round 2, critical and high bugs."""
from datetime import date

import pytest
from fastapi import HTTPException

from app.models.job import JobChange
from app.services import job_changes
from app.services import salary_structure as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)
from test_salary_structure import november, people, starter  # noqa: F401  (fixture + helpers)

pytestmark = pytest.mark.unit


# ─────────────────────────────────────────────────────────────── BUG-01

def test_a_future_structure_waits_for_its_month(db):
    hr, ravi = people(db)
    svc.assign(db, hr, ravi, starter(db, "Today").id, 2027, 1)
    assert ravi.monthly_salary == 31_000                          # today's pay untouched
    jc = db.query(JobChange).filter_by(employee_id=ravi.id, source="structure").one()
    assert jc.status == "approved" and jc.after == {"monthly_salary": 43_400}
    assert svc.employee_view(db, ravi)["today_rule"]["gross"] == 43_400
    assert svc.breakup_of(db, ravi, 2027, 1)[0].gross == 43_400    # January's breakup on January's pay
    job_changes.run_daily(db, today=date(2026, 12, 31))
    assert ravi.monthly_salary == 31_000
    job_changes.run_daily(db, today=date(2027, 1, 1))
    assert ravi.monthly_salary == 43_400 and jc.status == "applied"


def test_a_newer_choice_replaces_the_scheduled_one(db):
    hr, ravi = people(db)
    svc.assign(db, hr, ravi, starter(db, "Today").id, 2027, 2)
    svc.assign(db, hr, ravi, starter(db, "Staff").id, 2027, 1, ctc_annual=600_000)
    rows = db.query(JobChange).filter_by(employee_id=ravi.id, source="structure").order_by(JobChange.id).all()
    assert [r.status for r in rows] == ["cancelled", "approved"]
    assert rows[1].before == {"monthly_salary": 31_000} and ravi.monthly_salary == 31_000
    # the same month again: worked out from the scheduled gross, not today's basic
    svc.assign(db, hr, ravi, starter(db, "Today").id, 2027, 1)
    live = [r for r in db.query(JobChange).filter_by(employee_id=ravi.id, source="structure") if r.status == "approved"]
    assert len(live) == 1 and live[0].after == {"monthly_salary": rows[1].after["monthly_salary"]}


def test_a_scheduled_structure_change_is_not_cancelled_alone(db):
    hr, ravi = people(db)
    svc.assign(db, hr, ravi, starter(db, "Today").id, 2027, 1)
    jc = db.query(JobChange).filter_by(employee_id=ravi.id, source="structure").one()
    with pytest.raises(HTTPException) as e:
        job_changes.cancel(db, hr, jc)
    assert e.value.status_code == 409


def test_a_waiting_pay_change_blocks_a_structure_before_it(db):
    hr, ravi = people(db)
    db.add(JobChange(employee_id=ravi.id, kind="pay_change", effective_date=date(2027, 2, 1), status="approved",
                     before={"monthly_salary": 31_000}, after={"monthly_salary": 35_000}, source="manual"))
    db.commit()
    with pytest.raises(HTTPException) as e:
        svc.assign(db, hr, ravi, starter(db, "Today").id, 2027, 1)
    assert e.value.status_code == 422


def test_past_months_are_still_applied_at_once(db):
    hr, ravi = people(db)
    svc.assign(db, hr, ravi, starter(db, "Today").id, 2026, 11)
    assert ravi.monthly_salary == 43_400
    assert db.query(JobChange).filter_by(employee_id=ravi.id, source="structure").one().status == "applied"


# ─────────────────────────────────────────────────────────────── BUG-02..11, business items

def test_active_minutes_without_a_check_in_count_as_present():
    from datetime import datetime
    from types import SimpleNamespace
    from app.services import attendance_status as st
    log = SimpleNamespace(login_time=None, logout_time=None, active_minutes=480, is_holiday=False)
    day = date(2026, 12, 2)
    got = st.resolve(day, log, holiday=None, leave=None, now_local=datetime(2026, 12, 8, 12))
    assert got.status == "present"


def _import(db, rows):
    from test_bulk_import import run
    return run(db, "employees", rows)


def test_an_email_of_a_person_without_a_code_needs_the_same_name(db):
    from app.models.department import Department
    db.add(Department(name="Production"))
    old = make_employee(db, "Asha Rao")
    old.email, old.employee_code = "asha@acme.com", None
    db.commit()
    plan = _import(db, [{"employee_code": "QAIMP3", "name": "QA Import Dup", "email": "asha@acme.com"}])
    assert any(e["column"] == "email" and "no employee code" in e["message"] for e in plan.errors)
    plan = _import(db, [{"employee_code": "AR01", "name": "Asha  rao", "email": "asha@acme.com"}])
    assert not [e for e in plan.errors if e["column"] == "email"]
    assert any("gets the code AR01" in w["message"] for w in plan.warnings)


@pytest.mark.parametrize("bad", ['=HYPERLINK("http://evil.example")', "+1+1", "@SUM(A1)", "-2+3"])
def test_formula_names_are_refused(db, bad):
    from app.schemas.employee import check_person_name
    with pytest.raises(ValueError):
        check_person_name(bad)
    plan = _import(db, [{"employee_code": "F1", "name": bad}])
    assert any(e["column"] == "name" for e in plan.errors)


def test_a_joining_date_far_ahead_is_an_import_error(db):
    plan = _import(db, [{"employee_code": "J1", "name": "Late Joiner", "join_date": "2099-01-01"}])
    assert any(e["column"] == "join_date" for e in plan.errors)


def test_drafts_are_hr_only_and_an_edit_makes_a_new_version(db, monkeypatch):
    from app.models.hr_policy import HRPolicy
    from app.routers import hr_policies
    from app.schemas.hr_policy import HRPolicyUpdate
    from app.services import vault
    monkeypatch.setattr(vault, "_tell", lambda *a, **k: None)
    hr, staff = make_employee(db, "Hr", role="admin"), make_employee(db, "Staff")
    draft = HRPolicy(policy_name="Draft", category="general", description="x", is_active=True)
    live = HRPolicy(policy_name="Live", category="general", description="v1", is_active=True)
    db.add_all([draft, live])
    db.commit()
    vault.publish(db, hr, live, False, None)
    names = lambda u: [p.policy_name for p in hr_policies.list_policies(None, None, True, db, u)]  # noqa: E731
    assert names(staff) == ["Live"] and sorted(names(hr)) == ["Draft", "Live"]
    hr_policies.update_policy(live.id, HRPolicyUpdate(description="v2"), db, hr)
    assert live.version == 2
    hr_policies.update_policy(live.id, HRPolicyUpdate(is_active=True), db, hr)
    assert live.version == 2                                     # not a content change


def test_declining_needs_a_reason(db):
    from types import SimpleNamespace
    from app.services import esign
    r, s = SimpleNamespace(), SimpleNamespace()
    import app.services.esign as mod
    orig = mod._check_turn
    mod._check_turn = lambda *a: None
    try:
        with pytest.raises(HTTPException) as e:
            esign.decline(db, r, s, "  ", ip=None, agent=None)
        assert e.value.status_code == 422
    finally:
        mod._check_turn = orig


def test_leave_withdraw_has_the_usual_paths():
    from app.routers import leaves
    paths = {(m, r.path) for r in leaves.router.routes for m in getattr(r, "methods", ())}
    for m, p in [("PUT", "/leaves/{leave_id}/cancel"), ("POST", "/leaves/{leave_id}/cancel"),
                 ("POST", "/leaves/{leave_id}/withdraw"), ("DELETE", "/leaves/{leave_id}")]:
        assert (m, p) in paths


def test_state_codes_and_calculator_notes(db):
    from app.services.india_compliance import state_name
    assert state_name("MH") == ("Maharashtra", True) and state_name("tamil  nadu") == ("Tamil Nadu", True)
    assert state_name("Atlantis") == ("Atlantis", False) and state_name("") == (None, True)
    comps = [{"code": "basic", "label": "Basic", "calc": "pct_ctc", "value": 50}, {"code": "special", "label": "Special", "calc": "balance"}]
    out = svc.calculator(db, {"components": comps, "ctc_annual": 600000, "state": "XX"})
    assert any("Unknown state" in w for w in out["warnings"]) and any("whole CTC is gross" in w for w in out["warnings"])


def test_a_policy_search_matches_its_words(db):  # noqa: F811
    """The AI searched "carry-forward" and found nothing: the policy is "Leave Carry Forward"."""
    from app.models.hr_policy import HRPolicy
    from app.routers import hr_policies
    hr = make_employee(db, "Pia", role="admin")
    for name, text in (("Leave Carry Forward", "Earned leaves carry up to 30 days."),
                       ("Notice Period", "The notice period is 60 days."), ("Work From Home", "Two days a week.")):
        db.add(HRPolicy(policy_name=name, category="leave", description=text, is_active=True))
    db.commit()

    def find(s):
        return [p.policy_name for p in hr_policies.list_policies(None, s, True, db, hr)]
    assert find("carry-forward") == find("Carry Forward policy") == ["Leave Carry Forward"]
    assert find("work_from_home") == ["Work From Home"]
    assert set(find("notice carry")) == {"Leave Carry Forward", "Notice Period"}     # none has both: either
    assert len(find("policy")) == len(find(None)) == 3
