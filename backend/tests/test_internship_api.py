"""Internships over HTTP: who may do what, the review by the mentor, the intern's own view
without ratings, completing with the certificate released, the company's stipend rules and
the apprentice seats.

    HR_API_URL=http://localhost:8041 pytest tests/test_internship_api.py
"""
from datetime import date, timedelta

from conftest import auth
from test_journeys_api import people  # noqa: F401  (fixture: makes and removes people)

GOOD = {"learning": 4, "quality": 3, "attitude": 5, "attendance": 4}


def test_an_internship_from_start_to_certificate(client, admin_token, people):
    h = auth(admin_token)
    mentor = people("manager")
    intern = people(manager_id=mentor["id"], employment_type="intern")
    outsider = people("manager")
    body = {"employee_id": intern["id"], "end_date": str(date.today() + timedelta(days=5)), "mentor_id": mentor["id"],
            "stipend": 8000, "college": {"name": "COEP", "coordinator_email": "tp@coep.ac.in"}}
    assert client.post("/api/internships", headers=auth(mentor["token"]), json=body).status_code == 403
    bad = client.post("/api/internships", headers=h, json={**body, "end_date": str(date.today() - timedelta(days=3))})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "end_date"
    r = client.post("/api/internships", headers=h, json=body)
    assert r.status_code == 201, r.text
    i = r.json()
    assert i["status"] == "active" and i["stipend"] == 8000 and [x["kind"] for x in i["reviews"]] == ["mid", "final"]
    emp = client.get(f"/api/employees/{intern['id']}", headers=h).json()
    assert emp["pay_basis"] == "stipend" and emp["employment_type"] == "intern"

    # who sees it
    assert any(x["id"] == i["id"] for x in client.get("/api/internships", headers=auth(mentor["token"])).json())
    assert client.get(f"/api/internships/{i['id']}", headers=auth(outsider["token"])).status_code == 404
    assert client.get("/api/internships", headers=auth(intern["token"])).status_code == 403

    # goals and the final review by the mentor
    assert client.put(f"/api/internships/{i['id']}/goals", headers=auth(outsider["token"]),
                      json={"goals": ["x"]}).status_code == 404
    g = client.put(f"/api/internships/{i['id']}/goals", headers=auth(mentor["token"]),
                   json={"goals": ["Build the stock report", "Learn the ERP"]})
    assert g.status_code == 200 and len(g.json()["goals"]) == 2
    goals = g.json()["goals"]
    final = next(x for x in g.json()["reviews"] if x["kind"] == "final")
    miss = client.post(f"/api/internships/reviews/{final['id']}", headers=auth(mentor["token"]),
                       json={"ratings": GOOD, "goals": {str(goals[0]["id"]): "achieved"}})
    assert miss.status_code == 422 and miss.json()["errors"][0]["field"] == f"goals.{goals[1]['id']}"
    done = client.post(f"/api/internships/reviews/{final['id']}", headers=auth(mentor["token"]),
                       json={"ratings": GOOD, "goals": {str(goals[0]["id"]): "achieved", str(goals[1]["id"]): "partly"},
                             "comment": "Careful and quick"})
    assert done.status_code == 200 and done.json()["status"] == "submitted"

    # the intern: dates, mentor, goals and outcomes, never the ratings or the comment
    me = client.get("/api/internships/me", headers=auth(intern["token"])).json()
    assert me["mentor"]["id"] == mentor["id"] and [x["outcome"] for x in me["goals"]] == ["achieved", "partly"]
    assert "Careful" not in str(me) and "ratings" not in str(me["reviews"]) and "history" not in me

    # complete: the certificate is released to them
    assert client.post(f"/api/internships/{i['id']}/complete", headers=auth(mentor["token"])).status_code == 403
    c = client.post(f"/api/internships/{i['id']}/complete", headers=h)
    assert c.status_code == 200 and c.json()["status"] == "completed" and c.json()["certificate_id"]
    docs = client.get(f"/api/documents/list/{intern['id']}", headers=auth(intern["token"])).json()
    items = docs if isinstance(docs, list) else docs.get("documents", docs.get("items", []))
    assert any(d.get("document_type") == "internship_certificate" for d in items)
    assert client.post(f"/api/internships/{i['id']}/complete", headers=h).status_code == 409


def test_rules_and_apprentice_seats(client, admin_token, people):
    h = auth(admin_token)
    boss = people("manager")
    ents = client.get("/api/org/entities", headers=h).json()
    ent = next(e for e in ents if e.get("is_default")) if any(e.get("is_default") for e in ents) else ents[0]
    before = client.get(f"/api/internships/rules/{ent['id']}", headers=h).json()
    assert before["stipend_pf"] in (True, False)
    assert client.get(f"/api/internships/rules/{ent['id']}", headers=auth(boss["token"])).status_code == 403
    assert client.put(f"/api/internships/rules/{ent['id']}", headers=h,
                      json={"intern_casual_days_per_month": 9}).status_code == 422
    keep = {k: before[k] for k in ("stipend_pf", "stipend_esi", "stipend_tds", "stipend_pt", "intern_casual_days_per_month")}
    assert client.put(f"/api/internships/rules/{ent['id']}", headers=h, json=keep).json()["stipend_tds"] == keep["stipend_tds"]
    seats = client.get("/api/internships/apprentice-seats", headers=h).json()
    assert seats and {"workforce", "allowed", "minimum", "status"} <= set(seats[0])
    site = seats[0]["location_id"]
    assert client.put(f"/api/internships/apprentice-seats/{site}", headers=h,
                      json={"quota_percent": 20}).status_code == 422
    assert client.put(f"/api/internships/apprentice-seats/{site}", headers=h,
                      json={"quota_percent": 2.5, "stipend_floors": {"9": 1000}}).status_code == 422
    ok = client.put(f"/api/internships/apprentice-seats/{site}", headers=h,
                    json={"quota_percent": seats[0]["quota_percent"], "stipend_floors": seats[0]["stipend_floors"]})
    assert ok.status_code == 200
