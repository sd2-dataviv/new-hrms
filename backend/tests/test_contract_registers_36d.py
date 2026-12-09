"""Roadmap 36 D: contract labour registers and returns. Each register's columns per pack, a pack per state, the site's
default pack and HR's pick, muster roll days, wage register totals against the wage check, the deductions / fines /
advances / overtime registers, the returns' figures, the advisor note, Excel cells that stay data, slips, scoping."""
import io
from datetime import date, datetime

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.core.database import get_db
from app.core.errors import AppError
from app.models.attendance import AttendanceLog
from app.models.audit_log import AuditLog
from app.models.compliance import EmployeeLoan, LoanRecovery, PayDeduction
from app.models.contract_labour import ContractWorker
from app.models.holiday import Holiday
from app.models.location import Location
from app.models.org import HRScope, LegalEntity
from app.services import contract_registers as cr, contract_wages as cw, org_scope, register_packs as packs
from test_contract_wages_36c import NOW, agency, auth, drawing, fixed_day, hire, hr, pat, site  # noqa: F401
from test_payroll_by_day import WORKDAYS, db, emp, leave, make_employee, november, work  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def registers_day(monkeypatch):
    monkeypatch.setattr(cr, "today", lambda: NOW)


def book(data: bytes):
    return load_workbook(io.BytesIO(data)).active


def head_row(ws, first: str) -> int:
    return next(r for r in range(1, 20) if ws.cell(r, 1).value == first)


def certify(db, hr, c):
    cw.upload_proof(db, hr, c, "bank_file", "neft.csv", b"account,amount\n1,2000\n")
    cw.set_paid_on(db, c, "2026-11-05", None)
    return cw.certify(db, hr, c, {"name": "Hera Rao", "designation": "HR Manager", "confirm": True,
                                  "drawing": drawing()})


# ─────────────────────────────────────────────────────────────── the packs

def test_every_pack_has_each_register_and_the_advisor_note():
    assert {"central_osh", "central_clra"} <= set(packs.PACKS)
    for state, (code, *_rest) in packs.STATES.items():                        # a pack per state, under each rules
        for rules in ("osh", "clra"):
            p = packs.PACKS[f"{code}_{rules}"]
            assert p["state"] == state and p["rules"] == rules and state in p["label"] and state in p["law"]
            assert "Rule 78" not in packs.reference(p, "wages")                # central rule numbers stay central
    assert packs.PACKS["hr_clra"]["lang"] == "hi"
    for key, p in packs.PACKS.items():
        assert p["advisor"] == packs.ADVISOR and "Confirm with an advisor" in p["advisor"]
        for part in packs.REGISTERS:
            keys = [k for k, _ in packs.columns(p, part, 31)]
            assert keys[0] == "sl" and len(keys) == len(set(keys)), (key, part)
        for part in packs.RETURNS:
            assert p["registers"][part]["items"] and p["registers"][part]["columns"]
    clra = packs.PACKS["central_clra"]
    assert packs.reference(clra, "wages").startswith("Form XVII · Rule 78(1)(a)(i) · Contract Labour")
    assert [packs.PACKS[k]["registers"]["deductions"]["kinds"] for k in ("central_clra", "central_osh")] == \
        [["damage"], ["damage", "canteen", "uniform", "other"]]


def test_default_pack_from_rules_and_state_and_hr_picks_another(db, site):
    assert cr.pack_of(site) == ("mh_osh", "mh_osh")                          # rules default to OSH
    site.labour_rules, site.state = "clra", "GJ"
    assert cr.pack_of(site)[0] == "gj_clra"
    site.state = "Goa"
    assert cr.pack_of(site)[0] == "central_clra"
    db.commit()
    with pytest.raises(AppError) as e:
        cr.set_pack(db, site, "ka_osh", '"2000-01-01T00:00:00"')
    assert e.value.status_code == 412
    with pytest.raises(HTTPException) as e:
        cr.set_pack(db, site, "xx_osh", None)
    assert e.value.detail[0]["loc"] == ["body", "pack"]
    cr.set_pack(db, site, "ka_osh", f'"{site.updated_at.isoformat()}"')
    v = cr.site_pack(site)
    assert v["key"] == "ka_osh" and v["override"] and v["default"] == "central_clra" and "Confirm" in v["advisor"]
    cr.set_pack(db, site, None, None)
    assert cr.pack_of(site)[0] == "central_clra" and not cr.site_pack(site)["override"]


