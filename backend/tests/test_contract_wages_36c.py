"""Roadmap 36 C: the principal employer's monthly wage check of a contractor. Each check (minimum wage, double
overtime, deductions within half, paid by the 7th / 10th), the sheet from attendance and from Excel, the ECR and
ESI parsers and the match, the paid proof and the signed certificate, the bill's compliance line and the HR Head's
override, the alert after the 12th."""
import base64
import io
from datetime import date

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import create_access_token
from app.models.agency import Agency
from app.models.attendance import AttendanceLog
from app.models.compliance import ContractorChallan, EmployeeStatutory
from app.models.contract_labour import ContractAlert, ContractWageCheck
from app.models.org import MinimumWage
from app.services import contract_labour, contract_wages as cw
from test_payroll_by_day import WORKDAYS, db, emp, make_employee, november, work  # noqa: F401  (fixtures)
from test_punches import office

pytestmark = pytest.mark.unit

NOW = date(2026, 11, 10)


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch, tmp_path):
    from app.routers import employees
    monkeypatch.setattr(cw, "today", lambda: NOW)
    monkeypatch.setattr(contract_labour, "today", lambda: NOW)
    monkeypatch.setattr(employees, "EMPLOYEE_DOCS_DIR", str(tmp_path))


def auth(u):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(u.id)})}"}


@pytest.fixture
def hr(db):
    return make_employee(db, "Hera", role="admin")


@pytest.fixture
def agency(db):
    a = Agency(name="Sai Manpower", licence_no="CLRA/17")
    db.add(a)
    db.commit()
    return a


@pytest.fixture
def site(db):
    loc = office(db)
    loc.state = "Maharashtra"
    db.add(MinimumWage(state="Maharashtra", skill_grade="unskilled", daily=500.0, monthly=13000.0,
                       effective_from=date(2026, 1, 1)))
    db.commit()
    return loc


def hire(db, agency, e, code, rate=400.0, grade="unskilled", uan=None, ip=None):
    e.agency_id, e.employee_code, e.location_id = agency.id, code, office(db).id
    e.pay_basis, e.pay_rate, e.skill_grade = "daily", rate, grade
    if uan or ip:
        db.add(EmployeeStatutory(employee_id=e.id, uan=uan, esic_ip=ip))
    db.commit()
    return e


@pytest.fixture
def pat(db, emp, agency, site):
    hire(db, agency, emp, "W1", uan="100000000001", ip="1000000001")
    for d in WORKDAYS[:5]:
        work(db, emp, d)
    db.query(AttendanceLog).filter_by(employee_id=emp.id, date=WORKDAYS[0]).one().overtime_minutes = 60
    db.commit()
    return emp


def drawing():
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (300, 120), (0, 0, 0, 0))
    ImageDraw.Draw(img).line([(10, 60), (290, 60)], fill=(0, 0, 0, 255), width=5)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def codes(row):
    return {f["code"] for f in row["findings"]}


# ─────────────────────────────────────────────────────────────── each check

def test_each_rule_on_one_row(db, site):
    mw = cw.minimum_for(db, "MH", "unskilled", date(2026, 10, 31))           # the code finds the state too
    assert mw is not None and mw.daily == 500
    ok = {"days": 26, "wages": 13000, "ot_hours": 2, "ot_pay": 250, "deductions": 100, "net": 13150,
          "rate": 500, "basis": "daily", "grade": "unskilled"}
    assert cw.row_findings(ok, mw, "Maharashtra") == []
    low = {**ok, "rate": 450, "wages": 11700, "net": 11850}
    assert codes({"findings": cw.row_findings(low, mw, "Maharashtra")}) == {"min_wage"}
    ot = {**ok, "ot_pay": 150, "net": 13050}                                  # 2 h at double 500 / 8 = 250
    assert codes({"findings": cw.row_findings(ot, mw, "Maharashtra")}) == {"overtime"}
    ded = {**ok, "deductions": 7000, "net": 6250}
    assert codes({"findings": cw.row_findings(ded, mw, "Maharashtra")}) == {"deductions"}
    net = {**ok, "net": 12000}
    assert codes({"findings": cw.row_findings(net, mw, "Maharashtra")}) == {"net"}
    monthly = {**ok, "basis": "monthly", "rate": 12000}
    assert "min_wage" in codes({"findings": cw.row_findings(monthly, mw, "Maharashtra")})
    no_rate = {**ok, "rate": None, "basis": None, "wages": 26 * 480, "net": 26 * 480 + 150}
    assert "min_wage" in codes({"findings": cw.row_findings(no_rate, mw, "Maharashtra")})   # wages / days
    assert codes({"findings": cw.row_findings({**ok, "grade": None}, mw, "Maharashtra")}) == {"no_grade"}
    assert codes({"findings": cw.row_findings(ok, None, "Goa")}) == {"no_minimum"}


