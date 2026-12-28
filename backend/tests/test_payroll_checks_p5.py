"""Phase 5 (ONB-06): a new employee's pay, bank and IDs wait for Payroll. The check opens on hire, Add Employee,
import and (as a catch-all) the payroll run; pay is computed but held on every path money leaves; another pay HR
person approves (never a maker, never the person; a custom role needs the approve switch); return and resubmit.

    pytest tests/test_payroll_checks_p5.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from starlette.exceptions import HTTPException as HttpError

from app.core import access_areas
from app.models.audit_log import AuditLog
from app.models.compliance import EmployeeStatutory
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import LegalEntity
from app.models.pay_inputs import SalaryHold
from app.models.payroll import OffCycleRun, PayrollRecord
from app.models.payroll_check import PayrollCheck
from app.models.preboarding import Preboarding
from app.services import hiring, payouts, payroll_checks as svc, salary_advances, salary_holds
from test_bulk_import import apply as import_apply, run as import_run
from test_hiring import no_face, setup as hire_setup
from test_hr_access_roles import _person as custom_person, _role as custom_role
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def company(db, name="Acme India"):
    ent = LegalEntity(name=name, country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, rules={})
    db.add(ent)
    db.flush()
    db.query(Location).filter_by(name="Head Office").one().entity_id = ent.id
    db.commit()
    return ent


def turn_on(db, ent, *hr):
    svc.save_settings(db, hr[0], [ent.id])


def newcomer(db, name="Ravi", joined=None, bank="000111222333"):
    e = make_employee(db, name)
    e.monthly_salary, e.pay_basis, e.employee_code = 30_000.0, "monthly", f"N-{name}"
    e.join_date = datetime.combine(joined or TODAY, time.min)
    db.add(EmployeeStatutory(employee_id=e.id, bank_account=bank, bank_ifsc="HDFC0000001", payment_mode="bank",
                             pan="ABCDE1234F", uan="100200300400"))
    db.commit()
    return e


def payslip(db, emp, status="draft", y=None, m=None):
    r = PayrollRecord(employee_id=emp.id, year=y or TODAY.year, month=m or TODAY.month, status=status,
                      run_kind="regular", net_salary=25_000.0, gross_salary=30_000.0, basic_salary=15_000.0)
    db.add(r)
    db.commit()
    return r


def world(db):
    ent = company(db)
    a = make_employee(db, "PayOne", role="admin")
    b = make_employee(db, "PayTwo", role="admin")
    turn_on(db, ent, a, b)
    return ent, a, b


# ─────────────────────────────────────────────── the switch

def test_off_by_default_and_needs_two_pay_hr_people(db):
    ent = company(db)
    only = make_employee(db, "OnlyHr", role="admin")
    e = newcomer(db)
    assert svc.open_for(db, e, "add", [only.id]) is None                        # off: nothing waits
    with pytest.raises(HttpError) as x:
        svc.save_settings(db, only, [ent.id])
    assert x.value.status_code == 409 and x.value.code == "payroll_check_needs_two"
    make_employee(db, "Second", role="admin")
    out = svc.save_settings(db, only, [ent.id])
    row = next(r for r in out["entities"] if r["id"] == ent.id)
    assert row["on"] and row["on_since"] == TODAY.isoformat() and row["approvers"] == 2
    assert svc.on_since(db, ent.id) == TODAY
    assert db.query(AuditLog).filter_by(action="payroll_check_settings_changed").count() == 1
    svc.save_settings(db, only, [])                                              # off again
    assert svc.on_since(db, ent.id) is None


def test_pay_hr_limited_to_a_site_or_department_with_the_joiner_stand_in(db):
    """§72's scope rows by site or department meet the stand-in person (a site, no record) used for joiners."""
    from types import SimpleNamespace

    from app.models.department import Department
    from app.models.org import HRScope
    from app.services import org_scope
    ent = company(db)
    head = db.query(Location).filter_by(name="Head Office").one()
    whole = make_employee(db, "PayOne", role="admin")
    site_hr = make_employee(db, "SiteHr", role="admin")
    dep_hr = make_employee(db, "DeptHr", role="admin")
    dep = Department(name="Production")
    db.add(dep)
    db.flush()
    db.add_all([HRScope(employee_id=site_hr.id, entity_id=ent.id, location_id=head.id),
                HRScope(employee_id=dep_hr.id, entity_id=ent.id, department_id=dep.id)])
    db.commit()
    ids = svc.approvers(db, ent.id)
    assert whole.id in ids and site_hr.id in ids and dep_hr.id not in ids      # a department's HR is not the site's
    assert next(r for r in svc.settings_view(db)["entities"] if r["id"] == ent.id)["approvers"] == len(ids)
    seen = org_scope.hr_covering(db, SimpleNamespace(id=0, location=head, division_id=None))
    assert site_hr.id in seen and dep_hr.id not in seen