# ─────────────────────────────────────────────────────────────── the registers

def test_each_registers_columns_follow_the_pack(db, site, pat):
    for key in ("central_clra", "central_osh", "tn_clra"):
        p = packs.PACKS[key]
        for part in packs.REGISTERS:
            doc = cr.register(db, site, part, 2026, 10, key=key)
            assert doc["heads"] == [h for _, h in packs.columns(p, part, 31)], (key, part)
            assert doc["advisor"] == packs.ADVISOR and doc["title"].startswith(p["registers"][part]["title"])
            ws = book(cr.to_xlsx(doc))
            assert ws.cell(1, 1).value == doc["title"]
            assert any(ws.cell(r, 1).value == packs.ADVISOR for r in range(1, 12))
            r = head_row(ws, doc["heads"][0])
            assert [ws.cell(r, c).value for c in range(1, len(doc["heads"]) + 1)] == doc["heads"]
            assert cr.to_pdf(doc)[:5] == b"%PDF-"
    clra = cr.register(db, site, "wages", 2026, 10, key="central_clra")
    osh = cr.register(db, site, "wages", 2026, 10, key="central_osh")
    assert "Basic Wages and Dearness Allowance" in clra["heads"] and "1" not in clra["heads"]
    assert "Basic + DA + Allowances" in osh["heads"] and {"1", "31"} <= set(osh["heads"])    # wages-cum-muster roll
    assert clra["title"] == "Register of Wages (Form XVII)" and osh["title"] == "Register of Wages-cum-Muster Roll"
    w = cr.register(db, site, "workers", 2026, 10, key="central_osh")["rows"][0]
    assert w["code"] == "W1" and w["uan"] == "100000000001" and w["contractor"] == "Sai Manpower"


def test_muster_roll_days(db, site, pat, agency):
    oct6 = date(2026, 10, 6)
    db.query(AttendanceLog).filter_by(employee_id=pat.id, date=oct6).one().is_half_day = True
    db.add(Holiday(date=date(2026, 10, 2), name="Gandhi Jayanti"))
    db.query(AttendanceLog).filter_by(employee_id=pat.id, date=date(2026, 10, 2)).delete()
    db.add(ContractWorker(employee_id=pat.id, left_site_on=date(2026, 10, 20)))
    db.commit()
    leave(db, pat, date(2026, 10, 7))
    doc = cr.register(db, site, "muster", 2026, 10, key="central_osh")
    row = doc["rows"][0]
    days = [row[f"d{d}"] for d in range(1, 32)]
    assert days[:11] == ["P", "H", "P", "WO", "P", "HD", "L", "A", "A", "A", "WO"]
    assert days[19] == "A" and days[20:] == [""] * 11                         # left the site on the 20th
    assert row["present"] == 3.5 and row["leave"] == 1 and row["ot_hours"] == 1.0
    assert any(line.startswith("Codes: P Present") for line in doc["lines"])
    ws = book(cr.to_xlsx(doc))
    r = head_row(ws, "Sl. No.")
    heads = [ws.cell(r, c).value for c in range(1, 60) if ws.cell(r, c).value]
    assert ws.cell(r + 1, heads.index("1") + 1).value == "P" and ws.cell(r + 1, heads.index("6") + 1).value == "HD"


