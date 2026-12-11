"""Phase 14 F: profile change requests (checks, proof, HR approve / reject, applying, the bank alert),
the directory (phone only if allowed) and the org chart.

    pytest tests/test_profile_changes.py -v
"""
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

from app.models.compliance import EmployeeStatutory
from app.models.notification import Notification
from app.models.profile_change import ProfileChangeRequest
from app.services import profile_changes as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
JPG = b"\xff\xd8\xff\xe0" + b"2" * 120
BANK = {"bank_name": "State Bank", "account": "123456789012", "account_again": "123456789012", "ifsc": "sbin0001234"}


@pytest.fixture
def sent(monkeypatch, tmp_path):
    monkeypatch.setattr(svc, "FILES_DIR", str(tmp_path))
    out = []
    monkeypatch.setattr(svc, "_send", lambda db, emp, phone, text: out.append((phone, text)))   # never a real message
    return out


def err_field(e):
    return e.value.detail[0]["loc"][-1]


def test_checks_for_each_group(db, sent):
    ravi = make_employee(db, "Ravi")
    ravi.phone = "+919812345678"
    db.commit()
    cases = [("name", {"name": "R"}, "name"), ("name", {"name": "Ravi"}, "name"),
             ("phone", {"phone": "12"}, "phone"), ("phone", {"phone": "+919812345678"}, "phone"),
             ("address", {"line": "1", "city": "Pune"}, "line"),
             ("emergency", {"name": "Sita", "relation": "Wife", "phone": "+919812345678"}, "phone"),
             ("bank", {**BANK, "account_again": "1"}, "account_again"), ("bank", {**BANK, "ifsc": "SBIN1"}, "ifsc"),
             ("spaceship", {}, "group")]
    for group, values, field in cases:
        with pytest.raises(HTTPException) as e:
            svc.request(db, ravi, group, values, None, ("x.jpg", JPG))
        assert err_field(e) == field, (group, values)
    with pytest.raises(HTTPException) as e:                                   # a bank change needs proof
        svc.request(db, ravi, "bank", BANK, None, None)
    assert err_field(e) == "proof"
    with pytest.raises(HTTPException) as e:
        svc.request(db, ravi, "bank", BANK, None, ("x.txt", b"hello"))
    assert e.value.status_code == 415
    assert db.query(ProfileChangeRequest).count() == 0