def test_paid_by_the_7th_or_the_10th(db, hr, agency, site, pat, monkeypatch):
    c = cw.run_from_attendance(db, hr, agency, site, 2026, 10)
    due = cw.due_on(db, agency.id, 2026, 10)
    assert due["on"] == date(2026, 11, 7) and due["headcount"] == 1
    assert [f["code"] for f in cw.check_findings(db, c)] == ["paid_on_missing"]         # today 10 Nov
    cw.set_paid_on(db, c, "2026-11-08", None)
    assert cw.check_findings(db, c)[0]["code"] == "paid_late"
    monkeypatch.setattr(cw, "LARGE", 1)                                       # 1,000 or more: the 10th
    assert cw.check_findings(db, c) == [] and cw.due_on(db, agency.id, 2026, 10)["day"] == 10
    with pytest.raises(HTTPException) as e:
        cw.set_paid_on(db, c, "2026-09-30", None)
    assert e.value.status_code == 422
    with pytest.raises(HTTPException):
        cw.set_paid_on(db, c, "2026-11-11", None)                            # not in the future


def test_sheet_from_attendance(db, hr, agency, site, pat):
    other = hire(db, agency, make_employee(db, "Idle"), "W2")                # no punches: not on the sheet
    c = cw.run_from_attendance(db, hr, agency, site, 2026, 10)
    assert [r["code"] for r in c.rows] == ["W1"] and other.id not in {r["employee_id"] for r in c.rows}
    r = c.rows[0]
    assert r["days"] == 5 and r["wages"] == 2000 and r["ot_hours"] == 1 and r["deductions"] == 0
    assert codes(r) == {"min_wage", "overtime"}                              # 400 < 500; OT at 1.5 not double
    assert c.summary["workers"] == 1 and c.summary["with_findings"] == 1 and c.summary["by_code"]["overtime"] == 1
    v1 = c.updated_at.isoformat()
    with pytest.raises(AppError) as e:
        cw.run_from_attendance(db, hr, agency, site, 2026, 10, '"2000-01-01T00:00:00"')
    assert e.value.status_code == 412
    assert cw.run_from_attendance(db, hr, agency, site, 2026, 10, f'"{v1}"').id == c.id
    with pytest.raises(HTTPException) as e:
        cw.run_from_attendance(db, hr, agency, site, 2026, 9)
    assert e.value.status_code == 409                                        # nobody punched in September
    with pytest.raises(HTTPException) as e:
        cw.month_of(2026, 12)
    assert e.value.detail[0]["loc"] == ["body", "month"]


def _xlsx(rows, head=None):
    wb = Workbook()
    ws = wb.active
    ws.append(head or cw.COLUMNS)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_contractors_sheet_with_a_bad_row(db, hr, agency, site, pat):
    data = _xlsx([["W1", "Pat", 26, 13000, 2, 250, 100, 13150, 500, "day"],
                  ["W9", "Nobody", 26, 13000, 0, 0, 0, 13000, None, None],
                  ["W1", "Pat again", 1, 1, 0, 0, 0, 1, None, None]])
    out = cw.upload_sheet(db, hr, agency, site, 2026, 10, "oct.xlsx", data)
    assert out["saved"] == 1 and [e["row"] for e in out["errors"]] == [3, 4]
    assert "No worker of Sai Manpower" in out["errors"][0]["error"] and out["errors"][0]["column"] == "Employee code"
    c = out["check"]
    assert c.source == "upload" and c.sheet_name == "oct.xlsx" and c.rows[0]["findings"] == []
    bad = cw.read_sheet(db, agency, _xlsx([["W1", "Pat", 40, "x", 0, 0, 0, 0, None, None]]))[1]
    assert bad[0]["column"] == "Days worked" and "0 to 31" in bad[0]["error"]
    bad = cw.read_sheet(db, agency, _xlsx([["W1", "Pat", 26, 1000, 0, 0, 0, 1000, 20, "week"]]))[1]
    assert bad[0]["column"].startswith("Rate per")
    assert cw.upload_sheet(db, hr, agency, site, 2026, 10, "x.xlsx", _xlsx([["W9"]]))["check"] is None
    with pytest.raises(HTTPException):
        cw.read_sheet(db, agency, b"not a workbook")
    with pytest.raises(HTTPException):
        cw.read_sheet(db, agency, _xlsx([["W1"]], head=["Code"]))


