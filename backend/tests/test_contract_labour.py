"""Roadmap 36 A-B: contract labour. Work orders, the register of contract workers, the contractor's sheet,
the alerts (licence, caps, after the order, the 50 threshold), the card and the certificate, parity."""
import io
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import create_access_token
from app.models.agency import Agency
from app.models.attendance import AttendanceLog
from app.models.contract_labour import ContractAlert, ContractWorker, ContractWorkOrder
from app.models.hr_access_role import HRAccessRole
from app.services import contract_labour as svc
from test_punches import db, make_employee, office  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

T0 = date.today()


def auth(u):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(u.id)})}"}


@pytest.fixture
def hr(db):
    return make_employee(db, "Hera", role="admin")


@pytest.fixture
def agency(db):
    a = Agency(name="Sai Manpower", licence_no="CLRA/17", licence_expiry=T0 + timedelta(days=200), licence_max_workers=3)
    db.add(a)
    db.commit()
    return a


def worker(db, agency, name, code, **kw):
    e = make_employee(db, name)
    e.agency_id, e.employee_code, e.location_id = agency.id, code, office(db).id
    for k, v in kw.items():
        setattr(e, k, v)
    db.commit()
    return e


def present(db, emp, day):
    db.add(AttendanceLog(employee_id=emp.id, date=day, login_time=datetime.combine(day, datetime.min.time())
                         + timedelta(hours=9), worked_minutes=480))
    db.commit()


def order(db, hr, agency, **kw):
    body = {"agency_id": agency.id, "location_id": office(db).id, "number": "WO-1", "nature_of_work": "Loading",
            "starts_on": (T0 - timedelta(days=30)).isoformat(), "max_workers": 2, **kw}
    return svc.save_order(db, hr, body)


