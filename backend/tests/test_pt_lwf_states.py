"""Roadmap 28 J: PT and LWF in every state: the rule shapes (monthly slabs with February, women's slabs,
half-yearly in its month / spread over six, yearly), exemptions (a person's, by age), no-PT states, the
Rs 2,500 check, LWF fixed / tiers / a share with a cap / wage coverage, the rate validator, the plain-words
text, confirmation, the per-state list, the CTC estimate, and the payroll.

    pytest tests/test_pt_lwf_states.py -v
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import app.models.advance  # noqa: F401
import app.models.dues  # noqa: F401
import app.models.pay_inputs  # noqa: F401
import app.models.payee  # noqa: F401
import app.models.payout  # noqa: F401
import app.models.salary  # noqa: F401
from app.models.attendance import AttendanceLog
from app.models.compliance import PtExemption, StatutoryRate
from app.models.location import Location
from app.routers import compliance as routes
from app.services import india_compliance as ic
from app.services import location_service, payroll_service
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
ON = date(2026, 10, 31)


@pytest.fixture(autouse=True)
def november(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def rate(db, kind, state, data, start=date(2026, 4, 1)):
    db.add(StatutoryRate(kind=kind, state=state, effective_from=start, data=routes._check_rate_data(kind, data)))
    db.commit()


MONTHLY = {"slabs": [{"upto": 7500, "amount": 0}, {"upto": 10000, "amount": 175},
                     {"upto": None, "amount": 200, "february": 300}],
           "women_slabs": [{"upto": 25000, "amount": 0}, {"upto": None, "amount": 200, "february": 300}]}
HALF = {"period": "half_yearly", "months": [9, 3],
        "slabs": [{"upto": 21000, "amount": 0}, {"upto": 75000, "amount": 135}, {"upto": None, "amount": 1250}]}


# ─────────────────────────────────────────────────────────────── PT

def test_monthly_slabs_february_and_women(db):
    rate(db, "pt", "Alpha", MONTHLY)
    assert ic.professional_tax(db, "Alpha", 7500, 10, ON) == 0
    assert ic.professional_tax(db, "Alpha", 7501, 10, ON) == 175
    assert ic.professional_tax(db, "alpha", 30_000, 10, ON) == 200                # the state, any case
    assert ic.professional_tax(db, "Alpha", 30_000, 2, date(2027, 2, 28)) == 300
    w = make_employee(db, "Asha")
    w.gender = "female"
    db.commit()
    assert ic.professional_tax(db, "Alpha", 20_000, 10, ON, w) == 0                # women up to 25,000
    assert ic.professional_tax(db, "Alpha", 26_000, 10, ON, w) == 200
    assert ic.pt_year_check(MONTHLY) == []                                         # 200 x 11 + 300
    assert "over the Rs 2,500" in ic.pt_year_check({"slabs": [{"upto": None, "amount": 250}]})[0]


def test_half_yearly_in_its_month_or_spread_and_yearly(db):
    rate(db, "pt", "Beta", HALF)
    assert ic.professional_tax(db, "Beta", 15_000, 8, date(2026, 8, 31)) == 0       # not its month
    assert ic.professional_tax(db, "Beta", 15_000, 9, date(2026, 9, 30)) == 1250    # no person: 15,000 x 6
    assert ic.professional_tax(db, "Beta", 3_000, 9, date(2026, 9, 30)) == 0        # 18,000 a half-year
    assert ic.professional_tax(db, "Beta", 15_000, 9, date(2026, 9, 30), spread=True) == round(1250 / 6, 2)
    rate(db, "pt", "Gamma", {"period": "yearly", "months": [6], "slabs": [{"upto": 120000, "amount": 0},
                                                                          {"upto": None, "amount": 2500}]})
    assert ic.professional_tax(db, "Gamma", 20_000, 6, date(2026, 6, 30)) == 2500
    assert ic.professional_tax(db, "Gamma", 20_000, 7, date(2026, 7, 31)) == 0
    assert ic.pt_year_check(HALF) == []


def test_half_yearly_uses_the_payslips_so_far(db):
    from app.models.payroll import PayrollRecord
    rate(db, "pt", "Beta", HALF)
    e = make_employee(db, "Ravi")
    for m in range(4, 9):                                                          # Apr-Aug at 4,000
        db.add(PayrollRecord(employee_id=e.id, year=2026, month=m, basic_salary=4000, gross_salary=4000,
                             net_salary=4000, status="final"))
    db.commit()
    assert ic.professional_tax(db, "Beta", 4_000, 9, date(2026, 9, 30), e) == 135    # 24,000 in the half-year
    assert ic.professional_tax(db, "Beta", 4_000, 9, date(2026, 9, 30)) == 135         # no person: 4,000 x 6
    assert ic.professional_tax(db, "Beta", 500, 9, date(2026, 9, 30), e) == 0         # 20,500


def test_exemptions_and_no_pt(db):
    rate(db, "pt", "Alpha", {**MONTHLY, "exemptions": ["senior_citizen:65", "disability"]})
    rate(db, "pt", "Delhi", {"none": True})
    e = make_employee(db, "Old")
    e.date_of_birth = date(1960, 1, 1)
    db.commit()
    amount, why = ic.pt_detail(db, "Alpha", 30_000, 10, ON, e)
    assert amount == 0 and why == "senior citizen (65+)"
    y = make_employee(db, "Young")
    y.date_of_birth = date(1990, 1, 1)
    db.add(PtExemption(employee_id=y.id, reason="disability", valid_from=date(2026, 1, 1), valid_to=date(2026, 9, 30)))
    db.commit()
    assert ic.pt_detail(db, "Alpha", 30_000, 9, date(2026, 9, 30), y) == (0.0, "disability")
    assert ic.pt_detail(db, "Alpha", 30_000, 10, ON, y) == (200.0, None)           # the exemption ended
    assert ic.pt_detail(db, "Delhi", 90_000, 10, ON, y) == (0.0, None)
    assert ic.describe("pt", {"none": True}) == "No professional tax"
    assert ic.professional_tax(db, None, 90_000, 10, ON) == 0


def test_rate_by_date_old_rows_kept(db):
    rate(db, "pt", "Alpha", {"slabs": [{"upto": None, "amount": 150}]}, date(2024, 4, 1))
    rate(db, "pt", "Alpha", {"slabs": [{"upto": None, "amount": 200}]}, date(2026, 10, 1))
    assert ic.professional_tax(db, "Alpha", 50_000, 9, date(2026, 9, 30)) == 150
    assert ic.professional_tax(db, "Alpha", 50_000, 10, ON) == 200


# ─────────────────────────────────────────────────────────────── LWF

def test_lwf_fixed_tiers_share_and_coverage(db):
    rate(db, "lwf", "Alpha", {"employee": 25, "employer": 75, "months": [6, 12]})
    assert ic.lwf(db, "Alpha", 6, date(2026, 6, 30), 30_000) == (25, 75)
    assert ic.lwf(db, "Alpha", 7, date(2026, 7, 31), 30_000) == (0, 0)
    rate(db, "lwf", "Beta", {"months": [6, 12], "tiers": [{"wages_upto": 3000, "employee": 6, "employer": 18},
                                                          {"wages_upto": None, "employee": 12, "employer": 36}]})
    assert ic.lwf(db, "Beta", 12, date(2026, 12, 31), 3000) == (6, 18)
    assert ic.lwf(db, "Beta", 12, date(2026, 12, 31), 3001) == (12, 36)
    assert ic.lwf(db, "Beta", 12, date(2026, 12, 31)) == (12, 36)                   # the CTC: the top tier
    rate(db, "lwf", "Gamma", {"months": list(range(1, 13)), "percent": 0.2, "employee_max": 34,
                              "employer_multiple": 2})
    assert ic.lwf(db, "Gamma", 10, ON, 10_000) == (20.0, 40.0)
    assert ic.lwf(db, "Gamma", 10, ON, 50_000) == (34.0, 68.0)                      # capped
    rate(db, "lwf", "Delta", {"employee": 3, "employer": 30, "months": [12], "covered_wages_upto": 15000})
    assert ic.lwf(db, "Delta", 12, date(2026, 12, 31), 20_000) == (0, 0)
    assert ic.lwf(db, "Delta", 12, date(2026, 12, 31), 12_000) == (3, 30)
    assert "0.2 % of wages (at most Rs 34)" in ic.describe("lwf", db.query(StatutoryRate).filter_by(state="Gamma").one().data)


def test_validator(db):
    with pytest.raises(HTTPException):
        routes._check_rate_data("pt", {"slabs": [{"upto": 100, "amount": 0}]})       # no top slab
    with pytest.raises(HTTPException):
        routes._check_rate_data("pt", {**MONTHLY, "period": "weekly"})
    with pytest.raises(HTTPException):
        routes._check_rate_data("pt", {**MONTHLY, "exemptions": ["students"]})
    with pytest.raises(HTTPException):
        routes._check_rate_data("lwf", {"months": [6], "tiers": [{"wages_upto": 10, "employee": 1, "employer": 2}]})
    assert routes._check_rate_data("pt", {"none": True, "due_day": 20}) == {"none": True, "due_day": 20}
    assert routes._check_rate_data("pt", {**HALF})["months"] == [3, 9]
    with pytest.raises(HTTPException):
        routes._check_rate_data("lwf", {"months": [6], "employee": 1, "employer": 2, "due_day": 31})


# ─────────────────────────────────────────────────────────────── the routes, the CTC, the payroll

def test_routes_states_confirm_and_exemptions(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    hr = make_employee(db, "Hr", role="admin")
    w = make_employee(db, "Worker")
    db.add(Location(name="Cuttack plant", state="Odisha", timezone="Asia/Kolkata"))
    db.commit()
    rate(db, "pt", "Odisha", {"slabs": [{"upto": 13304, "amount": 0}, {"upto": None, "amount": 200}]})
    api = FastAPI()
    api.include_router(routes.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: hr
    c = TestClient(api)
    rows = {r["state"]: r for r in c.get("/api/compliance/rates/states").json()}
    assert len(rows) >= 36 and rows["Odisha"]["sites"] == 1 and rows["Odisha"]["pt"]["confirmed"] is False
    assert rows["Odisha"]["pt"]["text"] == "Income a month: Rs 200 over Rs 13,304" and rows["Delhi"]["pt"] is None
    rid = rows["Odisha"]["pt"]["id"]
    assert c.post(f"/api/compliance/rates/{rid}/confirm").json()["confirmed"] is True
    r = c.put(f"/api/compliance/rates/{rid}", json={"data": {"slabs": [{"upto": None, "amount": 200}]}})
    assert r.json()["confirmed"] is False                                          # changed: checked again
    r = c.post("/api/compliance/pt-exemptions", json={"employee_id": w.id, "reason": "disability",
                                                      "valid_from": "2026-04-01"})
    assert r.status_code == 201 and r.json()["label"] == "disability"
    assert c.get("/api/compliance/pt-exemptions", params={"employee_id": w.id}).json()[0]["reason"] == "disability"
    assert c.delete(f"/api/compliance/pt-exemptions/{r.json()['id']}").status_code == 204
    bad = c.post("/api/compliance/pt-exemptions", json={"employee_id": w.id, "reason": "disability",
                                                        "valid_from": "2026-04-01", "valid_to": "2026-01-01"})
    assert bad.status_code == 422


def test_ctc_estimate_uses_half_yearly(db):
    from app.services import salary_structure
    rate(db, "pt", "Beta", HALF)
    br = salary_structure.Breakup(gross=20_000.0, wages=10_000.0)
    ctx = salary_structure.ctx_for(db, state="Beta", on=ON)
    th = salary_structure.take_home(db, br, ctx, on=ON)
    assert round(th["pt"], 2) == round(1250 * 2 / 12, 2)


def test_payroll_exemption_warning_and_no_state(db):
    rate(db, "pt", "Odisha", {"slabs": [{"upto": 13304, "amount": 0}, {"upto": None, "amount": 200}]})
    rate(db, "lwf", "Odisha", {"employee": 20, "employer": 40, "months": [10]})
    loc = Location(name="Cuttack", state="Odisha", timezone="Asia/Kolkata")
    db.add(loc)
    db.commit()
    e = make_employee(db, "Ravi")
    e.monthly_salary, e.location_id = 30_000.0, loc.id
    db.commit()
    for d in range(1, 32):
        day = date(2026, 10, d)
        if day.weekday() != 6:
            db.add(AttendanceLog(employee_id=e.id, date=day, login_time=datetime.combine(day, time(10)),
                                 logout_time=datetime.combine(day, time(19))))
    db.commit()
    fields, warnings = payroll_service.calculate(db, e, 10, 2026)
    assert fields["professional_tax"] == 200 and fields["lwf_employee"] == 20 and fields["lwf_employer"] == 40
    db.add(PtExemption(employee_id=e.id, reason="armed_forces", valid_from=date(2026, 4, 1)))
    db.commit()
    fields, warnings = payroll_service.calculate(db, e, 10, 2026)
    assert fields["professional_tax"] == 0 and "Professional tax: exempt (armed forces)" in warnings


# ─────────────────────────────────────────────────────────────── the seeded states (the migration's rows)

def seed(db):
    import importlib.util
    from pathlib import Path
    f = Path(__file__).parent.parent / "alembic" / "versions" / "d4e9a1c3f5b7_pt_lwf_states.py"
    spec = importlib.util.spec_from_file_location("seed_28j", f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    for kind, state, start, data, note, url in m.RATES:
        assert routes._check_rate_data(kind, data) == data, state
        db.add(StatutoryRate(kind=kind, state=state, effective_from=start, data=data, notes=note, source_url=url))
    db.commit()
    return m.RATES


PT_EDGES = [   # (state, monthly gross, month, PT)
    ("Maharashtra", 7500, 10, 0), ("Maharashtra", 7501, 10, 175), ("Maharashtra", 10001, 10, 200),
    ("Maharashtra", 10001, 2, 300), ("Karnataka", 24999, 10, 0), ("Karnataka", 25000, 10, 200),
    ("Karnataka", 25000, 2, 300), ("Gujarat", 11999, 10, 0), ("Gujarat", 12000, 10, 200),
    ("West Bengal", 20000, 10, 0), ("West Bengal", 20001, 10, 100), ("West Bengal", 100001, 10, 208),
    ("Andhra Pradesh", 15001, 10, 150), ("Telangana", 20001, 10, 200), ("Assam", 25000, 10, 208),
    ("Madhya Pradesh", 40000, 10, 208), ("Madhya Pradesh", 40000, 3, 212), ("Madhya Pradesh", 30000, 3, 174),
    ("Tripura", 7501, 10, 150), ("Sikkim", 30001, 10, 150), ("Nagaland", 12000, 10, 208), ("Mizoram", 5001, 10, 75),
    ("Jharkhand", 30000, 10, 100), ("Jharkhand", 90000, 10, round(2500 / 12, 2)), ("Manipur", 5000, 10, 100),
    ("Punjab", 20000, 10, 0), ("Punjab", 21000, 10, 200), ("Bihar", 30000, 9, 1000), ("Bihar", 30000, 10, 0),
    ("Odisha", 90000, 10, 0), ("Delhi", 90000, 10, 0), ("Chhattisgarh", 90000, 10, 0),
]


@pytest.mark.parametrize("state,gross,month,pt", PT_EDGES)
def test_seeded_pt_edges(db, state, gross, month, pt):
    seed(db)
    on = date(2027 if month <= 3 else 2026, month, 28)
    assert ic.professional_tax(db, state, gross, month, on) == pt


def test_seeded_half_yearly_women_lwf_and_coverage(db):
    rows = seed(db)
    assert ic.professional_tax(db, "Tamil Nadu", 8000, 8, date(2026, 8, 31)) == 930      # 48,000 a half-year
    assert ic.professional_tax(db, "Tamil Nadu", 8000, 9, date(2026, 9, 30)) == 0
    assert ic.professional_tax(db, "Tamil Nadu", 8000, 1, date(2027, 1, 31)) == 930
    assert ic.professional_tax(db, "Kerala", 20000, 2, date(2027, 2, 28)) == 1000      # 1,20,000
    assert ic.professional_tax(db, "Kerala", 21000, 8, date(2026, 8, 31)) == 1250      # 1,26,000
    w = make_employee(db, "Meera")
    w.gender = "female"
    db.commit()
    assert ic.professional_tax(db, "Maharashtra", 24000, 10, ON, w) == 0
    assert ic.lwf(db, "Haryana", 10, ON, 10_000) == (20.0, 40.0)
    assert ic.lwf(db, "Haryana", 10, ON, 50_000) == (35.0, 70.0)
    assert ic.lwf(db, "Madhya Pradesh", 12, date(2026, 12, 31), 20_000) == (10, 50)
    assert ic.lwf(db, "Maharashtra", 6, date(2026, 6, 30), 5_000) == (25, 75)
    assert ic.lwf(db, "Uttar Pradesh", 6, date(2026, 6, 30), 5_000) == (0, 0)
    assert ic.lwf(db, "Tamil Nadu", 12, date(2026, 12, 31), 5_000) == (20, 40)
    for kind, state, *_ in rows:
        assert ic.pt_year_check(ic.rate_for(db, kind, state, ON).data or {}) == [] if kind == "pt" else True
    pt_states = {s for k, s, *_ in rows if k == "pt"}
    lwf_states = {s for k, s, *_ in rows if k == "lwf"}
    missing_pt = set(routes.INDIAN_STATES) - pt_states
    assert missing_pt == {"Jammu and Kashmir"}                                  # unresolved: left unset
    assert {"Haryana", "Delhi", "Kerala", "Punjab", "Goa"} <= lwf_states


def test_pt_notes_dont_hold_a_payslip_back():
    from app.services import payroll_run
    assert payroll_run.blocking(["The site has no state: no professional tax or LWF worked out",
                                 "Professional tax: exempt (disability)"]) == []
    assert payroll_run.blocking(["Professional tax: exempt (disability)", "2 day(s) have a check-in but no "
                                 "check-out"]) == ["2 day(s) have a check-in but no check-out"]
