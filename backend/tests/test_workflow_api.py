"""Phase 10 B and C over HTTP: the inbox, search, custom fields, delegation,
approval SLAs and automations.

    HR_API_URL=http://localhost:8031 pytest tests/test_workflow_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_workflow_api.py

Each test makes its own people (and retires them); custom fields made here are
optional and switched off at the end, so other tests' employee creates are untouched.
"""
import random
import uuid
from datetime import date, timedelta

import pytest

from conftest import add_department, auth, do_login, free_weekday

TAG = uuid.uuid4().hex[:6]


@pytest.fixture
def people(client, admin_token):
    made = []

    def make(role="employee", manager_id=None, sign_in=True, **extra):
        tag = uuid.uuid4().hex[:8]
        body = {"name": f"WF {role.title()} {tag}", "email": f"wf.{tag}@company.com", "password": "Welcome@123",
                "role": role, "designation": "QA", "reporting_manager_id": manager_id, **extra}
        r = client.post("/api/employees", headers=auth(admin_token), json=body)
        assert r.status_code == 201, r.text
        p = r.json()
        made.append(p["id"])
        if sign_in:
            p["token"] = do_login(client, (body["email"], body["password"]))["access_token"]
        return p
    yield make
    for eid in reversed(made):
        if client.delete(f"/api/employees/{eid}", headers=auth(admin_token)).status_code != 204:
            client.put(f"/api/employees/{eid}", headers=auth(admin_token), json={"is_active": False})


def leave(client, who, admin_token, days=1):
    start = free_weekday(client, admin_token, who["id"], date.today() + timedelta(days=30 + random.randint(0, 300)))
    r = client.post("/api/leaves/request", headers=auth(who["token"]), json={
        "leave_type": "casual", "start_date": str(start), "end_date": str(start + timedelta(days=days - 1)),
        "reason": "Family function"})
    assert r.status_code == 201, r.text
    return r.json()


# ─────────────────────────────────────────────────────────────── 10 B

def test_the_inbox_and_search(client, admin_token, people):
    boss = people("manager")
    worker = people(manager_id=boss["id"])
    lv = leave(client, worker, admin_token)
    box = client.get("/api/inbox", headers=auth(boss["token"])).json()
    item = next(i for i in box["items"] if i["kind"] == "leave" and i["id"] == lv["id"])
    assert box["counts"]["total"] >= 1 and box["counts"]["by_kind"]["leave"] >= 1
    approve = next(a for a in item["actions"] if a["action"] == "approve")
    assert client.request(approve["method"], approve["path"], headers=auth(boss["token"])).status_code == 200
    assert not any(i["id"] == lv["id"] and i["kind"] == "leave"
                   for i in client.get("/api/inbox", headers=auth(boss["token"])).json()["items"])
    assert client.get("/api/inbox/count", headers=auth(worker["token"])).json()["total"] == 0   # nothing to approve

    found = client.get(f"/api/search?q={worker['name'][-8:]}", headers=auth(admin_token)).json()
    assert [e["id"] for e in found["employees"]] == [worker["id"]]
    assert client.get("/api/search?q=x", headers=auth(admin_token)).json() == {"employees": [], "places": []}


