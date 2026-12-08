"""Roadmap 28 M: benefits and group insurance: plans, eligibility (type, probation, ESI, agency), dependants'
rules, the premium (flat with GST and shares, by age band, per thousand of a CTC multiple, a top-up), the
joining / window / life-event changes with pay HR's approval, mandatory enrolment and leavers, the payroll
deduction (monthly / at once), the CTC line, 80D, the settlement refund, the insurer's endorsements, e-cards,
the journal, renewal and the routes.

    pytest tests/test_benefits.py -v
"""
import io
import zipfile
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import app.models.advance  # noqa: F401
import app.models.benefits  # noqa: F401
import app.models.dues  # noqa: F401
import app.models.pay_inputs  # noqa: F401
import app.models.payee  # noqa: F401
import app.models.payout  # noqa: F401
import app.models.salary  # noqa: F401
from app.models.attendance import AttendanceLog
from app.models.benefits import BenefitCard, BenefitEnrolment, Dependant
from app.services import benefits as svc
from app.services import location_service, payroll_service
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
FY = (date(2026, 4, 1), date(2027, 3, 31))
NOW = {"t": datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))}


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    NOW["t"] = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: NOW["t"].astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(svc, "cards_dir", lambda: str(tmp_path))


def plan(db, hr, **kw):
    data = {"name": "GMC 2026-27", "kind": "health", "insurer": "Star Health", "policy_no": "P-1",
            "valid_from": FY[0], "valid_to": FY[1], "sum_insured": 300000, "mandatory": False,
            "premium": {"mode": "flat", "gst": 18, "flat": {"self": 5000, "spouse": 5000, "child": 3000, "parent": 10000}},
            "window_from": date(2026, 11, 1), "window_to": date(2026, 11, 30), **kw}
    return svc.save_plan(db, hr, data)


def person(db, name="Ravi", salary=50_000.0, joined=date(2026, 4, 1)):
    e = make_employee(db, name)
    e.monthly_salary, e.employee_code, e.join_date = salary, f"E{name}", datetime.combine(joined, time())
    e.date_of_birth = date(1990, 5, 1)
    db.commit()
    return e


def family(db, e, *rels):
    out = []
    for i, r in enumerate(rels):
        dob = {"child": date(2018, 1, 1), "spouse": date(1992, 1, 1)}.get(r, date(1960, 1, 1))
        out.append(svc.save_dependant(db, e, {"name": f"{r.title()} {i}", "relation": r, "date_of_birth": dob}))
    return out


# ─────────────────────────────────────────────────────────────── plans, eligibility, dependants, premium

def test_plan_checks_and_eligibility(db):
    from app.models.agency import Agency
    hr = make_employee(db, "Hr", role="admin")
    with pytest.raises(HTTPException):
        plan(db, hr, valid_to=date(2026, 1, 1))
    with pytest.raises(HTTPException):
        plan(db, hr, premium={"mode": "age_band", "bands": [{"age_upto": 35, "amount": 1}]})   # no top band
    p = plan(db, hr, eligibility={"employment_types": ["permanent"], "after_probation": True})
    assert p.eligibility["exclude_esi"] is True                                # health: ESI staff left out
    e = person(db)
    e.employment_type = "contract"
    db.commit()
    assert svc.eligible(db, p, e) == "Not for this employment type"
    e.employment_type, e.employment_status = "permanent", "probation"
    db.commit()
    assert svc.eligible(db, p, e) == "From confirmation"
    e.employment_status = "confirmed"
    db.commit()
    assert svc.eligible(db, p, e) is None
    low = person(db, "Low", salary=15_000)
    low.employment_type = "permanent"
    db.commit()
    assert svc.eligible(db, p, low) == "Covered by ESI"
    ag = Agency(name="Shakti")
    db.add(ag)
    db.commit()
    e.agency_id = ag.id
    db.commit()
    assert "agency" in svc.eligible(db, p, e)


def test_dependants_rules(db):
    hr = make_employee(db, "Hr", role="admin")
    p = plan(db, hr)
    e = person(db)
    s, c1, c2, c3 = family(db, e, "spouse", "child", "child", "child")
    svc.check_dependants(p, [s, c1, c2], FY[0])
    with pytest.raises(HTTPException) as x:
        svc.check_dependants(p, [c1, c2, c3], FY[0])
    assert "2 children" in x.value.detail[0]["msg"]
    old = svc.save_dependant(db, e, {"name": "Big", "relation": "child", "date_of_birth": date(2005, 1, 1)})
    old.date_of_birth = date(1995, 1, 1)                     # saving one this old is refused; a plan checks too
    with pytest.raises(HTTPException) as x:
        svc.check_dependants(p, [old], FY[0])
    assert "up to 25" in x.value.detail[0]["msg"]
    f, fil = family(db, e, "father", "father_in_law")
    with pytest.raises(HTTPException) as x:
        svc.check_dependants(p, [f, fil], FY[0])
    assert "not both" in x.value.detail[0]["msg"]
    other = person(db, "Other")
    with pytest.raises(HTTPException):
        svc.preview(db, other, p, [s.id], None)                                 # not your family


