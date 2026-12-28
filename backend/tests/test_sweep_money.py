"""QA sweep (money, statutory, assets): the fixes for findings F01-F39 and the security items M14, M15, L6, L7, L10.

    pytest tests/test_sweep_money.py -m unit -v
"""
import hashlib
import hmac
import json
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request

import app.models.advance  # noqa: F401
import app.models.benefits  # noqa: F401
import app.models.dues  # noqa: F401
import app.models.pay_inputs  # noqa: F401
import app.models.payee  # noqa: F401
import app.models.payout  # noqa: F401
import app.models.salary  # noqa: F401
from app.core import access_areas
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.asset import Asset
from app.models.audit_log import AuditLog
from app.models.compliance import EmployeeStatutory
from app.models.dues import StatutoryChallan, StatutoryDue
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import HRScope, LegalEntity
from app.models.payout import CompanyBankAccount, PayoutBatch, PayoutLine
from app.models.payroll import PayrollRecord
from app.models.salary import SalaryStructure
from app.services import (assets, benefits, expenses, income_tax, location_service, monthly_inputs, org_scope,
                          payee_tds, payouts, salary_structure, secretbox, statutory_dues, tax_declarations)
from test_payouts import approve, team, with_2step, work, WORKDAYS  # noqa: F401
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
NOW = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    monkeypatch.setattr(location_service, "utc_now", lambda: NOW.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(statutory_dues, "today", lambda: date(2026, 11, 10))
    monkeypatch.setattr(expenses, "FILES_DIR", str(tmp_path))
    monkeypatch.setattr(expenses, "_whatsapp", lambda db, emp, text: None)
    monkeypatch.setattr(assets, "_whatsapp", lambda db, emp, text: None)
    monkeypatch.setattr(tax_declarations, "FILES_DIR", str(tmp_path))


def companies(db):
    """India (the default, Head Office) and a UAE company with a Dubai site."""
    ind = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, is_default=True, rules={})
    uae = LegalEntity(name="ABC UAE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[4, 5],
                      payroll_pack="uae", registration={}, rules={})
    db.add_all([ind, uae])
    db.flush()
    db.query(Location).filter_by(name="Head Office").one().entity_id = ind.id
    dubai = Location(name="Dubai", timezone="Asia/Dubai", is_active=True, entity_id=uae.id)
    db.add(dubai)
    db.commit()
    return ind, uae, dubai


def scoped_hr(db, name, entity):
    hr = make_employee(db, name, role="admin")
    db.add(HRScope(employee_id=hr.id, entity_id=entity.id))
    db.commit()
    return hr


def client(db, routers, who):
    api = FastAPI()
    for r in routers:
        api.include_router(r, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    return TestClient(api)


def field(e: HTTPException) -> str:
    return e.value.detail[0]["loc"][-1]


# ─────────────────────────────────────────────────────────────── payouts (F01, F03, F04, F09, F13, F19, L10)

def test_bank_file_refuses_a_line_whose_account_changed_after_approval(db):
    maker, checker, secret, (a, b) = team(db)
    batch = payouts.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})
    approve(db, checker, secret, batch)
    st = db.query(EmployeeStatutory).filter_by(employee_id=a.id).one()
    st.bank_account = "99998888777"
    db.commit()
    with pytest.raises(HTTPException) as e:
        payouts.bank_file(db, checker, batch)
    assert e.value.status_code == 409 and "Worker0" in e.value.detail and "Worker1" not in e.value.detail
    st.bank_account = "50100000000"                                    # back to the approved account
    db.commit()
    data, name, _ = payouts.bank_file(db, checker, batch)
    assert data and name


def test_retry_is_in_the_approve_switch_and_travel_money_too():
    for path in ("/api/payouts/lines/7/retry", "/api/expenses/travel/3/advance-paid", "/api/expenses/travel/3/recover"):
        assert access_areas.need("POST", path)[2] == "approve"
    assert access_areas.need("POST", "/api/expenses/travel/3/cancel")[2] is None


def test_released_salaries_are_india_and_this_company_only(db):
    ind, uae, dubai = companies(db)
    maker, checker, secret, (a, b) = team(db)
    b.location_id = dubai.id                                           # now in the UAE company
    for r in db.query(PayrollRecord).all():
        r.payment_status, r.released_at = "released", datetime(2026, 11, 5, 10)
    db.commit()
    batch = payouts.prepare(db, maker, {"source": "released", "released_from": "2026-11-01",
                                        "released_to": "2026-11-30"})
    assert [ln.name for ln in batch.lines] == ["Worker0"]


def test_a_bill_net_of_zero_or_less_never_reaches_a_batch(db):
    maker, checker = make_employee(db, "Maker", role="admin"), make_employee(db, "Checker", role="admin")
    p = payee_tds.save_payee(db, maker, {"name": "Ravi Sharma", "pan": "ABCPS1234K", "category": "contractor",
                                         "bank_account": "50100000009", "bank_ifsc": "HDFC0000123"})
    with pytest.raises(HTTPException) as e:                            # F09: TDS above amount + GST
        payee_tds.save_bill(db, maker, {"payee_id": p.id, "number": "B1", "bill_date": date(2026, 10, 5),
                                        "amount": 1000, "tds_override": 5000, "override_reason": "testing it"})
    assert field(e) == "tds_override"
    b = payee_tds.save_bill(db, maker, {"payee_id": p.id, "number": "B2", "bill_date": date(2026, 10, 5),
                                        "amount": 1000, "tds_override": 1000, "override_reason": "all of it as TDS"})
    assert b.net == 0
    payee_tds.approve(db, checker, b)
    with pytest.raises(HTTPException) as e:
        payouts.prepare(db, maker, {"source": "bills"})
    assert e.value.status_code == 409 and "nothing to pay" in e.value.detail.lower()


