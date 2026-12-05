"""Phase 14 B over HTTP: a ticket with a photo, the owner's internal note and reply, solve and rate;
a grievance only the committee sees (HR gets 404); articles and suggestions; HR-only settings.

    HR_API_URL=http://localhost:8031 pytest tests/test_helpdesk_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_helpdesk_api.py
"""
import uuid

import pytest

from conftest import auth, do_login

JPG = b"\xff\xd8\xff\xe0" + b"5" * 200


@pytest.fixture
def people(client, admin_token):
    made = []

    def make(role="employee"):
        tag = uuid.uuid4().hex[:8]
        body = {"name": f"HD {role.title()} {tag}", "email": f"hd.{tag}@company.com", "password": "Welcome@123",
                "role": role, "designation": "QA"}
        r = client.post("/api/employees", headers=auth(admin_token), json=body)
        assert r.status_code == 201, r.text
        p = r.json()
        made.append(p["id"])
        p["token"] = do_login(client, (body["email"], body["password"]))["access_token"]
        return p
    yield make
    for eid in reversed(made):
        client.delete(f"/api/help/committee/{eid}", headers=auth(admin_token))
        client.put(f"/api/employees/{eid}", headers=auth(admin_token), json={"is_active": False})


def _cat(client, token, name):
    return next(c for c in client.get("/api/help/categories", headers=auth(token)).json() if c["name"] == name)


def test_a_ticket_from_raise_to_rating(client, admin_token, people):
    h = auth(admin_token)
    owner = people()
    worker = people()
    outsider = people()
    w = auth(worker["token"])
    it = next(c for c in client.get("/api/help/admin/categories", headers=h).json() if c["name"] == "IT")
    keep = it["owners"]
    try:
        r = client.put(f"/api/help/admin/categories/{it['id']}", headers=h, json={"owners": {"all": [owner["id"]]}})
        assert r.status_code == 200 and r.json()["owners"] == {"all": [owner["id"]]}
        bad = client.post("/api/help/tickets", headers=w, data={"category_id": it["id"], "subject": "Laptop", "description": "x"})
        assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "description"
        assert client.post("/api/help/tickets", headers=w, data={"category_id": it["id"], "subject": "Laptop",
                                                                 "description": "It does not start"},
                           files=[("files", ("a.exe", b"MZ\x90", "application/octet-stream"))]).status_code == 415
        r = client.post("/api/help/tickets", headers=w, data={"category_id": it["id"], "subject": "Laptop",
                                                              "description": "It does not start since morning"},
                        files=[("files", ("photo.jpg", JPG, "image/jpeg"))])
        assert r.status_code == 201, r.text
        t = r.json()
        assert t["number"].startswith("HD-") and t["status"] == "open" and t["response_due"]
        msg = t["messages"][0]
        assert client.get(msg["files"][0]["url"], headers=w).content == JPG
        assert client.get(f"/api/help/tickets/{t['id']}", headers=auth(outsider["token"])).status_code == 404

        o = auth(owner["token"])
        assert any(x["id"] == t["id"] for x in client.get("/api/help/tickets?scope=queue", headers=o).json())
        inbox = client.get("/api/inbox", headers=o).json()["items"]
        assert any(i["kind"] == "help" and i["id"] == t["id"] for i in inbox)
        assert client.post(f"/api/help/tickets/{t['id']}/messages", headers=w,
                           data={"body": "secret", "internal": "true"}).status_code == 403
        client.post(f"/api/help/tickets/{t['id']}/messages", headers=o, data={"body": "Vendor call booked", "internal": "true"})
        v = client.post(f"/api/help/tickets/{t['id']}/messages", headers=o, data={"body": "Hold the power button 10 s"}).json()
        assert v["status"] == "in_progress" and v["first_response_at"] and v["assignee"]["id"] == owner["id"]
        mine = client.get(f"/api/help/tickets/{t['id']}", headers=w).json()
        assert all(m["kind"] != "note" for m in mine["messages"]) and mine["can"]["note"] is False
        assert client.post(f"/api/help/tickets/{t['id']}/assign", headers=o,
                           json={"assignee_id": outsider["id"]}).json()["errors"][0]["field"] == "assignee_id"
        assert client.post(f"/api/help/tickets/{t['id']}/status", headers=o, json={"status": "resolved"}).json()["status"] == "resolved"
        assert client.post(f"/api/help/tickets/{t['id']}/rate", headers=w, json={"rating": 9}).status_code == 422
        done = client.post(f"/api/help/tickets/{t['id']}/rate", headers=w, json={"rating": 5, "comment": "Fast"}).json()
        assert done["status"] == "closed" and done["rating"] == 5
    finally:
        client.put(f"/api/help/admin/categories/{it['id']}", headers=h, json={"owners": keep})