def test_an_auditor_or_a_custom_role_without_the_switch_does_not_count(db):
    ent = company(db)
    make_employee(db, "PayOne", role="admin")
    aud = make_employee(db, "Audit", role="admin")
    aud.hr_role = "auditor"
    db.commit()
    custom_person(db, "NoSwitch", custom_role(db, areas={"payroll": "change"}))
    assert len(svc.approvers(db, ent.id)) == 1
    custom_person(db, "WithSwitch", custom_role(db, "Pay", areas={"payroll": "change"}, switches={"approve": True}))
    assert len(svc.approvers(db, ent.id)) == 2


# ─────────────────────────────────────────────── opening a check

def test_the_hire_opens_a_check_with_whoever_checked_the_bank_and_ids(db, monkeypatch):
    hr, boss, ent, loc, c = hire_setup(db)
    verifier = make_employee(db, "Verifier", role="admin")
    svc.save_settings(db, hr, [ent.id])
    pb = db.query(Preboarding).filter_by(candidate_id=c.id).one()
    pb.sections = {"bank": {"status": "verified", "by": verifier.id}, "ids": {"status": "verified", "by": verifier.id}}
    db.commit()
    no_face(monkeypatch)
    out = hiring.hire(db, c.id, hr)
    chk = db.query(PayrollCheck).one()
    assert (chk.employee_id, chk.source, chk.status, chk.candidate_id) == (out["employee_id"], "hire", "pending", c.id)
    assert sorted(chk.makers) == sorted([hr.id, verifier.id]) and chk.entity_id == ent.id
    hired = db.query(AuditLog).filter_by(action="employee_hired").one()
    assert hired.details["payroll_check"] == chk.id


def test_add_employee_and_an_import_open_one_check_each(db):
    ent, a, b = world(db)
    e = newcomer(db)
    chk = svc.open_for(db, e, "add", [a.id], audit_by=a.id)
    db.commit()
    assert chk.source == "add" and chk.makers == [a.id]
    assert svc.open_for(db, e, "add", [b.id]) is chk and sorted(chk.makers) == sorted([a.id, b.id])   # still one
    out = import_apply(db, import_run(db, "employees", [{"employee_code": "IMP1", "name": "Imported", "site": "Head Office"}]))
    assert out["payroll_checks"] == 1
    imp = db.query(PayrollCheck).filter_by(source="import").one()
    assert imp.employee_id == out["new_ids"][0] and imp.makers == []


def test_the_payroll_run_catches_someone_made_elsewhere_but_not_existing_staff(db):
    ent, a, b = world(db)
    sso = newcomer(db, "Sso")                                           # e.g. made by SSO sign-in today
    old = newcomer(db, "Old", joined=TODAY - timedelta(days=400))
    for e in (sso, old):
        svc.ensure(db, e)
    db.commit()
    assert [c.employee_id for c in db.query(PayrollCheck)] == [sso.id]
    assert db.query(PayrollCheck).one().source == "payroll"
    svc.ensure(db, sso)                                                 # never twice
    assert db.query(PayrollCheck).count() == 1


# ─────────────────────────────────────────────── pay is held everywhere

