"""Phase 17 C: consent (no gate until HR publishes; a new version asks again; withdrawing), the consent report,
"my data" (a ZIP of mine and nobody else's, a few a day, audited), legal holds and the breach log (HR only).

    pytest tests/test_privacy.py -v
"""
import io
import json
import os
import zipfile
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.models.privacy  # noqa: F401  (the tables, before the db fixture's create_all)
from app.core.database import get_db
from app.core.security import create_access_token
from app.models.attendance import AttendanceLog
from app.models.audit_log import AuditLog
from app.models.leave import LeaveRequest
from app.models.notification import Notification
from app.models.org import EmployeeIdDocument
from app.models.payroll import PayrollRecord
from app.models.privacy import ConsentRecord, DataBreach
from app.services import privacy as svc
from app.services import vault
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture
def people(db):
    hr = make_employee(db, "Hera", role="admin")
    asst = make_employee(db, "Asha", role="admin")
    asst.hr_role = "assistant"
    aud = make_employee(db, "Audrey", role="admin")
    aud.hr_role = "auditor"
    alice = make_employee(db, "Alice")
    bob = make_employee(db, "Bob")
    db.commit()
    return dict(hr=hr, asst=asst, aud=aud, alice=alice, bob=bob)


@pytest.fixture
def client(db):
    from app.routers import privacy
    api = FastAPI()
    api.include_router(privacy.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


def auth(u):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(u.id)})}"}


def publish_new(client, hr, **body):
    n = client.post("/api/privacy/notices", json=body, headers=auth(hr))
    assert n.status_code == 201, n.text
    r = client.post(f"/api/privacy/notices/{n.json()['id']}/publish", headers=auth(hr))
    assert r.status_code == 200
    return r.json()


# ─────────────────────────────────────────────────────────────── consent

def test_no_gate_until_a_notice_is_published(client, people):
    me = client.get("/api/privacy/me", headers=auth(people["alice"])).json()
    assert me["required"] is False and me["notice"] is None
    draft = client.post("/api/privacy/notices", json={}, headers=auth(people["hr"])).json()
    assert draft["status"] == "draft" and draft["version"] == 1
    assert {p["key"] for p in draft["purposes"]} == {"employment", "attendance", "payroll", "whatsapp", "directory_phone"}
    assert set(draft["title"]) == {"en", "hi", "ar"}                     # the ready-made text, three languages
    assert client.get("/api/privacy/me", headers=auth(people["alice"])).json()["required"] is False


def test_accept_and_a_new_version_asks_again(client, db, people):
    alice = people["alice"]
    alice.language = "hi"
    db.commit()
    n = publish_new(client, people["hr"])
    me = client.get("/api/privacy/me", headers=auth(alice)).json()
    assert me["required"] is True and me["notice"]["version"] == n["version"]
    assert me["notice"]["title"] == svc.DRAFT_TITLE["hi"]                 # in my language
    r = client.post("/api/privacy/me/accept", json={"version": 99}, headers=auth(alice))
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "version"
    r = client.post("/api/privacy/me/accept", json={"version": n["version"], "purposes": ["nope"]}, headers=auth(alice))
    assert r.status_code == 422
    r = client.post("/api/privacy/me/accept", json={"version": n["version"], "purposes": ["whatsapp"]}, headers=auth(alice))
    assert r.status_code == 200 and r.json()["required"] is False
    db.refresh(alice)
    assert alice.whatsapp_opt_in is True and alice.directory_show_phone is False
    rec = db.query(ConsentRecord).filter_by(employee_id=alice.id).one()
    assert rec.version == n["version"] and rec.purposes == ["whatsapp"] and rec.language == "hi"
    assert client.get("/api/privacy/me", headers=auth(alice)).json()["required"] is False   # doesn't come back
    n2 = publish_new(client, people["hr"], title={"en": "Updated notice"})
    me = client.get("/api/privacy/me", headers=auth(alice)).json()
    assert me["required"] is True and me["notice"]["version"] == n2["version"] == n["version"] + 1
    assert me["notice"]["title"] == "Updated notice"                     # no Hindi given: English
    assert me["record"]["version"] == n["version"]
    notices = client.get("/api/privacy/notices", headers=auth(people["hr"])).json()["notices"]
    assert [x["status"] for x in notices] == ["published", "archived"]
    assert db.query(AuditLog).filter_by(action="consent_given").count() == 1


def test_archive_takes_the_gate_down(client, people):
    n = publish_new(client, people["hr"])
    assert client.get("/api/privacy/me", headers=auth(people["bob"])).json()["required"] is True
    r = client.post(f"/api/privacy/notices/{n['id']}/archive", headers=auth(people["hr"]))
    assert r.status_code == 200 and r.json()["status"] == "archived"
    assert client.get("/api/privacy/me", headers=auth(people["bob"])).json()["required"] is False
    assert client.put(f"/api/privacy/notices/{n['id']}", json={"title": {"en": "x"}},
                      headers=auth(people["hr"])).status_code == 409   # only drafts change