# ─────────────────────────────────────────────────────────────── ECR and ESI

ECR = ("UAN#~#MEMBER NAME#~#GROSS WAGES#~#EPF WAGES#~#EPS WAGES#~#EDLI WAGES#~#EPF#~#EPS#~#DIFF#~#NCP DAYS#~#REFUND\n"
       "100000000001#~#PAT#~#1000#~#1000#~#1000#~#1000#~#120#~#83#~#37#~#0#~#0\r\n"
       "\n"
       "12345#~#SHORT UAN#~#1#~#1\n"
       "100000000001#~#AGAIN#~#1#~#1\n"
       "100000000002#~#X\x07Y#~#abc#~#1\n"
       "100000000003 no separators\n"
       "100000000004#~#OTHER SITE#~#9000#~#9000#~#9000#~#9000#~#0#~#0#~#0#~#31#~#0\n")


def test_ecr_parser():
    rows, errors = cw.parse_ecr(ECR.encode())
    assert [r["no"] for r in rows] == ["100000000001", "100000000004"]
    assert rows[0] == {"no": "100000000001", "name": "PAT", "gross": 1000.0, "wages": 1000.0, "days_off": 0}
    assert rows[1]["days_off"] == 31
    assert [(e["row"], e["column"]) for e in errors] == [(4, "UAN"), (5, "UAN"), (6, "Gross wages"), (7, "Line")]
    for bad in (b"", b"PK\x03\x04zip", b"%PDF-1.4", b"\x00\x01\x02"):
        with pytest.raises(HTTPException):
            cw.parse_ecr(bad)
    with pytest.raises(HTTPException):
        cw.parse_ecr(b"1" * (cw.ECR_MAX + 1))


def _esi(rows):
    return _xlsx(rows, head=["Sl No", "IP Number", "IP Name", "No. of Days", "Total Monthly Wages", "Reason Code"])


def test_esi_parser():
    rows, errors = cw.parse_esi(_esi([[1, 1000000001, "Pat", 5, 1500, None], [2, "12AB", "Bad", 1, 1, None],
                                      [3, "1000000001", "Again", 1, 1, None], [4, 1000000002, "No pay", 1, "x", None]]))
    assert rows == [{"no": "1000000001", "name": "Pat", "gross": 1500.0, "days": 5.0}]
    assert [e["column"] for e in errors] == ["IP Number", "IP Number", "Total Monthly Wages"]
    with pytest.raises(HTTPException):
        cw.parse_esi(_xlsx([["a"]], head=["Name", "Days"]))
    with pytest.raises(HTTPException):
        cw.parse_esi(b"IP Number,Wages\n")