def test_wage_register_totals_match_the_wage_check(db, hr, site, pat, agency):
    before = cr.register(db, site, "wages", 2026, 10, key="central_clra")
    assert any("from attendance" in x and "not certified" in x for x in before["lines"])
    c = cw.run_from_attendance(db, hr, agency, site, 2026, 10)
    rows = [{**c.rows[0], "wages": 2600.0, "net": 2650.0, "deductions": 0.0, "ot_pay": 50.0}]
    c.rows = rows
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(c, "rows")
    c.summary = cw._summarise(db, c)
    db.commit()
    certify(db, hr, c)
    doc = cr.register(db, site, "wages", 2026, 10, key="central_clra")
    assert any("the certified wage sheet" in x and "Hera Rao" in x for x in doc["lines"])
    t = doc["totals"]
    assert t["gross"] == c.summary["wages"] == 2650.0 and t["net"] == c.summary["net"] == 2650.0   # wages + overtime
    assert t["wages"] == 2600.0 and t["ot_pay"] == 50.0 and doc["rows"][0]["paid_on"] == date(2026, 11, 5)
    ws = book(cr.to_xlsx(doc))
    r = head_row(ws, "Sl. No.")
    last = r + 2
    assert ws.cell(last, 3).value == "Total"
    assert ws.cell(last, doc["keys"].index("net") + 1).value == 2650.0


def test_deductions_fines_advances_overtime(db, site, pat):
    for kind, amount, note in (("fine", 50.0, "Smoking on the shop floor"), ("damage", 120.0, "Broken gauge"),
                               ("canteen", 300.0, None)):
        db.add(PayDeduction(employee_id=pat.id, year=2026, month=10, kind=kind, amount=amount, note=note))
    adv = EmployeeLoan(employee_id=pat.id, kind="advance", amount=1000.0, instalment=250.0, start_year=2026,
                       start_month=10, reason="Festival", created_at=datetime(2026, 9, 25))
    loan = EmployeeLoan(employee_id=pat.id, kind="loan", amount=5000.0, instalment=500.0, start_year=2026,
                        start_month=10, created_at=datetime(2026, 9, 20))
    db.add_all([adv, loan])
    db.flush()
    db.add(LoanRecovery(loan_id=adv.id, employee_id=pat.id, year=2026, month=10, amount=250.0))
    db.commit()
    d = cr.register(db, site, "deductions", 2026, 10, key="central_clra")["rows"]
    assert [(x["particulars"], x["amount"]) for x in d] == [("Broken gauge", 120.0)]          # damage or loss only
    d = cr.register(db, site, "deductions", 2026, 10, key="central_osh")["rows"]
    assert sorted(x["nature"] for x in d) == ["Canteen", "Damage or loss"]
    f = cr.register(db, site, "fines", 2026, 10, key="central_clra")
    assert [(x["act"], x["amount"]) for x in f["rows"]] == [("Smoking on the shop floor", 50.0)]
    assert f["rows"][0]["wages_payable"] > 0 and any(x.startswith("Wages: ") for x in f["lines"])
    a = cr.register(db, site, "advances", 2026, 10, key="central_clra")["rows"]
    assert len(a) == 1 and a[0]["advance"] == "25 Sep 2026: 1,000.00" and a[0]["instalments"] == 4
    assert a[0]["repaid"] == "Oct 2026: 250.00" and a[0]["purpose"] == "Festival"
    a = cr.register(db, site, "advances", 2026, 10, key="central_osh")["rows"]
    assert {x["kind"]: (x["repaid"], x["balance"]) for x in a} == {"Advance": (250.0, 750.0), "Loan": (0.0, 5000.0)}
    o = cr.register(db, site, "overtime", 2026, 10, key="central_clra")["rows"]
    assert len(o) == 1 and o[0]["ot_dates"] == "01" and o[0]["ot_hours"] == 1.0
    assert o[0]["normal_rate"] == 50.0 and o[0]["ot_rate"] == 100.0
    nil = cr.register(db, site, "fines", 2026, 9, key="central_clra")
    assert nil["rows"] == []
    ws = book(cr.to_xlsx(nil))
    r = head_row(ws, "Sl. No.")
    assert ws.cell(r + 1, 2).value == cr.NIL["fines"]


def test_contractors_register(db, hr, site, pat, agency):
    from app.services import contract_labour
    contract_labour.save_order(db, hr, {"agency_id": agency.id, "location_id": site.id, "number": "WO-7",
                                        "nature_of_work": "Loading", "starts_on": "2026-09-01", "max_workers": 12})
    rows = cr.register(db, site, "contractors", 2026, 10, key="central_osh")["rows"]
    assert len(rows) == 1 and rows[0]["order_no"] == "WO-7" and rows[0]["max_workers"] == 12
    assert rows[0]["workers"] == 1 and rows[0]["contractor"].startswith("Sai Manpower") and rows[0]["to"] == "Open"


