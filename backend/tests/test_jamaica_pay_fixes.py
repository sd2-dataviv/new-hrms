"""Three Jamaica pay fixes (docs/plans/2026-12-29-jamaica-pay-fixes.md): offers follow the company's payroll pack
(HRA in India only), the pension exit notice reads both shares from the payslips, and a Jamaican payment batch's
bank file is not refused as "account changed".

    pytest tests/test_jamaica_pay_fixes.py -v
"""
import html
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import app.models.pay_inputs  # noqa: F401
import app.models.salary  # noqa: F401
from app.models.attendance import AttendanceLog
from app.models.candidate import Candidate
from app.models.compliance import EmployeeStatutory
from app.models.document import Document
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.payout import BankFileLayout
from app.models.payroll import PayrollRecord
from app.services import bank_files, candidates, exits, location_service, payouts, payroll_service, salary_structure
from test_jamaica_exits import jm_team
from test_offboarding_69 import client, quiet  # noqa: F401  (quiet: autouse fixture)
from test_payouts import approve, with_2step
from test_punches import db, make_employee  # noqa: F401  (fixtures)
from test_sop_leftovers_p11_exits import files  # noqa: F401  (autouse fixture)

pytestmark = pytest.mark.unit
PACKS = {"india": ("IN", "INR", "Asia/Kolkata"), "jamaica": ("JM", "JMD", "America/Jamaica"),
         "uae": ("AE", "AED", "Asia/Dubai")}


def at(monkeypatch, day: date, tz="America/Jamaica"):
    now = datetime(day.year, day.month, day.day, 12, tzinfo=ZoneInfo(tz))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def company(db, pack) -> LegalEntity:
    """The company of the Head Office site (where make_employee puts people), Sunday the weekly off."""
    country, cur, tz = PACKS[pack]
    e = LegalEntity(name=f"ABC {country}", country=country, currency=cur, timezone=tz, weekend_days=[6],
                    payroll_pack=pack, registration={}, is_default=True, rules={})
    db.add(e)
    db.flush()
    db.query(Location).filter_by(name="Head Office").one().entity_id = e.id
    db.commit()
    return e


def full_month(db, emp, year, month):
    d = date(year, month, 1)
    while d.month == month:
        if d.weekday() != 6:
            db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(10)),
                                 logout_time=datetime.combine(d, time(19)), overtime_minutes=0))
        d += timedelta(days=1)
    db.commit()


# ─────────────────────────────────────────────────────────────── 1 offers follow the payroll pack

PAY = 205000.0


def offer(db, monkeypatch, pack):
    at(monkeypatch, date(2027, 6, 10), PACKS[pack][2])
    ent = company(db, pack)
    hr = make_employee(db, "Hr", role="admin")
    site = db.query(Location).filter_by(name="Head Office").one()
    phone = {"india": "+919876500001", "jamaica": "+18765550123", "uae": "+971501234567"}[pack]
    c = Candidate(name="Ann Brown", phone=phone, location_id=site.id, designation="Clerk", pay_basis="monthly",
                  monthly_salary=PAY, joining_date=date(2027, 6, 21))
    db.add(c)
    db.commit()
    return ent, c, candidates.make_offer(db, c, hr, None, 7), hr


def payroll_gross(db, pay=PAY):
    """A full month at the same company, as payroll pays it."""
    emp = make_employee(db, "Worker")
    emp.monthly_salary = pay
    db.commit()
    full_month(db, emp, 2027, 5)
    return payroll_service.compute_payroll(db, emp.id, 5, 2027).gross_salary


@pytest.mark.parametrize("pack", ["jamaica", "uae"])
def test_a_jamaican_or_gulf_offer_is_the_monthly_pay_with_no_hra_as_payroll_pays(db, monkeypatch, pack):
    ent, c, o, _ = offer(db, monkeypatch, pack)
    cur = PACKS[pack][1]
    assert candidates.pays_hra(db, c) is False
    parts = candidates.pay_parts(o.terms, False)
    assert parts["amount"] == PAY and parts["per"] == "month" and "basic_only" not in parts and "gross_month" not in parts
    assert candidates.pay_text(o.terms, False) == f"{cur} 205,000 per month"
    rule = salary_structure.today_rule(PAY, ent)
    assert rule == {"basic": PAY, "hra": 0.0, "gross": PAY}
    h = o.html
    assert "House Rent Allowance" not in h and "HRA" not in h and "287,000" not in h
    assert "Monthly Salary" in h and "205,000.00" in h and "2,460,000.00" in h              # monthly and a year
    assert "PF and ESI" not in h
    assert payroll_gross(db) == rule["gross"] == PAY                                      # the letter = payroll