def test_ecr_and_esi_matched_with_who_punched(db, hr, agency, site, pat):
    ravi = hire(db, agency, make_employee(db, "Ravi"), "W2", uan="100000000009")
    noid = hire(db, agency, make_employee(db, "Noid"), "W3")
    for e in (ravi, noid):
        work(db, e, WORKDAYS[0])
    cw.run_from_attendance(db, hr, agency, site, 2026, 10)
    cw.upload_statutory(db, hr, agency, 2026, 10, "ecr", "ecr.txt", ECR.encode())
    cw.upload_statutory(db, hr, agency, 2026, 10, "esi", "esi.xlsx", _esi([[1, 1000000001, "Pat", 5, 2066.67, None]]))
    d = cw.detail(db, agency, site, 2026, 10)
    ecr = d["ecr"]["match"]
    assert [x["name"] for x in ecr["missing"]] == ["Ravi"] and [x["name"] for x in ecr["no_number"]] == ["Noid"]
    assert ecr["below"][0]["name"] == "Pat" and ecr["below"][0]["filed"] == 1000.0       # sheet 2,066.67
    assert ecr["others"] == 1 and ecr["matched"] == 1
    assert d["ecr"]["file"]["rows"] == 2 and len(d["ecr"]["file"]["errors"]) == 4
    esi = d["esi"]["match"]
    assert esi["below"] == [] and {x["name"] for x in esi["no_number"]} == {"Ravi", "Noid"}
    with pytest.raises(HTTPException) as e:
        cw.upload_statutory(db, hr, agency, 2026, 10, "ecr", "bad.txt", b"12#~#x#~#1#~#1\n")
    assert e.value.status_code == 422
    with pytest.raises(HTTPException):
        cw.upload_statutory(db, hr, agency, 2026, 10, "pdf", "x", ECR.encode())


# ─────────────────────────────────────────────────────────────── proof and certify

def test_proof_certify_and_the_lock(db, hr, agency, site, pat):
    c = cw.run_from_attendance(db, hr, agency, site, 2026, 10)
    with pytest.raises(HTTPException) as e:
        cw.certify(db, hr, c, {"name": "Hera", "confirm": True, "drawing": drawing()})
    assert "bank file" in e.value.detail
    with pytest.raises(HTTPException) as e:
        cw.upload_proof(db, hr, c, "bank_file", "evil.exe", b"MZ\x90\x00")
    assert e.value.detail[0]["loc"] == ["body", "file"]
    cw.upload_proof(db, hr, c, "bank_file", "neft.csv", b"account,amount\n123,2000\n")
    assert c.proof_name == "neft.csv" and c.proof_path.endswith(".csv")
    with pytest.raises(HTTPException) as e:
        cw.certify(db, hr, c, {"name": "Hera", "confirm": True, "drawing": drawing()})
    assert "paid" in e.value.detail
    cw.set_paid_on(db, c, "2026-11-05", None)
    for body, field in (({"confirm": True, "drawing": drawing()}, "name"),
                        ({"name": "Hera", "drawing": drawing()}, "confirm"),
                        ({"name": "Hera", "confirm": True, "drawing": "data:image/png;base64,AAAA"}, "drawing"),
                        ({"name": "=cmd", "confirm": True, "drawing": drawing()}, "name")):
        with pytest.raises(HTTPException) as e:
            cw.certify(db, hr, c, body)
        assert e.value.detail[0]["loc"] == ["body", field]
    cw.certify(db, hr, c, {"name": "Hera Rao", "designation": "HR Manager", "confirm": True, "drawing": drawing()},
               f'"{c.updated_at.isoformat()}"')
    v = cw.check_view(db, c)
    assert v["locked"] and v["certified"]["name"] == "Hera Rao" and v["certified"]["by"] == "Hera"
    assert v["proof"]["label"] == "Bank File"
    for fn in (lambda: cw.run_from_attendance(db, hr, agency, site, 2026, 10),
               lambda: cw.set_paid_on(db, c, "2026-11-04", None),
               lambda: cw.upload_proof(db, hr, c, "wage_register", "r.pdf", b"%PDF-1.4"),
               lambda: cw.certify(db, hr, c, {"name": "X Y", "confirm": True, "drawing": drawing()})):
        with pytest.raises(HTTPException) as e:
            fn()
        assert e.value.status_code == 409


def test_alert_after_the_12th_clears_once_certified(db, hr, agency, site, pat):
    contract_labour.daily_check(db, date(2026, 11, 11))
    assert not db.query(ContractAlert).filter_by(kind="wage_check_due").count()          # not due yet
    contract_labour.daily_check(db, date(2026, 11, 13))
    a = db.query(ContractAlert).filter_by(kind="wage_check_due").one()
    assert "Oct 2026 is not done" in a.message and a.resolved_at is None and "tab=wages" in a.link
    c = cw.run_from_attendance(db, hr, agency, site, 2026, 10)
    contract_labour.daily_check(db, date(2026, 11, 13))
    assert "is not certified" in db.get(ContractAlert, a.id).message
    cw.upload_proof(db, hr, c, "wage_register", "register.pdf", b"%PDF-1.4 signed")
    cw.set_paid_on(db, c, "2026-11-06", None)
    cw.certify(db, hr, c, {"name": "Hera", "confirm": True, "drawing": drawing()})
    assert db.get(ContractAlert, a.id).resolved_at is not None
    contract_labour.daily_check(db, date(2026, 11, 14))
    assert db.get(ContractAlert, a.id).resolved_at is not None