def test_custom_fields_on_employees(client, admin_token, people, alice_token):
    h = auth(admin_token)
    made = []
    try:
        r = client.post("/api/custom-fields", headers=h, json={"label": f"Blood group {TAG}", "type": "select",
                                                               "options": ["A+", "B+", "O+"], "employee_editable": True})
        assert r.status_code == 201, r.text
        blood = r.json()
        made.append(blood["id"])
        r = client.post("/api/custom-fields", headers=h, json={"label": f"Locker {TAG}", "type": "number"})
        locker = r.json()
        made.append(locker["id"])
        assert client.post("/api/custom-fields", headers=h, json={"label": f"Blood group {TAG}", "type": "text"}
                           ).status_code == 409                                             # same key
        assert client.post("/api/custom-fields", headers=h, json={"label": "Shoe", "type": "select"}).status_code == 422
        assert client.post("/api/custom-fields", headers=auth(alice_token),
                           json={"label": "Nope", "type": "text"}).status_code == 403

        bad = client.post("/api/employees", headers=h, json={
            "name": "Bad custom", "email": f"bad.{TAG}@company.com", "password": "Welcome@123", "role": "employee",
            "custom": {blood["key"]: "Z", locker["key"]: "big"}})
        assert bad.status_code == 422
        fields = {e["field"] for e in bad.json()["errors"]}
        assert {f"custom.{blood['key']}", f"custom.{locker['key']}"} <= fields, bad.json()

        p = people(custom={blood["key"]: "o+", locker["key"]: "12"})
        assert p["custom"] == {blood["key"]: "O+", locker["key"]: 12}
        me = client.put(f"/api/employees/{p['id']}", headers=auth(p["token"]), json={"custom": {blood["key"]: "A+"}})
        assert me.status_code == 200 and me.json()["custom"][blood["key"]] == "A+"
        assert client.put(f"/api/employees/{p['id']}", headers=auth(p["token"]),
                          json={"custom": {locker["key"]: 3}}).status_code == 422               # HR's field only
    finally:
        for fid in made:
            client.put(f"/api/custom-fields/{fid}", headers=h, json={"is_active": False})


# ─────────────────────────────────────────────────────────────── 10 C

def test_a_stand_in_approves_while_the_manager_is_away(client, admin_token, people):
    boss = people("manager")
    cover = people("manager")
    worker = people(manager_id=boss["id"])
    clerk = people(sign_in=False)
    lv = leave(client, worker, admin_token)
    assert client.put(f"/api/leaves/{lv['id']}/approve", headers=auth(cover["token"])).status_code == 403
    picks = {p["id"] for p in client.get("/api/workflow/approvers", headers=auth(boss["token"])).json()}
    assert cover["id"] in picks and worker["id"] not in picks and clerk["id"] not in picks
    assert client.get("/api/workflow/approvers", headers=auth(worker["token"])).status_code == 403

    today = date.today()
    body = {"delegate_id": cover["id"], "start_date": str(today), "end_date": str(today + timedelta(days=3)),
            "note": "On leave"}
    assert client.post("/api/workflow/delegations", headers=auth(boss["token"]),
                       json={**body, "delegate_id": clerk["id"]}).status_code == 400          # not an approver
    assert client.post("/api/workflow/delegations", headers=auth(boss["token"]),
                       json={**body, "delegate_id": boss["id"]}).status_code == 400
    assert client.post("/api/workflow/delegations", headers=auth(worker["token"]), json=body).status_code == 403
    bad = client.post("/api/workflow/delegations", headers=auth(boss["token"]),
                      json={**body, "end_date": str(today - timedelta(days=1))})
    assert bad.status_code == 422 and bad.json()["code"] == "validation_error"
    r = client.post("/api/workflow/delegations", headers=auth(boss["token"]), json=body)
    assert r.status_code == 201 and r.json()["active"], r.text
    d = r.json()
    assert any(x["id"] == d["id"] for x in client.get("/api/workflow/delegations", headers=auth(cover["token"])).json())
    assert any(n["title"] == "You are standing in for approvals"
               for n in client.get("/api/notifications/me", headers=auth(cover["token"])).json().get("notifications", []))

    assert any(i["id"] == lv["id"] for i in client.get("/api/inbox", headers=auth(cover["token"])).json()["items"])
    ok = client.put(f"/api/leaves/{lv['id']}/approve", headers=auth(cover["token"]))
    assert ok.status_code == 200, ok.text

    assert client.delete(f"/api/workflow/delegations/{d['id']}", headers=auth(cover["token"])).status_code == 403
    assert client.delete(f"/api/workflow/delegations/{d['id']}", headers=auth(boss["token"])).status_code == 204
    lv2 = leave(client, worker, admin_token)
    assert client.put(f"/api/leaves/{lv2['id']}/approve", headers=auth(cover["token"])).status_code == 403   # ended