def test_excel_cells_stay_data(db, site, pat):
    pat.name = '=HYPERLINK("http://evil/?x","Open")\x07'
    db.commit()
    ws = book(cr.to_xlsx(cr.register(db, site, "workers", 2026, 10, key="central_osh")))
    r = head_row(ws, "Sl. No.")
    cell = ws.cell(r + 1, 4)
    assert cell.value == '=HYPERLINK("http://evil/?x","Open")' and cell.data_type == "s" and cell.quotePrefix
    assert cr.safe_text("a\tb\x01c") == "a bc" and not cr._formula_like("-12.5") and cr._formula_like("@sum")


def test_wage_slips(db, site, pat):
    data, n = cr.slips_pdf(db, site, 2026, 10)
    assert data[:5] == b"%PDF-" and n == 1
    data, n = cr.slips_pdf(db, site, 2026, 10, employee_id=pat.id, lang="hi")
    assert data[:5] == b"%PDF-" and n == 1
    with pytest.raises(HTTPException) as e:
        cr.slips_pdf(db, site, 2026, 9)
    assert e.value.status_code == 409


# ─────────────────────────────────────────────────────────────── the returns

def test_returns_figures(db, hr, site, pat, agency):
    pat.gender = "female"
    other = make_employee(db, "Ravi")
    other.location_id = site.id
    db.commit()
    work(db, other, date(2026, 10, 1))                                       # regular staff: the site worked that day
    work(db, other, date(2026, 8, 3))
    doc = cr.half_yearly(db, site, agency, 2026, 2, key="central_clra")
    v = {k: val for k, _, val in doc["items"]}
    assert v["days_contractor"] == 5 and v["days_pe"] == 6 and v["mandays"] == 5 and v["max_total"] == 1
    assert (v["max_men"], v["max_women"], v["max_other"]) == (0, 1, 0) and v["ot_hours"] == 1.0
    oct_ = next(r for r in doc["rows"] if r["month"] == "Oct 2026")
    assert v["wages"] == oct_["gross"] > 0 and oct_["source"] == "From attendance" and oct_["mandays"] == 5
    assert [r["month"] for r in doc["rows"]] == ["Jul 2026", "Aug 2026", "Sep 2026", "Oct 2026", "Nov 2026"]
    assert v["canteen"] == packs.FILL and any("not over" in x for x in doc["lines"])
    assert doc["title"] == "Half-Yearly Return of the Contractor (Form XXIV)"
    ws = book(cr.return_xlsx(doc))
    assert ws.cell(1, 1).value == doc["title"] and any(ws.cell(r, 1).value == packs.ADVISOR for r in range(1, 10))
    assert cr.return_pdf(doc)[:5] == b"%PDF-"
    an = cr.annual(db, site, 2026, key="central_osh")
    v = {k: val for k, _, val in an["items"]}
    assert (v["contractors"], v["days"], v["mandays"], v["max_total"]) == (1, 5, 5, 1)
    assert an["rows"][0]["contractor"] == "Sai Manpower" and an["rows"][0]["mandays"] == 5
    assert cr.return_pdf(an)[:5] == b"%PDF-" and book(cr.return_xlsx(an)).cell(1, 1).value == an["title"]
    for fn, field in ((lambda: cr.half_of(2027, 1), "year"), (lambda: cr.half_of(2026, 3), "half"),
                      (lambda: cr.year_of(2019), "year")):
        with pytest.raises(HTTPException) as e:
            fn()
        assert e.value.detail[0]["loc"] == ["query", field]


# ─────────────────────────────────────────────────────────────── the API and scoping