# ─────────────────────────────────────────────────────────────── the bill

def test_bill_compliance_line_and_the_hr_heads_override(db, hr, agency, site, pat):
    from app.services import payee_tds
    clerk = make_employee(db, "Clerk", role="admin")
    officer = make_employee(db, "Payo", role="admin")
    officer.hr_role = "payroll"
    db.commit()
    p = payee_tds.agency_payee(db, clerk, agency)
    b = payee_tds.save_bill(db, clerk, {"payee_id": p.id, "number": "SM-11", "bill_date": date(2026, 11, 2),
                                        "amount": 50_000.0, "category": "contractor"})
    c = cw.bill_compliance(db, b)
    assert (c["year"], c["month"]) == (2026, 10)
    assert c["missing"] == ["PF challan", "ESI challan", "ECR", "Wage check (Head Office)"] and not c["ok"]
    with pytest.raises(HTTPException) as e:
        payee_tds.approve(db, officer, b)
    assert e.value.status_code == 403 and "HR Head" in e.value.detail
    with pytest.raises(HTTPException) as e:
        payee_tds.approve(db, hr, b)
    assert e.value.detail[0]["loc"] == ["body", "compliance_reason"]
    payee_tds.approve(db, hr, b, compliance_reason="Challans paid, copy on the way")
    assert b.status == "approved" and b.compliance_override["by_name"] == "Hera"
    assert b.compliance_override["missing"][0] == "PF challan"
    assert payee_tds.bill_view(b)["compliance_override"]["reason"].startswith("Challans")

    for kind in ("pf", "esi"):
        db.add(ContractorChallan(agency_id=agency.id, year=2026, month=10, kind=kind))
    db.commit()
    cw.upload_statutory(db, hr, agency, 2026, 10, "ecr", "ecr.txt", ECR.encode())
    cw.run_from_attendance(db, hr, agency, site, 2026, 10)
    b2 = payee_tds.save_bill(db, clerk, {"payee_id": p.id, "number": "SM-12", "bill_date": date(2026, 11, 3),
                                         "amount": 10_000.0, "category": "contractor"})
    assert cw.bill_compliance(db, b2)["ok"]
    payee_tds.approve(db, officer, b2)                                     # nothing missing: anyone with pay HR
    assert b2.status == "approved" and b2.compliance_override is None
    b3 = payee_tds.save_bill(db, clerk, {"payee_id": p.id, "number": "SM-09", "bill_date": date(2026, 10, 3),
                                         "amount": 5_000.0, "category": "contractor"})
    assert cw.bill_compliance(db, b3)["missing"] == []                     # nobody punched in September


# ─────────────────────────────────────────────────────────────── API