def test_mark_paid_with_a_bad_line_id_is_a_field_error(db):
    maker, checker, secret, people = team(db, (20_000.0,))
    batch = payouts.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})
    approve(db, checker, secret, batch)
    payouts.bank_file(db, maker, batch)                                  # §78 B: sent with the file made here
    payouts.mark_sent(db, checker, batch)
    for failed in ([{}], [{"line_id": "a"}], ["x"]):
        with pytest.raises(HTTPException) as e:
            payouts.mark_paid(db, checker, batch, failed)
        assert e.value.status_code == 422
    payouts.mark_paid(db, checker, batch, [{"line_id": str(batch.lines[0].id), "reason": "Closed"}])
    assert batch.lines[0].status == "failed"


def test_salary_credited_message_uses_the_company_currency(db):
    ind, uae, dubai = companies(db)
    omar = make_employee(db, "Omar")
    omar.location_id = dubai.id
    db.commit()
    payouts._tell_paid(db, SimpleNamespace(employee_id=omar.id, amount=1234.5, paid_at=datetime(2026, 11, 9), utr=None))
    n = db.query(Notification).filter_by(employee_id=omar.id).one()
    assert n.message.startswith("AED 1,234.50")


def test_webhook_checks_the_signature_before_saying_no_match(db):
    db.add(CompanyBankAccount(entity_id=None, account_number="1", ifsc="YESB0CMSNOC", provider="razorpayx",
                              rzp_webhook_secret=secretbox.seal("whsec")))
    db.commit()
    body = json.dumps({"payload": {"payout": {"entity": {"id": "pout_x"}}}}).encode()
    with pytest.raises(HTTPException) as e:
        payouts.webhook(db, body, "forged")
    assert e.value.status_code == 401
    good = hmac.new(b"whsec", body, hashlib.sha256).hexdigest()
    assert payouts.webhook(db, body, good) == {"ok": True, "matched": False}


# ─────────────────────────────────────────────────────────────── statutory bank edits (F02)

def test_hr_bank_edit_flags_the_change_refuses_self_and_audits(db):
    from app.routers import compliance
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    db.add(EmployeeStatutory(employee_id=ravi.id, bank_account="50100000001", bank_ifsc="HDFC0000123", payment_mode="bank"))
    db.commit()
    c = client(db, [compliance.router], {"u": hr})
    r = c.put(f"/api/compliance/employees/{hr.id}/statutory", json={"bank_account": "123456789012", "bank_ifsc": "HDFC0000123"})
    assert r.status_code == 403
    r = c.put(f"/api/compliance/employees/{ravi.id}/statutory", json={"bank_account": "123456789012"})
    assert r.status_code == 200, r.text
    st = db.query(EmployeeStatutory).filter_by(employee_id=ravi.id).one()
    assert st.bank_changed_at is not None
    log = db.query(AuditLog).filter_by(action="statutory_details_updated").one()
    assert log.details["bank"]["bank_account"] == {"from": "•••••••0001", "to": "••••••••9012"}
    st.bank_changed_at = None
    db.commit()
    assert c.put(f"/api/compliance/employees/{ravi.id}/statutory", json={"uan": "100200300400"}).status_code == 200
    assert db.query(EmployeeStatutory).filter_by(employee_id=ravi.id).one().bank_changed_at is None