def test_an_indian_offer_is_basic_plus_40_percent_hra_as_payroll_pays(db, monkeypatch):
    ent, c, o, _ = offer(db, monkeypatch, "india")
    assert candidates.pays_hra(db, c) is True
    parts = candidates.pay_parts(o.terms, True)
    assert parts["basic_only"] is True and parts["gross_month"] == 287000.0
    assert "HRA at 40 % of basic" in candidates.pay_text(o.terms, True)
    h = o.html
    assert "House Rent Allowance (HRA, 40% of Basic)" in h and "Gross Salary" in h and "2,87,000.00" in h
    assert payroll_gross(db) == salary_structure.today_rule(PAY, ent)["gross"] == 287000.0


def test_a_jamaican_offer_has_the_policys_probation_and_the_laws_notice(db, monkeypatch):
    from app.models.probation import ProbationPolicy
    ent, c, o, hr = offer(db, monkeypatch, "jamaica")
    h = " ".join(html.unescape(o.html).split())
    assert ("on probation for ninety (90) days from your date of joining, extendable once, in writing, by up to ninety "
            "(90) days.") in h
    assert "During probation either party may end this employment by giving two (2) weeks' written notice." in h
    assert "After confirmation you give at least two (2) weeks' written notice" in h
    assert ("Employment (Termination and Redundancy Payments) Act sets for your years of service (two (2) weeks under "
            "five years of service, four (4) weeks under ten years of service, six (6) weeks under fifteen years of "
            "service, eight (8) weeks under twenty years of service and twelve (12) weeks after that), or pay in "
            "lieu.") in h
    assert "six (6) months" not in h and "sixty (60) days" not in h and "as the law allows" not in h
    db.add(ProbationPolicy(entity_id=ent.id, length_days=60, max_extension_days=0, notice_days=7))     # HR's own
    db.commit()
    h = " ".join(html.unescape(candidates.make_offer(db, c, hr, None, 7).html).split())
    assert "probation for sixty (60) days from your date of joining, with no extension." in h
    assert "by giving one (1) week's written notice." in h


def test_an_indian_offer_keeps_its_probation_and_notice_wording(db, monkeypatch):
    ent, c, o, _ = offer(db, monkeypatch, "india")
    h = " ".join(html.unescape(o.html).split())
    assert "probation for six (6) months from your date of joining, as the law allows." in h
    assert "thirty (30) days' written notice during probation and sixty (60) days thereafter" in h
    assert "Termination and Redundancy" not in h


def test_the_candidates_offer_page_sends_the_pay_without_hra_outside_india(db, monkeypatch):
    from app.routers import candidates as candidate_routes
    from signing import company_signs
    ent, c, o, hr = offer(db, monkeypatch, "jamaica")
    company_signs(db, o, hr)
    out = candidates.send_offer(db, o, hr, "https://hr.example")
    monkeypatch.setattr(candidates, "otp_required", lambda db: False)
    r = client(db, {"u": None}, candidate_routes.public).get(f"/api/public/offer/{out['link'].rsplit('/', 1)[1]}/letter")
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["pay"] == "JMD 205,000 per month" and v["pay_parts"]["amount"] == PAY
    assert "basic_only" not in v["pay_parts"] and "gross_month" not in v["pay_parts"]


def test_an_employee_appointment_letter_has_no_hra_outside_india(db):
    from app.routers import documents
    company(db, "jamaica")
    hr = make_employee(db, "Hr", role="admin")
    emp = make_employee(db, "Marcia")
    emp.monthly_salary = PAY
    db.commit()
    r = client(db, {"u": hr}, documents.router).post("/api/documents/generate", json={
        "employee_id": emp.id, "document_type": "appointment_letter", "position": "Clerk", "start_date": "2027-01-04"})
    assert r.status_code in (200, 201), r.text
    h = db.query(Document).filter_by(employee_id=emp.id).order_by(Document.id.desc()).first().html_content
    assert "HRA" not in h and "Monthly Salary" in h and "205,000.00" in h


