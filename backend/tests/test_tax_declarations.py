"""Phase 14 E: tax declarations, the regime lock, HRA and the old-regime limits, proofs and the proof
window, the previous employer, and the year-end statement / 24Q rows.

    pytest tests/test_tax_declarations.py -v
"""
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.models.payroll import PayrollRecord
from app.services import income_tax, india_compliance, location_service
from app.services import tax_declarations as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
FY = "2026-27"
APRIL = date(2026, 4, 10)             # before the lock (30 Apr)
NOV = date(2026, 11, 10)
MARCH = date(2027, 3, 1)              # after the proof window (15 Feb)
JPG = b"\xff\xd8\xff\xe0" + b"1" * 100


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(svc, "FILES_DIR", str(tmp_path))


def person(db, name="Ravi", salary=50_000):
    e = make_employee(db, name)
    e.monthly_salary, e.pay_basis = salary, "monthly"
    db.commit()
    return e


def test_the_dates_and_settings(db):
    d = svc.dates(db, FY)
    assert (d["lock"], d["proof_start"], d["proof_end"]) == (date(2026, 4, 30), date(2027, 1, 1), date(2027, 2, 15))
    with pytest.raises(HTTPException):
        svc.save_settings(db, {"proof_end": "13-40"})
    with pytest.raises(HTTPException):
        svc.save_settings(db, {"proof_start": "02-20", "proof_end": "02-15"})
    svc.save_settings(db, {"proof_end": "02-28", "lock": "05-31"})
    assert svc.dates(db, FY)["proof_end"] == date(2027, 2, 28) and svc.dates(db, FY)["lock"] == date(2026, 5, 31)
    with pytest.raises(HTTPException):
        svc.dates(db, "2026-28")


def test_the_regime_locks_and_hr_unlocks_it_once(db):
    ravi = person(db)
    svc.save(db, ravi, FY, {"regime": "old"}, today=APRIL)
    with pytest.raises(HTTPException) as e:
        svc.save(db, ravi, FY, {"regime": "new"}, today=NOV)
    assert e.value.detail[0]["loc"][-1] == "regime"
    d = svc.get(db, ravi, FY)
    svc.unlock(db, d)
    svc.save(db, ravi, FY, {"regime": "new"}, today=NOV)
    assert d.regime == "new" and d.regime_unlocked is False
    with pytest.raises(HTTPException):
        svc.save(db, ravi, FY, {"regime": "old"}, today=NOV)
    with pytest.raises(HTTPException) as e:                       # after the proof window: closed
        svc.save(db, ravi, FY, {"items": {"80c_ppf": 1000}}, today=MARCH)
    assert e.value.status_code == 409


def test_rent_needs_the_landlords_pan_over_one_lakh(db):
    ravi = person(db)
    with pytest.raises(HTTPException) as e:
        svc.save(db, ravi, FY, {"rent": {"monthly": 9000, "months": 12, "landlord_name": "S. Kulkarni"}}, today=APRIL)
    assert e.value.detail[0]["loc"][-1] == "rent.landlord_pan"
    with pytest.raises(HTTPException) as e:
        svc.save(db, ravi, FY, {"rent": {"monthly": 9000, "landlord_name": "S. Kulkarni", "landlord_pan": "ABC"}},
                 today=APRIL)
    assert e.value.detail[0]["loc"][-1] == "rent.landlord_pan"
    svc.save(db, ravi, FY, {"rent": {"monthly": 8000, "months": 12, "landlord_name": "S. Kulkarni"}}, today=APRIL)
    assert svc.get(db, ravi, FY).rent["landlord_pan"] is None        # ₹96,000 a year: no PAN needed
    with pytest.raises(HTTPException) as e:
        svc.save(db, ravi, FY, {"items": {"80x": 5}}, today=APRIL)
    assert e.value.detail[0]["loc"][-1] == "items.80x"


def test_old_regime_hra_80c_with_pf_and_the_80d_limit(db):
    ravi = person(db)                                             # basic 50,000, HRA 20,000 a month
    svc.save(db, ravi, FY, {"regime": "old", "items": {"80c_ppf": 100_000, "80d_self": 30_000},
                            "rent": {"monthly": 25_000, "months": 12, "metro": True, "landlord_name": "S. Kulkarni",
                                     "landlord_pan": "ABCDE1234F"}}, today=APRIL)
    ann = svc.annual(db, ravi, 2026, 4)
    pf = ann["pf"]
    assert ann["basic"] == 600_000 and ann["hra"] == 240_000 and pf > 0
    ded = svc.deductions(db, svc.get(db, ravi, FY), FY, ann, "old", proven=False)
    by = {line["code"]: line["counted"] for line in ded["lines"]}
    assert by["hra"] == 240_000                                   # least of 2.4 L, 3 L - 60 k, 50% of 6 L
    assert by["80c"] == min(150_000, 100_000 + pf) and by["80d_self"] == 25_000
    assert svc.deductions(db, svc.get(db, ravi, FY), FY, ann, "new", proven=False)["total"] == 0
    comp = svc.computation(db, ravi, FY, today=APRIL)
    assert comp["regimes"]["old"]["deductions"] == ded["total"] and comp["better"] in ("new", "old")
    assert comp["saving"] == abs(comp["regimes"]["new"]["annual_tax"] - comp["regimes"]["old"]["annual_tax"])


