"""Roadmap 26 D: salary structures (the template checks, the breakup and the CTC both ways), payroll on a
structure (the lines by day, PF / ESI on the marked lines, employer ESI, TDS on the real month, the employer's
part on the record), assigning (today's gross kept, dated, final months refused), wages for the other rules,
arrears, offers and the ECR.

    pytest tests/test_salary_structure.py -v
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import app.models.salary  # noqa: F401  (the tables)
from app.models.attendance import AttendanceLog
from app.models.job import JobChange
from app.models.payroll import PayrollRecord
from app.models.salary import EmployeeStructure, SalaryStructure
from app.services import job_changes, location_service, payroll_service
from app.services import salary_structure as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date(2026, 11, 10)
OCT = [date(2026, 10, d) for d in range(1, 32)]
WORKDAYS = [d for d in OCT if d.weekday() != 6]          # the General shift: Sunday off
CTX = svc.Ctx()


@pytest.fixture(autouse=True)
def november(monkeypatch, tmp_path):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(job_changes, "today", lambda: TODAY)
    monkeypatch.setattr(job_changes, "_send", lambda db, emp, text: None)
    monkeypatch.setattr(job_changes, "make_letter", lambda db, emp, jc, hr, request=None: None)
    from app.routers import documents
    monkeypatch.setattr(documents, "DOCS_DIR", str(tmp_path))


def comps(name: str) -> list[dict]:
    return svc.clean_components(next(s for s in svc.STARTERS if s["name"].startswith(name))["components"])


def starter(db, name: str) -> SalaryStructure:
    svc.ensure_starters(db)
    return db.query(SalaryStructure).filter(SalaryStructure.name.like(f"{name}%")).one()


def work(db, emp, days):
    for d in days:
        db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(10)),
                             logout_time=datetime.combine(d, time(19))))
    db.commit()


def people(db, salary=31_000.0):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.monthly_salary = salary
    db.commit()
    return hr, ravi


# ─────────────────────────────────────────────────────────────── the template

@pytest.mark.parametrize("lines, field", [
    ([{"code": "hra", "calc": "pct_basic", "value": 40}, {"code": "special", "calc": "balance"}], "components"),
    ([{"code": "basic", "calc": "balance"}, {"code": "special", "calc": "balance"}], "components"),
    ([{"code": "basic", "calc": "pct_basic", "value": 50}, {"code": "special", "calc": "balance"}], "calc"),
    ([{"code": "basic", "calc": "balance"}, {"code": "employer_pf", "kind": "employer", "calc": "fixed"}], "calc"),
    ([{"code": "basic", "calc": "balance"}, {"code": "da", "calc": "pct_wages", "value": 10, "wage": True}], "calc"),
    ([{"code": "Basic!", "calc": "balance"}], "code"),
    ([{"code": "basic", "calc": "balance"}, {"code": "bonus_x", "label": "Bonus", "calc": "pct_ctc", "value": 150}], "value"),
])
def test_template_checks_name_the_field(lines, field):
    with pytest.raises(HTTPException) as e:
        svc.clean_components(lines)
    assert e.value.status_code == 422 and e.value.detail[0]["loc"][-1] == field


def test_starters_are_made_once(db):
    svc.ensure_starters(db)
    svc.ensure_starters(db)
    assert db.query(SalaryStructure).count() == 3
    assert {s["name"] for s in svc.structures(db)} == {s["name"] for s in svc.STARTERS}


# ─────────────────────────────────────────────────────────────── the breakup

def test_todays_rule_splits_like_payroll_without_a_structure():
    b = svc.compute(comps("Today"), 42_000, CTX)
    assert (b.basic, b.hra, b.gross) == (30_000, 12_000, 42_000)
    assert b.amount("employer_pf") == 3_000 and b.employee_pf == 3_000       # 12 % of the ₹25,000 ceiling
    assert b.amount("employer_esi") == 0 and not b.esi_applies                # over ₹21,000
    assert b.ctc_monthly == 45_000 and b.ctc_annual == 540_000


def test_staff_basic_is_half_the_ctc_and_special_takes_the_rest():
    c = comps("Staff")
    g = svc.gross_for_ctc(c, 600_000, CTX)
    b = svc.compute(c, g, CTX)
    assert b.ctc_annual == pytest.approx(600_000, abs=1)
    assert b.basic == 25_000 and b.hra == 10_000                             # 50 % of 50,000; 40 % of basic
    assert b.amount("gratuity") == pytest.approx(25_000 * 0.0481, abs=0.01)
    assert b.amount("special") == pytest.approx(b.gross - 35_000, abs=0.01)
    assert sum(x["monthly"] for x in b.lines if x["kind"] == "earning") == pytest.approx(b.gross, abs=0.005)


def test_esi_on_a_low_gross_and_the_employer_part():
    b = svc.compute(comps("Factory"), 15_000, CTX)
    assert b.esi_applies and b.esi_wages == 15_000
    assert b.amount("employer_esi") == round(15_000 * 0.0325, 2) and b.employee_esi == round(15_000 * 0.0075, 2)


@pytest.mark.parametrize("name", ["Factory", "Staff", "Today"])
@pytest.mark.parametrize("ctc", [150_000, 254_000, 262_000, 300_000, 480_000, 1_500_000])
def test_ctc_to_gross_and_back(name, ctc):
    c = comps(name)
    b = svc.compute(c, svc.gross_for_ctc(c, ctc, CTX), CTX)
    assert b.ctc_annual == pytest.approx(ctc, abs=1.0) and not b.short


def test_too_low_for_the_structure_and_the_labour_code_share():
    fixed = svc.clean_components([{"code": "basic", "calc": "fixed", "value": 8_000},
                                  {"code": "conveyance", "calc": "fixed", "value": 5_000},
                                  {"code": "special", "calc": "balance"}])
    low = svc.compute(fixed, 10_000, CTX)
    assert low.short == 3_000 and "Too low" in low.warnings[0]
    thin = svc.compute(fixed, 30_000, CTX)
    assert thin.wages == 8_000 and any("Labour Codes" in w for w in thin.warnings)


def test_take_home_estimate(db):
    b = svc.compute(comps("Staff"), 40_000, CTX)
    th = svc.take_home(db, b, CTX, "new", date(2026, 11, 10))
    assert th["tds"] == 0                                  # under the new regime's ₹12 L rebate
    assert th["take_home"] == pytest.approx(40_000 - b.employee_pf - b.employee_esi, abs=0.01)


# ─────────────────────────────────────────────────────────────── payroll on a structure

def test_no_structure_pays_exactly_as_before(db):
    hr, ravi = people(db)
    work(db, ravi, WORKDAYS)
    r = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    assert (r.basic_salary, r.hra, r.gross_salary) == (31_000, 12_400, 43_400)
    assert r.structure_id is None and r.earning_items is None and r.employer_items is None
    assert r.pf_wages == 31_000                                         # 48 B8: the PF basis is kept without one too


def test_assign_keeps_todays_gross_and_is_dated(db):
    hr, ravi = people(db)
    work(db, ravi, WORKDAYS)
    s = starter(db, "Today")
    view = svc.assign(db, hr, ravi, s.id, 2026, 10)
    assert ravi.monthly_salary == 43_400 and view["structure"]["name"].startswith("Today")
    jc = db.query(JobChange).filter_by(employee_id=ravi.id, source="structure").one()
    assert jc.effective_date == date(2026, 10, 1) and jc.before == {"monthly_salary": 31_000}
    r = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    assert (r.basic_salary, r.hra, r.gross_salary) == (31_000, 12_400, 43_400)     # the same pay as before
    assert r.structure_id == s.id and [i["code"] for i in r.employer_items] == ["employer_pf"]


def test_months_before_the_structure_keep_the_old_pay(db):
    hr, ravi = people(db)
    work(db, ravi, WORKDAYS + [date(2026, 11, d) for d in range(2, 10) if date(2026, 11, d).weekday() != 6])
    svc.assign(db, hr, ravi, starter(db, "Staff").id, 2026, 11, ctc_annual=600_000)
    oct_rec = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    assert (oct_rec.basic_salary, oct_rec.hra, oct_rec.structure_id) == (31_000, 12_400, None)


def test_structure_lines_pf_esi_tds_and_the_employer_part(db):
    hr, ravi = people(db, 10_000)
    work(db, ravi, WORKDAYS[:-4])                           # four working days absent
    s = starter(db, "Staff")
    svc.assign(db, hr, ravi, s.id, 2026, 10, ctc_annual=180_000)
    full = svc.compute(s.components, ravi.monthly_salary, svc.ctx_for(db, ravi, date(2026, 10, 31)))
    r = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    share = r.paid_days / 31
    assert r.paid_days == 27
    assert r.basic_salary == round(full.basic * share, 2) and r.hra == round(full.hra * share, 2)
    special = next(i for i in r.earning_items if i["code"] == "special")
    assert special["amount"] == round(full.amount("special") * share, 2)
    assert r.gross_salary == round(r.basic_salary + r.hra + special["amount"], 2)
    assert r.pf_wages == r.basic_salary and r.employee_pf == round(r.basic_salary * 0.12, 2)
    assert r.esi_wages == r.gross_salary and r.esi == round(r.gross_salary * 0.0075, 2)
    assert r.employer_esi == round(r.gross_salary * 0.0325, 2)
    er = {i["code"]: i["amount"] for i in r.employer_items}
    assert er["employer_esi"] == r.employer_esi and er["employer_pf"] == r.employer_pf
    assert er["gratuity"] == round(full.amount("gratuity") * share, 2)


def test_employer_esi_for_everyone_with_esi(db):
    hr, ravi = people(db, 12_000)
    work(db, ravi, WORKDAYS)
    r = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    assert r.gross_salary == 16_800 and r.employer_esi == round(16_800 * 0.0325, 2)


def test_final_months_are_refused_and_wrong_pay_basis(db):
    hr, ravi = people(db)
    work(db, ravi, WORKDAYS)
    payroll_service.compute_payroll(db, ravi.id, 10, 2026).status = "final"
    db.commit()
    s = starter(db, "Staff")
    with pytest.raises(HTTPException) as e:
        svc.assign(db, hr, ravi, s.id, 2026, 10, ctc_annual=600_000)
    assert e.value.status_code == 409 and "Nov 2026" in e.value.detail
    ravi.pay_basis, ravi.pay_rate = "daily", 900
    db.commit()
    with pytest.raises(HTTPException) as e:
        svc.assign(db, hr, ravi, s.id, 2026, 11, ctc_annual=600_000)
    assert e.value.status_code == 422


def test_wages_drive_gratuity_minimum_wage_and_encashment(db):
    hr, ravi = people(db)
    svc.assign(db, hr, ravi, starter(db, "Staff").id, 2026, 11, ctc_annual=600_000)
    assert svc.wages_monthly(db, ravi, date(2026, 11, 15)) == 25_000          # Basic (no DA in Staff)
    from app.services import india_compliance
    due = india_compliance.leave_due(db, ravi, date(2026, 12, 31), india_compliance.rules_of(None))
    assert due["days"] > 0 and due["amount"] == round(due["days"] * 25_000 / 26, 2)


def test_back_to_todays_rule(db):
    hr, ravi = people(db)
    s = starter(db, "Today")
    svc.assign(db, hr, ravi, s.id, 2026, 11)
    assert ravi.monthly_salary == 43_400
    svc.assign(db, hr, ravi, None, 2026, 12)
    assert ravi.monthly_salary == 43_400                         # December is ahead: scheduled (39 BUG-01)
    job_changes.run_daily(db, today=date(2026, 12, 1))
    assert ravi.monthly_salary == 31_000
    assert svc.assignment_for(db, ravi.id, 2026, 12).structure_id is None
    assert [h["from"] for h in svc.employee_view(db, ravi)["history"]] == ["2026-12", "2026-11"]


def test_arrears_on_a_structure_are_on_the_whole_gross(db):
    hr, ravi = people(db)
    work(db, ravi, WORKDAYS)
    s = starter(db, "Today")
    svc.assign(db, hr, ravi, s.id, 2026, 10)                       # gross 43,400 = 31,000 + 12,400
    oct_rec = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    oct_rec.status = "final"
    db.commit()
    jc = job_changes.propose(db, hr, ravi, "pay_change", date(2026, 10, 1), {"monthly_salary": 50_400})
    job_changes.approve(db, hr, jc)
    item = jc.arrears[0]
    assert item["amount"] == 7_000 and item["basic"] == 5_000 and item["hra"] == 2_000     # basic 36,000 / HRA 14,400


def test_change_ctc_makes_a_pay_change(db):
    hr, ravi = people(db)
    s = starter(db, "Staff")
    svc.assign(db, hr, ravi, s.id, 2026, 11, ctc_annual=600_000)
    jc, br = svc.change_ctc(db, hr, ravi, 720_000, date(2026, 12, 1), None)
    assert jc.kind == "pay_change" and jc.status == "pending" and jc.after["monthly_salary"] == br.gross
    assert br.ctc_annual == pytest.approx(720_000, abs=1)


def test_calculator(db):
    s = starter(db, "Staff")
    out = svc.calculator(db, {"structure_id": s.id, "ctc_annual": 600_000, "regime": "new"})
    assert out["ctc_annual"] == pytest.approx(600_000, abs=1) and out["take_home"]["take_home"] > 0
    with pytest.raises(HTTPException):
        svc.calculator(db, {"structure_id": s.id})


# ─────────────────────────────────────────────────────────────── the files and the payslip

def test_ecr_and_esic_use_the_structure_wages(db):
    from app.models.compliance import EmployeeStatutory
    from app.services import statutory_files
    hr, ravi = people(db, 10_000)
    work(db, ravi, WORKDAYS)
    svc.assign(db, hr, ravi, starter(db, "Staff").id, 2026, 10, ctc_annual=180_000)
    r = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    r.status = "final"
    db.add(EmployeeStatutory(employee_id=ravi.id, uan="100200300400", esic_ip="1234567890", payment_mode="bank"))
    db.commit()
    rows = statutory_files.month_rows(db, 2026, 10)
    line = statutory_files.pf_ecr(rows).strip().split("#~#")
    assert int(line[3]) == round(r.pf_wages)
    _, data = statutory_files.esic_sheet(rows)
    assert data[0][3] == round(r.esi_wages)


def test_payslip_pdf_has_the_lines_and_the_ctc(db):
    from app.services import payslip_pdf
    hr, ravi = people(db, 10_000)
    work(db, ravi, WORKDAYS)
    svc.assign(db, hr, ravi, starter(db, "Staff").id, 2026, 10, ctc_annual=180_000)
    r = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    for lang in ("en", "hi", "ar"):
        assert payslip_pdf.render(r, ravi, None, lang).startswith(b"%PDF")


# ─────────────────────────────────────────────────────────────── offers

def test_offer_by_ctc_and_the_letter(db):
    from app.models.candidate import Candidate
    from app.models.location import Location
    from app.services import candidates
    loc = db.query(Location).first()
    s = starter(db, "Staff")
    gross, br = svc.offer_pay(db, s.id, 600_000, loc.id, "monthly")
    c = Candidate(name="Asha Rao", phone="+919800000001", location_id=loc.id, designation="Engineer",
                  pay_basis="monthly", monthly_salary=gross, salary_structure_id=s.id, ctc_annual=600_000,
                  joining_date=date(2026, 12, 1))
    db.add(c)
    db.commit()
    t = candidates.terms_of(db, c)
    assert t["ctc_annual"] == 600_000 and t["salary_structure_id"] == s.id
    html = candidates.render_offer(db, c, t, None)
    assert "Total Cost to Company (CTC)" in html and "Special allowance" in html and "6,00,000" in html
    from app.models.org import LegalEntity
    ent = LegalEntity(name="Shreeji India", legal_name="Shreeji Auto Components Pvt. Ltd.", country="IN", currency="INR",
                      timezone="Asia/Kolkata", weekend_days=[6], payroll_pack="india", is_default=True, rules={},
                      address="Plot 12, Chakan MIDC, Pune 410501", registration={"CIN": "U34300PN2019PTC000001"})
    db.add(ent)
    db.flush()
    loc.entity_id = ent.id
    db.commit()
    head = candidates.render_offer(db, c, candidates.terms_of(db, c), None)      # the company's own letterhead
    assert "Chakan MIDC" in head and "U34300PN2019PTC000001" in head and "Shreeji Auto Components" in head
    assert "acmetech" not in head.lower() and "Cyber Towers" not in head
    legacy = Candidate(name="Old Way", phone="+919800000002", location_id=loc.id, designation="Fitter",
                       pay_basis="monthly", monthly_salary=30_000, joining_date=date(2026, 12, 1))
    db.add(legacy)
    db.commit()
    html2 = candidates.render_offer(db, legacy, candidates.terms_of(db, legacy), None)
    assert "42,000" in html2 and "Total Cost to Company" not in html2         # basic 30,000 + HRA 12,000
    with pytest.raises(HTTPException) as e:
        svc.offer_pay(db, s.id, 600_000, loc.id, "daily")
    assert e.value.detail[0]["loc"][-1] == "salary_structure_id"


# ─────────────────────────────────────────── 48 A6: the monthly salary and the CTC must agree

def _joiner(db, **kw):
    from types import SimpleNamespace

    from app.models.location import Location
    from app.routers import candidates as cr
    hr = make_employee(db, "Hr", role="admin")
    body = {"name": "Asha Rao", "phone": "9800000001", "location_id": db.query(Location).first().id,
            "designation": "Engineer", "joining_date": date(2026, 12, 1), **kw}
    req = SimpleNamespace(client=None, headers={}, state=SimpleNamespace())
    return cr, hr, req, cr.add_candidate(cr.CandidateIn(**body), req, db, hr)


@pytest.fixture
def near_today(monkeypatch):
    from app.routers import candidates as cr
    monkeypatch.setattr(cr, "_check_joining", lambda *a, **k: None)


def test_monthly_and_ctc_must_match_on_add(db, near_today):
    s = starter(db, "Staff")
    with pytest.raises(HTTPException) as e:
        _joiner(db, salary_structure_id=s.id, ctc_annual=600_000, monthly_salary=60_000)
    d = e.value.detail[0]
    assert e.value.status_code == 422 and d["loc"][-1] == "monthly_salary"
    assert "60,000" in d["msg"] and "600,000" in d["msg"]


def test_matching_figures_pass_and_edits_are_checked(db, near_today):
    from app.models.candidate import Candidate
    from app.models.location import Location
    s = starter(db, "Staff")
    gross, _ = svc.offer_pay(db, s.id, 600_000, db.query(Location).first().id, "monthly")
    cr, hr, req, out = _joiner(db, salary_structure_id=s.id, ctc_annual=600_000, monthly_salary=gross + 0.6)
    c = db.get(Candidate, out["id"])
    assert float(c.monthly_salary) == pytest.approx(gross)
    edit = lambda **kw: cr.update_candidate(c.id, cr.CandidateUpdate(**kw), req, None, db, hr)  # noqa: E731
    for bad in ({"monthly_salary": 70_000}, {"monthly_salary": gross, "ctc_annual": 900_000}):
        with pytest.raises(HTTPException) as e:
            edit(**bad)
        assert e.value.status_code == 422
        db.refresh(c)
        assert float(c.monthly_salary) == pytest.approx(gross) and float(c.ctc_annual) == 600_000
    edit(monthly_salary=gross, notes="same pay")                       # unchanged pay never blocks an edit
    edit(ctc_annual=900_000)
    assert float(c.monthly_salary) > gross


def test_ctc_without_a_structure_is_refused(db, near_today):
    with pytest.raises(HTTPException) as e:
        _joiner(db, ctc_annual=600_000, monthly_salary=40_000)
    assert e.value.status_code == 422 and e.value.detail[0]["loc"][-1] == "ctc_annual"