# ─────────────────────────────────────────────────────────────── 2 the pension exit notice

def payslip(db, emp, year, month, gross, *, own=0.0, firm=0.0):
    items = [{"code": "nis", "label": "NIS", "employee": round(gross * 0.03, 2), "employer": round(gross * 0.03, 2),
              "wage": gross}]
    if own or firm:
        items.insert(0, {"code": "pension", "label": "Acme Staff Pension Plan", "employee": own, "employer": firm,
                         "wage": gross})
    db.add(PayrollRecord(employee_id=emp.id, year=year, month=month, gross_salary=gross, net_salary=gross * 0.8,
                         status="final", currency="JMD", run_kind="regular", social_items=items))
    db.commit()


def notice(db, t, last):
    t.ravi.date_of_birth = last.replace(year=last.year - 65)
    db.commit()
    c = exits.start_by_hr(db, t.hr, t.ravi, "retirement", "Retirement age", last)
    r = client(db, {"u": t.hr}).post(f"/api/exits/{c.id}/pension-notice", json={"plan_number": "PL-9"})
    db.refresh(c)
    return r, (db.get(Document, c.letters["pension_notice"]).html_content if r.status_code == 200 else "")


def test_a_jamaican_notice_shows_both_pension_shares_from_the_final_payslips(db):
    t = jm_team(db, pension_name="Acme Staff Pension Plan", pension_employee_percent=5.0, pension_employer_percent=7.5)
    last = date(date.today().year, 12, 31)
    for m in (1, 2, 3):
        payslip(db, t.ravi, last.year, m, 300000.0, own=15000.0, firm=22500.0)
    payslip(db, t.ravi, last.year - 1, 12, 300000.0, own=15000.0, firm=22500.0)          # last year: not counted
    r, h = notice(db, t, last)
    assert r.status_code == 200, r.text
    assert "Acme Staff Pension Plan" in h and "Member's basic contributions" in h
    assert "45,000.00" in h and "67,500.00" in h                                           # 3 x each share
    assert f"01 January {last.year} to 31 December {last.year}" in h


def test_a_jamaican_notice_without_a_pension_plan_is_made_without_contributions(db):
    t = jm_team(db)
    last = date(date.today().year, 12, 31)
    payslip(db, t.ravi, last.year, 1, 300000.0)
    r, h = notice(db, t, last)
    assert r.status_code == 200, r.text
    assert "Employer's contributions" not in h and "PL-9" in h


def test_a_january_last_day_with_no_payslips_that_year_is_made_without_contributions(db):
    t = jm_team(db, pension_name="Acme Staff Pension Plan", pension_employee_percent=5.0, pension_employer_percent=7.5)
    last = date(date.today().year + 1, 1, 15)
    payslip(db, t.ravi, last.year - 1, 12, 300000.0, own=15000.0, firm=22500.0)
    r, h = notice(db, t, last)
    assert r.status_code == 200, r.text
    assert "Employer's contributions" not in h and "PL-9" in h


# ─────────────────────────────────────────────────────────────── 3 a Jamaican payment batch

def jm_batch(db, monkeypatch, tmp_path, everyone=False):
    monkeypatch.setattr(payouts, "FILES_DIR", str(tmp_path))
    at(monkeypatch, date(2026, 11, 10))
    ent = company(db, "jamaica")
    maker = make_employee(db, "Maker", role="admin")
    checker = make_employee(db, "Checker", role="admin")
    secret = with_2step(db, checker)
    for i, (pay, branch) in enumerate(((300000.0, "077035"), (250000.0, "042011"))):
        e = make_employee(db, f"Worker{i}")
        e.monthly_salary, e.employee_code = pay, f"W{i}"
        db.add(EmployeeStatutory(employee_id=e.id, bank_account=f"35400011{i}", bank_routing_code=branch,
                                 bank_name="NCB", payment_mode="bank"))
        db.commit()
        full_month(db, e, 2026, 10)
        payroll_service.compute_payroll(db, e.id, 10, 2026).status = "final"
        db.commit()
    bank_files.ensure_presets(db)
    ncb = db.query(BankFileLayout).filter_by(preset="jm_ncb").one()
    payouts.save_account(db, maker, ent.id, {"account_number": "354000999", "ifsc": "077 035", "bank_name": "NCB",
                                             "layout_id": ncb.id})
    pick = {} if everyone else {"entity_id": ent.id}
    b = payouts.prepare(db, maker, {"source": "month", "year": 2026, "month": 10, **pick})
    return ent, maker, checker, secret, b