def test_a_grievance_is_only_for_the_committee(client, admin_token, people):
    h = auth(admin_token)
    member = people("manager")
    worker = people()
    assert client.post("/api/help/committee", headers=h, json={"member_id": member["id"]}).status_code == 201
    g = _cat(client, worker["token"], "Grievance (confidential)")
    t = client.post("/api/help/tickets", headers=auth(worker["token"]), data={
        "category_id": g["id"], "subject": "Line supervisor", "description": "Shouts at the women on the line daily",
        "anonymous": "true"}).json()
    assert client.get(f"/api/help/tickets/{t['id']}", headers=h).status_code == 404             # HR at large: no
    seen = client.get(f"/api/help/tickets/{t['id']}", headers=auth(member["token"]))
    assert seen.status_code == 200 and seen.json()["employee"] is None
    assert not any(x["id"] == t["id"] for x in client.get("/api/help/tickets?scope=queue", headers=h).json())
    s = client.post("/api/help/suggest", headers=auth(worker["token"]), json={"q": "supervisor shouts", "category_id": g["id"]})
    assert s.json()["ai"] == "skipped"
    client.post(f"/api/help/tickets/{t['id']}/status", headers=auth(worker["token"]), json={"status": "withdrawn"})


def test_articles_suggestions_and_settings(client, admin_token, alice_token):
    h = auth(admin_token)
    tag = uuid.uuid4().hex[:6]
    bad = client.post("/api/help/articles", headers=h, json={"title": "Hi", "body": "short"})
    assert bad.status_code == 422
    a = client.post("/api/help/articles", headers=h, json={"title": f"Canteen timings {tag}", "status": "published",
                                                           "body": f"The canteen {tag} opens at 12:30 for lunch."}).json()
    try:
        assert client.post("/api/help/articles", headers=auth(alice_token), json={"title": "x" * 5, "body": "y" * 20}).status_code == 403
        s = client.post("/api/help/suggest", headers=auth(alice_token), json={"q": f"canteen {tag} lunch time", "ai": False}).json()
        assert s["results"][0]["id"] == a["id"] and s["ai"] == "off"
        assert client.post("/api/help/deflect", headers=auth(alice_token),
                           json={"q": "canteen", "article_ids": [a["id"]], "helped": True}).status_code == 204
        assert client.get(f"/api/help/articles/{a['id']}", headers=auth(alice_token)).json()["helpful"] == 1
    finally:
        client.delete(f"/api/help/articles/{a['id']}", headers=h)
    assert client.get("/api/help/settings", headers=auth(alice_token)).status_code == 403
    bad = client.put("/api/help/settings", headers=h, json={"start": "25:00"})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "start"
    rep = client.get("/api/help/report?start=2026-01-01&end=2026-12-31", headers=h)
    assert rep.status_code == 200 and "rows" in rep.json()


@pytest.mark.hr_only
def test_helpdesk_in_the_hr_only_portal(client, admin_token):
    assert client.get("/api/help/categories", headers=auth(admin_token)).status_code == 200
    assert client.get("/api/help/tickets?scope=queue", headers=auth(admin_token)).status_code == 200