@pytest.fixture
def client(db):
    from app.routers import contract_labour as cl_router, contract_wages, payees
    api = FastAPI()
    for r in (cl_router, contract_wages, payees):
        api.include_router(r.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


def test_api_run_upload_statutory_certify(client, db, hr, agency, site, pat):
    h = auth(hr)
    body = {"agency_id": agency.id, "location_id": site.id, "year": 2026, "month": 10}
    r = client.get("/api/contract-labour/wages", params={"year": 2026, "month": 10}, headers=h)
    assert r.status_code == 200 and r.json()["rows"][0]["status"] == "not_run" and r.json()["rows"][0]["punched"] == 1
    assert client.get("/api/contract-labour/wages", params={"year": 1999, "month": 10}, headers=h).status_code == 422
    assert client.get("/api/contract-labour/wages", params={"year": 2026, "month": 13}, headers=h).status_code == 422
    r = client.post("/api/contract-labour/wages/run", json={**body, "month": "x"}, headers=h)
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "month"]
    r = client.post("/api/contract-labour/wages/run", json={**body, "location_id": 999}, headers=h)
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "location_id"]
    r = client.post("/api/contract-labour/wages/run", json=body, headers=h)
    assert r.status_code == 200, r.text
    chk = r.json()["check"]
    assert chk["summary"]["workers"] == 1 and r.json()["due"]["on"] == "2026-11-07"
    r = client.post("/api/contract-labour/wages/run", json=body, headers={**h, "If-Match": '"2000-01-01T00:00:00"'})
    assert r.status_code == 412
    r = client.get("/api/contract-labour/wages/template.xlsx", headers=h)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    files = {"file": ("oct.xlsx", _xlsx([["W1", "Pat", 5, 2500, 0, 0, 0, 2500, 500, "day"], ["ZZ"]]),
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    r = client.post("/api/contract-labour/wages/upload", data={k: str(v) for k, v in body.items()}, files=files,
                    headers={**h, "If-Match": f'"{chk["version"]}"'})
    assert r.status_code == 200, r.text
    assert r.json()["saved"] == 1 and r.json()["errors"][0]["row"] == 3
    chk = r.json()["detail"]["check"]
    assert chk["source"] == "upload" and chk["rows"][0]["findings"] == []
    r = client.post("/api/contract-labour/wages/statutory", headers=h,
                    data={"agency_id": str(agency.id), "year": "2026", "month": "10", "kind": "ecr"},
                    files={"file": ("ecr.txt", ECR.encode(), "text/plain")})
    assert r.status_code == 201 and r.json()["rows"] == 2
    cid, ver = chk["id"], chk["version"]
    r = client.put(f"/api/contract-labour/wages/{cid}", json={"paid_on": "2026-11-05"}, headers={**h, "If-Match": f'"{ver}"'})
    assert r.status_code == 200 and r.json()["paid_on"] == "2026-11-05" and r.json()["findings"] == []
    r = client.put(f"/api/contract-labour/wages/{cid}", json={"paid_on": "2026-11-04"}, headers={**h, "If-Match": f'"{ver}"'})
    assert r.status_code == 412
    r = client.post(f"/api/contract-labour/wages/{cid}/proof", data={"kind": "wage_register"}, headers=h,
                    files={"file": ("register.pdf", b"%PDF-1.4 signed", "application/pdf")})
    assert r.status_code == 200 and r.json()["proof"]["file_name"] == "register.pdf"
    assert client.get(f"/api/contract-labour/wages/{cid}/proof", headers=h).status_code == 200
    r = client.post(f"/api/contract-labour/wages/{cid}/certify", headers=h,
                    json={"name": "Hera Rao", "designation": "HR", "confirm": True, "drawing": drawing()})
    assert r.status_code == 200 and r.json()["locked"]
    r = client.get("/api/contract-labour/wages/check", headers=h, params={**body})
    assert r.json()["check"]["certified"]["name"] == "Hera Rao" and r.json()["ecr"]["match"]["matched"] == 1
    assert client.get("/api/contract-labour/wages/999999/proof", headers=h).status_code == 404
    worker = make_employee(db, "Plain")
    assert client.get("/api/contract-labour/wages", params={"year": 2026, "month": 10},
                      headers=auth(worker)).status_code == 403


def test_api_bill_list_shows_compliance(client, db, hr, agency, site, pat):
    from app.services import payee_tds
    clerk = make_employee(db, "Clerk", role="admin")
    p = payee_tds.agency_payee(db, clerk, agency)
    b = payee_tds.save_bill(db, clerk, {"payee_id": p.id, "number": "SM-21", "bill_date": date(2026, 11, 2),
                                        "amount": 9_000.0, "category": "contractor"})
    rows = client.get("/api/payees/bills", headers=auth(hr)).json()
    assert rows[0]["compliance"]["missing"][0] == "PF challan"
    r = client.post(f"/api/payees/bills/{b.id}/approve", headers=auth(hr))
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "compliance_reason"]
    r = client.post(f"/api/payees/bills/{b.id}/approve", json={"compliance_reason": "Paid late by agreement"},
                    headers=auth(hr))
    assert r.status_code == 200 and r.json()["compliance_override"]["reason"] == "Paid late by agreement"
    assert db.query(ContractWageCheck).count() == 0