def test_premium_flat_age_band_ctc_multiple_and_top_up(db):
    hr = make_employee(db, "Hr", role="admin")
    p = plan(db, hr, top_ups=[{"code": "topup5", "label": "5 lakh top-up", "sum_insured": 500000, "premium": 2000}])
    e = person(db)
    s, c, f = family(db, e, "spouse", "child", "father")
    x = svc.premium(db, p, e, [s, c, f], "topup5")
    assert x["base"] == 5000 + 5000 + 3000 + 10000 + 2000 and x["total"] == round(25000 * 1.18, 2)
    assert x["employer"] == round(13000 * 1.18, 2)                             # self, spouse, child: 100 %
    assert x["employee"] == round(10000 * 1.18 + 2000 * 1.18, 2)                # the parent and the top-up
    band = plan(db, hr, name="Band", premium={"mode": "age_band", "gst": 18, "bands": [
        {"age_upto": 35, "amount": 4000}, {"age_upto": 60, "amount": 6000}, {"age_upto": None, "amount": 15000}]})
    y = svc.premium(db, band, e, [f])
    assert [m["premium"] for m in y["members"]] == [4000, 15000]               # 35 and 66 on the plan's start
    life = plan(db, hr, name="GTL", kind="life", cover_type="ctc_multiple", ctc_multiple=3,
                premium={"mode": "per_thousand", "rate": 1.2, "gst": 18})
    z = svc.premium(db, life, e, [])
    assert z["sum_insured"] == 50000 * 12 * 3 and z["total"] == round(1800000 / 1000 * 1.2 * 1.18, 2)
    assert life.dependants["children"] == 0


# ─────────────────────────────────────────────────────────────── changes