def test_withdraw(client, db, people):
    alice, hr = people["alice"], people["hr"]
    n = publish_new(client, hr)
    client.post("/api/privacy/me/accept", json={"version": n["version"], "purposes": ["whatsapp", "directory_phone"]},
                headers=auth(alice))
    db.refresh(alice)
    assert alice.whatsapp_opt_in and alice.directory_show_phone
    r = client.post("/api/privacy/me/withdraw", json={"purpose": "whatsapp"}, headers=auth(alice))
    assert r.status_code == 200 and "whatsapp" in r.json()["record"]["withdrawn"]
    db.refresh(alice)
    assert alice.whatsapp_opt_in is False and alice.directory_show_phone is True
    client.post("/api/privacy/me/withdraw", json={"purpose": "directory_phone"}, headers=auth(alice))
    db.refresh(alice)
    assert alice.directory_show_phone is False
    assert client.post("/api/privacy/me/withdraw", json={"purpose": "whatsapp"}, headers=auth(alice)).status_code == 422
    r = client.post("/api/privacy/me/withdraw", json={"purpose": "employment"}, headers=auth(alice))
    assert r.status_code == 422                                          # needed while employed
    r = client.post("/api/privacy/me/withdraw", json={"purpose": "attendance"}, headers=auth(alice))
    assert r.status_code == 200
    told = db.query(Notification).filter_by(title="Offer another way to punch").all()
    assert {t.employee_id for t in told} == {hr.id, people["asst"].id}      # not the auditor
    assert "PIN or kiosk" in told[0].message
    assert db.query(AuditLog).filter_by(action="consent_withdrawn").count() == 3


def test_report(client, people):
    n = publish_new(client, people["hr"])
    client.post("/api/privacy/me/accept", json={"version": n["version"], "purposes": ["whatsapp"]}, headers=auth(people["alice"]))
    rep = client.get("/api/privacy/report", headers=auth(people["hr"])).json()
    assert rep["total"] == 5 and rep["accepted"] == 1 and rep["percent"] == 20.0
    assert rep["optional_yes"] == {"whatsapp": 1} and rep["by_version"] == {str(n["version"]): 1}
    row = next(r for r in rep["rows"] if r["employee_id"] == people["alice"].id)
    assert row["accepted_current"] and row["version"] == n["version"]
    assert client.get("/api/privacy/report", headers=auth(people["alice"])).status_code == 403


def test_who_may_manage_notices(client, people):
    assert client.post("/api/privacy/notices", json={}, headers=auth(people["alice"])).status_code == 403
    assert client.post("/api/privacy/notices", json={}, headers=auth(people["asst"])).status_code == 403
    assert client.post("/api/privacy/notices", json={}, headers=auth(people["aud"])).status_code == 403
    assert client.get("/api/privacy/notices", headers=auth(people["aud"])).status_code == 200      # reads: yes
    r = client.post("/api/privacy/notices", json={"title": {"hi": "no English"}}, headers=auth(people["hr"]))
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "title"
    # the auditor can still answer their own notice
    n = publish_new(client, people["hr"])
    r = client.post("/api/privacy/me/accept", json={"version": n["version"]}, headers=auth(people["aud"]))
    assert r.status_code == 200


# ─────────────────────────────────────────────────────────────── my data

