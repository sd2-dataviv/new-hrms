"""§79 (Phase 13): Jamaica's returns. The S01 from the final payslips (regular and off-cycle) with totals equal to the
payroll's lines, due the 14th, people with no TRN or NIS listed, HEART not due under the floor; the S02 for the year;
the P24 published to its owner only and made again without a duplicate; the S01 on the dues register (India's dues
as before); Payroll HR only, the numbers masked on screen and in full in the audited file.

    pytest tests/test_jamaica_returns.py -v
"""
import csv
import io
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import app.models.dues  # noqa: F401
import app.models.pay_inputs  # noqa: F401
import app.models.payout  # noqa: F401
import app.models.salary  # noqa: F401
from app.core import access_areas
from app.core.dependencies import get_current_user
from app.models.attendance import AttendanceLog
from app.models.audit_log import AuditLog
from app.models.compliance import EmployeeStatutory
from app.models.document import Document
from app.models.dues import StatutoryDue
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.payroll import PayrollRecord
from app.routers import documents as documents_routes
from app.routers import jamaica as jamaica_routes
from app.services import jamaica_returns as svc
from app.services import location_service, payroll_service
from app.services import statutory_dues as dues
from test_file_links_48 import _api
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
CODES = ("nis", "nht", "edtax", "paye", "heart")


