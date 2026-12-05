"""Phase 12 over HTTP: who sees and does what, a check-in, a manager's extension that HR
approves (with the letter released to the employee), the employee's own view without
ratings, and the policy form's checks.

    HR_API_URL=http://localhost:8041 pytest tests/test_probation_api.py
"""
from datetime import date, timedelta

from conftest import auth
from test_journeys_api import people  # noqa: F401  (fixture: makes and removes people)

GOOD = {"attendance": 4, "skill": 3, "safety": 5, "behaviour": 4}


def test_a_probation_from_start_to_extension(client, admin_token, people):
    h = auth(admin_token)
    boss = people("manager")
    worker = people(manager_id=boss["id"], join_date=str(date.today() - timedelta(days=35)))
    outsider = people("manager")
    assert client.post(f"/api/probation/employees/{worker['id']}/start", headers=auth(boss["token"]), json={}).status_code == 403
    r = client.post(f"/api/probation/employees/{worker['id']}/start", headers=h, json={})
    assert r.status_code == 200, r.text
    view = r.json()
    assert view["status"] == "probation" and [x["kind"] for x in view["reviews"]][-1] == "decision"
    assert client.post(f"/api/probation/employees/{worker['id']}/start", headers=h, json={}).status_code == 409

    # the list: HR and the manager see them, another manager doesn't, an employee may not look
    assert any(x["id"] == worker["id"] for x in client.get("/api/probation?view=all", headers=h).json()["items"])
    mine = client.get("/api/probation?view=all", headers=auth(boss["token"])).json()
    assert [x["id"] for x in mine["items"]] == [worker["id"]] and mine["counts"]["overdue"] == 0   # nothing made late
    assert mine["items"][0]["next"]["due_date"] == str(date.today())                               # the missed day 30: today
    assert client.get("/api/probation", headers=auth(outsider["token"])).json()["items"] == []
    assert client.get("/api/probation", headers=auth(worker["token"])).status_code == 403

    # the day-30 check-in, by the manager; the employee and another manager can't open it
    first = view["reviews"][0]
    assert client.get(f"/api/probation/reviews/{first['id']}", headers=auth(worker["token"])).status_code == 404
    assert client.get(f"/api/probation/reviews/{first['id']}", headers=auth(outsider["token"])).status_code == 404
    form = client.get(f"/api/probation/reviews/{first['id']}", headers=auth(boss["token"])).json()
    assert form["kind"] == "checkin" and not form["overdue"] and "present" in form["attendance"]
    bad = client.post(f"/api/probation/reviews/{first['id']}/submit", headers=auth(boss["token"]),
                      json={"ratings": {"attendance": 6}})
    assert bad.status_code == 422 and {"ratings.attendance", "ratings.skill"} <= {e["field"] for e in bad.json()["errors"]}
    ok = client.post(f"/api/probation/reviews/{first['id']}/submit", headers=auth(boss["token"]),
                     json={"ratings": GOOD, "comment": "Quick learner, careless with gloves"})
    assert ok.status_code == 200 and ok.json()["status"] == "submitted"

    # the decision: the manager recommends an extension, HR approves it
    decision = next(x for x in view["reviews"] if x["kind"] == "decision")
    too_long = client.post(f"/api/probation/reviews/{decision['id']}/recommend", headers=auth(boss["token"]),
                           json={"outcome": "extend", "reason": "More time on the press", "extend_days": 999})
    assert too_long.status_code == 422 and too_long.json()["errors"][0]["field"] == "extend_days"
    rec = client.post(f"/api/probation/reviews/{decision['id']}/recommend", headers=auth(boss["token"]),
                      json={"outcome": "extend", "reason": "More time on the press", "extend_days": 30})
    assert rec.status_code == 200 and rec.json()["status"] == "pending_hr"
    inbox = client.get("/api/inbox", headers=h).json()["items"]
    item = next(i for i in inbox if i["kind"] == "probation_decision" and i["id"] == rec.json()["id"])
    assert client.post(item["actions"][0]["path"], headers=auth(boss["token"]), json={}).status_code == 403   # HR only
    done = client.post(item["actions"][0]["path"], headers=h, json={"note": "Agreed"})
    assert done.status_code == 200 and done.json()["status"] == "approved" and done.json()["document_id"]

    # the employee: the outcome and the letter, never the ratings or the reasons
    me = client.get("/api/probation/me", headers=auth(worker["token"])).json()
    assert me["status"] == "probation" and me["decisions"][0]["outcome"] == "extend"
    assert "gloves" not in str(me) and "press" not in str(me) and "Agreed" not in str(me)
    own = client.get(f"/api/probation/employees/{worker['id']}", headers=auth(worker["token"])).json()
    assert "reviews" not in own
    docs = client.get(f"/api/documents/list/{worker['id']}", headers=auth(worker["token"])).json()
    items = docs if isinstance(docs, list) else docs.get("documents", docs.get("items", []))
    assert any(d.get("document_type") == "probation_extension_letter" for d in items)


def test_the_policy_form_is_checked(client, admin_token, people):
    h = auth(admin_token)
    pols = client.get("/api/probation/policies", headers=h).json()
    assert pols and all("length_days" in p for p in pols)
    boss = people("manager")
    assert client.get("/api/probation/policies", headers=auth(boss["token"])).status_code == 403
    ent = pols[0]["entity_id"]
    bad = client.put(f"/api/probation/policies/{ent}", headers=h, json={"length_days": 60, "checkin_days": [30, 90]})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "checkin_days"
    assert client.put(f"/api/probation/policies/{ent}", headers=h, json={"length_days": 3}).status_code == 422
    before = next(p for p in pols if p["entity_id"] == ent and p["employment_type"] is None)
    keep = {k: before[k] for k in ("length_days", "checkin_days", "max_extension_days", "notice_days",
                                   "decision_lead_days", "leave_after_confirmation", "loans_after_confirmation")}
    r = client.put(f"/api/probation/policies/{ent}", headers=h, json={**keep, "notice_days": keep["notice_days"]})
    assert r.status_code == 200 and r.json()["length_days"] == keep["length_days"]