def test_settlement_last_day_before_joining_and_item_bounds(db):
    from app.routers import compliance
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.join_date = datetime(2026, 6, 1)
    db.commit()
    c = client(db, [compliance.router], {"u": hr})
    r = c.post("/api/compliance/settlements/preview", json={"employee_id": ravi.id, "last_working_day": "2026-05-01"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "last_working_day"
    r = c.post("/api/compliance/settlements/preview", json={"employee_id": ravi.id, "last_working_day": "2026-10-31",
                                                             "extra_items": [{"label": "Bonus", "amount": 1e12}]})
    assert r.status_code == 422
    r = c.post("/api/compliance/loans", json={"employee_id": ravi.id, "amount": 1e12, "instalment": 10,
                                              "start_year": 2026, "start_month": 11})
    assert r.status_code == 422


def test_contractor_challan_upload_is_sniffed(db, tmp_path, monkeypatch):
    from app.models.agency import Agency
    from app.routers import compliance
    monkeypatch.setattr(compliance, "_challan_dir", lambda: str(tmp_path))
    hr = make_employee(db, "Hr", role="admin")
    a = Agency(name="Shakti Manpower")
    db.add(a)
    db.commit()
    c = client(db, [compliance.router], {"u": hr})
    form = {"agency_id": str(a.id), "year": "2026", "month": "10", "kind": "pf"}
    r = c.post("/api/compliance/challans", data=form, files={"file": ("c.pdf", b"MZ not a pdf", "application/pdf")})
    assert r.status_code == 400
    r = c.post("/api/compliance/challans", data=form, files={"file": ("c.pdf", b"%PDF-1.4 ok", "application/pdf")})
    assert r.status_code == 201, r.text


# ─────────────────────────────────────────────────────────────── expenses (F07, F08, F15, F27, F28, F29)

def trip(db, hr, ravi, start="2026-11-01", end="2026-11-03", advance=2000):
    t = expenses.create_trip(db, ravi, {"from_place": "Pune", "to_place": "Delhi", "start_date": start, "end_date": end,
                                        "purpose": "Expo", "estimated_cost": 9000, "advance_amount": advance})
    expenses.trip_hr_decide(db, t, hr, True, None)
    return t


def test_travel_advance_in_a_batch_is_not_paid_again_or_cancelled(db):
    hr, other = make_employee(db, "Hr", role="admin"), make_employee(db, "Hr2", role="admin")
    ravi = make_employee(db, "Ravi")
    t = trip(db, hr, ravi)
    b = PayoutBatch(source="claims", mode="file", status="approved", created_by=other.id)
    db.add(b)
    db.flush()
    db.add(PayoutLine(batch_id=b.id, trip_id=t.id, employee_id=ravi.id, name="Ravi", amount=2000, status="ready"))
    db.commit()
    with pytest.raises(HTTPException) as e:
        expenses.pay_advance(db, t, hr, 2000)
    assert e.value.status_code == 409 and "batch" in e.value.detail
    with pytest.raises(HTTPException) as e:
        expenses.cancel_trip(db, t, ravi)
    assert e.value.status_code == 409 and "batch" in e.value.detail
    with pytest.raises(HTTPException) as e:                            # HR's own trip
        expenses.pay_advance(db, trip(db, other, hr, "2026-11-04", "2026-11-05"), hr, 2000)
    assert e.value.status_code == 403


def test_an_advance_is_recovered_only_after_the_trip(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    t = trip(db, hr, ravi, "2026-11-09", "2026-11-12")
    expenses.pay_advance(db, t, hr, 2000)
    with pytest.raises(HTTPException) as e:
        expenses.recover_advance(db, t, hr, date(2026, 11, 10))
    assert e.value.status_code == 409 and "ends on" in e.value.detail
    expenses.recover_advance(db, t, hr, date(2026, 11, 13))
    assert t.recovery_loan_id


def test_overlapping_and_far_future_trips_are_refused(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    trip(db, hr, ravi, "2026-11-20", "2026-11-25")
    for start, end in (("2026-11-22", "2026-11-23"), ("2099-01-01", "2099-01-02")):
        with pytest.raises(HTTPException) as e:
            expenses.create_trip(db, ravi, {"from_place": "Pune", "to_place": "Goa", "start_date": start,
                                            "end_date": end, "purpose": "Audit", "estimated_cost": 100})
        assert field(e) == "start_date"


def test_expense_line_rate_currency_days_and_joining(db):
    ravi = make_employee(db, "Ravi")
    ravi.join_date = datetime(2026, 11, 1)
    db.commit()
    c = expenses.create_claim(db, ravi, "Trip")
    base = {"date": date(2026, 11, 5), "category": "other", "description": "Visa fee"}
    for bad, where in (({"amount": 10_000_000, "currency": "USD", "rate": 100_000}, "rate"),
                       ({"amount": 10, "currency": "XYZ", "rate": 80}, "currency"),
                       ({"amount": 10, "date": date(2026, 10, 30)}, "date"),
                       ({"amount": 10, "category": "lodging", "days": "two"}, "days"),
                       ({"amount": float("nan")}, "amount")):
        with pytest.raises(HTTPException) as e:
            expenses.add_line(db, c, {**base, **bad})
        assert field(e) == where
    assert expenses.add_line(db, c, {**base, "amount": 10, "currency": "usd", "rate": 83.5}).base_amount == 835


def _request(path="/api/x"):
    return Request({"type": "http", "method": "POST", "path": path, "headers": [], "query_string": b"",
                    "client": ("127.0.0.1", 1)})


def test_money_moves_need_pay_hr(db):
    from app.routers import expenses as routes
    helper = make_employee(db, "Helper", role="admin")
    helper.hr_role = "assistant"                                       # 17 C: no pay area
    db.commit()
    with pytest.raises(HTTPException) as e:
        routes._pays_out(_request(), helper, db)
    assert e.value.status_code == 403
    routes._pays_out(_request(), make_employee(db, "Full", role="admin"), db)


def test_hr_notices_go_to_hr_of_the_persons_company(db):
    ind, uae, dubai = companies(db)
    group = make_employee(db, "Group", role="admin")
    gulf_hr = scoped_hr(db, "GulfHr", uae)
    helper = make_employee(db, "Helper", role="admin")
    helper.hr_role = "assistant"
    ravi = make_employee(db, "Ravi")
    db.commit()
    assert set(org_scope.hr_covering(db, ravi)) == {group.id, helper.id}
    assert org_scope.hr_covering(db, ravi, "pay") == [group.id]
    omar = make_employee(db, "Omar")
    omar.location_id = dubai.id
    db.commit()
    assert set(org_scope.hr_covering(db, omar, "pay")) == {group.id, gulf_hr.id}
    assert set(expenses._hr_ids(db, ravi.id)) == {group.id, helper.id}


def test_expense_policy_of_another_company_is_not_found(db):
    from app.routers import expenses as routes
    ind, uae, dubai = companies(db)
    hr = scoped_hr(db, "GulfHr", uae)
    org_scope.apply(db, hr)
    assert routes._entity(db, None).id == uae.id                       # their only company
    with pytest.raises(HTTPException) as e:
        routes._entity(db, ind.id)
    assert e.value.status_code in (403, 404)


# ─────────────────────────────────────────────────────────────── tax (F11, F20, F21, F34)

def test_tax_declaration_bad_numbers_are_field_errors(db):
    ravi = make_employee(db, "Ravi")
    ravi.monthly_salary, ravi.pay_basis = 50_000, "monthly"
    db.commit()
    for data, where in (({"rent": {"monthly": "abc"}}, "rent.monthly"), ({"rent": "x"}, "rent"),
                        ({"prev_employer": {"income": "x"}}, "prev_employer.income"),
                        ({"items": {"80c_ppf": "nan"}}, "items.80c_ppf"), ({"items": []}, "items")):
        with pytest.raises(HTTPException) as e:
            tax_declarations.save(db, ravi, "2026-27", data, today=date(2026, 4, 10))
        assert e.value.status_code == 422 and field(e) == where


def test_tax_rules_open_top_slab_sane_deductions_and_stale_edit(db):
    from app.routers import tax
    hr = make_employee(db, "Hr", role="admin")
    c = client(db, [tax.router], {"u": hr})
    rules = c.get("/api/tax/rules", params={"fy": "2026-27"}).json()
    new = {k: rules["new"][k] for k in ("slabs", "standard_deduction", "rebate_limit", "rebate_max", "surcharge", "cess")}
    capped = {**new, "slabs": [[400_000, 0], [1_500_000, 0.3]]}
    r = c.put("/api/tax/rules", params={"fy": "2026-27"}, json={"new": capped})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "new.slabs"
    r = c.put("/api/tax/rules", params={"fy": "2026-27"}, json={"new": {**new, "standard_deduction": -50_000}})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "new.standard_deduction"
    v = rules["version"]
    assert c.put("/api/tax/rules", params={"fy": "2026-27"}, json={"new": new}, headers={"If-Match": v}).status_code == 200
    r = c.put("/api/tax/rules", params={"fy": "2026-27"}, json={"new": new}, headers={"If-Match": v})
    assert r.status_code == 412                                        # changed since this tab opened it


def test_hr_does_not_unlock_their_own_regime(db):
    from app.routers import tax
    hr = make_employee(db, "Hr", role="admin")
    d = tax_declarations.get(db, hr, "2026-27", create=True)
    db.commit()
    c = client(db, [tax.router], {"u": hr})
    assert c.post(f"/api/tax/declarations/{d.id}/unlock").status_code == 403


# ─────────────────────────────────────────────────────────────── benefits (F12, F14, F17)

def plan_data(**kw):
    return {"name": "GMC 2026-27", "kind": "health", "valid_from": date(2026, 4, 1), "valid_to": date(2027, 3, 31),
            "premium": {"mode": "flat", "gst": 18, "flat": {"self": 5000}}, **kw}


def test_benefit_plan_bad_numbers_are_field_errors(db):
    hr = make_employee(db, "Hr", role="admin")
    for kw in ({"eligibility": {"grade_ids": ["x"]}}, {"dependants": {"children": "two"}},
               {"premium": {"mode": "age_band", "bands": [{"age_upto": "x", "amount": 1}, {"age_upto": None, "amount": 2}]}},
               {"join_days": "soon"}, {"sum_insured": float("inf")}):
        with pytest.raises(HTTPException) as e:
            benefits.save_plan(db, hr, plan_data(**kw))
        assert e.value.status_code == 422


def test_an_ended_plan_is_not_running(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    p = benefits.save_plan(db, hr, plan_data(valid_from=date(2025, 4, 1), valid_to=date(2026, 3, 31)))
    assert benefits.eligible(db, p, ravi, date(2026, 11, 10)) == "The plan is not running"
    assert benefits.eligible(db, p, ravi, date(2025, 1, 15)) == "The plan is not running"     # > 60 days ahead
    assert benefits.eligible(db, p, ravi, date(2025, 3, 1)) is None                           # pre-enrolment


def test_month_13_is_a_field_error_not_a_500(db):
    from app.routers import accounting_apps, benefits as routes, dues
    hr = make_employee(db, "Hr", role="admin")
    p = benefits.save_plan(db, hr, plan_data())
    c = client(db, [routes.router, dues.router, accounting_apps.router], {"u": hr})
    assert c.get("/api/benefits/report", params={"plan_id": p.id, "year": 2026, "month": 13}).status_code == 422
    assert c.get("/api/benefits/endorsements", params={"plan_id": p.id, "year": 2026, "month": 13}).status_code == 422
    assert c.get("/api/compliance/calendar", params={"year": 0, "month": 5}).status_code == 422


# ─────────────────────────────────────────────────────────────── dues (F10, M14)

def test_challan_amount_nan_duplicate_and_old_dates(db):
    d = SimpleNamespace(kind="pf", due_date=date(2026, 11, 15), challans=[])
    for amount in ("nan", "inf", 1e12):
        with pytest.raises(HTTPException) as e:
            statutory_dues.clean_challan(d, {"amount": amount, "paid_on": "2026-11-09", "reference": "TRRN1234"})
        assert field(e) == "amount"
    with pytest.raises(HTTPException) as e:
        statutory_dues.clean_challan(d, {"amount": 10, "paid_on": "2020-01-01", "reference": "TRRN1234"})
    assert field(e) == "paid_on"


def test_challans_are_scoped_and_the_file_goes_after_the_row(db, tmp_path):
    from app.routers import dues
    ind, uae, dubai = companies(db)
    hr = make_employee(db, "Hr", role="admin")
    due = StatutoryDue(entity_id=uae.id, kind="pf", year=2026, month=10, amount=100, due_date=date(2026, 11, 15))
    db.add(due)
    db.flush()
    f = tmp_path / "c.pdf"
    f.write_bytes(b"%PDF-1.4")
    ch = StatutoryChallan(due_id=due.id, reference="TRRN1", amount=100, paid_on=date(2026, 11, 9), file_path=str(f),
                          created_by=hr.id)
    db.add(ch)
    db.commit()
    with pytest.raises(HTTPException) as e:                            # the same challan again
        statutory_dues.add_challan(db, hr, due, {"amount": 100, "paid_on": "2026-11-09", "reference": "TRRN1"})
    assert field(e) == "reference"
    india_hr = scoped_hr(db, "IndiaHr", ind)
    org_scope.apply(db, india_hr)
    with pytest.raises(HTTPException) as e:
        dues._challan(db, ch.id)
    assert e.value.status_code == 404
    org_scope.apply(db, hr)
    statutory_dues.delete_challan(db, hr, dues._challan(db, ch.id))
    assert not f.exists() and db.get(StatutoryChallan, ch.id) is None


def test_dues_file_kind_by_content():
    from app.routers.dues import file_kind
    assert file_kind(b"%PDF-1.7") == "pdf" and file_kind(b"\x89PNG\r\n\x1a\nxx") == "png"
    assert file_kind(b"\xff\xd8\xff\xe0") == "jpg" and file_kind(b"MZ\x90\x00") is None


# ─────────────────────────────────────────────────────────────── payees (F22, F23, F24, F35, M15)

def test_payee_bill_dates_cancel_twice_and_certificates(db):
    maker, checker = make_employee(db, "Maker", role="admin"), make_employee(db, "Checker", role="admin")
    p = payee_tds.save_payee(db, maker, {"name": "Asha Rao", "pan": "ABCPR1234K", "category": "technical"})
    with pytest.raises(HTTPException) as e:
        payee_tds.save_bill(db, maker, {"payee_id": p.id, "number": "OLD", "bill_date": date(1950, 1, 1), "amount": 10})
    assert field(e) == "bill_date"
    b = payee_tds.save_bill(db, maker, {"payee_id": p.id, "number": "A1", "bill_date": date(2026, 10, 1), "amount": 100})
    payee_tds.cancel(db, maker, b, "typo")
    with pytest.raises(HTTPException) as e:
        payee_tds.cancel(db, maker, b, "again")
    assert e.value.status_code == 409
    cert = {"number": "ABCDE12345", "rate": 1, "limit": 100000, "valid_from": "2026-04-01", "valid_to": "2027-03-31"}
    payee_tds.add_certificate(db, maker, p, cert)
    with pytest.raises(HTTPException) as e:
        payee_tds.add_certificate(db, maker, p, cert)
    assert field(e) == "number"
    assert db.query(AuditLog).filter_by(action="payee_certificate_added").count() == 1


def test_payee_certificate_delete_is_scoped_and_logged(db):
    from app.routers import payees
    ind, uae, dubai = companies(db)
    group = make_employee(db, "Group", role="admin")
    p = payee_tds.save_payee(db, group, {"name": "Gulf Vendor", "pan": "ABCPG1234K", "category": "technical",
                                         "entity_id": uae.id})
    p.entity_id = uae.id
    db.commit()
    payee_tds.add_certificate(db, group, p, {"number": "ABCDE12345", "rate": 1, "limit": 1000,
                                             "valid_from": "2026-04-01", "valid_to": "2027-03-31"})
    cid = p.certificates[0].id
    india_hr = scoped_hr(db, "IndiaHr", ind)
    who = {"u": india_hr}
    c = client(db, [payees.router], who)
    org_scope.apply(db, india_hr)
    assert c.delete(f"/api/payees/certificates/{cid}").status_code == 404
    org_scope.apply(db, group)
    who["u"] = group
    assert c.delete(f"/api/payees/certificates/{cid}").status_code == 200
    assert db.query(AuditLog).filter_by(action="payee_certificate_deleted").count() == 1


def test_an_approved_bills_file_is_not_replaced(db, tmp_path, monkeypatch):
    from app.routers import employees, payees
    monkeypatch.setattr(employees, "EMPLOYEE_DOCS_DIR", str(tmp_path))
    maker, checker = make_employee(db, "Maker", role="admin"), make_employee(db, "Checker", role="admin")
    p = payee_tds.save_payee(db, maker, {"name": "Asha Rao", "pan": "ABCPR1234K", "category": "technical"})
    b = payee_tds.save_bill(db, maker, {"payee_id": p.id, "number": "A1", "bill_date": date(2026, 10, 1), "amount": 100})
    payee_tds.approve(db, checker, b)
    c = client(db, [payees.router], {"u": maker})
    assert c.post(f"/api/payees/bills/{b.id}/file", files={"file": ("b.pdf", b"%PDF-1.4 a", "application/pdf")}).status_code == 200
    r = c.post(f"/api/payees/bills/{b.id}/file", files={"file": ("c.pdf", b"%PDF-1.4 b", "application/pdf")})
    assert r.status_code == 409
    assert db.query(AuditLog).filter_by(action="payee_bill_file_saved").count() == 1


def test_accounting_apps_of_another_company_are_not_found(db):
    from app.models.integrations import Connector
    from app.routers import accounting_apps
    ind, uae, dubai = companies(db)
    app_ = Connector(kind="xero", name="Xero UAE", entity_id=uae.id)
    db.add(app_)
    db.commit()
    org_scope.apply(db, scoped_hr(db, "IndiaHr", ind))
    with pytest.raises(HTTPException) as e:
        accounting_apps._app(db, app_.id)
    assert e.value.status_code == 404


# ─────────────────────────────────────────────────────────────── pay inputs, structures (F05, F25, F26, F34, F39)

def test_pay_input_twice_and_outside_employment(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.join_date = datetime(2026, 9, 15)
    db.commit()
    monthly_inputs.add_input(db, hr, ravi, 2026, 11, "bonus", 5000)
    with pytest.raises(HTTPException) as e:
        monthly_inputs.add_input(db, hr, ravi, 2026, 11, "bonus", 5000)
    assert field(e) == "amount"
    monthly_inputs.add_input(db, hr, ravi, 2026, 11, "bonus", 2500)    # a different amount is fine
    with pytest.raises(HTTPException) as e:
        monthly_inputs.add_input(db, hr, ravi, 2026, 8, "bonus", 100)
    assert field(e) == "month"


def test_structures_of_another_company_and_name_wildcards(db):
    ind, uae, dubai = companies(db)
    other = LegalEntity(name="ABC Pune", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, rules={})
    db.add(other)
    db.commit()
    group = make_employee(db, "Group", role="admin")
    s = salary_structure.save_structure(db, group, {"name": "Factory worker", "entity_id": other.id,
                                                    "components": salary_structure.structures(db)[0]["components"]})
    shared = db.query(SalaryStructure).filter(SalaryStructure.entity_id.is_(None)).first()
    assert salary_structure.save_structure(db, group, {"name": "Fact%", "entity_id": other.id,
                                                       "components": s.components}).id   # % is not a wildcard
    with pytest.raises(HTTPException) as e:
        salary_structure.save_structure(db, group, {"name": "factory WORKER", "entity_id": other.id,
                                                    "components": s.components})
    assert field(e) == "name"
    org_scope.apply(db, scoped_hr(db, "IndiaHr", ind))
    with pytest.raises(HTTPException) as e:
        salary_structure.structure_for(db, s.id)
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:
        salary_structure.structure_for(db, shared.id, change=True)
    assert e.value.status_code == 403
    assert s.id not in [x["id"] for x in salary_structure.structures(db)]


def test_structure_edit_needs_the_version_it_was_opened_at(db):
    from app.routers import salary
    hr = make_employee(db, "Hr", role="admin")
    c = client(db, [salary.router], {"u": hr})
    s = c.get("/api/salary/structures").json()[0]
    assert c.put(f"/api/salary/structures/{s['id']}", json={"description": "A"}, headers={"If-Match": s["updated_at"]}).status_code == 200
    assert c.put(f"/api/salary/structures/{s['id']}", json={"description": "B"}, headers={"If-Match": s["updated_at"]}).status_code == 412


def test_calculator_regime_and_gross(db):
    salary_structure.ensure_starters(db)
    sid = salary_structure.structures(db)[0]["id"]
    for data, where in (({"structure_id": sid, "gross": 30000, "regime": "xyz"}, "regime"),
                        ({"structure_id": sid, "gross": float("nan")}, "gross"),
                        ({"structure_id": sid, "gross": 1e12}, "gross"),
                        ({"structure_id": sid, "ctc_annual": float("inf")}, "ctc_annual")):
        with pytest.raises(HTTPException) as e:
            salary_structure.calculator(db, data)
        assert field(e) == where


def test_same_pay_assignment_far_ahead_is_refused(db, monkeypatch):
    from app.services import job_changes
    monkeypatch.setattr(job_changes, "today", lambda: date(2026, 11, 10))
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.monthly_salary = 30_000
    db.commit()
    with pytest.raises(HTTPException) as e:
        salary_structure._dated_pay(db, hr, ravi, 30_000, date(2099, 12, 1), "x")
    assert field(e) == "from_month"


# ─────────────────────────────────────────────────────────────── Gulf (F30, L6)

def test_gulf_allowance_guards_and_csv_cells(db):
    from app.routers import gulf
    ind, uae, dubai = companies(db)
    hr = make_employee(db, "Hr", role="admin")
    omar, ravi = make_employee(db, "Omar"), make_employee(db, "Ravi")
    omar.location_id, omar.join_date = dubai.id, datetime(2026, 1, 1)
    db.commit()
    c = client(db, [gulf.router], {"u": hr})
    body = {"kind": "housing", "amount": 2000, "effective_from": "2026-02-01"}
    assert c.post(f"/api/gulf/employees/{ravi.id}/allowances", json=body).status_code == 409      # not Gulf
    r = c.post(f"/api/gulf/employees/{omar.id}/allowances", json=body)
    assert r.status_code == 201, r.text
    assert c.post(f"/api/gulf/employees/{omar.id}/allowances", json=body).status_code == 422      # same start
    assert c.post(f"/api/gulf/employees/{omar.id}/allowances",
                  json={**body, "effective_from": "2025-06-01"}).status_code == 422             # before joining
    db.add(PayrollRecord(employee_id=omar.id, year=2026, month=3, status="final", net_salary=1000))
    db.commit()
    assert c.delete(f"/api/gulf/allowances/{r.json()['id']}").status_code == 409                 # paid in a final month
    from app.services import gulf_bank_files
    assert gulf_bank_files._csv(["=HYPERLINK(1)", "-12.50", "+971", "Omar"]) == "'=HYPERLINK(1),-12.50,'+971,Omar"
    assert gulf_bank_files._rfc4180([["@x", None, 5]]) == "'@x,,5\r\n"


# ─────────────────────────────────────────────────────────────── assets (F06, F31, F34, F36)

def laptop(db, hr, **kw):
    assets.ensure_defaults(db)
    from app.models.asset import AssetCategory
    cat = db.query(AssetCategory).filter(AssetCategory.name == "Laptop").one()
    return assets.create(db, hr, {"category_id": cat.id, "name": "Dell Latitude", "cost": 72_000,
                                  "purchase_date": "2025-06-15", **kw})


def test_assets_are_scoped_by_site_and_reported_per_currency(db):
    ind, uae, dubai = companies(db)
    group = make_employee(db, "Group", role="admin")
    a = laptop(db, group, serial="IN1")
    b = laptop(db, group, serial="AE1", location_id=dubai.id)
    assert (a.currency, b.currency) == ("INR", "AED")
    a_tag = a.tag
    rep = assets.report(db, group)
    assert {t["currency"]: t["cost"] for t in rep["totals"]} == {"INR": 72_000, "AED": 72_000}
    assert rep["book_value"] is None and rep["currency"] is None
    org_scope.apply(db, scoped_hr(db, "IndiaHr", ind))
    assert [x.tag for x in db.query(Asset).all()] == [a_tag]
    rep = assets.report(db, group)
    assert rep["currency"] == "INR" and rep["totals"] == [{"currency": "INR", "cost": 72_000, "book_value": rep["book_value"]}]


def test_asset_dates_category_names_exit_charge_and_retired(db):
    from app.routers import assets as routes
    hr = make_employee(db, "Hr", role="admin")
    with pytest.raises(HTTPException) as e:
        laptop(db, hr, warranty_end="2025-01-01")
    assert field(e) == "warranty_end"
    a = laptop(db, hr, serial="S1")
    with pytest.raises(HTTPException) as e:
        assets.update(db, hr, a, {"amc_end": "2024-12-31"})
    assert field(e) == "amc_end"
    ravi = make_employee(db, "Ravi")
    assets.assign(db, hr, a, ravi.id)
    with pytest.raises(HTTPException) as e:
        assets.set_exit_charge(db, hr, a, 1e12, None)
    assert field(e) == "amount"
    c = client(db, [routes.router], {"u": hr})
    cats = c.get("/api/assets/meta").json()["categories"]
    r = c.put(f"/api/assets/categories/{cats[0]['id']}", json={"name": cats[1]["name"].upper()})
    assert r.status_code == 422
    v = c.get(f"/api/assets/{a.id}").json()["version"]
    assert c.put(f"/api/assets/{a.id}", json={"notes": "A"}, headers={"If-Match": v}).status_code == 200
    assert c.put(f"/api/assets/{a.id}", json={"notes": "B"}, headers={"If-Match": v}).status_code == 412
    b = laptop(db, hr, serial="S2")
    assets.retire(db, hr, b, "Broken")
    with pytest.raises(HTTPException) as e:
        assets.update(db, hr, b, {"notes": "x"})
    assert e.value.status_code == 409


# ─────────────────────────────────────────────────────────────── API fuzz follow-up

def test_webhook_odd_bodies_and_signatures_are_refused_not_500(db):
    from app.services import razorpayx
    db.add(CompanyBankAccount(entity_id=None, account_number="1", ifsc="YESB0CMSNOC", provider="razorpayx",
                              rzp_webhook_secret=secretbox.seal("whsec")))
    db.commit()
    for body in (b'"payload"', b'{"payload": "x"}', b'{"payload": {"payout": {"entity": {"id": ["a"]}}}}',
                 b'{"payload": {"payout": [1]}}', b'[1, 2]'):
        with pytest.raises(HTTPException) as e:
            payouts.webhook(db, body, "forged")
        assert e.value.status_code == 401, body
    assert razorpayx.verify_signature(b"x", "été", "whsec") is False             # non-ASCII header
    assert razorpayx.verify_signature(b"x", None, "whsec") is False
    st, utr, why = razorpayx.line_status({"status": "failed", "status_details": ["x"], "utr": ["u"], "failure_reason": "No"})
    assert (st, utr, why) == ("failed", None, "No")


def test_payee_ledger_and_certificates_bound_the_tax_year(db):
    from app.routers import payees as routes
    from app.routers import tds_certificates as certs
    hr = make_employee(db, "Hr", role="admin")
    c = client(db, [routes.router, certs.router], {"u": hr})
    assert c.get("/api/payees/ledger", params={"tax_year": 9999}).status_code == 422
    assert c.get("/api/payees/tds-rates", params={"tax_year": 9999}).status_code == 422
    assert c.get("/api/payees/tds-certificates", params={"tax_year": 2026, "quarter": 5}).status_code == 422
    assert c.get("/api/payees/ledger", params={"tax_year": 2026}).status_code == 200


def test_settlement_with_a_huge_stored_loan_is_refused_not_inf(db):
    from app.models.compliance import EmployeeLoan
    from app.routers import compliance
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    for _ in range(2):
        db.add(EmployeeLoan(employee_id=ravi.id, kind="loan", amount=1e308, instalment=1e308, start_year=2026, start_month=1))
    db.commit()
    c = client(db, [compliance.router], {"u": hr})
    body = {"employee_id": ravi.id, "last_working_day": "2026-10-31"}
    r = c.post("/api/compliance/settlements/preview", json=body)
    assert r.status_code == 422 and "Out of range" in r.json()["detail"]
    assert c.post("/api/compliance/settlements", json=body).status_code == 422
    assert compliance._total([{"label": "A", "amount": 10.5}, {"label": "B", "amount": -0.5}]) == 10.0


def test_rate_tables_refuse_odd_shapes_and_huge_numbers(db):
    from app.routers import compliance
    for data in ({"slabs": [None]}, {"slabs": [{"upto": None, "amount": 1e300}]}, {"slabs": [{"upto": None, "amount": 200}],
                                                                                    "exemptions": 5}):
        with pytest.raises(HTTPException) as e:
            compliance._check_rate_data("pt", data)
        assert e.value.status_code == 400
    for data in ({"months": [6], "tiers": "x"}, {"months": [6], "tiers": [[1]]}, {"months": [6], "employee": 1e300, "employer": 1},
                 {"months": [True], "employee": 1, "employer": 1}):
        with pytest.raises(HTTPException):
            compliance._check_rate_data("lwf", data)
    assert compliance._check_rate_data("lwf", {"months": [6, 12], "employee": 6, "employer": 18})["employee"] == 6


def test_expense_policy_overrides_are_typed(db):
    from app.routers import expenses as routes
    companies(db)
    hr = make_employee(db, "Hr", role="admin")
    c = client(db, [routes.router], {"u": hr})
    assert c.put("/api/expenses/policy", json={"overrides": [[None]]}).status_code == 422
    assert c.put("/api/expenses/policy", json={"overrides": [None]}).status_code == 422
    r = c.put("/api/expenses/policy", json={"km_rates": [1]})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "km_rates"
    r = c.put("/api/expenses/policy", json={"overrides": [{"match": "grade", "value": "M1", "category": "lodging",
                                                            "limit_per_day": 5000}]})
    assert r.status_code == 200, r.text
    assert r.json()["overrides"][0]["limit_per_day"] == 5000


def test_minimum_wage_state_amounts_dates_and_daily_within_monthly(db):
    from app.models.org import MinimumWage
    from app.routers import compliance
    from app.services import india_compliance
    hr = make_employee(db, "Hr", role="admin")
    c = client(db, [compliance.router], {"u": hr})
    good = {"state": "mh", "skill_grade": "skilled", "monthly": 20000, "daily": 770,
            "effective_from": (date.today() - timedelta(days=30)).isoformat()}

    def bad(**kw):
        r = c.post("/api/compliance/minimum-wages", json={**good, **kw})
        assert r.status_code == 422, (kw, r.text)
        return r.json()["detail"][0]["loc"][-1]

    assert bad(state="ZZ") == "state"
    assert bad(monthly=0.01) == "monthly"
    assert bad(daily=0.01) == "daily"
    assert bad(effective_from="1970-01-01") == "effective_from"
    assert bad(daily=30000) == "daily"                                    # above the monthly one
    r = c.post("/api/compliance/minimum-wages", json=good)
    assert r.status_code == 201 and r.json()["state"] == "Maharashtra"
    assert c.put(f"/api/compliance/minimum-wages/{r.json()['id']}", json={"daily": 25000}).status_code == 422
    assert db.get(MinimumWage, r.json()["id"]).daily == 770
    db.query(Location).filter_by(name="Head Office").one().state = "MH"          # a site typed with the code
    db.add(Location(name="Test Plant", timezone="Asia/Kolkata", is_active=True, state="QA State"))
    db.commit()
    assert c.post("/api/compliance/minimum-wages", json={**good, "state": "QA State"}).status_code == 201
    ravi = make_employee(db, "Ravi")
    ravi.skill_grade, ravi.monthly_salary = "skilled", 15000
    db.commit()
    mw = india_compliance.minimum_wage_check(db, ravi, date.today())
    assert mw is not None and mw.below


def test_pay_grade_and_revision_budget_are_capped(db):
    from app.services import job_changes, pay_revision
    hr = make_employee(db, "Hr", role="admin")
    for bad in (1e12, float("inf"), float("nan")):
        with pytest.raises(HTTPException) as e:
            job_changes.save_grade(db, hr, {"name": "G1", "min_pay": 1, "mid_pay": 2, "max_pay": bad})
        assert field(e) == "max_pay"
    assert job_changes.save_grade(db, hr, {"name": "G1", "min_pay": 1, "mid_pay": 2, "max_pay": 3}).max_pay == 3
    base = {"name": "Increment 2027", "effective_date": "2027-04-01"}
    for kind, value in (("amount", 1e12), ("amount", float("nan")), ("percent", 101)):
        with pytest.raises(HTTPException) as e:
            pay_revision._clean(db, {**base, "budget_kind": kind, "budget_value": value}, None)
        assert field(e) == "budget_value"
    assert pay_revision._clean(db, {**base, "budget_kind": "amount", "budget_value": 500_000}, None)["budget_value"] == 500_000


# ─────────────────────────────────────────────────────────────── F16: the year statement and the monthly TDS

def test_year_statement_uses_the_monthly_tds_basis(db, monkeypatch):
    """March's TDS working (all the year's actuals) and the year statement give the same taxable income and tax:
    basic with DA (wage lines), the group health premium in 80D, the old payroll's months (28 P)."""
    from app.models.payroll import YtdFigure
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.monthly_salary, ravi.pay_basis = 70_000, "monthly"
    db.commit()
    fy, march = "2026-27", date(2027, 3, 31)
    tax_declarations.save(db, ravi, fy, {"regime": "old", "rent": {"monthly": 25_000, "months": 12, "metro": True,
                                                                     "landlord_name": "S. Kulkarni", "landlord_pan": "ABCDE1234F"}},
                          today=date(2026, 4, 10))
    jpg = b"\xff\xd8\xff\xe0" + b"1" * 100
    p = tax_declarations.add_proof(db, ravi, fy, "rent", 300_000, "rent.jpg", jpg, today=date(2027, 1, 5))
    tax_declarations.review_proof(db, p, hr, "accepted", 300_000, "")
    monkeypatch.setattr(benefits, "fy_premium", lambda db, emp, start: {"self": 12_000.0, "parents": 0.0})
    db.add(YtdFigure(employee_id=ravi.id, year=2026, month=4, gross=70_000, basic=50_000, hra=20_000, pf=1_800,
                     pt=200, tds=1_000, source="old payroll"))                    # April: paid by the old payroll
    base = dict(active_hours=0, expected_hours=0, overtime_pay=0, bonus=0, employer_pf=0, esi=0, deductions=0, tax=0,
                leave_deduction=0, lop_days=0, net_salary=0)
    recs = {}
    for y, m in [(2026, m) for m in range(5, 13)] + [(2027, m) for m in (1, 2, 3)]:
        recs[(y, m)] = PayrollRecord(employee_id=ravi.id, year=y, month=m, gross_salary=70_000, basic_salary=30_000,
                                     earning_items=[{"code": "da", "label": "DA", "amount": 20_000, "wage": True}],
                                     hra=20_000, employee_pf=1_800, professional_tax=200, tds=1_000, status="final",
                                     finalized_at=datetime(y, m, 28), **base)
        db.add(recs[(y, m)])
    db.commit()
    now = {"gross": 70_000, "basic": 50_000, "hra": 20_000, "pf": 1_800, "pt": 200}       # March, as payroll passes it
    tx = tax_declarations.tds_inputs(db, ravi, 2027, 3, current=now, today=march)
    _, info = income_tax.monthly_tds(db, ravi, 2027, 3, 70_000, 70_000, regime=tx["regime"], other_income=tx["other_income"],
                                     deductions=tx["deductions"], prior_tds=tx["prior_tds"],
                                     exclude_record_id=recs[(2027, 3)].id)
    st = tax_declarations.statement(db, ravi, fy)
    assert st["gross"] == info["annual_gross"] == 840_000
    assert st["deductions_total"] == info["deductions"] == tx["deductions"]
    assert st["taxable"] == info["taxable"] and st["tax"] == info["annual_tax"]
    assert st["tds"] == 12_000 and len(st["months"]) == 12
    by = {x["code"]: x["counted"] for x in st["deductions"]}
    assert by["hra"] == 240_000 and by["80d_self"] == 12_000           # HRA on basic + DA; the group premium
    assert st["months"][0] == {"month": "2026-04", "gross": 70_000, "tds": 1_000, "previous_payroll": True}
    from app.services import tax_statement_pdf
    assert tax_statement_pdf.build(st, "Acme").startswith(b"%PDF")
