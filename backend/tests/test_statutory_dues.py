"""Roadmap 26 B: dues from the final payslips (regular and off-cycle, held included), due dates, status (part,
paid, late, overdue, short-paid after a reopen), the late-cost estimate, challans (TDS CIN), reminders once per
step, the rates review, cross-checks (TDS deducted vs deposited, PAN / UAN), the quarter's data, the ECR at the
ceiling and the ESIC leaver code, the PT summary.

    pytest tests/test_statutory_dues.py -v
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import app.models.dues  # noqa: F401
import app.models.pay_inputs  # noqa: F401
import app.models.payout  # noqa: F401
import app.models.salary  # noqa: F401
from app.models.attendance import AttendanceLog
from app.models.compliance import EmployeeStatutory
from app.models.dues import StatutoryDue
from app.models.notification import Notification
from app.models.payroll import PayrollRecord
from app.services import location_service, payroll_service, statutory_files
from app.services import statutory_dues as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
OCT = [date(2026, 10, d) for d in range(1, 32)]
WORKDAYS = [d for d in OCT if d.weekday() != 6]


@pytest.fixture(autouse=True)
def november(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(svc, "today", lambda: date(2026, 11, 10))


def work(db, emp, days):
    for d in days:
        db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(10)),
                             logout_time=datetime.combine(d, time(19))))
    db.commit()


def people(db, salaries=(31_000.0, 12_000.0)):
    hr = make_employee(db, "Hr", role="admin")
    out = []
    for i, sal in enumerate(salaries):
        e = make_employee(db, f"W{i}")
        e.monthly_salary = sal
        db.add(EmployeeStatutory(employee_id=e.id, uan=f"10020030040{i}", esic_ip=f"123456789{i}",
                                 pan="ABCDE1234F" if i == 0 else None, payment_mode="bank"))
        db.commit()
        work(db, e, WORKDAYS)
        r = payroll_service.compute_payroll(db, e.id, 10, 2026)
        r.status = "final"
        db.commit()
        out.append(e)
    return hr, out


def due(db, kind):
    return db.query(StatutoryDue).filter_by(kind=kind, year=2026, month=10).one()


def test_dues_from_final_payslips_and_due_dates(db):
    hr, (a, b) = people(db)
    svc.refresh(db, 2026, 10)
    recs = db.query(PayrollRecord).filter_by(month=10, year=2026).all()
    pf = due(db, "pf")
    assert pf.amount == round(sum(r.employee_pf + r.employer_pf for r in recs), 2) and pf.people == 2
    assert pf.due_date == date(2026, 11, 15) and due(db, "esi").due_date == date(2026, 11, 15)
    esi = due(db, "esi")
    assert esi.amount == round(sum((r.esi or 0) + (r.employer_esi or 0) for r in recs), 2) and esi.people == 1
    assert svc.due_date(db, "tds", "", 2027, 3) == date(2027, 4, 30) and svc.due_date(db, "tds", "", 2026, 10) == date(2026, 11, 7)


def test_status_challans_late_cost_and_short_paid(db):
    hr, (a,) = people(db, (300_000.0,))                         # TDS even on Oct-Mar alone
    svc.refresh(db, 2026, 10)
    tds = due(db, "tds")
    assert tds.amount > 0 and tds.status == "overdue"                      # due 7 Nov, today 10 Nov
    rates = svc.settings_of(db)
    assert svc.late_cost(tds, rates) == round(tds.amount * 0.015, 2)       # 1.5 % for a month or part
    with pytest.raises(HTTPException) as e:
        svc.add_challan(db, hr, tds, {"amount": tds.amount, "paid_on": date(2026, 11, 9), "bsr_code": "12345",
                                      "serial": "1"})
    assert e.value.detail[0]["loc"][-1] == "bsr_code"
    v = svc.add_challan(db, hr, tds, {"amount": tds.amount, "paid_on": date(2026, 11, 9), "bsr_code": "0510002",
                                      "serial": "17"})
    assert v["status"] == "late" and v["challans"][0]["reference"] == "05100020911202600017"
    pf = due(db, "pf")
    svc.add_challan(db, hr, pf, {"amount": pf.amount, "paid_on": date(2026, 11, 9), "reference": "1234567890123"})
    assert pf.status == "paid" and svc.late_cost(pf, rates) == 0.0
    rec = db.query(PayrollRecord).filter_by(month=10).one()
    rec.employee_pf = float(rec.employee_pf) + 100                           # reopened and paid more
    db.commit()
    svc.refresh(db, 2026, 10)
    assert pf.status == "part" and pf.short_after_paid == 100


def test_offcycle_and_held_count(db):
    hr, (a,) = people(db, (300_000.0,))                         # TDS even on Oct-Mar alone
    db.query(PayrollRecord).filter_by(employee_id=a.id).one().payment_status = "held"
    db.add(PayrollRecord(employee_id=a.id, year=2026, month=10, status="final", run_kind="off_cycle", tds=5_000,
                         gross_salary=50_000, net_salary=45_000, employee_pf=0, employer_pf=0, esi=0))
    db.commit()
    reg_tds = db.query(PayrollRecord).filter_by(employee_id=a.id, run_kind="regular").one().tds
    svc.refresh(db, 2026, 10)
    assert due(db, "tds").amount == round(reg_tds + 5_000, 2)


def test_reminders_once_per_step(db):
    hr, _ = people(db)
    assert svc.remind(db, date(2026, 11, 12)) >= 2                         # 3 days before the 15th: PF, ESI
    n = db.query(Notification).filter_by(employee_id=hr.id).count()
    assert svc.remind(db, date(2026, 11, 12)) == 0
    svc.remind(db, date(2026, 11, 18))                                     # 3 days overdue
    assert db.query(Notification).filter_by(employee_id=hr.id).count() > n


def test_rates_review_twice_a_year(db, monkeypatch):
    hr, _ = people(db)
    assert svc.review_due(db, date(2026, 11, 2))["due"] is False
    assert svc.remind_review(db, date(2027, 4, 2)) is True and svc.remind_review(db, date(2027, 4, 3)) is False
    monkeypatch.setattr(svc, "today", lambda: date(2027, 4, 3))
    svc.confirm_review(db, hr, "Checked with our CA")
    assert svc.review_due(db, date(2027, 4, 5))["due"] is False


def test_cross_checks_and_the_quarter(db):
    hr, (a, b) = people(db, (300_000.0, 12_000.0))
    db.query(EmployeeStatutory).filter_by(employee_id=b.id).one().uan = None
    db.commit()
    c = svc.cross_checks(db, 2026, 3)                                       # Oct-Dec 2026
    assert c["tds_deducted"] > 0 and c["tds_deposited"] == 0 and c["difference"] == c["tds_deducted"]
    assert any(i["kind"] == "uan" and i["employee_id"] == b.id for i in c["issues"])
    tds = due(db, "tds")
    svc.add_challan(db, hr, tds, {"amount": tds.amount, "paid_on": date(2026, 11, 6), "bsr_code": "0510002",
                                  "serial": "1"})
    c = svc.cross_checks(db, 2026, 3)
    assert c["difference"] == 0
    data = svc.return_rows(db, 2026, 3)
    assert data["tds_people"] == data["tds_challans"] and data["challans"][0]["cin"].startswith("0510002")
    assert {p["pan"] for p in data["people"] if p["tds"]} == {"ABCDE1234F"}


def test_ecr_at_the_ceiling_and_esic_leaver(db):
    hr, (a, b) = people(db)
    b.last_working_day = date(2026, 10, 20)
    db.commit()
    rows = statutory_files.month_rows(db, 2026, 10)
    lines = {l.split("#~#")[1]: l.split("#~#") for l in statutory_files.pf_ecr(rows).strip().splitlines()}
    assert int(lines["W0"][3]) == 25_000 and int(lines["W1"][3]) == 12_000      # EPF wages = what PF was on
    rec = db.query(PayrollRecord).filter_by(employee_id=a.id).one()
    assert int(lines["W0"][6]) == round(rec.employee_pf)
    _, data = statutory_files.esic_sheet(rows)
    assert data[0][4] == "2" and data[0][5] == "20/10/2026"


def test_pt_summary(db):
    hr, _ = people(db)
    assert svc.pt_summary(db, 2026, 10).startswith(b"PK")


# ─────────────────────────────────────────────────────────────── Form 138 (earlier 24Q): Protean's text file

def company(db, deductor=True):
    from app.models.org import LegalEntity
    from app.services import form138
    ent = LegalEntity(name="ABC India", legal_name="ABC Industries Pvt Ltd", country="IN", currency="INR",
                      timezone="Asia/Kolkata", weekend_days=[6], payroll_pack="india", is_default=True,
                      registration={"PAN": "AABCA1234B", "TAN": "MUMA12345B"})
    if deductor:
        ent.registration = {**ent.registration, "tds_deductor": form138.clean_deductor({
            "address1": "Plot 7, MIDC", "state": "Maharashtra", "pin": "411018", "email": "hr@abc.example",
            "phone": "+91 98200 00001", "deductor_type": "K", "person_name": "Anita Rao",
            "person_designation": "HR Head", "person_pan": "ABCPR1234K", "person_address1": "Plot 7, MIDC",
            "person_state": "MAHARASHTRA", "person_pin": "411018", "person_email": "anita@abc.example",
            "person_phone": "9820000002"})}
    db.add(ent)
    db.commit()
    return ent


def test_form138_file_follows_the_format(db):
    from app.services import form138
    ent = company(db)
    hr, (a, b) = people(db, (300_000.0, 290_000.0))
    svc.refresh(db, 2026, 10)
    tds = due(db, "tds")
    svc.add_challan(db, hr, tds, {"amount": tds.amount, "paid_on": date(2026, 11, 6), "bsr_code": "0510002",
                                  "serial": "17"})
    body, summary = form138.build(db, ent, 2026, 3, 1, created=date(2026, 11, 10))
    assert body.endswith("\r\n") and body.isascii()
    recs = [l.split("^") for l in body.rstrip("\r\n").split("\r\n")]
    kinds = [r[1] for r in recs]
    assert kinds == ["FH", "BH", "CD", "DD", "DD"] and [r[0] for r in recs] == ["1", "2", "3", "4", "5"]
    for r in recs:                                                 # one "^" fewer than the record's fields
        assert len(r) == form138.FIELDS[r[1]]
    fh, bh, cd, d1, d2 = recs
    assert fh[2:5] == ["SL1", "R", "10112026"] and fh[6:9] == ["D", "MUMA12345B", "1"]
    assert bh[4] == "138" and bh[15:18] == ["202728", "202627", "Q3"] and bh[25] == "19" and bh[31] == "K"
    assert bh[51] == "N" and bh[58] == "ABCPR1234K" and bh[46] == cd[11]
    assert cd[4] == "2" and cd[5] == "N" and cd[12] == "C" and cd[14] == "0510002" and cd[16] == "17"
    assert cd[18] == "06112026" and cd[22] == "200" and cd[7].endswith(".00") and cd[20] == cd[21]
    assert float(cd[20]) == round(float(d1[23]) + float(d2[23]), 2) == summary["tds"]
    assert d1[7] == "ABCDE1234F" and d2[7] == "PANNOTAVBL" and d2[31] == "C" and d1[14] == "1002"
    assert d1[18].endswith("2026") and d1[23] == d1[24] and d1[28] == "06112026"


def test_form138_refusals(db):
    from app.services import form138
    ent = company(db, deductor=False)
    hr, _ = people(db, (300_000.0,))
    with pytest.raises(HTTPException) as e:
        form138.build(db, ent, 2026, 3, 1)
    assert e.value.status_code == 409 and "Responsible person" in e.value.detail
    with pytest.raises(HTTPException) as e:
        form138.build(db, ent, 2026, 4, 1)
    assert "Q4" in e.value.detail
    with pytest.raises(HTTPException) as e:
        form138.build(db, ent, 2025, 1, 1)
    assert "24Q" in e.value.detail
    ent.registration = {**ent.registration, "tds_deductor": form138.clean_deductor({
        "address1": "Plot 7", "state": "Gujarat", "pin": "380001", "email": "hr@abc.example", "phone": "9820000001",
        "deductor_type": "K", "person_name": "Anita Rao", "person_designation": "HR Head",
        "person_pan": "ABCPR1234K", "person_address1": "Plot 7", "person_state": "Gujarat", "person_pin": "380001",
        "person_email": "anita@abc.example", "person_phone": "9820000002"})}
    db.commit()
    with pytest.raises(HTTPException) as e:                       # TDS deducted, but no challan entered
        form138.build(db, ent, 2026, 3, 1)
    assert e.value.status_code == 409 and "No TDS challan" in e.value.detail
    with pytest.raises(HTTPException) as e:
        form138.clean_deductor({"pin": "12345"})
    assert e.value.detail[0]["loc"][-1] == "pin"


def test_finalising_payroll_makes_the_months_dues_at_once(db):
    from app.services import payroll_run
    hr = make_employee(db, "Hr", role="admin")
    e = make_employee(db, "W9")
    e.monthly_salary = 31_000.0
    db.add(EmployeeStatutory(employee_id=e.id, uan="100200300499", payment_mode="bank"))
    db.commit()
    work(db, e, WORKDAYS)
    r = payroll_service.compute_payroll(db, e.id, 10, 2026)
    assert db.query(StatutoryDue).count() == 0
    payroll_run.finalise(db, [r.id], hr)
    assert due(db, "pf").amount == round(r.employee_pf + r.employer_pf, 2)          # no wait for the daily run


# ── 48 A3: the portal's file is blocked while a number is missing; a draft report instead ────────

@pytest.mark.parametrize("route, file, field, number, amount", [
    ("pf_ecr", "pf_ecr", "uan", "UAN", "employee_pf"), ("esic_file", "esic", "esic_ip", "ESIC IP number", "esi")])
def test_a_missing_number_blocks_the_file_and_leaves_a_draft(db, route, file, field, number, amount):
    import io

    from fastapi import HTTPException
    from pydantic import ValidationError
    from pypdf import PdfReader

    from app.models.audit_log import AuditLog
    from app.routers import compliance as C
    hr, (a, b) = people(db)
    call = getattr(C, route)
    ask = dict(year=2026, month=10, request=None, db=db, current_user=hr)
    assert call(**ask).status_code == 200                                    # everyone has a number
    draft = lambda why="The joiner's UAN is being generated": C.draft_report(  # noqa: E731
        C.DraftReportIn(file=file, year=2026, month=10, reason=why), None, db, hr)
    with pytest.raises(HTTPException) as err:
        draft()
    assert err.value.status_code == 409                                      # nothing is missing: no draft needed
    st = db.query(EmployeeStatutory).filter_by(employee_id=b.id).one()
    old = getattr(st, field)
    setattr(st, field, None)
    db.commit()
    with pytest.raises(Exception) as err:
        call(**ask)
    assert err.value.status_code == 409 and err.value.code == "missing_numbers"
    assert "W1" in err.value.detail and number in err.value.detail
    with pytest.raises(ValidationError):
        draft(" x ")
    out = draft()
    pages = [pg.extract_text() for pg in PdfReader(io.BytesIO(out.body)).pages]
    assert "Not for submission" in pages[0] and "MISSING" in pages[0] and "DRAFT_" in out.headers["content-disposition"]
    paid = round(getattr(db.query(PayrollRecord).filter_by(employee_id=b.id).one(), amount), 2)
    log = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
    assert log.details["missing"] == [{"employee_id": b.id, "name": "W1", "amount": paid}]
    row, = C.list_exceptions(db=db)
    assert (row["name"], row["reason"], row["by"], row["status"]) == ("W1", "The joiner's UAN is being generated", hr.name, "open")
    draft("Still waiting for the portal")                                    # again: the same row, the new reason
    assert [x["reason"] for x in C.list_exceptions(db=db)] == ["Still waiting for the portal"]
    setattr(st, field, old)
    db.commit()
    row, = C.list_exceptions(db=db)
    assert row["status"] == "resolved" and row["resolved_at"] and C.list_exceptions(open_only=True, db=db) == []
    assert call(**ask).status_code == 200


@pytest.mark.parametrize("route", ["pf_ecr", "esic_file"])        # the bank file: a payment batch (Phase 7)
def test_a_file_to_submit_is_never_empty(db, route):
    from app.routers import compliance as C
    hr, _ = people(db)
    for st in db.query(EmployeeStatutory):
        st.bank_account, st.bank_ifsc = "50100123456789", "HDFC0000123"
    db.commit()
    call = getattr(C, route)
    ask = dict(year=2026, request=None, db=db, current_user=hr)
    assert call(month=10, **ask).status_code == 200
    with pytest.raises(Exception) as err:
        call(month=9, **ask)
    assert err.value.status_code == 409 and err.value.code == "nothing_to_file"
    assert "No final payroll for September 2026" in err.value.detail
