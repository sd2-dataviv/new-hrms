"""2026-12-01: fixes from stage 7 on 5195 (access by entity, Dubai exit, agency bill, travel, Hindi / Arabic).

    pytest tests/test_stage7_fixes.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.models.audit_log import AuditLog
from app.models.dues import StatutoryDue
from app.models.payout import PayoutBatch
from app.models.payroll import OffCycleRun, PayrollRun
from app.services import org_scope
from test_org_scope import org  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


def _company_rows(o):
    db = o.db
    for ent in (o.india, o.uae):
        db.add(PayrollRun(year=2026, month=11, entity_id=ent.id, trigger="manual", status="done", results=[],
                          created_by=o.uae_hr.id))
        db.add(OffCycleRun(kind="bonus", label=f"Bonus {ent.name}", year=2026, month=11, pay_date=date(2026, 12, 5),
                           entity_id=ent.id, status="draft"))
        db.add(PayoutBatch(source="salary", entity_id=ent.id, mode="bank_file", status="draft", total=1.0, count=1))
        db.add(StatutoryDue(entity_id=ent.id, kind="tds", state="", year=2026, month=11, amount=100.0,
                            due_date=date(2026, 12, 7)))
    db.add(PayrollRun(year=2026, month=12, entity_id=None, trigger="manual", status="done", results=[],
                      created_by=o.uae_hr.id))                      # company-wide: not for a scoped HR
    db.add_all([AuditLog(performed_by=o.raj.id, action="x"), AuditLog(performed_by=o.omar.id, action="y"),
                AuditLog(performed_by=None, action="root")])
    db.commit()


def test_an_hr_head_of_one_entity_sees_only_its_runs_batches_dues_and_log(org):
    o = org
    _company_rows(o)
    org_scope.apply(o.db, o.uae_hr)
    for m in (OffCycleRun, PayoutBatch, StatutoryDue):
        assert {r.entity_id for r in o.db.query(m)} == {o.uae.id}, m
    assert [r.entity_id for r in o.db.query(PayrollRun)] == [o.uae.id]
    assert [a.action for a in o.db.query(AuditLog)] == ["y"]
    org_scope.apply(o.db, o.group)
    assert o.db.query(PayrollRun).count() == 3 and o.db.query(AuditLog).count() == 3


def test_a_scoped_hr_head_runs_only_their_own_company(org):
    o = org
    org_scope.apply(o.db, o.uae_hr)
    assert org_scope.ensure_entity(o.db, None) == o.uae.id
    assert org_scope.ensure_entity(o.db, o.uae.id) == o.uae.id
    with pytest.raises(HTTPException) as e:
        org_scope.ensure_entity(o.db, o.india.id)
    assert e.value.status_code == 403
    org_scope.apply(o.db, o.group)
    assert org_scope.ensure_entity(o.db, None) is None


def test_unscoped_lifts_the_scope_for_a_company_wide_recompute(org):
    o = org
    org_scope.apply(o.db, o.uae_hr)
    with org_scope.unscoped(o.db):
        assert org_scope.current(o.db) is None
        assert o.db.query(org_scope.Employee).count() == 7
    assert org_scope.current(o.db) is not None


def test_webhooks_need_group_hr(org):
    from app.routers.integrations import require_group_admin
    o = org
    with pytest.raises(HTTPException) as e:
        require_group_admin(o.db, o.uae_hr)
    assert e.value.status_code == 403
    assert require_group_admin(o.db, o.group) is o.group


def test_a_grievance_goes_to_group_hr_while_there_is_no_committee(org):
    from app.models.helpdesk import HelpCommittee
    from app.services import helpdesk
    o = org
    assert helpdesk.grievance_ids(o.db) == {o.group.id}           # not the HR Heads limited to an entity
    o.db.add(HelpCommittee(member_id=o.fatima.id))
    o.db.commit()
    assert helpdesk.grievance_ids(o.db) == {o.fatima.id}


def test_an_fnf_with_the_month_still_to_work_is_not_approved(org):
    from app.models.compliance import FinalSettlement
    from app.routers.compliance import approve_settlement
    o = org
    s = FinalSettlement(employee_id=o.omar.id, last_working_day=date.today() + timedelta(days=30), reason="resignation",
                        items=[{"code": "salary", "label": "Salary", "amount": 0.0, "pending": True}], total=0.0,
                        status="draft", currency="AED")
    o.db.add(s)
    o.db.commit()
    with pytest.raises(HTTPException) as e:
        approve_settlement(s.id, None, o.db, o.group)
    assert e.value.status_code == 409 and "Save this F&F again" in e.value.detail


def test_an_agency_bill_is_checked_with_pf_esi_and_its_service_charge(monkeypatch):
    from types import SimpleNamespace

    from app.routers import agencies
    from app.services import payee_tds
    monkeypatch.setattr(agencies, "_summary", lambda db, a, y, m: {"total": 30_000.0, "rows": [
        {"amount": 15_000.0}, {"amount": 15_000.0}]})
    monkeypatch.setattr(org_scope, "default_entity", lambda db: None)
    p = SimpleNamespace(agency=SimpleNamespace(service_charge_pct=8.0))
    c = payee_tds.agency_check(None, p, "2026-11", 37_000.0)
    assert c["wages"] == 30_000.0 and c["employer_pf"] == 3_900.0 and c["employer_esi"] == 975.0
    assert c["service_charge"] == 2_400.0 and c["expected"] == 37_275.0 and not c["flag"]
    assert payee_tds.agency_check(None, p, "2026-11", 45_000.0)["flag"]


def test_a_worker_gets_the_notification_in_their_language(org):
    from app.services import messaging
    o = org
    o.raj.language = "hi"
    o.db.commit()
    t, m = messaging.in_app(o.db, o.raj.id, "leave_approved", "Leave approved", "Your casual leave ...",
                            {"kind": "casual", "dates": "19 Dec"})
    assert t == "छुट्टी मंज़ूर" and "19 दिस॰" in m and "Raj" in m
    t, m = messaging.in_app(o.db, o.omar.id, "leave_approved", "Leave approved", "Your casual leave ...",
                            {"kind": "casual", "dates": "19 Dec"})
    assert (t, m) == ("Leave approved", "Your casual leave ...")    # English stays as given


def test_an_employee_changing_their_own_salary_is_refused(org):
    from app.routers.employees import update_employee
    from app.schemas.employee import EmployeeUpdate
    o = org
    with pytest.raises(HTTPException) as e:
        update_employee(o.raj.id, EmployeeUpdate(monthly_salary=95_000), o.db, o.raj, None)
    assert e.value.status_code == 403 and "monthly_salary" in e.value.detail