def test_pay_is_held_on_every_path_while_the_check_is_open(db):
    ent, a, b = world(db)
    e = newcomer(db)
    draft = payslip(db, e)
    svc.open_for(db, e, "add", [a.id])
    db.commit()
    db.refresh(draft)
    assert draft.payment_status == "held"                                # computed already: marked held
    assert salary_holds.payment_status_for(db, e.id, TODAY.year, TODAY.month, None) == "held"
    # payouts: salary and off-cycle lines left out with the reason
    run = OffCycleRun(entity_id=ent.id, kind="bonus", label="Joining bonus", year=TODAY.year, month=TODAY.month,
                      pay_date=TODAY, status="final", created_by=a.id)
    db.add(run)
    db.flush()
    rec = PayrollRecord(employee_id=e.id, year=TODAY.year, month=TODAY.month, status="final", run_kind="offcycle",
                        offcycle_id=run.id, net_salary=5_000.0, gross_salary=5_000.0, basic_salary=0.0)
    db.add(rec)
    db.commit()
    with pytest.raises(HttpError) as x:                                  # §73: off-cycle pay goes by a payment batch
        payouts.prepare(db, a, {"source": "offcycle", "offcycle_id": run.id})
    assert x.value.status_code == 409 and svc.WAITING[1:] in str(x.value.detail)    # left out: no bank line
    assert (salary_advances.why_not(db, e, TODAY, {"enabled": True, "interns": True})
            == "Payroll is still checking your new-hire details")


def test_releasing_another_hold_keeps_the_pay_held_until_payroll_approves(db):
    ent, a, b = world(db)
    e = newcomer(db)
    final = payslip(db, e, status="final")
    final.payment_status = "held"
    h = SalaryHold(employee_id=e.id, kind="hold", from_year=TODAY.year, from_month=TODAY.month, reason="Docs",
                   created_by=a.id)
    db.add(h)
    db.commit()
    svc.open_for(db, e, "add", [a.id])
    db.commit()
    salary_holds.release(db, b, h, "fine")
    db.refresh(final)
    assert final.payment_status == "held"                                # Payroll's check still waits
    chk = db.query(PayrollCheck).one()
    svc.approve(db, b, chk)
    db.refresh(final)
    assert final.payment_status == "released" and final.released_at is not None


# ─────────────────────────────────────────────── deciding

def test_only_another_pay_hr_person_approves(db):
    ent, a, b = world(db)
    e = newcomer(db)
    draft = payslip(db, e)
    chk = svc.open_for(db, e, "add", [a.id])
    db.commit()
    with pytest.raises(HttpError) as x:
        svc.approve(db, a, chk)
    assert x.value.status_code == 403 and x.value.code == "maker_cannot_approve"
    db.rollback()
    asst = make_employee(db, "Asst", role="admin")
    asst.hr_role = "assistant"
    no_switch = custom_person(db, "NoSwitch", custom_role(db, areas={"payroll": "change"}))
    db.commit()
    for who in (asst, no_switch):
        with pytest.raises(HttpError) as x:
            svc.approve(db, who, chk)
        assert x.value.status_code == 403
        db.rollback()
    own = svc.open_for(db, b, "add", [a.id])                             # Payroll's own record
    db.commit()
    with pytest.raises(HttpError) as x:
        svc.approve(db, b, own)
    assert x.value.status_code == 403
    db.rollback()
    svc.approve(db, b, chk, "Bank letter seen")
    db.refresh(draft)
    assert chk.status == "approved" and chk.decided_by == b.id and draft.payment_status is None
    snap = chk.snapshot
    assert snap["bank_last4"] == "2333" and snap["pan_last4"] == "234F" and "000111222333" not in str(snap)
    assert db.query(AuditLog).filter_by(action="payroll_check_approved").count() == 1
    assert db.query(Notification).filter_by(employee_id=a.id, title="Payroll approved a new hire").count() == 1
    assert not svc.blocks_pay(db, e.id)


def test_return_then_resubmit_and_who_resubmits_cannot_approve(db):
    ent, a, b = world(db)
    c3 = make_employee(db, "PayThree", role="admin")
    e = newcomer(db)
    chk = svc.open_for(db, e, "add", [a.id])
    db.commit()
    with pytest.raises(HttpError):
        svc.return_(db, b, chk, "no")                                    # too short
    db.rollback()
    svc.return_(db, b, chk, "IFSC does not match the bank")
    assert chk.status == "returned" and svc.blocks_pay(db, e.id)
    told = db.query(Notification).filter_by(employee_id=e.id).one()
    assert told.link == "/my-profile" and "IFSC" not in (told.message or "")    # the person: no internal note
    assert db.query(Notification).filter_by(employee_id=a.id, title="Payroll returned a new hire").count() == 1
    with pytest.raises(HttpError):
        svc.approve(db, c3, chk)                                         # returned: send it again first
    db.rollback()
    svc.resubmit(db, c3, chk)
    assert chk.status == "pending" and c3.id in chk.makers
    with pytest.raises(HttpError) as x:
        svc.approve(db, c3, chk)
    assert x.value.code == "maker_cannot_approve"
    db.rollback()
    svc.approve(db, b, chk)
    assert chk.status == "approved"