@pytest.fixture
def client(db):
    from app.routers import compliance, contract_labour, dues
    api = FastAPI()
    for r in (contract_labour, compliance, dues):
        api.include_router(r.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


def test_work_order_rules(db, hr, agency):
    o = order(db, hr, agency)
    assert o.id and o.number == "WO-1"
    with pytest.raises(HTTPException) as e:
        order(db, hr, agency, number="wo-1")
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:
        order(db, hr, agency, number="WO-2", core=True, core_reason="short")
    assert "listed cases" in e.value.detail
    with pytest.raises(HTTPException):
        order(db, hr, agency, number="WO-3", ends_on=(T0 - timedelta(days=60)).isoformat())
    other = Agency(name="Other Co")
    db.add(other)
    db.commit()
    with pytest.raises(HTTPException):
        svc.save_order(db, hr, {"agency_id": other.id}, o)
    ok = order(db, hr, agency, number="WO-4", core=True, core_reason="Seasonal peak beyond regular capacity")
    assert ok.core and svc.save_order(db, hr, {"core": False}, ok).core_reason is None


def test_register_fields_and_checks(db, hr, agency):
    o = order(db, hr, agency)
    w = worker(db, agency, "Ramu", "W1", gender="male", date_of_birth=date(1990, 1, 1))
    v = svc.workers(db)[0]
    assert "Father's / spouse's name" in v["missing"] and "Work order" in v["missing"]
    with pytest.raises(HTTPException):
        svc.save_worker(db, hr, w, {"aadhaar_last4": "123456789012"})
    other = Agency(name="Other Co")
    db.add(other)
    db.commit()
    o2 = order(db, hr, other, number="X-1")
    with pytest.raises(HTTPException):
        svc.save_worker(db, hr, w, {"work_order_id": o2.id})
    with pytest.raises(HTTPException):
        svc.save_worker(db, hr, w, {"joined_site_on": (T0 + timedelta(days=3)).isoformat()})
    v = svc.save_worker(db, hr, w, {"work_order_id": o.id, "relative_name": "Shyam", "relation": "father",
                                    "aadhaar_last4": "xx12-34", "permanent_address": "Rampur"})
    assert v["aadhaar_last4"] == "1234" and v["nature_of_work"] == "Loading"       # from the order
    assert v["missing"] == ["UAN"]                                                # join date: the employee's
    assert svc.workers(db, work_order_id=o.id)[0]["employee_id"] == w.id
    regular = make_employee(db, "Reg")
    with pytest.raises(HTTPException):
        svc.contract_employee(db, regular.id)


def _sheet(rows):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(svc.COLUMNS)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_import_takes_the_good_rows(db, hr, agency):
    order(db, hr, agency)
    worker(db, agency, "Ramu", "W1")
    worker(db, agency, "Gopi", "W2")
    data = _sheet([["W1", "WO-1", "Shyam", "Father", 1234, "Rampur", "2026-04-01", "", ""],
                   ["W2", "WO-9", "Hari", "father", "5678", "", "", "", ""],
                   ["W3", "", "Nobody", "", "", "", "", "", ""],
                   ["W2", "", "Hari", "uncle", "", "", "", "", ""]])
    out = svc.import_workers(db, hr, data)
    assert out["updated"] == 1 and [e["row"] for e in out["errors"]] == [3, 4, 5]
    w1 = db.query(ContractWorker).join(ContractWorker.employee).filter_by(employee_code="W1").one()
    assert (w1.relative_name, w1.relation, w1.aadhaar_last4, w1.work_order.number) == ("Shyam", "father", "1234", "WO-1")
    assert db.query(ContractWorker).count() == 1                                 # the bad rows left nothing behind
    assert svc.template()[:2] == b"PK"


def test_alerts_raise_resolve_and_stay(db, hr, agency):
    o = order(db, hr, agency, ends_on=(T0 - timedelta(days=1)).isoformat(), max_workers=1)
    ws = [worker(db, agency, f"W{i}", f"C{i}") for i in range(4)]
    for w in ws:
        svc.save_worker(db, hr, w, {"work_order_id": o.id})
        present(db, w, T0)
    agency.licence_expiry = T0 + timedelta(days=30)
    db.commit()
    out = svc.daily_check(db)
    kinds = {a.kind for a in db.query(ContractAlert).filter(ContractAlert.resolved_at.is_(None))}
    assert {"licence_ending", "over_licence", "over_order", "after_order"} <= kinds, kinds
    assert out["open"] >= 4
    from app.models.notification import Notification
    assert db.query(Notification).filter_by(employee_id=hr.id).count() >= 4
    agency.licence_expiry = T0 + timedelta(days=400)                             # renewed
    db.commit()
    svc.daily_check(db)
    open_ = {a.kind for a in db.query(ContractAlert).filter(ContractAlert.resolved_at.is_(None))}
    assert "licence_ending" not in open_ and "over_licence" in open_             # a past breach stays until seen
    agency.licence_expiry = T0 - timedelta(days=1)
    db.commit()
    svc.daily_check(db)
    assert db.query(ContractAlert).filter_by(kind="licence_lapsed", resolved_at=None).count() == 1


def test_threshold_and_no_order(db, hr, agency):
    agency.licence_no, agency.licence_max_workers = None, None
    db.commit()
    day = T0 - timedelta(days=100)
    for i in range(svc.THRESHOLD):
        present(db, worker(db, agency, f"T{i}", f"T{i}"), day if i else T0)
    assert svc.peaks(db, "agency")[agency.id][0] == svc.THRESHOLD - 1       # one of them came on another day
    svc.daily_check(db)
    assert db.query(ContractAlert).filter_by(kind="threshold").count() == 0
    present(db, worker(db, agency, "Extra", "TX"), day)
    svc.daily_check(db)
    refs = {a.ref for a in db.query(ContractAlert).filter_by(kind="threshold")}
    assert refs == {f"agency:{agency.id}", f"site:{office(db).id}"}
    assert db.query(ContractAlert).filter_by(kind="no_order").count() == 1
    ov = svc.overview(db)
    assert ov["agencies"][0]["licence_needed"] and ov["sites"][0]["registration_needed"]
    agency.licence_no = "CLRA/99"
    office(db).pe_registration_no = "PE/1"
    db.commit()
    svc.daily_check(db)
    assert db.query(ContractAlert).filter_by(kind="threshold", resolved_at=None).count() == 0


def test_card_and_certificate(db, hr, agency):
    o = order(db, hr, agency)
    w = worker(db, agency, "Ramu", "W1", pay_basis="daily", pay_rate=650)
    svc.save_worker(db, hr, w, {"work_order_id": o.id, "relative_name": "Shyam"})
    pdf = svc.card_pdf(db, w, "en")
    assert pdf[:4] == b"%PDF"
    no = db.query(ContractWorker).filter_by(employee_id=w.id).one().card_no
    assert no.startswith("EC-")
    assert svc.card_pdf(db, w, "hi")[:4] == b"%PDF"
    assert db.query(ContractWorker).filter_by(employee_id=w.id).one().card_no == no      # kept
    with pytest.raises(HTTPException) as e:
        svc.certificate_pdf(db, w)
    assert e.value.status_code == 409
    svc.save_worker(db, hr, w, {"left_site_on": T0.isoformat()})
    assert svc.certificate_pdf(db, w, "hi")[:4] == b"%PDF"
    assert db.query(ContractWorker).filter_by(employee_id=w.id).one().certificate_no.startswith("SC-")


def test_parity_flags_lower_pay_and_longer_hours(db, hr, agency):
    reg = make_employee(db, "Reg")
    reg.designation, reg.location_id, reg.monthly_salary = "Welder", office(db).id, 26000      # 1000 a day
    c = worker(db, agency, "Con", "C1", designation="welder ", pay_basis="daily", pay_rate=800)
    ok = worker(db, agency, "Ok", "C2", designation="Welder", pay_basis="daily", pay_rate=1000)
    db.commit()
    rows = svc.parity(db)
    assert [r["employee_id"] for r in rows] == [c.id] and rows[0]["pay_gap"] and rows[0]["regular_lowest_day_rate"] == 1000
    for d in range(3):
        day = T0 - timedelta(days=d)
        db.add(AttendanceLog(employee_id=reg.id, date=day, login_time=datetime.now(), worked_minutes=480))
        db.add(AttendanceLog(employee_id=ok.id, date=day, login_time=datetime.now(), worked_minutes=600))
    db.commit()
    assert {r["employee_id"]: r["hours_gap"] for r in svc.parity(db)}[ok.id] is True


def test_api_is_hr_only_and_the_worker_gets_their_card(db, hr, agency, client):
    w = worker(db, agency, "Ramu", "W1")
    plain = make_employee(db, "Plain")
    assert client.get("/api/contract-labour/overview", headers=auth(plain)).status_code == 403
    assert client.get("/api/contract-labour/overview", headers=auth(hr)).status_code == 200
    r = client.post("/api/contract-labour/work-orders", headers=auth(hr),
                    json={"agency_id": agency.id, "location_id": office(db).id, "number": "A1",
                          "nature_of_work": "Packing", "starts_on": T0.isoformat()})
    assert r.status_code == 201, r.text
    r = client.put(f"/api/contract-labour/workers/{w.id}", headers=auth(hr), json={"work_order_id": r.json()["id"]})
    assert r.status_code == 200 and r.json()["work_order"] == "A1"
    r = client.put(f"/api/contract-labour/sites/{office(db).id}", headers=auth(hr),
                   json={"pe_registration_no": "PE/MH/9", "labour_rules": "clra"})
    assert r.json() == {"id": office(db).id, "pe_registration_no": "PE/MH/9", "labour_rules": "clra"}
    assert client.get("/api/contract-labour/me", headers=auth(plain)).json() == {"contract_worker": False}
    assert client.get("/api/contract-labour/me/card.pdf", headers=auth(plain)).status_code == 404
    mine = client.get("/api/contract-labour/me/card.pdf", headers=auth(w))
    assert mine.status_code == 200 and mine.content[:4] == b"%PDF"
    assert client.get(f"/api/contract-labour/workers/{w.id}/card.pdf", headers=auth(w)).status_code == 403


def test_seen_only_for_events_and_inbox(db, hr, agency, client):
    o = order(db, hr, agency, max_workers=1)
    for i in range(2):
        w = worker(db, agency, f"W{i}", f"C{i}")
        svc.save_worker(db, hr, w, {"work_order_id": o.id})
        present(db, w, T0)
    agency.licence_expiry = T0 + timedelta(days=7)
    db.commit()
    assert client.post("/api/contract-labour/alerts/check", headers=auth(hr)).status_code == 200
    rows = client.get("/api/contract-labour/alerts", headers=auth(hr)).json()["rows"]
    ev = next(a for a in rows if a["kind"] == "over_order")
    st = next(a for a in rows if a["kind"] == "licence_ending")
    assert client.post(f"/api/contract-labour/alerts/{st['id']}/seen", headers=auth(hr)).status_code == 409
    assert client.post(f"/api/contract-labour/alerts/{ev['id']}/seen", headers=auth(hr)).json()["resolved_at"]
    from app.services import inbox
    kinds = [i["kind"] for i in inbox.items_for(db, hr)]
    assert kinds.count("contract_labour") == len(rows) - 1


def test_custom_role_needs_the_compliance_area(db, hr, agency, client):
    role = HRAccessRole(name="Payroll only", areas={"payroll": "change"}, switches={})
    db.add(role)
    db.commit()
    p = make_employee(db, "Pam", role="admin")
    p.hr_role, p.hr_access_role_id = "custom", role.id
    db.commit()
    assert client.get("/api/contract-labour/overview", headers=auth(p)).status_code == 403
    role.areas = {"compliance": "view"}
    db.commit()
    assert client.get("/api/contract-labour/overview", headers=auth(p)).status_code == 200
    assert client.post("/api/contract-labour/alerts/check", headers=auth(p)).status_code == 403


def test_calendar_shows_licences_ending(db, hr, agency, client):
    agency.licence_expiry = date(T0.year, T0.month, 20)
    db.commit()
    r = client.get("/api/compliance/calendar", headers=auth(hr), params={"year": T0.year, "month": T0.month})
    assert r.status_code == 200, r.text
    assert [l["agency"] for l in r.json()["licences"]] == ["Sai Manpower"]


def test_licence_valid_to_not_before_valid_from(db, hr, agency):
    from app.routers import agencies
    api = FastAPI()
    api.include_router(agencies.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    c = TestClient(api)
    bad = {"licence_from": (T0 + timedelta(days=30)).isoformat(), "licence_expiry": (T0 - timedelta(days=30)).isoformat()}
    r = c.put(f"/api/agencies/{agency.id}", headers=auth(hr), json=bad)
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "licence_expiry"]
    assert c.put(f"/api/agencies/{agency.id}", headers=auth(hr),
                 json={"licence_from": (T0 + timedelta(days=300)).isoformat()}).status_code == 422
    assert c.post("/api/agencies", headers=auth(hr), json={"name": "Late Crew", **bad}).status_code == 422
    ok = c.put(f"/api/agencies/{agency.id}", headers=auth(hr), json={"licence_from": (T0 - timedelta(days=30)).isoformat()})
    assert ok.status_code == 200 and ok.json()["licence_from"] == (T0 - timedelta(days=30)).isoformat()