def test_join_window_life_event_and_approval(db):
    hr = make_employee(db, "Hr", role="admin")
    p = plan(db, hr)
    e = person(db, joined=date(2026, 11, 2))
    s, = family(db, e, "spouse")
    c = svc.ask(db, e, p, {"reason": "joining", "dependant_ids": [s.id]})
    assert c.status == "requested" and c.effective == date(2026, 11, 2) and c.preview["employee"] == 0
    with pytest.raises(HTTPException):
        svc.ask(db, e, p, {"reason": "window"})                                 # one waiting at a time
    with pytest.raises(HTTPException) as x:
        svc.approve(db, e, c)                                                  # not your own
    assert x.value.status_code == 403
    svc.approve(db, hr, c)
    en = db.query(BenefitEnrolment).filter_by(employee_id=e.id).one()
    assert en.from_date == date(2026, 11, 2) and en.dependant_ids == [s.id] and en.employer_year == 11800
    kid, = family(db, e, "child")
    with pytest.raises(HTTPException):                                         # the event is too old
        svc.ask(db, e, p, {"reason": "life_event", "event": "birth", "event_date": date(2026, 9, 1),
                           "dependant_ids": [s.id, kid.id]})
    c2 = svc.ask(db, e, p, {"reason": "life_event", "event": "birth", "event_date": date(2026, 11, 5),
                            "dependant_ids": [s.id, kid.id]})
    svc.approve(db, hr, c2)
    rows = db.query(BenefitEnrolment).filter_by(employee_id=e.id).order_by(BenefitEnrolment.id).all()
    assert rows[0].to_date == date(2026, 11, 4) and rows[1].from_date == date(2026, 11, 5)
    c3 = svc.ask(db, e, p, {"reason": "window", "action": "leave"})
    with pytest.raises(HTTPException):
        svc.reject(db, hr, c3, "")
    svc.reject(db, hr, c3, "Keep the cover")
    assert c3.status == "rejected"
    NOW["t"] = datetime(2026, 12, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    with pytest.raises(HTTPException) as x:
        svc.ask(db, e, p, {"reason": "window", "dependant_ids": [s.id]})
    assert "not open" in x.value.detail


def test_mandatory_enrolment_and_leavers(db):
    hr = make_employee(db, "Hr", role="admin")
    p = plan(db, hr, mandatory=True, eligibility={"exclude_esi": False})
    e = person(db)
    late = person(db, "Late", joined=date(2026, 8, 10))
    assert svc.enrol_eligible(db, p, date(2026, 11, 10)) >= 2
    assert db.query(BenefitEnrolment).filter_by(employee_id=late.id).one().from_date == date(2026, 8, 10)
    with pytest.raises(HTTPException):
        svc.ask(db, e, p, {"reason": "window", "action": "leave"})             # mandatory: can't leave
    e.last_working_day = date(2026, 11, 5)
    db.commit()
    assert svc.run_daily(db, date(2026, 11, 10))["ended"] == 1
    assert db.query(BenefitEnrolment).filter_by(employee_id=e.id).one().to_date == date(2026, 11, 5)


# ─────────────────────────────────────────────────────────────── pay, CTC, tax, settlement

def work(db, emp, month=10):
    for d in range(1, 32):
        try:
            day = date(2026, month, d)
        except ValueError:
            break
        if day.weekday() != 6:
            db.add(AttendanceLog(employee_id=emp.id, date=day, login_time=datetime.combine(day, time(10)),
                                 logout_time=datetime.combine(day, time(19))))
    db.commit()


def test_payroll_deduction_ctc_line_and_80d(db):
    from app.services import salary_structure, tax_declarations
    hr = make_employee(db, "Hr", role="admin")
    p = plan(db, hr)
    e = person(db)
    s, f = family(db, e, "spouse", "father")
    svc.ask(db, e, p, {"reason": "hr", "effective": date(2026, 10, 1), "dependant_ids": [s.id, f.id]}, by=hr)
    en = db.query(BenefitEnrolment).filter_by(employee_id=e.id).one()
    assert en.employee_year == 11800 and en.employer_year == 11800
    items = svc.month_items(db, e.id, 2026, 10)
    assert items == [{"kind": "benefit", "label": "GMC 2026-27 (your share)", "amount": round(11800 * 31 / 365, 2)}]
    assert svc.month_items(db, e.id, 2026, 9) == []
    work(db, e)
    fields, _ = payroll_service.calculate(db, e, 10, 2026)
    assert any(i["kind"] == "benefit" for i in fields["deduction_items"])
    ctx = salary_structure.ctx_for(db, e, on=date(2026, 11, 1))
    assert ctx.insurance_employer == round(11800 * 365 / 365 / 12, 2)
    br = salary_structure.compute(salary_structure.STARTERS[1]["components"], 50_000, ctx)
    assert br.amount("insurance") == ctx.insurance_employer
    fy = svc.fy_premium(db, e, 2026)
    assert fy["parents"] == round(11800 * 182 / 365, 2) and fy["self"] == 0
    ann = tax_declarations.annual(db, e, 2026, 11)
    ded = tax_declarations.deductions(db, None, "2026-27", ann, "old", False)
    assert any(l["code"] == "80d_parents" and l["counted"] == min(fy["parents"], 25000) for l in ded["lines"])


def test_once_recovery_and_the_settlement_refund(db):
    hr = make_employee(db, "Hr", role="admin")
    p = plan(db, hr, recovery="once")
    e = person(db)
    f, = family(db, e, "father")
    svc.ask(db, e, p, {"reason": "hr", "effective": date(2026, 10, 1), "dependant_ids": [f.id]}, by=hr)
    once = round(11800 * 182 / 365, 2)
    assert svc.month_items(db, e.id, 2026, 10)[0]["amount"] == once
    assert svc.month_items(db, e.id, 2026, 11) == []
    refund = svc.settlement_items(db, e.id, date(2026, 12, 31))
    assert refund[0]["amount"] == round(11800 * 90 / 365, 2) and "refund" in refund[0]["label"]


# ─────────────────────────────────────────────────────────────── the insurer

def test_endorsements_cards_and_journal(db):
    from app.services import accounting
    from test_statutory_dues import company
    ent = company(db)
    hr = make_employee(db, "Hr", role="admin")
    p = plan(db, hr)
    e = person(db)
    s, = family(db, e, "spouse")
    svc.ask(db, e, p, {"reason": "hr", "effective": date(2026, 11, 5), "dependant_ids": [s.id]}, by=hr)
    data = svc.endorsement(db, p, 2026, 11)
    assert data["additions"] == 2 and data["deletions"] == 0
    assert data["rows"][0]["premium"] == round(5900 * ((FY[1] - date(2026, 11, 5)).days + 1) / 365, 2)
    e.last_working_day = date(2026, 12, 15)
    db.commit()
    dec = svc.endorsement(db, p, 2026, 12)
    assert dec["deletions"] == 2 and dec["rows"][0]["premium"] < 0
    assert svc.endorsement_xlsx(db, p, 2026, 11)[:2] == b"PK"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"ecard_{e.employee_code}.pdf", b"%PDF-1.4 card")
        z.writestr("ecard_UNKNOWN.pdf", b"%PDF-1.4 other")
    r = svc.upload_cards(db, hr, p, "cards.zip", buf.getvalue())
    assert (r["matched"], r["unmatched"]) == (1, 1)
    mine = svc.my_benefits(db, e)
    assert mine["plans"][0]["card_id"] == db.query(BenefitCard).filter_by(employee_id=e.id).one().id
    work(db, e, 11)
    r = payroll_service.compute_payroll(db, e.id, 11, 2026)
    r.status = "final"
    db.commit()
    j = accounting.journal(db, ent, 2026, 11)
    by = {(l["ledger_key"], bool(l["debit"])): l for l in j["lines"]}
    assert j["balanced"] and by[("insurance", True)]["debit"] == svc.employer_cost(db, e.id, 2026, 11)
    assert by[("insurance_payable", False)]["credit"] == svc.employer_cost(db, e.id, 2026, 11)