def test_a_jamaican_batch_downloads_its_ncb_file_is_sent_and_reads_the_response(db, monkeypatch, tmp_path):
    ent, maker, checker, secret, b = jm_batch(db, monkeypatch, tmp_path)
    assert b.entity_id == ent.id and b.currency == "JMD" and [ln.name for ln in b.lines] == ["Worker0", "Worker1"]
    assert [ln.ifsc for ln in b.lines] == ["077035", "042011"]
    assert payouts.limits_of(payouts.account_for(db, ent.id), "JMD") == (5_000_000.0, 500_000_000.0)    # not rupees
    assert payouts.account_view(None, ent.id, "JMD")["per_batch_limit"] == 500_000_000.0
    approve(db, checker, secret, b)
    data, name, _ = payouts.bank_file(db, maker, b)
    text = data.decode()
    assert name.endswith("_jm_ncb.csv") and "354000110" in text and "077035" in text and "042011" in text
    assert [ln.pay_mode for ln in b.lines] == ["IFT", "NEFT"]                       # same bank, then ACH
    view = payouts.batch_view(db, b)
    assert view["region"] == "jamaica" and view["currency"] == "JMD"
    payouts.mark_sent(db, maker, b)
    assert b.status == "sent" and payouts.response_spec_of(db, b)["match"] == "code"
    body = (f"Reference,Status,UTR,Reason,Amount\nW0,Success,FT123,,{b.lines[0].amount}\n"
            f"W1,Rejected,,Account closed,{b.lines[1].amount}\n").encode()
    r = payouts.upload_response(db, maker, b, "resp.csv", body)
    first, second = b.lines
    assert (first.status, first.utr) == ("paid", "FT123") and db.get(PayrollRecord, first.record_id).paid_at
    assert (second.status, second.failure_reason) == ("failed", "Account closed") and b.status == "failures"
    assert (r.paid, r.failed) == (1, 1)


def test_everyone_in_a_setup_with_one_jamaican_company_is_that_company(db, monkeypatch, tmp_path):
    ent, maker, checker, secret, b = jm_batch(db, monkeypatch, tmp_path, everyone=True)
    assert b.entity_id == ent.id and b.currency == "JMD" and len(b.lines) == 2 and not b.left_out


@pytest.mark.parametrize("field", ["bank_account", "bank_routing_code"])
def test_a_really_changed_jamaican_account_is_still_refused(db, monkeypatch, tmp_path, field):
    ent, maker, checker, secret, b = jm_batch(db, monkeypatch, tmp_path)
    approve(db, checker, secret, b)
    st = db.query(EmployeeStatutory).filter_by(employee_id=b.lines[1].employee_id).one()
    setattr(st, field, "999999999" if field == "bank_account" else "061041")
    db.commit()
    with pytest.raises(HTTPException) as e:
        payouts.bank_file(db, maker, b)
    assert e.value.status_code == 409 and "changed after approval for Worker1" in e.value.detail
    assert "Worker0" not in e.value.detail


def test_jamaican_claims_and_advances_use_the_branch_code_and_jmd(db, monkeypatch, tmp_path):
    from app.models.advance import SalaryAdvance
    monkeypatch.setattr(payouts, "FILES_DIR", str(tmp_path))
    at(monkeypatch, date(2026, 11, 10))
    ent = company(db, "jamaica")
    maker = make_employee(db, "Maker", role="admin")
    e = make_employee(db, "Worker0")
    db.add(EmployeeStatutory(employee_id=e.id, bank_account="354000110", bank_routing_code="077035", bank_name="NCB",
                             payment_mode="bank"))
    db.add(SalaryAdvance(employee_id=e.id, entity_id=ent.id, year=2026, month=11, amount=50000.0,
                         approved_amount=50000.0, currency="JMD", status="approved"))
    db.commit()
    b = payouts.prepare(db, maker, {"source": "advances"})
    assert b.entity_id == ent.id and b.currency == "JMD" and [ln.ifsc for ln in b.lines] == ["077035"]
    assert payouts._account_changed(db, b.lines[0]) is False