def test_one_pending_per_group_cancel_and_hr_told(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    r = svc.request(db, ravi, "address", {"line": "12 MG Road, Kothrud", "city": "Pune", "state": "MH", "pin": "411038"},
                    "Moved", None)
    assert r.status == "pending" and r.new_values["city"] == "Pune"
    assert db.query(Notification).filter(Notification.employee_id == hr.id).count() == 1
    with pytest.raises(HTTPException) as e:
        svc.request(db, ravi, "address", {"line": "13 MG Road", "city": "Pune"}, None, None)
    assert e.value.status_code == 409
    with pytest.raises(HTTPException):
        svc.cancel(db, hr, r)                                                 # only the person
    svc.cancel(db, ravi, r)
    assert r.status == "cancelled"
    svc.request(db, ravi, "address", {"line": "13 MG Road", "city": "Pune"}, None, None)     # may ask again


def test_approve_applies_and_audits_reject_needs_reason(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    r = svc.request(db, ravi, "emergency", {"name": "Sita", "relation": "Wife", "phone": "+919800000001"}, None, None)
    with pytest.raises(HTTPException):
        svc.approve(db, ravi, r)                                              # not HR
    svc.approve(db, hr, r)
    db.refresh(ravi)
    assert ravi.emergency_contact == {"name": "Sita", "relation": "Wife", "phone": "+919800000001"}
    assert r.status == "approved" and r.decided_by == hr.id
    with pytest.raises(HTTPException) as e:
        svc.approve(db, hr, r)
    assert e.value.status_code == 409
    n = svc.request(db, ravi, "name", {"name": "Ravi Kumar"}, None, ("id.jpg", JPG))
    with pytest.raises(HTTPException) as e:
        svc.reject(db, hr, n, "")
    assert err_field(e) == "reason"
    svc.reject(db, hr, n, "The ID photo is blurred")
    db.refresh(ravi)
    assert n.status == "rejected" and ravi.name == "Ravi"


def test_hr_cannot_approve_their_own(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    r = svc.request(db, hr, "address", {"line": "1 Park Street", "city": "Kolkata"}, None, None)
    with pytest.raises(HTTPException) as e:
        svc.approve(db, hr, r)
    assert e.value.status_code == 403
    assert svc.inbox_items(db, hr) == []                                     # not in their own inbox
    hr2 = make_employee(db, "Hrtwo", role="admin")
    assert [i["kind"] for i in svc.inbox_items(db, hr2)] == ["profile_change"]


def test_bank_change_masked_flagged_and_alerted(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.phone, ravi.whatsapp_opt_in = "+919812345678", True
    db.add(EmployeeStatutory(employee_id=ravi.id, bank_name="Old Bank", bank_account="999988887777", bank_ifsc="HDFC0000001"))
    db.commit()
    # the phone changed 10 days ago: the old number hears of the bank change too
    p = svc.request(db, ravi, "phone", {"phone": "+919800000002"}, None, None)
    svc.approve(db, hr, p)
    p.decided_at = datetime.utcnow() - timedelta(days=10)
    db.commit()
    sent.clear()
    r = svc.request(db, ravi, "bank", BANK, None, ("cheque.jpg", JPG))
    assert r.old_values["account"] == "••••••••7777"                         # the old account kept masked
    view = svc.request_view(r, ravi)
    assert view["new_values"]["account"] == "••••••••9012" and svc.request_view(r, hr)["new_values"]["account"] == BANK["account"]
    svc.approve(db, hr, r)
    st = db.query(EmployeeStatutory).filter_by(employee_id=ravi.id).one()
    assert (st.bank_account, st.bank_ifsc, st.bank_name) == ("123456789012", "SBIN0001234", "State Bank")
    assert st.bank_changed_at is not None
    assert {ph for ph, _ in sent} == {"+919800000002", "+919812345678"}     # the new phone and the old one
    assert all("9012" in t for _, t in sent)
    assert db.query(Notification).filter(Notification.employee_id == ravi.id,
                                         Notification.title == "Salary account changed").count() == 1
    from app.models.audit_log import AuditLog
    a = db.query(AuditLog).filter(AuditLog.action == "profile_change_approved").order_by(AuditLog.id.desc()).first()
    assert "123456789012" not in str(a.details) and "9012" in str(a.details)   # audited masked


def test_directory_phone_only_if_allowed_and_org_chart(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    gone = make_employee(db, "Gone")
    gone.is_active = False
    ravi.phone, boss.phone = "+919812345678", "+919800000009"
    boss.directory_show_phone = True
    db.commit()
    seen = {c["name"]: c for c in svc.directory(db, ravi)}
    assert "Gone" not in seen
    assert seen["Boss"]["phone"] == "+919800000009"                           # allowed
    assert seen["Ravi"]["phone"] == "+919812345678"                           # my own
    other = {c["name"]: c for c in svc.directory(db, boss)}
    assert other["Ravi"]["phone"] == "+919812345678"                         # a manager: their direct report
    stranger = make_employee(db, "Stranger", role="manager")
    assert {c["name"]: c for c in svc.directory(db, stranger)}["Ravi"]["phone"] is None   # not their report
    assert {c["name"]: c for c in svc.directory(db, gone)}.get("Ravi", {}).get("phone") is None
    assert {c["name"]: c for c in svc.directory(db, hr)}["Ravi"]["phone"] == "+919812345678"   # HR sees all
    assert [c["name"] for c in svc.directory(db, ravi, q="bos")] == ["Boss"]
    assert seen["Ravi"]["manager"]["name"] == "Boss" and seen["Ravi"]["initials"] == "R"
    chart = svc.org_chart(db, ravi)
    by = {p["name"]: p for p in chart["people"]}
    assert by["Ravi"]["manager_id"] == boss.id and "Gone" not in by and chart["me"] == ravi.id


def test_directory_pages_and_searches_in_the_database(db, sent):
    """Stage 4: the directory a page at a time (no 1,000 cap), with the total; the search runs in SQL."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.models.location import Location
    from app.routers import profile as router
    plant = Location(name="Pune Plant", timezone="Asia/Kolkata", is_default=False, is_active=True)
    db.add(plant)
    db.commit()
    people = [make_employee(db, f"Person{i:03d}") for i in range(250)]
    for i, p in enumerate(people):
        p.department = "Welding" if i % 2 else "Assembly"
        p.designation = "Welder 50%" if i == 7 else None
        p.employee_code = f"E{i:04d}"
    people[3].location_id = plant.id
    people[4].is_active = False
    people[5].phone, people[5].directory_show_phone = "+919811111111", True
    people[6].phone = "+919822222222"
    db.commit()
    viewer = people[0]
    first = svc.directory_page(db, viewer, page=1, page_size=100)
    assert first["total"] == 249 and len(first["items"]) == 100 and first["has_more"]
    assert first["departments"] == ["Assembly", "Welding"]
    last = svc.directory_page(db, viewer, page=3, page_size=100)
    assert len(last["items"]) == 49 and not last["has_more"] and "departments" not in last
    names = [c["name"] for c in first["items"]] + [c["name"] for c in svc.directory_page(db, viewer, page=2, page_size=100)["items"]]         + [c["name"] for c in last["items"]]
    assert names == sorted(names) and len(set(names)) == 249 and "Person004" not in names
    assert svc.directory_page(db, viewer, page_size=5000)["page_size"] == 200            # capped
    by = {c["name"]: c for c in svc.directory_page(db, viewer, q="person00", page_size=50)["items"]}
    assert set(by) == {f"Person00{i}" for i in range(10)} - {"Person004"}
    assert by["Person005"]["phone"] == "+919811111111" and by["Person006"]["phone"] is None   # as before
    assert [c["name"] for c in svc.directory_page(db, viewer, q="pune")["items"]] == ["Person003"]   # by site name
    assert [c["name"] for c in svc.directory_page(db, viewer, q="E0007")["items"]] == ["Person007"]  # by code
    assert [c["name"] for c in svc.directory_page(db, viewer, q="50%")["items"]] == ["Person007"]    # % is literal
    assert svc.directory_page(db, viewer, q="welding", department="Assembly")["total"] == 0
    api = FastAPI()
    api.include_router(router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: viewer
    client = TestClient(api)
    r = client.get("/api/directory", params={"page": 2, "page_size": 100, "department": "Welding"}).json()
    assert r["total"] == 125 and r["page"] == 2 and len(r["items"]) == 25
    assert client.get("/api/directory", params={"page": 1, "page_size": 201}).status_code == 422
    assert isinstance(client.get("/api/directory").json(), list)                 # older callers: the list


def test_neft_file_flags_a_bank_change_in_the_pay_month():
    from types import SimpleNamespace as NS
    from app.services import statutory_files as sf
    stat = NS(bank_changed_at=datetime(2026, 11, 12, 9, 0))
    r = NS(stat=stat)
    assert sf.bank_changed(r, 2026, 11) == "Changed 12 Nov 2026"
    assert sf.bank_changed(r, 2026, 12) == ""
    assert sf.bank_changed(NS(stat=NS(bank_changed_at=None)), 2026, 11) == ""
    assert sf.BANK_HEADERS[-1] == "Bank changed this month"


def test_hr_assistant_cannot_see_or_decide_a_bank_change(db, sent):
    """Go-live Stage 3: the new account number, the cheque proof and the decision are pay data."""
    from fastapi import Request
    from app.routers import profile as router
    hr = make_employee(db, "Hr", role="admin")
    asst = make_employee(db, "Asst", role="admin")
    asst.hr_role = "assistant"
    ravi = make_employee(db, "Ravi")
    db.commit()
    r = svc.request(db, ravi, "bank", BANK, None, ("cheque.jpg", JPG))
    assert svc.request_view(r, asst)["new_values"]["account"].startswith("•")      # masked for the assistant
    assert svc.request_view(r, hr)["new_values"]["account"] == BANK["account"]      # full HR sees it
    req = Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1), "method": "POST", "path": "/"})
    for call in (lambda: router.approve(r.id, req, db, asst), lambda: router.proof(r.id, req, db, asst)):
        with pytest.raises(HTTPException) as e:
            call()
        assert e.value.status_code == 403
    assert r.status == "pending"
    router.approve(r.id, req, db, hr)                                                 # full HR decides
    assert r.status == "approved"


def test_an_indian_pin_with_a_space_is_the_same_pin(db, sent, monkeypatch):
    monkeypatch.setattr(svc, "_country", lambda db, emp: "IN")
    ravi = make_employee(db, "Ravi")
    r = svc.request(db, ravi, "address", {"line": "12 MG Road, Kothrud", "city": "Pune", "pin": "411 038"}, None, None)
    assert r.new_values["pin"] == "411038"
    svc.cancel(db, ravi, r)
    with pytest.raises(HTTPException) as e:
        svc.request(db, ravi, "address", {"line": "12 MG Road, Kothrud", "city": "Pune", "pin": "4110 38 9"}, None, None)
    assert err_field(e) == "pin"
