"""Roadmap 33: the gate. Gate passes (ask, approve, out / in, short-leave hours, not back), visitors (at the gate,
host answers, safety, invite code, inside now, blanking), material passes (approve, out, part back, overdue, assets),
the inbox, WhatsApp and the routes.

    pytest tests/test_gate.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException

from app.models.asset import Asset, AssetCategory, AssetMovement
from app.models.gate import GatePass, MaterialPass, Visitor
from app.models.messaging import MessageLog
from app.models.notification import Notification
from app.services import gate, inbox, messaging
from app.services import wa_selfservice as wa
from app.services.leave_policy import short_allowance
from test_punches import clock, db, make_employee, office  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
DAY = date(2026, 12, 2)


@pytest.fixture
def people(db, clock, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "FILES_DIR", str(tmp_path / "gate"))
    clock(datetime(2026, 12, 2, 11, 0))                     # 11:00 at the Head Office (IST)
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    guard = make_employee(db, "Guard")
    hr = make_employee(db, "Hr", role="admin")
    site = office(db)
    for e in (boss, ravi, guard, hr):
        e.location_id = site.id
    guard.gate_location_id = site.id
    db.commit()
    return {"boss": boss, "ravi": ravi, "guard": guard, "hr": hr, "site": site}


def ask(db, emp, **kw):
    return gate.request_pass(db, emp, {"kind": "personal", "out_time": "12:00", "back_time": "13:00", **kw})


def notes(db, emp):
    return [n.title for n in db.query(Notification).filter_by(employee_id=emp.id).order_by(Notification.id)]


def err(fn, *a, **kw):
    with pytest.raises(HTTPException) as e:
        fn(*a, **kw)
    return e.value


def test_gate_pass_ask_approve_out_in(db, people):
    ravi, boss, guard = people["ravi"], people["boss"], people["guard"]
    assert err(gate.request_pass, db, ravi, {"kind": "fun", "out_time": "12:00", "back_time": "13:00"}).status_code == 422
    assert err(ask, db, ravi, back_time="12:05").status_code == 422                     # under 10 minutes
    assert err(ask, db, ravi, out_time="08:00", back_time="17:00").status_code == 422   # over 8 hours
    assert err(ask, db, ravi, day="2026-12-01").status_code == 422                     # yesterday
    assert err(ask, db, ravi, out_time="09:00", back_time="10:00").status_code == 422  # already past today
    p = ask(db, ravi, reason="Bank work")
    assert p.status == "pending" and p.day == DAY and not p.over_allowance
    assert "Gate pass: Ravi" in notes(db, boss)
    assert err(ask, db, ravi).status_code == 422                                        # one a day
    assert err(gate.mark_out, db, guard, p).status_code == 409                          # not approved yet
    assert err(gate.decide_pass, db, guard, p, True).status_code == 403                 # not the manager
    assert err(gate.decide_pass, db, ravi, p, True).status_code == 403                  # not their own
    gate.decide_pass(db, boss, p, True)
    assert p.status == "approved" and p.approver_id == boss.id
    assert "Gate pass approved" in notes(db, ravi)
    assert err(gate.mark_out, db, ravi, p).status_code == 403                           # no gate duty
    gate.mark_out(db, guard, p)
    assert p.status == "out" and p.out_by == guard.id
    p.out_at = datetime.utcnow() - timedelta(minutes=75)
    gate.mark_in(db, guard, p)
    assert p.status == "back" and p.minutes == 75
    assert short_allowance(db, ravi.id, 2026, 12)["used_hours"] == 1.25                 # the short-leave hours
    v = gate.pass_view(db, p)
    assert v["status"] == "back" and v["minutes"] == 75 and v["out_time"] == "12:00"


def test_hr_decides_without_a_manager_and_official_time_is_free(db, people):
    hr, guard = people["hr"], people["guard"]
    lone = make_employee(db, "Lone")
    lone.location_id = people["site"].id
    db.commit()
    p = ask(db, lone, kind="official")
    assert "Gate pass: Lone" in notes(db, hr)
    gate.decide_pass(db, hr, p, False, "Send someone else")
    assert p.status == "rejected" and p.note == "Send someone else"
    assert short_allowance(db, lone.id, 2026, 12)["used_hours"] == 0
    q = ask(db, lone, kind="official", day="2026-12-03")
    gate.decide_pass(db, hr, q, True)
    gate.cancel_pass(db, lone, q)
    assert q.status == "cancelled"
    assert err(gate.mark_out, db, guard, q).status_code == 409


def test_personal_time_past_the_short_leave_hours_is_flagged(db, people):
    ravi, boss, guard, hr = people["ravi"], people["boss"], people["guard"], people["hr"]
    p = ask(db, ravi, out_time="11:30", back_time="15:30")                              # 4 h: all of the month's
    assert not p.over_allowance
    gate.decide_pass(db, boss, p, True)
    gate.mark_out(db, guard, p)
    p.out_at = datetime.utcnow() - timedelta(hours=5)
    gate.mark_in(db, guard, p)
    assert p.minutes == 300 and p.over_allowance
    assert any("past the short-leave hours" in t for t in notes(db, hr))
    q = ask(db, ravi, day="2026-12-04")
    assert q.over_allowance and short_allowance(db, ravi.id, 2026, 12)["remaining_hours"] == 0
    from app.services.leave_policy import check_short
    with pytest.raises(ValueError):
        check_short(db, ravi.id, date(2026, 12, 10), time(10), time(11))                # no short leave left
    rep = gate.month_report(db, 2026, 12)
    assert rep[0]["employee"]["name"] == "Ravi" and rep[0]["personal_minutes"] == 300 and rep[0]["over_allowance"]


def test_not_back_by_the_end_of_the_shift(db, people):
    ravi, boss, guard = people["ravi"], people["boss"], people["guard"]
    p = ask(db, ravi, out_time="16:00", back_time="17:00")
    gate.decide_pass(db, boss, p, True)
    gate.mark_out(db, guard, p)
    p.out_at = datetime(2026, 12, 2, 10, 30)                                           # 16:00 IST
    db.commit()
    assert gate.check_not_back(db, now=datetime(2026, 12, 2, 13, 0)) == 0               # 18:30 IST: shift till 19:00
    assert gate.check_not_back(db, now=datetime(2026, 12, 2, 13, 45)) == 1
    assert p.status == "not_back" and p.minutes == 180 and "Not back: Ravi" in notes(db, boss)
    assert gate.inside(db, [people["site"].id])["employees_out"][0]["status"] == "not_back"
    gate.mark_in(db, guard, p)                                                          # came back late after all
    assert p.status == "back"


def test_visitor_at_the_gate_host_allows_safety_and_out(db, people):
    guard, boss, site = people["guard"], people["boss"], people["site"]
    boss.phone, boss.whatsapp_opt_in = "9811111111", True
    db.commit()
    assert err(gate.register_visitor, db, people["ravi"], site.id, {"name": "Amit", "host_id": boss.id}).status_code == 403
    assert err(gate.register_visitor, db, guard, site.id, {"name": "Amit"}).status_code == 422
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 50
    v = gate.register_visitor(db, guard, site.id, {"name": "Amit Shah", "host_id": boss.id, "company": "ABC Ltd",
                                                   "purpose": "Machine service", "id_kind": "aadhaar",
                                                   "id_last4": "1234 5678 9012", "phone": "98200 00000"},
                              ("me.png", png))
    assert v.status == "waiting" and v.id_last4 == "9012" and v.photo_stored
    assert "Visitor at the gate: Amit Shah (ABC Ltd)" in notes(db, boss)
    assert db.query(MessageLog).filter_by(event="visitor_at_gate", employee_id=boss.id).count() == 1
    assert err(gate.let_in, db, guard, v, "B-7", True).status_code == 409               # the host hasn't answered
    assert err(gate.host_decide, db, people["ravi"], v, True).status_code == 403
    gate.host_decide(db, boss, v, True)
    assert err(gate.let_in, db, guard, v, "B-7", False).status_code == 422              # safety first
    gate.let_in(db, guard, v, "B-7", True)
    assert v.status == "in" and v.badge == "B-7"
    inside = gate.inside(db, [site.id])
    assert inside["visitors"][0]["name"] == "Amit Shah" and inside["visitor_people"] == 1
    gate.let_out(db, guard, v)
    assert v.status == "out" and gate.inside(db, [site.id])["visitors"] == []
    w = gate.register_visitor(db, guard, site.id, {"name": "Courier", "host_id": boss.id, "people": 2})
    gate.let_in(db, guard, w, None, True, phone_ok=True)                                # the host said yes on the phone
    assert w.status == "in" and "phone" in w.host_note
    x = gate.register_visitor(db, guard, site.id, {"name": "Seller", "host_id": boss.id})
    gate.host_decide(db, boss, x, False, "Busy today")
    assert x.status == "declined" and err(gate.let_in, db, guard, x, None, True).status_code == 409
    d = gate.desk(db, guard, site.id)
    assert {r["name"] for r in d["visitors"]} == {"Amit Shah", "Courier", "Seller"}


def test_invited_visitor_with_a_code_and_blanking(db, people):
    boss, guard, site = people["boss"], people["guard"], people["site"]
    messaging.save_settings(db, {"provider": "test"})
    v, code = gate.invite_visitor(db, boss, {"name": "Priya Rao", "phone": "9822222222", "company": "Audit Co", "purpose": "Audit",
                                             "expected_on": "2026-12-02"})
    assert v.status == "expected" and len(code) == 6
    log = db.query(MessageLog).filter_by(event="visitor_invite").one()
    assert code in log.body                                                            # the test provider shows it
    assert err(gate.find_by_code, db, guard, site.id, "000000" if code != "000000" else "111111").status_code == 404
    assert gate.find_by_code(db, guard, site.id, code).id == v.id
    assert err(gate.let_in, db, guard, v, None, True, code="999999" if code != "999999" else "1").status_code == 409
    gate.let_in(db, guard, v, "V-1", True, code=code)
    assert v.status == "in" and v.code_hash is None
    gate.let_out(db, guard, v)
    v.created_at = datetime.utcnow() - timedelta(days=91)
    db.commit()
    assert gate.blank_old_visitors(db) == 1
    assert v.name == "(removed)" and v.phone is None and v.company == "Audit Co" and v.blanked_at
    later, _ = gate.invite_visitor(db, boss, {"name": "Next", "purpose": "Audit", "expected_on": "2026-12-05"})
    gate.cancel_visitor(db, boss, later)
    assert later.status == "cancelled"


def test_material_pass_returnable_with_an_asset(db, people):
    ravi, boss, guard, site = people["ravi"], people["boss"], people["guard"], people["site"]
    cat = AssetCategory(name="Tools", prefix="TL")
    db.add(cat)
    db.flush()
    drill = Asset(tag="AST-1", name="Drill", category_id=cat.id, status="in_stock")
    db.add(drill)
    db.commit()
    assert err(gate.create_material, db, ravi, {"kind": "returnable", "purpose": "Repair", "items": []}).status_code == 422
    assert err(gate.create_material, db, ravi, {"kind": "returnable", "purpose": "Repair",
                                                "items": [{"description": "Motor"}]}).status_code == 422   # no date
    mp = gate.create_material(db, ravi, {"kind": "returnable", "purpose": "Motor rewinding", "party": "Shah Electric",
                                         "expected_back": "2026-12-09",
                                         "items": [{"description": "Motor 5 HP", "qty": 2, "unit": "nos"},
                                                   {"description": "Drill", "qty": 1, "asset_id": drill.id}]})
    assert mp.number == "MP-0001" and mp.status == "pending" and "Material gate pass MP-0001: Ravi" in notes(db, boss)
    assert err(gate.material_out, db, guard, mp).status_code == 409
    gate.decide_material(db, boss, mp, True)
    gate.material_out(db, guard, mp)
    assert mp.status == "out"
    assert db.query(AssetMovement).filter_by(asset_id=drill.id).one().note.startswith("Gate pass MP-0001: out")
    motor, d_item = mp.items
    assert err(gate.material_back, db, guard, mp, {str(motor.id): 3}).status_code == 422          # more than went
    gate.material_back(db, guard, mp, {str(motor.id): 1})
    assert mp.status == "part_back" and motor.back_qty == 1
    assert gate.check_overdue(db, today=date(2026, 12, 10)) == 1
    assert any("Not back yet" in t for t in notes(db, ravi)) and gate.check_overdue(db, today=date(2026, 12, 11)) == 0
    gate.material_back(db, guard, mp, {str(motor.id): 1, str(d_item.id): 1})
    assert mp.status == "back" and mp.closed_at
    assert db.query(AssetMovement).filter_by(asset_id=drill.id).count() == 2
    scrap = gate.create_material(db, people["hr"], {"kind": "non_returnable", "purpose": "Scrap sale",
                                                    "items": [{"description": "Iron scrap", "qty": 250, "unit": "kg"}]})
    assert scrap.status == "approved"                                                  # HR's own
    gate.material_out(db, guard, scrap)
    assert scrap.status == "out" and scrap.closed_at
    assert err(gate.material_back, db, guard, scrap, {str(scrap.items[0].id): 1}).status_code == 409


def test_inbox_and_whatsapp(db, people):
    ravi, boss, guard, site = people["ravi"], people["boss"], people["guard"], people["site"]
    wa.save_settings(db, {"enabled": True})
    ravi.phone, ravi.whatsapp_opt_in = "9876543210", True
    boss.phone, boss.whatsapp_opt_in = "9811111111", True
    db.commit()
    say = lambda phone, text=None, opt=None: wa.handle(db, phone, text, opt, None, provider="test")  # noqa: E731
    out = say("+919876543210", "gate pass")[0]
    assert [o[0] for o in out["options"]] == ["gk:personal", "gk:official", "gk:medical"]
    say("+919876543210", None, "gk:personal")
    assert "couldn't read" in say("+919876543210", "after lunch")[0]["text"]
    assert "Skip" in str(say("+919876543210", "2-3 pm")[0])
    out = say("+919876543210", "Bank work")[0]["text"]
    assert "Sent to your manager" in out and "14:00-15:00" in out
    p = db.query(GatePass).one()
    assert p.source == "whatsapp" and p.reason == "Bank work"
    items = inbox.items_for(db, boss)
    assert any(i["kind"] == "gate_pass" and i["id"] == p.id for i in items)
    v = gate.register_visitor(db, guard, site.id, {"name": "Amit", "host_id": boss.id, "company": "ABC"})
    menu = say("+919811111111", "hi")[0]
    assert "m:approvals" in [o[0] for o in menu["options"]]
    lst = say("+919811111111", None, "m:approvals")[0]
    assert [o[0] for o in lst["options"]] == [f"va:{v.id}", f"ga:{p.id}"]
    card = say("+919811111111", None, f"va:{v.id}")[0]
    assert "Amit (ABC)" in card["text"]
    assert "let Amit in" in say("+919811111111", None, "vd:allow")[0]["text"] and v.status == "allowed"
    say("+919811111111", None, f"ga:{p.id}")
    assert "Approved" in say("+919811111111", None, "gd:approve")[0]["text"] and p.status == "approved"
    assert db.query(MessageLog).filter_by(event="gate_pass_approved", employee_id=ravi.id).count() == 1
    assert "already answered" in say("+919811111111", None, f"ga:{p.id}")[0]["text"]


def test_routes(db, people):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.core.permissions import permissions_for_user
    from app.routers import gate as router_mod
    who = {"u": people["ravi"]}
    api = FastAPI()
    api.include_router(router_mod.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)
    assert "gate.desk" in permissions_for_user(people["guard"]) and "gate.desk" not in permissions_for_user(people["ravi"])
    r = c.post("/api/gate/passes", json={"kind": "medical", "out_time": "12:00", "back_time": "14:00", "reason": "Clinic"})
    assert r.status_code == 201, r.text
    me = c.get("/api/gate/me").json()
    assert me["passes"][0]["kind"] == "medical" and me["desk_sites"] == [] and me["allowance"]["hours_per_month"]
    assert c.get("/api/gate/desk").status_code == 403 and c.get("/api/gate/staff").status_code == 403
    who["u"] = people["boss"]
    assert c.get("/api/gate/approvals").json()["passes"][0]["employee"]["name"] == "Ravi"
    pid = me["passes"][0]["id"]
    assert c.post(f"/api/gate/passes/{pid}/approve", json={}).json()["status"] == "approved"
    who["u"] = people["guard"]
    d = c.get("/api/gate/desk").json()
    assert d["site"]["name"] == "Head Office" and d["passes"][0]["id"] == pid
    assert c.post(f"/api/gate/passes/{pid}/out").json()["status"] == "out"
    assert c.get("/api/gate/hosts", params={"q": "bos"}).json()[0]["name"] == "Boss"
    r = c.post("/api/gate/visitors", data={"location_id": str(people["site"].id), "name": "Amit",
                                           "host_id": str(people["boss"].id)})
    assert r.status_code == 201 and r.json()["status"] == "waiting"
    who["u"] = people["hr"]
    st = c.put(f"/api/gate/staff/{people['ravi'].id}", json={"location_id": people["site"].id}).json()
    assert {s["name"] for s in st["staff"]} == {"Guard", "Ravi"}
    assert c.get("/api/gate/records", params={"kind": "passes", "start": "2026-12-01", "end": "2026-12-31"}).json()
    assert c.get("/api/gate/records", params={"kind": "visitors", "start": "2026-11-01", "end": "2026-12-31"}).json()
    assert c.get("/api/gate/report", params={"year": 2026, "month": 12}).status_code == 200