def test_my_data_zip(client, db, people, tmp_path, monkeypatch):
    alice, bob = people["alice"], people["bob"]
    alice.phone = "+919800000001"
    bob.phone = "+919800000002"
    monkeypatch.setattr(vault, "FILES_DIR", str(tmp_path))
    (tmp_path / "a.pdf").write_bytes(b"%PDF alice")
    (tmp_path / "b.pdf").write_bytes(b"%PDF bob")
    db.add_all([
        AttendanceLog(employee_id=alice.id, date=date(2026, 11, 2)),
        AttendanceLog(employee_id=bob.id, date=date(2026, 11, 2)),
        LeaveRequest(employee_id=alice.id, leave_type="casual", start_date=date(2026, 11, 3), end_date=date(2026, 11, 3),
                     days_requested=1),
        PayrollRecord(employee_id=alice.id, month=10, year=2026, status="final", net_salary=1000),
        PayrollRecord(employee_id=alice.id, month=11, year=2026, status="draft", net_salary=1000),
        EmployeeIdDocument(employee_id=alice.id, kind="passport", number="P111", file_stored="a.pdf", file_name="pass.pdf"),
        EmployeeIdDocument(employee_id=bob.id, kind="passport", number="P222", file_stored="b.pdf", file_name="pass.pdf"),
    ])
    db.commit()
    r = client.get("/api/privacy/me/export", headers=auth(alice))
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"README.txt", "me.json", "attendance.json", "leave.json", "payroll.json", "documents.json",
            "requests.json"} <= names
    me = json.loads(z.read("me.json"))
    assert me["employee"]["email"] == alice.email and "hashed_password" not in me["employee"]
    assert len(json.loads(z.read("attendance.json"))["days"]) == 1
    assert len(json.loads(z.read("payroll.json"))["payslips"]) == 1          # final payslips only
    files = [n for n in names if n.startswith("files/vault/")]
    assert len(files) == 1 and z.read(files[0]) == b"%PDF alice"
    everything = b"".join(z.read(n) for n in names)
    assert b"P222" not in everything and b"+919800000002" not in everything and b"%PDF bob" not in everything
    log = db.query(AuditLog).filter_by(action="my_data_exported").one()
    assert log.performed_by == alice.id and log.details["parts"] >= 7
    client.get("/api/privacy/me/export", headers=auth(alice))
    client.get("/api/privacy/me/export", headers=auth(alice))
    me = client.get("/api/privacy/me", headers=auth(alice)).json()
    assert me["exports_left_today"] == 0
    first = db.query(AuditLog).filter_by(action="my_data_exported").order_by(AuditLog.timestamp).first().timestamp
    assert me["next_export_at"] == (first + timedelta(days=1)).isoformat() + "Z"     # 24 h after the oldest, not midnight
    assert client.get("/api/privacy/me/export", headers=auth(alice)).status_code == 429
    assert client.get("/api/privacy/me/export", headers=auth(bob)).status_code == 200      # per person


# ─────────────────────────────────────────────────────────────── holds and breaches

def test_legal_holds(client, db, people):
    hr, bob = people["hr"], people["bob"]
    r = client.post("/api/privacy/holds", json={"employee_id": bob.id, "reason": "Labour court case"}, headers=auth(hr))
    assert r.status_code == 201 and r.json()["active"] and r.json()["name"] == "Bob"
    assert svc.held_ids(db) == {bob.id}
    again = client.post("/api/privacy/holds", json={"employee_id": bob.id, "reason": "Again"}, headers=auth(hr))
    assert again.status_code == 422
    assert client.post("/api/privacy/holds", json={"employee_id": bob.id, "reason": "x y"},
                       headers=auth(people["asst"])).status_code == 403
    client.post(f"/api/privacy/holds/{r.json()['id']}/release", headers=auth(hr))
    assert svc.held_ids(db) == set()
    assert [a.action for a in db.query(AuditLog).filter(AuditLog.action.like("legal_hold%"))] == \
        ["legal_hold_placed", "legal_hold_released"]


def test_breach_log(client, db, people):
    hr = people["hr"]
    body = {"found_at": "2026-11-10T09:30", "title": "Laptop lost", "description": "A laptop with payslips was lost on a bus.",
            "data_affected": ["monthly_salary", "bank_account"], "people_ids": [people["alice"].id, people["bob"].id],
            "severity": "high"}
    r = client.post("/api/privacy/breaches", json=body, headers=auth(hr))
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["people_count"] == 2 and b["status"] == "open" and b["reported_to_board_at"] is None
    r = client.put(f"/api/privacy/breaches/{b['id']}", json={"reported_to_board_at": "2026-11-11T10:00",
                                                             "people_told_at": "2026-11-11T12:00", "status": "closed",
                                                             "actions": "Remote wipe; passwords reset."}, headers=auth(hr))
    assert r.status_code == 200 and r.json()["status"] == "closed" and r.json()["reported_to_board_at"].startswith("2026-11-11")
    r = client.put(f"/api/privacy/breaches/{b['id']}", json={"people_told_at": "2026-01-01T00:00"}, headers=auth(hr))
    assert r.status_code == 422                                          # not before it was found
    assert client.post("/api/privacy/breaches", json={**body, "title": "x"}, headers=auth(hr)).status_code == 422
    assert client.get("/api/privacy/breaches", headers=auth(people["alice"])).status_code == 403
    assert client.post("/api/privacy/breaches", json=body, headers=auth(people["asst"])).status_code == 403
    assert len(client.get("/api/privacy/breaches", headers=auth(people["aud"])).json()) == 1   # the auditor reads
    acts = [a.action for a in db.query(AuditLog).filter(AuditLog.resource_type == "data_breach")]
    assert acts == ["data_breach_recorded", "data_breach_updated"]
    assert db.query(DataBreach).count() == 1
