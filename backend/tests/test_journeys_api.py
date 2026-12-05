"""Phase 11 A over HTTP: journey templates, owners, journeys and tasks.

    HR_API_URL=http://localhost:8031 pytest tests/test_journeys_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_journeys_api.py

Each test makes its own people and templates (and retires them).
"""
import uuid
from datetime import date, timedelta

import pytest

from conftest import auth, do_login

TAG = uuid.uuid4().hex[:6]


@pytest.fixture
def people(client, admin_token):
    made = []

    def make(role="employee", manager_id=None, sign_in=True, **extra):
        tag = uuid.uuid4().hex[:8]
        body = {"name": f"JR {role.title()} {tag}", "email": f"jr.{tag}@company.com", "password": "Welcome@123",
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


@pytest.fixture
def templates(client, admin_token):
    made = []

    def make(**body):
        r = client.post("/api/journeys/templates", headers=auth(admin_token), json=body)
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        return r.json()
    yield make
    for tid in made:
        if client.delete(f"/api/journeys/templates/{tid}", headers=auth(admin_token)).status_code != 204:
            client.put(f"/api/journeys/templates/{tid}", headers=auth(admin_token), json={"is_active": False})


STEPS = [
    {"title": "Choose a buddy", "owner": "manager", "offset_days": -3},
    {"title": "Accept the rules", "owner": "employee", "offset_days": 0, "type": "acknowledge",
     "config": {"text": "I accept the safety rules"}},
    {"title": "Work permit", "owner": "hr", "offset_days": 0, "type": "upload"},
    {"title": "Laptop", "owner": "manager", "offset_days": 1, "type": "issue_asset", "required": False},
]


def test_templates_are_checked_and_seeded(client, admin_token, alice_token, templates):
    h = auth(admin_token)
    names = {t["name"] for t in client.get("/api/journeys/templates", headers=h).json()}
    assert {"India factory worker", "India staff", "Gulf worker", "Contractor"} <= names
    assert client.get("/api/journeys/templates", headers=auth(alice_token)).status_code == 403
    meta = client.get("/api/journeys/meta", headers=auth(alice_token)).json()
    assert "issue_ppe" in meta["types"] and meta["labels"]["owners"]["buddy"] == "Their buddy"

    bad = client.post("/api/journeys/templates", headers=h, json={"name": f"Bad {TAG}", "steps": [
        {"title": "PPE", "type": "issue_ppe", "config": {"items": []}},
        {"title": "Form", "type": "form", "config": {"fields": [f"nope_{TAG}"]}}]})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"].startswith("steps.0")
    bad2 = client.post("/api/journeys/templates", headers=h, json={"name": f"Bad {TAG}", "steps": [
        {"title": "Form", "type": "form", "config": {"fields": [f"nope_{TAG}"]}}]})
    assert bad2.status_code == 422 and bad2.json()["errors"][0]["field"] == "steps.0.config.fields"
    assert client.post("/api/journeys/templates", headers=h, json={"name": f"Bad {TAG}", "conditions": {"shoe": 1},
                                                                     "steps": STEPS}).status_code == 422
    t = templates(name=f"Plant {TAG}", conditions={"pay_basis": ["daily"]}, steps=STEPS)
    assert [s["title"] for s in t["steps"]] == [s["title"] for s in STEPS] and t["conditions"] == {"pay_basis": ["daily"]}
    copy = client.post(f"/api/journeys/templates/{t['id']}/copy", headers=h)
    assert copy.status_code == 201 and copy.json()["is_active"] is False and len(copy.json()["steps"]) == 4
    assert client.delete(f"/api/journeys/templates/{copy.json()['id']}", headers=h).status_code == 204


def test_a_journey_from_start_to_finish(client, admin_token, people, templates):
    h = auth(admin_token)
    boss = people("manager")
    worker = people(manager_id=boss["id"])
    outsider = people()
    t = templates(name=f"Flow {TAG}", steps=STEPS)
    joining = date.today() + timedelta(days=5)
    body = {"employee_id": worker["id"], "template_id": t["id"], "anchor_date": str(joining)}
    assert client.post("/api/journeys", headers=auth(boss["token"]), json=body).status_code == 403   # HR starts it
    r = client.post("/api/journeys", headers=h, json=body)
    assert r.status_code == 201, r.text
    j = r.json()
    assert client.post("/api/journeys", headers=h, json=body).status_code == 409                    # one at a time
    tasks = {x["title"]: x for x in j["tasks"]}
    assert tasks["Choose a buddy"]["due_date"] == str(joining - timedelta(days=3))
    assert tasks["Choose a buddy"]["assignee"]["id"] == boss["id"] and tasks["Work permit"]["assignee"] is None

    mine = client.get("/api/journeys/tasks/mine", headers=auth(boss["token"])).json()
    assert {x["title"] for x in mine if x["journey_id"] == j["id"]} == {"Choose a buddy", "Laptop"}
    inbox = client.get("/api/inbox", headers=auth(boss["token"])).json()["items"]
    buddy = next(i for i in inbox if i["kind"] == "journey_task" and i["id"] == tasks["Choose a buddy"]["id"])
    assert buddy["overdue"] is False and buddy["actions"][0]["path"].endswith("/done")

    tid = lambda name: tasks[name]["id"]  # noqa: E731
    assert client.post(f"/api/journeys/tasks/{tid('Choose a buddy')}/done", headers=auth(outsider["token"]),
                       json={}).status_code == 403
    assert client.post(f"/api/journeys/tasks/{tid('Choose a buddy')}/skip", headers=auth(boss["token"]),
                       json={"note": "busy"}).status_code == 403                                    # required: HR only
    ok = client.post(buddy["actions"][0]["path"], headers=auth(boss["token"]), json={"note": "Gopal"})
    assert ok.status_code == 200 and ok.json()["status"] == "done"
    assert client.post(f"/api/journeys/tasks/{tid('Accept the rules')}/done", headers=h, json={}).status_code == 403
    acc = client.post(f"/api/journeys/tasks/{tid('Accept the rules')}/done", headers=auth(worker["token"]), json={})
    assert acc.status_code == 200 and acc.json()["evidence"]["accepted"]["text"] == "I accept the safety rules"

    permit = tid("Work permit")
    assert client.post(f"/api/journeys/tasks/{permit}/done", headers=h, json={}).status_code == 409   # no file yet
    f = client.post(f"/api/journeys/tasks/{permit}/file", headers=h, files={"file": ("permit.exe", b"MZ..", "application/octet-stream")})
    assert f.status_code == 415
    fake = client.post(f"/api/journeys/tasks/{permit}/file", headers=h, files={"file": ("permit.pdf", b"hello", "application/pdf")})
    assert fake.status_code == 415 and "not really" in fake.json()["detail"]
    real = client.post(f"/api/journeys/tasks/{permit}/file", headers=h,
                       files={"file": ("permit.pdf", b"%PDF-1.4 test", "application/pdf")})
    assert real.status_code == 200 and real.json()["evidence"]["file"]["name"] == "permit.pdf"
    assert client.get(f"/api/journeys/tasks/{permit}/file", headers=h).content == b"%PDF-1.4 test"
    assert client.get(f"/api/journeys/tasks/{permit}/file", headers=auth(outsider["token"])).status_code == 404
    assert client.post(f"/api/journeys/tasks/{permit}/done", headers=h, json={}).status_code == 200

    own = client.get(f"/api/journeys/{j['id']}", headers=auth(worker["token"]))
    assert own.status_code == 200
    seen = {x["title"]: x for x in own.json()["tasks"]}
    assert seen["Choose a buddy"]["note"] is None and seen["Work permit"]["evidence"] is None   # HR's, not theirs
    assert seen["Accept the rules"]["evidence"]["accepted"]                                      # their own step stays
    assert {x["title"]: x for x in client.get(f"/api/journeys/{j['id']}", headers=h).json()["tasks"]}["Choose a buddy"]["note"] == "Gopal"
    assert client.get(f"/api/journeys/tasks/{permit}/file", headers=auth(worker["token"])).status_code == 404
    assert client.get(f"/api/journeys/{j['id']}", headers=auth(outsider["token"])).status_code == 404
    laptop = tid("Laptop")
    assert client.post(f"/api/journeys/tasks/{laptop}/done", headers=auth(boss["token"]), json={}).status_code == 422
    sk = client.post(f"/api/journeys/tasks/{laptop}/skip", headers=auth(boss["token"]), json={"note": "Shop floor job"})
    assert sk.status_code == 200
    done = client.get(f"/api/journeys/{j['id']}", headers=h).json()
    assert done["status"] == "completed" and done["progress"] == 100
    assert client.delete(f"/api/journeys/templates/{t['id']}", headers=h).status_code == 409        # it was used


def test_moving_cancelling_and_owners(client, admin_token, people, templates):
    h = auth(admin_token)
    boss = people("manager")
    worker = people(manager_id=boss["id"])
    it_person = people(sign_in=False)
    t = templates(name=f"Move {TAG}", steps=[{"title": "Accounts", "owner": "it", "offset_days": -5}])
    j = client.post("/api/journeys", headers=h, json={"employee_id": worker["id"], "template_id": t["id"],
                                                       "anchor_date": str(date.today() + timedelta(days=20))}).json()
    assert j["tasks"][0]["assignee"] is None or j["tasks"][0]["assignee"]["id"] != it_person["id"]
    before = client.get("/api/journeys/owners", headers=h).json()
    try:
        bad = client.put("/api/journeys/owners", headers=h, json=[{"owner": "it", "person_id": it_person["id"]},
                                                                   {"owner": "it", "person_id": boss["id"]}])
        assert bad.status_code == 400
        assert client.put("/api/journeys/owners", headers=h,
                          json=[{"owner": "it", "person_id": it_person["id"]}]).status_code == 200
        moved = client.get(f"/api/journeys/{j['id']}", headers=h).json()
        assert moved["tasks"][0]["assignee"]["id"] == it_person["id"]                     # open tasks follow
    finally:
        client.put("/api/journeys/owners", headers=h, json=[{"owner": o["owner"], "location_id": o["location_id"],
                                                             "person_id": o["person"]["id"]} for o in before])
    later = date.today() + timedelta(days=30)
    assert client.put(f"/api/journeys/{j['id']}", headers=auth(boss["token"]),
                      json={"anchor_date": str(later)}).status_code == 403
    r = client.put(f"/api/journeys/{j['id']}", headers=h, json={"anchor_date": str(later)})
    assert r.status_code == 200 and r.json()["tasks"][0]["due_date"] == str(later - timedelta(days=5))
    assert client.put(f"/api/journeys/{j['id']}", headers=auth(boss["token"]),
                      json={"buddy_id": worker["id"]}).status_code == 400                # not themself
    assert client.post(f"/api/journeys/{j['id']}/cancel", headers=h, json={"note": " "}).status_code == 422
    c = client.post(f"/api/journeys/{j['id']}/cancel", headers=h, json={"note": "Did not join"})
    assert c.status_code == 200 and c.json()["status"] == "cancelled"
    assert client.post(f"/api/journeys/tasks/{j['tasks'][0]['id']}/done", headers=h, json={}).status_code == 409
    run = client.post("/api/journeys/run", headers=h)
    assert run.status_code == 200 and set(run.json()) == {"auto", "reminders", "escalations"}


@pytest.mark.hr_only
def test_journeys_in_the_hr_only_portal(client, admin_token):
    h = auth(admin_token)
    assert client.get("/api/journeys/templates", headers=h).status_code == 200
    assert client.get("/api/journeys", headers=h).status_code == 200
    assert client.get("/api/journeys/tasks/mine", headers=h).status_code == 200