def test_approve_many_reports_the_refused_ones(db):
    ent, a, b = world(db)
    one, two = newcomer(db, "One"), newcomer(db, "Two")
    c1 = svc.open_for(db, one, "import", [])
    c2 = svc.open_for(db, two, "import", [b.id])
    db.commit()
    out = svc.approve_many(db, b, [c1.id, c2.id, 999])
    assert out["approved"] == [c1.id]
    assert {r["id"] for r in out["refused"]} == {c2.id, 999}


def test_the_inbox_and_the_list(db):
    ent, a, b = world(db)
    e = newcomer(db)
    chk = svc.open_for(db, e, "add", [a.id])
    db.commit()
    assert [i["kind"] for i in svc.inbox_items(db, b)] == ["payroll_check"]
    assert svc.inbox_items(db, a) == []                                  # the maker: nothing to approve
    rows = svc.listing(db, b)
    assert rows[0]["can_approve"] and not svc.listing(db, a)[0]["can_approve"]
    assert rows[0]["bank"]["account"] == "••••2333" and "bank_account" in rows[0]["can_reveal"]   # masked; Show is logged
    svc.return_(db, b, chk, "Wrong PAN")
    assert [i["kind"] for i in svc.inbox_items(db, a)] == ["payroll_check_returned"]
    assert svc.status_of(db, e.id) == {"id": chk.id, "status": "returned", "note": "Wrong PAN"}


def test_the_approve_routes_need_the_approve_switch():
    assert access_areas.need("POST", "/api/payroll/new-hires/5/approve") == ("payroll", "change", "approve")
    assert access_areas.need("POST", "/api/payroll/new-hires/approve-many") == ("payroll", "change", "approve")
    assert access_areas.need("POST", "/api/payroll/new-hires/5/return") == ("payroll", "change", None)


def test_the_numbers_are_masked_and_each_show_is_logged(db):
    ent, a, b = world(db)
    e = newcomer(db)
    chk = svc.open_for(db, e, "add", [a.id])
    db.commit()
    row = svc.listing(db, b)[0]
    assert (row["bank"]["account"], row["ids"]["pan"], row["ids"]["uan"]) == ("••••2333", "••••234F", "••••0400")
    assert row["bank"]["ifsc"] == "HDFC0000001" and row["can_reveal"] == ["bank_account", "pan", "uan"]
    assert svc.reveal(db, b, chk, ["bank_account", "pan"]) == {"bank_account": "000111222333", "pan": "ABCDE1234F"}
    log = db.query(AuditLog).filter(AuditLog.action == "sensitive_field_viewed").one()
    assert log.performed_by == b.id
    assert log.details == {"fields": ["bank_account", "pan"], "screen": "new_hires", "employee_id": e.id}
    with pytest.raises(HttpError) as none:
        svc.reveal(db, b, chk, ["iban"])                                  # no IBAN entered
    assert none.value.status_code == 422
    # Payroll access but not "See Full ID Numbers": masked, no Show; a refused Show is logged too
    clerk = custom_person(db, "Clerk", custom_role(db, "PayView", areas={"payroll": "change"},
                                                   switches={"sens_bank": True, "sens_tax": True}))
    seen = svc.view(db, chk, clerk)
    assert seen["bank"]["account"] == "••••2333" and seen["can_reveal"] == []
    with pytest.raises(HttpError) as refused:
        svc.reveal(db, clerk, chk, ["bank_account"])
    assert refused.value.status_code == 403
    assert db.query(AuditLog).filter(AuditLog.action == "sensitive_field_viewed",
                                     AuditLog.status == "failure").count() == 1
    assert access_areas.need("POST", f"/api/payroll/new-hires/{chk.id}/reveal")[:2] == ("payroll", "view")