def test_renewal_carries_members_and_drops_an_overage_child(db):
    hr = make_employee(db, "Hr", role="admin")
    p = plan(db, hr)
    e = person(db)
    kid = svc.save_dependant(db, e, {"name": "Kid", "relation": "child", "date_of_birth": date(2001, 3, 1)})
    sp, = family(db, e, "spouse")
    svc.ask(db, e, p, {"reason": "hr", "effective": date(2026, 6, 1), "dependant_ids": [kid.id, sp.id]}, by=hr)
    new = svc.renew(db, hr, p, {"name": "GMC 2027-28"})
    assert new.valid_from == date(2027, 4, 1) and new.valid_to == date(2028, 3, 31) and new.renewed_from_id == p.id
    carried = db.query(BenefitEnrolment).filter_by(plan_id=new.id).one()
    assert carried.dependant_ids == [sp.id]                                    # the child is 26 by then


def test_routes(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import benefits as routes
    hr = make_employee(db, "Hr", role="admin")
    e = person(db, joined=date(2026, 11, 1))
    api = FastAPI()
    api.include_router(routes.router, prefix="/api")
    who = {"u": hr}
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)
    r = c.post("/api/benefits/plans", json={"name": "GMC", "kind": "health", "valid_from": "2026-04-01",
                                            "valid_to": "2027-03-31", "sum_insured": 300000, "mandatory": False,
                                            "premium": {"mode": "flat", "flat": {"self": 5000, "spouse": 5000}}})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    who["u"] = e
    r = c.post("/api/benefits/me/dependants", json={"name": "Asha", "relation": "spouse", "date_of_birth": "1992-01-01"})
    dep = r.json()["id"]
    pv = c.post("/api/benefits/me/preview", json={"plan_id": pid, "dependant_ids": [dep]}).json()
    assert pv["total"] == 11800
    r = c.post("/api/benefits/me/changes", json={"plan_id": pid, "reason": "joining", "dependant_ids": [dep]})
    assert r.status_code == 201, r.text
    assert c.get("/api/benefits/me").json()["plans"][0]["can_join"] is True
    assert c.get("/api/benefits/changes").status_code == 403
    who["u"] = hr
    cid = c.get("/api/benefits/changes").json()[0]["id"]
    assert c.post(f"/api/benefits/changes/{cid}/approve").json()["status"] == "approved"
    assert c.get("/api/benefits/members", params={"plan_id": pid}).json()[0]["employee_id"] == e.id
    rep = c.get("/api/benefits/report", params={"plan_id": pid}).json()
    assert rep["employer"] > 0 and rep["cards_missing"] == 1
    assert c.get(f"/api/benefits/plans/{pid}/members.xlsx").content[:2] == b"PK"


def test_retention_erases_family_and_cards(db, tmp_path):
    from app.services import retention
    hr = make_employee(db, "Hr", role="admin")
    p = plan(db, hr)
    e = person(db)
    d, = family(db, e, "spouse")
    f = tmp_path / "card.pdf"
    f.write_bytes(b"%PDF-1.4")
    db.add(BenefitCard(plan_id=p.id, employee_id=e.id, file_name="card.pdf", file_path=str(f), sha256="x"))
    db.commit()
    retention.anonymise(db, e)
    db.commit()
    assert db.get(Dependant, d.id).name == "Removed" and db.get(Dependant, d.id).date_of_birth is None
    assert db.query(BenefitCard).filter_by(employee_id=e.id).count() == 0 and not f.exists()
