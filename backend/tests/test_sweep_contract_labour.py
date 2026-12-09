"""QA sweep (contract labour): bad ids are 422s, rules per work order state, strict fields, entity scope
for work orders and alerts, notices only to the HR who manage the site, stale saves, paging."""
import io
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import create_access_token
from app.models.agency import Agency
from app.models.attendance import AttendanceLog
from app.models.contract_labour import ContractAlert, ContractWorkOrder
from app.models.employee import Employee
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import HRScope, LegalEntity
from app.services import contract_labour as svc
from app.services import org_scope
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
    a = Agency(name="Sai Manpower", licence_no="CLRA/17", licence_expiry=T0 + timedelta(days=200))
    db.add(a)
    db.commit()
    return a


@pytest.fixture
def client(db):
    from app.core.errors import install
    from app.routers import contract_labour
    api = FastAPI()
    install(api)
    api.include_router(contract_labour.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    yield TestClient(api, raise_server_exceptions=False)
    db.info.pop(org_scope.SCOPE_KEY, None)


def worker(db, agency, name, code, site=None, **kw):
    e = make_employee(db, name)
    e.agency_id, e.employee_code, e.location_id = agency.id, code, (site or office(db)).id
    e.join_date = T0 - timedelta(days=30)
    for k, v in kw.items():
        setattr(e, k, v)
    db.commit()
    return e


def order(db, hr, agency, site=None, **kw):
    body = {"agency_id": agency.id, "location_id": (site or office(db)).id, "number": "WO-1",
            "nature_of_work": "Loading", "starts_on": (T0 - timedelta(days=30)).isoformat(), "max_workers": 5, **kw}
    return svc.save_order(db, hr, body)


def field_of(e: HTTPException) -> str:
    return e.detail[0]["loc"][-1]


def refused(fn, *a, **kw) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        fn(*a, **kw)
    return e.value


@pytest.fixture
def two(db, agency):
    """Two entities, a site each; HR scoped to the second; a work order at each site."""
    india = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, is_default=True)
    uae = LegalEntity(name="ABC FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={})
    db.add_all([india, uae])
    db.flush()
    pune = office(db)
    pune.entity_id = india.id
    dubai = Location(name="Jebel Ali", timezone="Asia/Dubai", entity_id=uae.id, is_active=True)
    db.add(dubai)
    group = make_employee(db, "Group", role="admin")
    layla = make_employee(db, "Layla", role="admin")
    layla.location_id = dubai.id
    db.add(HRScope(employee_id=layla.id, entity_id=uae.id))
    db.commit()
    o_in = order(db, group, agency, site=pune, number="IN-1")
    o_ae = order(db, group, agency, site=dubai, number="AE-1")
    return type("Two", (), dict(pune=pune, dubai=dubai, group=group, layla=layla, o_in=o_in, o_ae=o_ae))


# ── QA-09: ids that are not numbers are field errors, never a database error

def test_bad_ids_are_field_errors(db, hr, agency, client):
    r = client.post("/api/contract-labour/work-orders", headers=auth(hr),
                    json={"agency_id": "abc", "location_id": office(db).id, "number": "X", "nature_of_work": "Loading",
                          "starts_on": T0.isoformat()})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "agency_id"
    r = client.post("/api/contract-labour/work-orders", headers=auth(hr),
                    json={"agency_id": agency.id, "location_id": {"x": 1}, "number": "X", "nature_of_work": "Loading",
                          "starts_on": T0.isoformat()})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "location_id"
    w = worker(db, agency, "Ramu", "W1")
    r = client.put(f"/api/contract-labour/workers/{w.id}", headers=auth(hr), json={"work_order_id": "x"})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "work_order_id"
    for odd in ("²", "1.5", True, -3, "99999999999"):                # superscript two, a decimal, a bool...
        r = client.put(f"/api/contract-labour/workers/{w.id}", headers=auth(hr), json={"work_order_id": odd})
        assert r.status_code == 422, (odd, r.text)
    assert client.put("/api/contract-labour/work-orders/99999999999", headers=auth(hr), json={}).status_code == 422
    assert client.get("/api/contract-labour/workers?agency_id=99999999999", headers=auth(hr)).status_code == 422
    assert client.put(f"/api/contract-labour/workers/{w.id}", headers=auth(hr),
                      json={"relative_name": {"a": 1}}).status_code == 422


# ── QA-12, QA-14: a deactivated contractor's order can still be edited and closed; closed orders are locked

def test_inactive_contractor_order_can_close(db, hr, agency):
    o = order(db, hr, agency)
    agency.is_active = False
    db.commit()
    body = {**svc.order_view(o), "max_workers": 3}
    svc.save_order(db, hr, body, o)
    assert o.max_workers == 3
    svc.save_order(db, hr, {**body, "is_active": False}, o)
    assert not o.is_active and svc.order_view(o)["state"] == "closed"
    e = refused(svc.save_order, db, hr, {**body, "is_active": True}, o)
    assert field_of(e) == "is_active" and "contractor is inactive" in svc._detail(e)


def test_closed_order_locked_until_reopened(db, hr, agency):
    o = order(db, hr, agency, starts_on=(T0 + timedelta(days=5)).isoformat())
    svc.save_order(db, hr, {"is_active": False}, o)
    assert svc.order_view(o)["state"] == "closed"                     # not "not started"
    e = refused(svc.save_order, db, hr, {"number": "WO-9"}, o)
    assert e.status_code == 409 and "reopen" in svc._detail(e)
    assert svc.save_order(db, hr, {"is_active": False}, o).number == "WO-1"
    e = refused(svc.save_order, db, hr, {"is_active": "true"}, o)
    assert field_of(e) == "is_active"
    svc.save_order(db, hr, {"is_active": True, "number": "WO-9"}, o)
    assert o.is_active and o.number == "WO-9"
    e = refused(svc.save_order, db, hr, {"is_active": "false"}, o)
    assert field_of(e) == "is_active" and o.is_active


# ── QA-30, QA-36, QA-37, QA-32: field errors with the right words

def test_order_fields(db, hr, agency):
    assert field_of(refused(order, db, hr, agency, max_workers=2.7)) == "max_workers"
    e = refused(order, db, hr, agency, max_workers=200000)
    assert field_of(e) == "max_workers" and "100,000" in svc._detail(e)
    assert order(db, hr, agency, max_workers="7").max_workers == 7
    assert field_of(refused(order, db, hr, agency, number="WO-2", starts_on="2099-01-01")) == "starts_on"
    assert field_of(refused(order, db, hr, agency, number="WO-2", starts_on="1990-01-01")) == "starts_on"
    assert field_of(refused(order, db, hr, agency, number="WO-2", starts_on="31-12-2026")) == "starts_on"
    e = refused(order, db, hr, agency, number="WO-2", ends_on=(T0 + timedelta(days=11 * 366)).isoformat())
    assert field_of(e) == "ends_on"
    assert field_of(refused(order, db, hr, agency, number="WO-2", ends_on=(T0 - timedelta(days=60)).isoformat())) == "ends_on"
    assert field_of(refused(order, db, hr, agency, number="=HYPERLINK(1)")) == "number"
    assert field_of(refused(order, db, hr, agency, number="WO-2", nature_of_work="ab")) == "nature_of_work"
    assert field_of(refused(order, db, hr, agency, number="WO-2", core="yes")) == "core"
    e = refused(order, db, hr, agency, number="wo-1")
    assert e.status_code == 409 and field_of(e) == "number"
    assert db.query(ContractWorkOrder).count() == 1                    # nothing half-saved


# ── QA-13, QA-15, QA-31, QA-32: the register

def test_worker_rules(db, hr, agency):
    run = order(db, hr, agency)
    closed = order(db, hr, agency, number="WO-2")
    svc.save_order(db, hr, {"is_active": False}, closed)
    ended = order(db, hr, agency, number="WO-3", starts_on=(T0 - timedelta(days=90)).isoformat(),
                  ends_on=(T0 - timedelta(days=1)).isoformat())
    w = worker(db, agency, "Ramu", "W1")
    assert "closed" in svc._detail(refused(svc.save_worker, db, hr, w, {"work_order_id": closed.id}))
    assert "ended" in svc._detail(refused(svc.save_worker, db, hr, w, {"work_order_id": ended.id}))
    svc.save_worker(db, hr, w, {"work_order_id": run.id, "aadhaar_last4": "1234"})
    for bad in ("abcd", "12", "12345", "xx12-34"):
        assert field_of(refused(svc.save_worker, db, hr, w, {"aadhaar_last4": bad})) == "aadhaar_last4"
    assert svc.save_worker(db, hr, w, {"aadhaar_last4": " 0042 "})["aadhaar_last4"] == "0042"
    assert svc.save_worker(db, hr, w, {"aadhaar_last4": None})["aadhaar_last4"] is None    # cleared on purpose
    e = refused(svc.save_worker, db, hr, w, {"left_site_on": (T0 + timedelta(days=10)).isoformat()})
    assert field_of(e) == "left_site_on"
    assert field_of(refused(svc.save_worker, db, hr, w, {"relative_name": "=HYPERLINK(\"x\")"})) == "relative_name"
    assert field_of(refused(svc.save_worker, db, hr, w, {"relation": "uncle"})) == "relation"
    assert field_of(refused(svc.save_worker, db, hr, w, {"joined_site_on": "1900-01-01"})) == "joined_site_on"
    # the worker's order ended after they joined it: their other fields still save
    run.ends_on = T0 - timedelta(days=1)
    db.commit()
    assert svc.save_worker(db, hr, w, {"work_order_id": run.id, "relative_name": "Shyam"})["relative_name"] == "Shyam"


def test_certificate_not_for_a_future_leaving_day(db, hr, agency):
    w = worker(db, agency, "Ramu", "W1")
    w.is_active, w.last_working_day = False, T0 + timedelta(days=5)
    db.commit()
    e = refused(svc.certificate_pdf, db, w)
    assert e.status_code == 409 and "leaves on" in svc._detail(e)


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


def test_import_strict_aadhaar_and_formulas(db, hr, agency):
    order(db, hr, agency)
    for i in range(1, 6):
        worker(db, agency, f"W{i}", f"W{i}")
    data = _sheet([["W1", "WO-1", "Shyam", "father", 1234, "Rampur", "", "", ""],
                   ["W2", "", "", "", 12, "", "", "", ""],
                   ["W3", "", "", "", "abcd", "", "", "", ""],
                   ["W4", "", "@SUM(1+1)", "", "", "", "", "", ""],
                   ["W5", "", "", "", "0042", "", "", "", ""]])
    out = svc.import_workers(db, hr, data)
    assert out["updated"] == 2 and [e["row"] for e in out["errors"]] == [3, 4, 5], out
    assert "Text" in out["errors"][0]["error"]


# ── QA-03, QA-16: work orders and alerts by the HR's entity

def test_scoped_hr_sees_and_changes_only_their_orders(db, agency, two, client):
    r = client.get("/api/contract-labour/work-orders", headers=auth(two.layla))
    assert [o["number"] for o in r.json()["rows"]] == ["AE-1"]
    r = client.put(f"/api/contract-labour/work-orders/{two.o_in.id}", headers=auth(two.layla), json={"is_active": False})
    assert r.status_code == 404
    r = client.post("/api/contract-labour/work-orders", headers=auth(two.layla),
                    json={"agency_id": agency.id, "location_id": two.pune.id, "number": "Z", "nature_of_work": "Loading",
                          "starts_on": T0.isoformat()})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "location_id"
    db.info.pop(org_scope.SCOPE_KEY, None)                            # one session in tests; a request each in use
    r = client.get("/api/contract-labour/work-orders", headers=auth(two.group))
    assert r.status_code == 200, r.text
    assert sorted(o["number"] for o in r.json()["rows"]) == ["AE-1", "IN-1"]


def test_scoped_hr_alerts_and_check_now(db, agency, two, client):
    for o in (two.o_in, two.o_ae):
        o.ends_on = T0 + timedelta(days=7)
    agency.licence_expiry = T0 + timedelta(days=30)
    w = worker(db, agency, "Omar", "D1", site=two.dubai)
    db.commit()
    db.info.pop(org_scope.SCOPE_KEY, None)
    svc.daily_check(db)
    n = db.query(ContractAlert).count()
    r = client.post("/api/contract-labour/alerts/check", headers=auth(two.layla))
    assert r.status_code == 200, r.text
    db.info.pop(org_scope.SCOPE_KEY, None)
    assert db.query(ContractAlert).count() == n                      # no duplicates from a scoped check
    rows = client.get("/api/contract-labour/alerts", headers=auth(two.layla)).json()["rows"]
    seen = {(a["kind"], a["work_order_id"]) for a in rows}
    assert ("order_ending", two.o_ae.id) in seen and ("order_ending", two.o_in.id) not in seen
    assert any(a["kind"] == "licence_ending" for a in rows)          # their worker's contractor
    assert r.json()["open"] == len(rows)
    assert w.id


# ── QA-04: notices only to the HR who manage the site

def test_notices_follow_the_site(db, agency, two):
    two.o_in.ends_on = T0 + timedelta(days=7)
    db.commit()
    db.info.pop(org_scope.SCOPE_KEY, None)
    svc.daily_check(db)
    text = lambda u: [n.message for n in db.query(Notification).filter_by(employee_id=u.id)]  # noqa: E731
    assert any("IN-1" in m for m in text(two.group))
    assert not any("IN-1" in m for m in text(two.layla))
    w = worker(db, agency, "Raj", "P1", site=two.pune)
    db.add(AttendanceLog(employee_id=w.id, date=T0, login_time=datetime.combine(T0, datetime.min.time())))
    db.commit()
    svc.daily_check(db)
    assert any("without a work order" in m for m in text(two.group))
    assert not any("without a work order" in m for m in text(two.layla))


def test_scoped_save_does_not_trip_on_notices(db, agency, two, client):
    r = client.post("/api/contract-labour/work-orders", headers=auth(two.layla),
                    json={"agency_id": agency.id, "location_id": two.dubai.id, "number": "AE-2",
                          "nature_of_work": "Loading", "starts_on": (T0 - timedelta(days=5)).isoformat(),
                          "ends_on": (T0 + timedelta(days=7)).isoformat()})
    assert r.status_code == 201, r.text
    db.info.pop(org_scope.SCOPE_KEY, None)
    assert db.query(Notification).filter_by(employee_id=two.group.id).count() >= 1


# ── QA-19: a save from an older copy is refused

def test_stale_saves(db, hr, agency, client):
    o = order(db, hr, agency)
    old = svc.order_view(o)["version"]
    o.updated_at = datetime.utcnow() + timedelta(seconds=5)
    db.commit()
    r = client.put(f"/api/contract-labour/work-orders/{o.id}", headers={**auth(hr), "If-Match": f'"{old}"'},
                   json={"max_workers": 9})
    assert r.status_code == 412 and r.json()["code"] == "edit_conflict"
    r = client.put(f"/api/contract-labour/work-orders/{o.id}",
                   headers={**auth(hr), "If-Match": f'"{svc.order_view(o)["version"]}"'}, json={"max_workers": 9})
    assert r.status_code == 200 and r.json()["max_workers"] == 9
    w = worker(db, agency, "Ramu", "W1")
    v1 = client.put(f"/api/contract-labour/workers/{w.id}", headers=auth(hr), json={"relative_name": "A"}).json()["version"]
    svc._row(db, w).updated_at = datetime.utcnow() + timedelta(seconds=5)
    db.commit()
    r = client.put(f"/api/contract-labour/workers/{w.id}", headers={**auth(hr), "If-Match": f'"{v1}"'},
                   json={"relative_name": "B"})
    assert r.status_code == 412


# ── QA-35: the register pages and filters in the database

def test_workers_page_and_total(db, hr, agency, client):
    o = order(db, hr, agency)
    for i in range(7):
        w = worker(db, agency, f"Worker{i}", f"C{i}")
        if i < 3:
            svc.save_worker(db, hr, w, {"work_order_id": o.id, "aadhaar_last4": f"10{i}0"})
    r = client.get("/api/contract-labour/workers?limit=5", headers=auth(hr)).json()
    assert len(r["rows"]) == 5 and r["total"] == 7
    r = client.get("/api/contract-labour/workers?limit=5&offset=5", headers=auth(hr)).json()
    assert len(r["rows"]) == 2 and r["total"] == 7
    r = client.get(f"/api/contract-labour/workers?work_order_id={o.id}", headers=auth(hr)).json()
    assert r["total"] == 3
    assert client.get("/api/contract-labour/workers?q=1010", headers=auth(hr)).json()["total"] == 1
    assert client.get("/api/contract-labour/workers?q=%25", headers=auth(hr)).json()["total"] == 0
    assert client.get("/api/contract-labour/workers?limit=0", headers=auth(hr)).status_code == 422


# ── gate notices follow the site too (same rule as QA-04)

def test_gate_notices_follow_the_site(db, agency, two, hr):
    from app.services import gate
    db.info.pop(org_scope.SCOPE_KEY, None)
    assert two.layla.id in gate._hr_ids(db, two.dubai.id) and two.group.id in gate._hr_ids(db, two.dubai.id)
    assert two.layla.id not in gate._hr_ids(db, two.pune.id) and two.group.id in gate._hr_ids(db, two.pune.id)
    assert two.layla.id in gate._hr_ids(db)