@pytest.fixture
def client(db):
    from app.routers import contract_registers
    api = FastAPI()
    api.include_router(contract_registers.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    yield TestClient(api)
    db.info.pop(org_scope.SCOPE_KEY, None)


def test_api_downloads_pack_and_scope(client, db, hr, site, pat, agency):
    h = auth(hr)
    q = {"location_id": site.id, "year": 2026, "month": 10}
    r = client.get("/api/contract-labour/registers", params=q, headers=h)
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["pack"]["key"] == "mh_osh" and v["agencies"][0]["source"] == "attendance"
    assert v["workers"][0]["code"] == "W1" and len(v["packs"]) == len(packs.PACKS)
    r = client.get("/api/contract-labour/registers/wages.xlsx", params=q, headers=h)
    assert r.status_code == 200 and r.content[:2] == b"PK" and "wages_Head_Office_2026-10.xlsx" in \
        r.headers["content-disposition"]
    r = client.get("/api/contract-labour/registers/muster.pdf", params={**q, "agency_id": agency.id}, headers=h)
    assert r.status_code == 200 and r.content[:5] == b"%PDF-"
    assert client.get("/api/contract-labour/registers/salary.xlsx", params=q, headers=h).status_code == 422
    assert client.get("/api/contract-labour/registers/wages.csv", params=q, headers=h).status_code == 422
    assert client.get("/api/contract-labour/registers", params={**q, "month": 13}, headers=h).status_code == 422
    r = client.get("/api/contract-labour/registers", params={**q, "month": 12}, headers=h)
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["query", "month"]          # the future
    assert client.get("/api/contract-labour/registers", params={**q, "location_id": 999}, headers=h).status_code == 404
    r = client.get("/api/contract-labour/registers/slips.pdf", params={**q, "lang": "hi"}, headers=h)
    assert r.status_code == 200 and r.content[:5] == b"%PDF-"
    r = client.get("/api/contract-labour/registers/returns/half-yearly.xlsx",
                   params={"location_id": site.id, "agency_id": agency.id, "year": 2026, "half": 2}, headers=h)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    r = client.get("/api/contract-labour/registers/returns/annual.pdf", params={"location_id": site.id, "year": 2026},
                   headers=h)
    assert r.status_code == 200 and r.content[:5] == b"%PDF-"
    r = client.put(f"/api/contract-labour/registers/sites/{site.id}", json={"pack": "mh_clra"},
                   headers={**h, "If-Match": '"2000-01-01T00:00:00"'})
    assert r.status_code == 412
    r = client.put(f"/api/contract-labour/registers/sites/{site.id}", json={"pack": "mh_clra"},
                   headers={**h, "If-Match": f'"{v["pack"]["version"]}"'})
    assert r.status_code == 200 and r.json()["key"] == "mh_clra" and r.json()["override"]
    r = client.get("/api/contract-labour/registers/wages.xlsx", params=q, headers=h)
    assert book(r.content).cell(1, 1).value == "Register of Wages (Form XVII)"                  # the pack switched
    acts = [a.action for a in db.query(AuditLog).all()]
    assert acts.count("contract_register_downloaded") == 6 and "contract_register_pack_changed" in acts
    india = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, is_default=True)
    uae = LegalEntity(name="ABC FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={})
    db.add_all([india, uae])
    db.flush()
    site.entity_id = india.id
    dubai = Location(name="Jebel Ali", timezone="Asia/Dubai", entity_id=uae.id, is_active=True)
    db.add(dubai)
    layla = make_employee(db, "Layla", role="admin")
    layla.location_id = dubai.id
    db.add(HRScope(employee_id=layla.id, entity_id=uae.id))
    db.commit()
    for path in ("", "/wages.xlsx", "/slips.pdf"):
        r = client.get(f"/api/contract-labour/registers{path}", params=q, headers=auth(layla))
        assert r.status_code == 404, (path, r.text)                          # another entity's site
    r = client.put(f"/api/contract-labour/registers/sites/{site.id}", json={"pack": None}, headers=auth(layla))
    assert r.status_code == 404


def test_a_joining_day_with_a_time_still_counts_the_month(db, site, pat):
    pat.join_date = datetime(2026, 9, 1, 0, 0)                                 # the employee record keeps a datetime
    db.commit()
    [row] = [r for r in cr.roster(db, site, 2026, 10) if r["emp"].id == pat.id]
    assert row["start"] == date(2026, 9, 1)