@pytest.fixture(autouse=True)
def november(monkeypatch, tmp_path):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("America/Jamaica"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(dues, "today", lambda: date(2026, 11, 10))
    monkeypatch.setattr(documents_routes, "DOCS_DIR", str(tmp_path))


def jamaica(db, **rules):
    ent = LegalEntity(name="Island Co", legal_name="Island Co Ltd", country="JM", currency="JMD",
                      timezone="America/Jamaica", weekend_days=[5, 6], payroll_pack="jamaica",
                      registration={"trn": "000111222", "nis_employer": "E123456"}, rules=rules)
    db.add(ent)
    db.flush()
    site = Location(name="Kingston", timezone="America/Jamaica", is_active=True, entity_id=ent.id)
    db.add(site)
    db.commit()
    return ent, site


def person(db, name, salary, site=None, trn=None, nis=None):
    e = make_employee(db, name)
    e.monthly_salary, e.join_date = salary, datetime(2020, 1, 6)
    e.location_id = site.id if site is not None else None
    db.add(EmployeeStatutory(employee_id=e.id, trn=trn, nis_number=nis, payment_mode="bank"))
    db.commit()
    return e


def paid(db, emp, year=2026, month=10, final=True):
    first = date(year, month, 1)
    for d in range(1, 32):
        try:
            day = date(year, month, d)
        except ValueError:
            break
        if day.weekday() != 6 and day >= first:
            db.add(AttendanceLog(employee_id=emp.id, date=day, login_time=datetime.combine(day, time(10)),
                                 logout_time=datetime.combine(day, time(19))))
    db.commit()
    r = payroll_service.compute_payroll(db, emp.id, month, year)
    if final:
        r.status = "final"
    db.commit()
    return r


def line(rec, code, side):
    return float(next((i[side] for i in rec.social_items or [] if i["code"] == code), 0) or 0)


def staff(db):
    ent, site = jamaica(db)
    hr = make_employee(db, "Hr", role="admin")
    a = person(db, "Andre", 300_000.0, site, trn="123456789", nis="A123456")
    b = person(db, "Beth", 150_000.0, site, trn="987654321")                    # no NIS number
    return ent, site, hr, a, b


def test_s01_totals_are_the_payslips_lines_and_due_on_the_14th(db):
    ent, site, hr, a, b = staff(db)
    ra, rb = paid(db, a), paid(db, b)
    assert ra.currency == "JMD" and ra.gross_salary == 300_000 and line(ra, "nis", "employee") == 9_000
    db.add(PayrollRecord(employee_id=a.id, year=2026, month=10, status="final", run_kind="off_cycle",
                         gross_salary=50_000, net_salary=40_000, currency="JMD",
                         social_items=[{"code": "nis", "label": "NIS", "employee": 1500.0, "employer": 1500.0,
                                        "wage": 50_000.0},
                                       {"code": "paye", "label": "PAYE income tax", "employee": 8000.0,
                                        "employer": 0.0, "wage": 48_500.0, "threshold": 0.0}]))
    c = person(db, "Cara", 120_000.0, site, trn="111222333", nis="C654321")
    paid(db, c, final=False)                                                     # a draft: counted, not filed
    india = person(db, "Ravi", 30_000.0)                                         # the default site: India
    paid(db, india)
    rep = svc.s01(db, ent, 2026, 10)
    recs = db.query(PayrollRecord).filter(PayrollRecord.employee_id.in_((a.id, b.id)),
                                          PayrollRecord.status == "final").all()
    assert len(recs) == 3 and rep["due_date"] == "2026-11-14" and rep["drafts"] == 1 and rep["heart_due"]
    t = rep["totals"]
    for code, key, side in svc.PARTS:
        assert t[key] == round(sum(line(r, code, side) for r in recs), 2), key
    assert t["gross"] == 500_000 and t["paye"] > 8000 and t["heart"] == round(450_000 * 0.03, 2)
    assert [r["name"] for r in rep["rows"]] == ["Andre", "Beth"]
    andre = rep["rows"][0]
    assert andre["gross"] == 350_000 and andre["nis_employee"] == 10_500 and andre["trn"] == "123456789"
    assert rep["missing"] == [{"employee_id": b.id, "name": "Beth", "missing": ["NIS number"]}]
    assert rep["entity"] == {"id": ent.id, "name": "Island Co", "trn": "000111222", "nis_employer": "E123456"}


def test_heart_is_not_due_when_the_month_is_under_the_floor(db):
    ent, site = jamaica(db)
    e = person(db, "Dee", 14_000.0, site, trn="222333444", nis="D111222")
    r = paid(db, e)
    assert line(r, "heart", "employer") == 420                                   # the payslip keeps its line
    rep = svc.s01(db, ent, 2026, 10)
    assert rep["heart_due"] is False and rep["totals"]["heart"] == 0 and rep["rows"][0]["heart"] == 0
    dues.refresh(db, 2026, 10)
    d = db.query(StatutoryDue).filter_by(kind="s01").one()
    assert d.detail["heart"] == 0 and d.amount == pytest.approx(
        sum(line(r, c, s) for c in CODES if c != "heart" for s in ("employee", "employer")))
    assert rep["rows"][0]["statutory_income"] == 14_000 - line(r, "nis", "employee")     # no PAYE line (no tax)


def test_s02_is_the_year_per_person(db):
    ent, site, hr, a, b = staff(db)
    sep_a, oct_a = paid(db, a, month=9), paid(db, a, month=10)
    paid(db, b, month=10)
    rep = svc.s02(db, ent, 2026)
    assert rep["due_date"] == "2027-03-31" and [r["name"] for r in rep["rows"]] == ["Andre", "Beth"]
    andre = rep["rows"][0]
    assert andre["gross"] == 600_000
    assert andre["paye"] == round(line(sep_a, "paye", "employee") + line(oct_a, "paye", "employee"), 2)
    assert andre["statutory_income"] == round(line(sep_a, "paye", "wage") + line(oct_a, "paye", "wage"), 2)
    assert rep["totals"]["gross"] == 750_000 and rep["missing"][0]["employee_id"] == b.id


def test_the_s01_on_the_dues_register_and_india_as_before(db):
    ent, site, hr, a, b = staff(db)
    paid(db, a)
    paid(db, b)
    india = person(db, "Ravi", 31_000.0)
    db.query(EmployeeStatutory).filter_by(employee_id=india.id).one().uan = "100200300400"
    db.commit()
    paid(db, india)
    dues.refresh(db, 2026, 10)

    def india_dues():
        return sorted((d.entity_id, d.kind, d.state, d.amount, d.people, d.detail, d.due_date)
                      for d in db.query(StatutoryDue).filter(StatutoryDue.kind != "s01"))
    before = india_dues()
    assert before and all(k[0] != ent.id for k in before)
    s01 = db.query(StatutoryDue).filter_by(kind="s01").one()
    t = svc.s01(db, ent, 2026, 10)["totals"]
    want = sum(t[k] for k in ("nis_employee", "nis_employer", "nht_employee", "nht_employer", "edtax_employee",
                              "edtax_employer", "paye", "heart"))
    assert (s01.entity_id, s01.due_date, s01.people) == (ent.id, date(2026, 11, 14), 2)
    assert s01.amount == pytest.approx(want, abs=0.01)
    assert s01.detail["nis"] == pytest.approx(t["nis_employee"] + t["nis_employer"]) and s01.detail["paye"] == t["paye"]
    assert s01.detail["employee"] + s01.detail["employer"] == pytest.approx(s01.amount)
    view = dues.due_view(s01, dues.settings_of(db))
    assert view["kind_label"] == "S01 (PAYE, NIS, NHT, Education Tax, HEART)" and view["late_cost"] is None
    for r in db.query(PayrollRecord).filter(PayrollRecord.employee_id.in_((a.id, b.id))):
        r.status = "draft"                                                       # Jamaica's payslips reopened
    db.commit()
    dues.refresh(db, 2026, 10)
    assert india_dues() == before and not db.query(StatutoryDue).filter_by(kind="s01").count()
    assert dues.due_date(db, "s01", "", 2026, 12) == date(2027, 1, 14)


def client_as(db, who):
    api = _api(db, jamaica_routes.router, documents_routes.router)
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    return TestClient(api)


def test_screen_masks_the_numbers_and_the_file_has_them_in_full_audited(db):
    ent, site, hr, a, b = staff(db)
    paid(db, a)
    paid(db, b)
    who = {"u": hr}
    c = client_as(db, who)
    assert c.get("/api/jamaica/entities").json() == [{"id": ent.id, "name": "Island Co"}]
    got = c.get("/api/jamaica/s01", params={"entity_id": ent.id, "year": 2026, "month": 10}).json()
    assert got["rows"][0]["trn"] == "••••6789" and got["rows"][0]["nis_number"] == "••••3456"
    assert got["rows"][1]["nis_number"] is None and got["due_date"] == "2026-11-14"
    r = c.get("/api/jamaica/s01/file", params={"entity_id": ent.id, "year": 2026, "month": 10, "format": "csv"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0][:3] == ["TRN", "NIS number", "Name"] and rows[1][:3] == ["123456789", "A123456", "Andre"]
    assert rows[-1][2] == "TOTAL" and float(rows[-1][3]) == 450_000
    x = c.get("/api/jamaica/s01/file", params={"entity_id": ent.id, "year": 2026, "month": 10})
    assert x.status_code == 200 and x.content[:2] == b"PK"
    logged = db.query(AuditLog).filter_by(action="statutory_file_downloaded").all()
    assert [(l.details["file"], l.details["format"]) for l in logged] == [("s01", "csv"), ("s01", "xlsx")]
    s2 = c.get("/api/jamaica/s02/file", params={"entity_id": ent.id, "year": 2026, "format": "csv"})
    assert s2.status_code == 200 and "S02_2026" in s2.headers["content-disposition"]
    empty = c.get("/api/jamaica/s01/file", params={"entity_id": ent.id, "year": 2026, "month": 8})
    assert empty.status_code == 409
    india = LegalEntity(name="India Co", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, rules={})
    db.add(india)
    db.commit()
    assert c.get("/api/jamaica/s01", params={"entity_id": india.id, "year": 2026, "month": 10}).status_code == 400
    assert access_areas.need("GET", "/api/jamaica/s01/file") == ("compliance", "view", "download")
    assert access_areas.need("POST", "/api/jamaica/p24") == ("compliance", "change", None)


def test_only_payroll_hr(db):
    ent, site, hr, a, b = staff(db)
    paid(db, a)
    assistant = make_employee(db, "Asha", role="admin")
    assistant.hr_role = "assistant"
    db.commit()
    who = {"u": a}
    c = client_as(db, who)
    q = {"entity_id": ent.id, "year": 2026, "month": 10}
    for u in (a, assistant):
        who["u"] = u
        assert c.get("/api/jamaica/s01", params=q).status_code == 403
        assert c.get("/api/jamaica/s01/file", params=q).status_code == 403
        assert c.post("/api/jamaica/p24", params={"entity_id": ent.id, "year": 2026}).status_code == 403
        assert c.get(f"/api/jamaica/p24/{a.id}", params={"year": 2026}).status_code == 403


def test_p24_reaches_its_owner_only_and_is_not_duplicated(db):
    ent, site, hr, a, b = staff(db)
    paid(db, a, month=9)
    paid(db, a)
    paid(db, b)
    nobody = person(db, "Noel", 90_000.0, site, nis="N123456")                   # no TRN
    paid(db, nobody)
    db.add(PayrollRecord(employee_id=a.id, year=2025, month=12, status="final", run_kind="regular",
                         gross_salary=280_000, net_salary=220_000, currency="JMD",
                         social_items=[{"code": "paye", "label": "PAYE income tax", "employee": 30_000.0,
                                        "employer": 0.0, "wage": 271_600.0, "threshold": 149_948.0}]))
    db.commit()
    who = {"u": hr}
    c = client_as(db, who)
    old = c.post("/api/jamaica/p24", params={"entity_id": ent.id, "year": 2025}).json()
    assert old == {"made": 1, "skipped": []}
    got = c.post("/api/jamaica/p24", params={"entity_id": ent.id, "year": 2026}).json()
    assert got["made"] == 2 and [(s["employee_id"], s["reason"][:6]) for s in got["skipped"]] == [(nobody.id, "No TRN")]
    again = c.post("/api/jamaica/p24", params={"entity_id": ent.id, "year": 2026}).json()
    assert again["made"] == 2

    def live(emp, year):
        return [d for d in db.query(Document).filter_by(employee_id=emp.id, document_type=svc.P24, status="published")
                if d.filename.startswith(f"{svc.P24}_{year}_{emp.id}_")]
    assert len(live(a, 2026)) == 1 and len(live(b, 2026)) == 1 and len(live(a, 2025)) == 1
    assert live(a, 2026)[0].version == 3 and live(a, 2026)[0].supersedes is not None
    assert db.query(Document).filter_by(employee_id=a.id, document_type=svc.P24, status="archived").count() == 1
    assert not db.query(Document).filter_by(employee_id=nobody.id).count()
    who["u"] = a
    mine = c.get(f"/api/documents/list/{a.id}").json()
    assert sorted(d["filename"][:21] for d in mine) == [f"{svc.P24}_2025_", f"{svc.P24}_2026_"]
    pdf = c.get(f"/api/documents/download/{mine[0]['filename']}")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    theirs = live(b, 2026)[0].filename
    assert c.get(f"/api/documents/download/{theirs}").status_code == 404
    assert c.get(f"/api/documents/list/{b.id}").status_code in (403, 404)
    who["u"] = hr
    prev = c.get(f"/api/jamaica/p24/{a.id}", params={"year": 2026})
    assert prev.status_code == 200 and prev.content[:4] == b"%PDF"
    assert c.get(f"/api/jamaica/p24/{a.id}", params={"year": 2024}).status_code == 404
    assert db.query(AuditLog).filter_by(action="jamaica_p24_made").count() == 3
    assert c.post("/api/jamaica/p24", params={"entity_id": ent.id, "year": 2100}).status_code == 422
