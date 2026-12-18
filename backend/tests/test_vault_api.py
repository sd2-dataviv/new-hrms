"""Phase 14 D over HTTP: a worker adds a licence, HR rejects then verifies; who can open the file (and the
audit of HR's views); a policy published, acknowledged, a new version asks again; HR-only parts.

    HR_API_URL=http://localhost:8031 pytest tests/test_vault_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_vault_api.py
"""
import uuid
from datetime import date, timedelta

import pytest

from conftest import auth, do_login

JPG = b"\xff\xd8\xff\xe0" + b"9" * 150


@pytest.fixture
def people(client, admin_token):
    made = []

    def make(role="employee"):
        tag = uuid.uuid4().hex[:8]
        body = {"name": f"DV {role.title()} {tag}", "email": f"dv.{tag}@company.com", "password": "Welcome@123",
                "role": role, "designation": "QA"}
        r = client.post("/api/employees", headers=auth(admin_token), json=body)
        assert r.status_code == 201, r.text
        p = r.json()
        made.append(p["id"])
        p["token"] = do_login(client, (body["email"], body["password"]))["access_token"]
        return p
    yield make
    for eid in reversed(made):
        client.put(f"/api/employees/{eid}", headers=auth(admin_token), json={"is_active": False})


def _add(client, token, **form):
    data = {"kind": "driving_licence", "number": "MH12 0001", "expiry_date": str(date.today() + timedelta(days=300)), **form}
    return client.post("/api/vault/me/documents", headers=auth(token), data=data, files={"file": ("dl.jpg", JPG, "image/jpeg")})


def test_a_licence_rejected_then_verified(client, admin_token, people):
    h = auth(admin_token)
    worker = people()
    boss = people("manager")
    w = auth(worker["token"])
    bad = _add(client, worker["token"], expiry_date="")
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "expiry_date"
    r = _add(client, worker["token"])
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["status"] == "pending" and d["file"]
    assert client.get(d["file"]["url"], headers=w).content == JPG
    assert client.get(d["file"]["url"], headers=auth(boss["token"])).status_code == 404       # not shared
    assert any(x["id"] == d["id"] for x in client.get("/api/vault/queue", headers=h).json())
    assert client.get("/api/vault/queue", headers=w).status_code == 403

    nr = client.post(f"/api/vault/documents/{d['id']}/reject", headers=h, json={})
    assert nr.status_code == 422 and nr.json()["errors"][0]["field"] == "reason"
    item = next(i for i in client.get("/api/inbox", headers=h).json()["items"] if i["kind"] == "document" and i["id"] == d["id"])
    rej = next(a for a in item["actions"] if a["action"] == "reject")
    assert client.post(rej["path"], headers=h, json={"note": "Blurred photo"}).json()["status"] == "rejected"
    mine = client.get("/api/vault/me", headers=w).json()
    assert mine["documents"][0]["reject_reason"] == "Blurred photo"

    d2 = _add(client, worker["token"]).json()                                   # sends it again: replaces
    mine = client.get("/api/vault/me", headers=w).json()
    assert [x["id"] for x in mine["documents"]] == [d2["id"]] and d["id"] in [x["id"] for x in mine["history"]]
    assert client.post(f"/api/vault/documents/{d2['id']}/verify", headers=h).json()["status"] == "verified"
    assert client.put(f"/api/vault/documents/{d2['id']}/share", headers=h,
                      json={"manager_ids": [worker["id"]]}).status_code == 422             # not a manager
    client.put(f"/api/vault/documents/{d2['id']}/share", headers=h, json={"manager_ids": [boss["id"]]})
    assert [x["id"] for x in client.get("/api/vault/shared", headers=auth(boss["token"])).json()] == [d2["id"]]
    assert client.get(d2["file"]["url"], headers=auth(boss["token"])).status_code == 200
    org = client.get(f"/api/org/employees/{worker['id']}/documents", headers=h).json()
    assert [x["id"] for x in org] == [d2["id"]] and org[0]["check"] == "verified"


def test_a_policy_to_accept_and_a_new_version(client, admin_token, people):
    h = auth(admin_token)
    worker = people()
    w = auth(worker["token"])
    p = client.post("/api/hr-policies", headers=h, json={"policy_name": f"Phones on the floor {uuid.uuid4().hex[:5]}",
                                                         "category": "conduct", "description": "No phones near machines."}).json()
    try:
        assert client.post(f"/api/vault/policies/{p['id']}/ack", headers=w).status_code == 404    # not published: not shown
        assert client.post(f"/api/vault/policies/{p['id']}/publish", headers=w, json={}).status_code == 403
        pub = client.post(f"/api/vault/policies/{p['id']}/publish", headers=h, json={"require_ack": True}).json()
        assert pub["version"] == 1 and pub["status"]["acknowledged"] == 0
        assert any(x["id"] == p["id"] for x in client.get("/api/vault/policies/mine", headers=w).json()["to_read"])
        assert any(i["kind"] == "policy" and i["id"] == p["id"] for i in client.get("/api/inbox", headers=w).json()["items"])
        a = client.post(f"/api/vault/policies/{p['id']}/ack", headers=w).json()
        assert a["acknowledged_at"] and not a["needs_ack"]
        st = client.get(f"/api/vault/policies/{p['id']}/status", headers=h).json()
        assert st["acknowledged"] >= 1 and worker["id"] in [x["id"] for x in st["done"]]
        assert client.post(f"/api/vault/policies/{p['id']}/file", headers=h,
                           files={"file": ("p.jpg", JPG, "image/jpeg")}).status_code == 415          # a PDF only
        client.post(f"/api/vault/policies/{p['id']}/publish", headers=h, json={"require_ack": True})
        again = client.get(f"/api/vault/policies/{p['id']}", headers=w).json()
        assert again["version"] == 2 and again["needs_ack"]
    finally:
        client.delete(f"/api/hr-policies/{p['id']}", headers=h)


@pytest.mark.hr_only
def test_vault_in_the_hr_only_portal(client, admin_token):
    assert client.get("/api/vault/queue", headers=auth(admin_token)).status_code == 200
    assert client.get("/api/vault/meta", headers=auth(admin_token)).status_code == 200