def test_after_the_window_only_accepted_proofs_count(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = person(db)
    svc.save(db, ravi, FY, {"regime": "old", "items": {"80c_ppf": 100_000}}, today=APRIL)
    p = svc.add_proof(db, ravi, FY, "80c_ppf", 60_000, "ppf.jpg", JPG, today=date(2027, 1, 5))
    with pytest.raises(HTTPException) as e:
        svc.add_proof(db, ravi, FY, "80c_ppf", 100, "x.exe", b"MZ", today=date(2027, 1, 5))
    assert e.value.status_code == 415
    with pytest.raises(HTTPException) as e:
        svc.review_proof(db, p, hr, "accepted", 50_000, "")     # part needs a reason
    assert e.value.detail[0]["loc"][-1] == "note"
    with pytest.raises(HTTPException):
        svc.review_proof(db, p, ravi, "accepted", None, None)   # not your own (and not HR)
    svc.review_proof(db, p, hr, "accepted", 50_000, "One receipt is from last year")
    d = svc.get(db, ravi, FY)
    ann = svc.annual(db, ravi, 2026, 4)
    before = {x["code"]: x["counted"] for x in svc.deductions(db, d, FY, ann, "old", proven=False)["lines"]}
    after = {x["code"]: x["counted"] for x in svc.deductions(db, d, FY, ann, "old", proven=True)["lines"]}
    assert before["80c"] == min(150_000, 100_000 + ann["pf"]) and after["80c"] == min(150_000, 50_000 + ann["pf"])
    assert svc.proven_only(db, FY, MARCH) and not svc.proven_only(db, FY, date(2027, 2, 15))
    with pytest.raises(HTTPException):
        svc.remove_proof(db, p)                                   # checked: stays
    with pytest.raises(HTTPException) as e:
        svc.add_proof(db, ravi, FY, "80c_ppf", 100, "late.jpg", JPG, today=MARCH)
    assert e.value.status_code == 409


def test_the_previous_employer_counts_in_tds(db):
    hr = make_employee(db, "Hr", role="admin")
    asha = person(db, "Asha", 100_000)
    with pytest.raises(HTTPException) as e:
        svc.save(db, asha, FY, {"prev_employer": {"name": "Old Co", "income": 100_000, "tds": 150_000}}, today=NOV)
    assert e.value.detail[0]["loc"][-1] == "prev_employer.tds"
    svc.save(db, asha, FY, {"prev_employer": {"name": "Old Co", "income": 600_000, "tds": 40_000}}, today=NOV)
    inp = svc.tds_inputs(db, asha, 2026, 11, today=NOV)
    assert (inp["regime"], inp["other_income"], inp["prior_tds"]) == ("new", 600_000, 40_000)
    with_prev, info = income_tax.monthly_tds(db, asha, 2026, 11, 140_000, 140_000, other_income=1_500_000, prior_tds=40_000)
    without, _ = income_tax.monthly_tds(db, asha, 2026, 11, 140_000, 140_000)
    assert with_prev > without and info["prior_tds"] == 40_000
    assert svc.tds_inputs(db, asha, 2027, 2, today=MARCH)["prior_tds"] == 0     # no Form 12B accepted
    p = svc.add_proof(db, asha, FY, "prev_employer", 40_000, "12b.pdf", b"%PDF-1.4 x", today=NOV)
    svc.review_proof(db, p, hr, "accepted", None, None)
    assert svc.tds_inputs(db, asha, 2027, 2, today=MARCH)["prior_tds"] == 40_000


def test_gulf_staff_have_no_declarations(db, monkeypatch):
    omar = person(db, "Omar")
    monkeypatch.setattr(india_compliance, "is_indian", lambda entity: False)
    assert svc.applies(db, omar) is False
    with pytest.raises(HTTPException) as e:
        svc.save(db, omar, FY, {"regime": "old"}, today=APRIL)
    assert e.value.status_code == 409


def test_the_year_end_statement_and_24q_rows(db):
    ravi = person(db)
    base = dict(active_hours=0, expected_hours=0, overtime_pay=0, bonus=0, employer_pf=0, esi=0, deductions=0, tax=0,
                leave_deduction=0, lop_days=0, net_salary=0)
    for m in (4, 5, 6):
        db.add(PayrollRecord(employee_id=ravi.id, year=2026, month=m, gross_salary=70_000, basic_salary=50_000,
                             hra=20_000, employee_pf=1800, professional_tax=200, tds=1_000, status="final",
                             finalized_at=datetime(2026, m + 1, 1), **base))
    db.add(PayrollRecord(employee_id=ravi.id, year=2026, month=7, gross_salary=70_000, tds=1_000, status="draft", **base))
    db.commit()
    st = svc.statement(db, ravi, FY)
    assert st["gross"] == 210_000 and st["tds"] == 3_000 and len(st["months"]) == 3      # drafts don't count
    assert st["taxable"] == 210_000 - 75_000 and st["tax"] == 0 and st["balance"] == -3_000
    rows = svc.quarter_rows(db, FY, 1)
    assert [(r["month"], r["tds"]) for r in rows] == [("2026-04", 1000), ("2026-05", 1000), ("2026-06", 1000)]
    assert svc.quarter_rows(db, FY, 2) == []
    from app.services import tax_statement_pdf
    assert tax_statement_pdf.build(st, "Acme").startswith(b"%PDF")
    import io
    from pypdf import PdfReader
    pdf = tax_statement_pdf.build(st, "Shreeji Auto Components Pvt. Ltd.", "Plot B-14, Chakan MIDC – Pune 410501")
    text = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    assert "Shreeji Auto Components Pvt. Ltd." in text and "Chakan MIDC" in text     # the legal name and address
