"""Phase 14 C over HTTP: add a laptop (serial unique), hand it over, the holder acknowledges, take it back
damaged to repair; a category owner manages only their category; labels PDF; exit charges in the F&F.

    HR_API_URL=http://localhost:8031 pytest tests/test_assets_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_assets_api.py
"""
import uuid
from datetime import date

import pytest

from conftest import auth, do_login


@pytest.fixture
def people(client, admin_token):
    made = []

    def make(role="employee"):
        tag = uuid.uuid4().hex[:8]
        body = {"name": f"AS {role.title()} {tag}", "email": f"as.{tag}@company.com", "password": "Welcome@123",
                "role": role, "designation": "QA", "monthly_salary": 30000}
        r = client.post("/api/employees", headers=auth(admin_token), json=body)
        assert r.status_code == 201, r.text
        p = r.json()
        made.append(p["id"])
        p["token"] = do_login(client, (body["email"], body["password"]))["access_token"]
        return p
    yield make
    for eid in reversed(made):
        client.put(f"/api/employees/{eid}", headers=auth(admin_token), json={"is_active": False})


def _cat(client, token, name):
    return next(c for c in client.get("/api/assets/meta", headers=auth(token)).json()["categories"] if c["name"] == name)


def test_hand_over_acknowledge_take_back(client, admin_token, people):
    h = auth(admin_token)
    worker = people()
    w = auth(worker["token"])
    serial = f"SN-{uuid.uuid4().hex[:8]}"
    lap = _cat(client, admin_token, "Laptop")
    r = client.post("/api/assets", headers=h, json={"category_id": lap["id"], "name": "Dell Latitude 5440", "serial": serial,
                                                    "cost": 72000, "purchase_date": str(date.today())})
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["tag"].startswith("LAP-") and a["status"] == "in_stock" and a["book_value"] == 72000
    dup = client.post("/api/assets", headers=h, json={"category_id": lap["id"], "name": "Again", "serial": serial})
    assert dup.status_code == 422 and dup.json()["errors"][0]["field"] == "serial"
    assert client.get("/api/assets", headers=w).status_code == 403
    assert client.get(f"/api/assets/{a['id']}", headers=w).status_code == 404

    v = client.post(f"/api/assets/{a['id']}/assign", headers=h, json={"employee_id": worker["id"]}).json()
    assert v["status"] == "assigned" and v["holder"]["id"] == worker["id"] and v["acknowledged_at"] is None
    mine = client.get("/api/assets/mine", headers=w).json()
    assert [x["id"] for x in mine] == [a["id"]] and mine[0]["can"]["acknowledge"]
    assert client.post(f"/api/assets/{a['id']}/acknowledge", headers=w).json()["acknowledged_at"]
    assert client.post(f"/api/assets/{a['id']}/return", headers=w, json={"condition": "good"}).status_code == 403

    bad = client.post(f"/api/assets/{a['id']}/return", headers=h, json={"condition": "damaged", "to": "repair"})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "note"
    v = client.post(f"/api/assets/{a['id']}/return", headers=h,
                    json={"condition": "damaged", "to": "repair", "note": "Cracked screen"}).json()
    assert v["status"] == "in_repair" and v["holder"] is None
    assert [m["kind"] for m in v["history"]] == ["added", "assigned", "acknowledged", "returned", "repair_out"]
    pdf = client.get(f"/api/assets/labels.pdf?ids={a['id']}", headers=h)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    client.post(f"/api/assets/{a['id']}/repair-back", headers=h, json={"condition": "good"})
    client.post(f"/api/assets/{a['id']}/retire", headers=h, json={"note": "test"})


def test_a_category_owner_and_an_exit_charge(client, admin_token, people):
    h = auth(admin_token)
    owner = people()
    leaver = people()
    phone = _cat(client, admin_token, "Phone")
    keep = phone.get("owners") or []
    try:
        assert client.put(f"/api/assets/categories/{phone['id']}", headers=h, json={"owners": [owner["id"]]}).status_code == 200
        o = auth(owner["token"])
        assert client.get("/api/assets/meta", headers=o).json()["manager"] is True
        p = client.post("/api/assets", headers=o, json={"category_id": phone["id"], "name": "Redmi 13", "cost": 12000,
                                                         "purchase_date": str(date.today())}).json()
        veh = _cat(client, admin_token, "Vehicle")
        assert client.post("/api/assets", headers=o, json={"category_id": veh["id"], "name": "Tata Ace"}).status_code == 403
        assert all(x["category"]["id"] == phone["id"] for x in client.get("/api/assets", headers=o).json())
        client.post(f"/api/assets/{p['id']}/assign", headers=o, json={"employee_id": leaver["id"]})
        assert client.put(f"/api/assets/{p['id']}/exit-charge", headers=o, json={"amount": 0}).status_code == 403
        pre = client.post("/api/compliance/settlements/preview", headers=h, json={
            "employee_id": leaver["id"], "last_working_day": str(date.today()), "reason": "resignation"})
        assert pre.status_code == 200, pre.text
        item = next(i for i in pre.json()["items"] if i["code"] == f"asset:{p['id']}")
        assert item["amount"] == -12000
        bad = client.put(f"/api/assets/{p['id']}/exit-charge", headers=h, json={"amount": 500})
        assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "note"
        client.put(f"/api/assets/{p['id']}/exit-charge", headers=h, json={"amount": 0, "note": "Old phone"})
        pre = client.post("/api/compliance/settlements/preview", headers=h, json={
            "employee_id": leaver["id"], "last_working_day": str(date.today()), "reason": "resignation"}).json()
        assert not any(i["code"] == f"asset:{p['id']}" for i in pre["items"])
        client.post(f"/api/assets/{p['id']}/return", headers=o, json={"condition": "good"})
        client.post(f"/api/assets/{p['id']}/retire", headers=o, json={"note": "test"})
    finally:
        client.put(f"/api/assets/categories/{phone['id']}", headers=h, json={"owners": keep})


def test_the_assets_import_template(client, admin_token):
    kinds = client.get("/api/imports/kinds", headers=auth(admin_token)).json()
    keys = [k.get("kind") or k.get("key") for k in (kinds if isinstance(kinds, list) else kinds.get("kinds", []))]
    assert "assets" in keys or "assets" in str(kinds)
    t = client.get("/api/imports/assets/template.xlsx", headers=auth(admin_token))
    assert t.status_code == 200 and t.content[:2] == b"PK"


@pytest.mark.hr_only
def test_assets_in_the_hr_only_portal(client, admin_token):
    assert client.get("/api/assets/meta", headers=auth(admin_token)).status_code == 200
    assert client.get("/api/assets", headers=auth(admin_token)).status_code == 200