def test_approval_sla_settings_and_run(client, admin_token, alice_token):
    h = auth(admin_token)
    before = client.get("/api/workflow/sla", headers=h).json()
    assert set(before) == {"leave", "overtime", "correction", "expense", "expense_hr", "travel", "travel_hr",
                           "headcount_plan"}
    try:
        r = client.put("/api/workflow/sla", headers=h, json={"overtime": {"remind_hours": 6, "escalate_hours": 18}})
        assert r.status_code == 200 and r.json()["overtime"] == {"remind_hours": 6, "escalate_hours": 18}
        assert client.put("/api/workflow/sla", headers=h,
                          json={"leave": {"remind_hours": 50, "escalate_hours": 10}}).status_code == 400
        assert client.put("/api/workflow/sla", headers=h, json={"leave": {"remind_hours": 0}}).status_code == 422
        run = client.post("/api/workflow/sla/run", headers=h)
        assert run.status_code == 200 and set(run.json()) == {"reminders", "escalations"}
        assert client.get("/api/workflow/sla", headers=auth(alice_token)).status_code == 403
    finally:
        client.put("/api/workflow/sla", headers=h, json=before)


def test_an_automation_runs_on_its_event(client, admin_token, people, alice_token):
    h = auth(admin_token)
    events = client.get("/api/workflow/events", headers=h).json()
    assert any(e["event"] == "employee.created" and "department" in e["fields"] for e in events)
    dept = f"Paint {TAG}"
    rule = {"name": f"Welcome kit {TAG}", "event": "employee.created",
            "conditions": [{"field": "department", "op": "eq", "value": dept}],
            "actions": [{"type": "notify", "to": "manager", "title": "{name} joins your team"},
                        {"type": "task", "to": "manager", "title": "Issue safety shoes to {name}", "due_in_days": 1,
                         "priority": "high"}]}
    assert client.post("/api/workflow/automations", headers=h, json={**rule, "event": "nope"}).status_code == 422
    assert client.post("/api/workflow/automations", headers=h, json={**rule, "actions": []}).status_code == 422
    assert client.post("/api/workflow/automations", headers=auth(alice_token), json=rule).status_code == 403
    r = client.post("/api/workflow/automations", headers=h, json=rule)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    try:
        boss = people("manager")
        add_department(client, admin_token, "Stores")
        add_department(client, admin_token, dept)
        people(manager_id=boss["id"], sign_in=False, department="Stores")        # no match
        new = people(manager_id=boss["id"], sign_in=False, department=dept)
        got = client.get(f"/api/workflow/automations/{rid}/runs", headers=h).json()
        assert len(got) == 1 and got[0]["ok"] and got[0]["detail"] == "notified 1; 1 task(s)", got
        notes = client.get("/api/notifications/me", headers=auth(boss["token"])).json().get("notifications", [])
        assert any(n["title"] == f"{new['name']} joins your team" for n in notes)
        tasks = client.get("/api/tasks/me", headers=auth(boss["token"]))
        assert tasks.status_code == 200 and any(t["title"] == f"Issue safety shoes to {new['name']}"
                                                for t in (tasks.json() if isinstance(tasks.json(), list)
                                                          else tasks.json().get("tasks", [])))
        off = client.put(f"/api/workflow/automations/{rid}", headers=h, json={"is_active": False})
        assert off.status_code == 200 and off.json()["run_count"] == 1 and off.json()["is_active"] is False
        people(sign_in=False, department=dept)
        assert len(client.get(f"/api/workflow/automations/{rid}/runs", headers=h).json()) == 1   # off: no run
    finally:
        assert client.delete(f"/api/workflow/automations/{rid}", headers=h).status_code == 204


@pytest.mark.hr_only
def test_workflow_in_the_hr_only_portal(client, admin_token):
    h = auth(admin_token)
    assert client.get("/api/inbox", headers=h).status_code == 200
    assert client.get("/api/workflow/sla", headers=h).status_code == 200
    assert client.get("/api/workflow/automations", headers=h).status_code == 200
    assert client.get("/api/custom-fields", headers=h).status_code == 200
