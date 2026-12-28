"""§78 C (ADR 0018): per-case HR access for discipline cases, grievances and confidential exits.

  11  restricted to named HR: other HR get 404 and miss it in lists, exports, files, Inbox, calendar, case history
  12  the parties by role keep their access; notifications and approvals go only to the named people
  13  audit rows and evidence-pack rows about the case show their details only to the named people
  14  only a named person changes or lifts it, each change audited with a reason
  15  nobody named still active: the HR Heads covering the person see it again
"""
import csv
import io
import zipfile
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.helpdesk import HelpCategory, HelpCommittee
from app.models.notification import Notification
from app.routers import audit as audit_routes
from app.routers import case_access as access_routes
from app.routers import discipline as discipline_routes
from app.routers import exits as exit_routes
from app.routers import helpdesk as help_routes
from app.services import case_access as access
from app.services import discipline, evidence_pack, exits, helpdesk, messaging, webhooks
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


@pytest.fixture(autouse=True)
def _quiet(tmp_path, monkeypatch):
    from app.routers import documents
    monkeypatch.setattr(documents, "DOCS_DIR", str(tmp_path / "docs"))
    monkeypatch.setattr(discipline, "FILES_DIR", str(tmp_path / "disc"))
    monkeypatch.setattr(helpdesk, "FILES_DIR", str(tmp_path / "help"))
    monkeypatch.setattr(helpdesk, "_whatsapp", lambda db, emp, text: None)
    monkeypatch.setattr(webhooks, "emit", lambda db, event, data: None)
    monkeypatch.setattr(messaging, "notify_employee", lambda db, emp, *a, **k: None)
    (tmp_path / "docs").mkdir()


@pytest.fixture
def org(db):
    hema = make_employee(db, "Hema", role="admin")              # full HR: HR Heads
    harsh = make_employee(db, "Harsh", role="admin")
    omar = make_employee(db, "Omar", role="admin")              # left out of each restriction
    asha = make_employee(db, "Asha", role="admin")
    asha.hr_role = "assistant"                                  # HR, not a Head (and no Employment Relations)
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    officer = make_employee(db, "Ofelia", role="manager")
    ravi.monthly_salary, ravi.employee_code, ravi.designation, ravi.department = 30000, "P7", "Operator", "Production"
    db.commit()
    return SimpleNamespace(hema=hema, harsh=harsh, omar=omar, asha=asha, boss=boss, ravi=ravi, officer=officer)


def raise_case(db, by, emp, **kw):
    data = {"employee_id": emp.id, "category": "misconduct", "incident_date": (TODAY - timedelta(days=2)).isoformat(),
            "place": "Line 2", "description": "Shouted at the supervisor and left the line", **kw}
    return discipline.create(db, by, data, [("photo.png", b"\x89PNG....")])


def told(db, who, title_start: str) -> int:
    return db.query(Notification).filter(Notification.employee_id == who.id,
                                         Notification.title.startswith(title_start)).count()


def client(db, who, *routers):
    api = FastAPI()
    for r in routers:
        api.include_router(r.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    return TestClient(api)


def grievance(db, o):
    for m in (o.hema, o.harsh, o.boss):
        db.add(HelpCommittee(member_id=m.id))
    db.commit()
    helpdesk.ensure_defaults(db)
    cat = db.query(HelpCategory).filter(HelpCategory.confidential == True).one()  # noqa: E712
    return helpdesk.create(db, o.ravi, cat.id, "Shift lead", "He shouts at us every day on the line")


# ─────────────────────────────────────────────────────────────── 11: gone for other HR

def test_a_restricted_discipline_case_is_gone_for_other_hr(db, org):
    o = org
    case = raise_case(db, o.hema, o.ravi)
    other = raise_case(db, o.hema, o.ravi, category="lateness")
    v = access.save(db, "discipline", case.id, o.hema, True, [o.hema.id, o.harsh.id], "Omar is the person's cousin")
    assert v["restricted"] and {p["id"] for p in v["people"]} == {o.hema.id, o.harsh.id} and v["can_change"]
    with pytest.raises(HTTPException) as e:
        discipline.get_case(db, o.omar, case.id)
    assert e.value.status_code == 404
    mine = {r["id"]: r for r in discipline.register(db, o.hema)}
    assert mine[case.id]["restricted"] and not mine[other.id]["restricted"]
    assert {r["id"] for r in discipline.register(db, o.omar)} == {other.id}             # the register and its export
    assert [h["id"] for h in discipline.case_view(db, other, "handler", o.omar)["history"]] == []
    assert [h["id"] for h in discipline.case_view(db, other, "handler", o.hema)["history"]] == [case.id]
    assert {i["id"] for i in discipline.inbox_items(db, o.omar)} == {other.id}
    assert case.id in {i["id"] for i in discipline.inbox_items(db, o.harsh)}
    discipline.show_cause(db, o.hema, case, {"charges": "Left the line without leave on Monday", "shared": [0]})
    letter = db.query(Document).filter(Document.document_type == "discipline_letter").one()
    assert discipline.can_read_letter(db, o.harsh, letter) and not discipline.can_read_letter(db, o.omar, letter)
    discipline.reply(db, o.ravi, case, {"text": "I was unwell"})
    discipline.decide(db, o.hema, case, {"action": "inquiry", "officer_id": o.officer.id,
                                         "hearing_at": f"{TODAY + timedelta(days=2)}T10:00"})
    span = (TODAY, TODAY + timedelta(days=5))
    assert discipline.hearings_for(db, o.omar, *span) == [] and len(discipline.hearings_for(db, o.harsh, *span)) == 1
    who = {"u": o.omar}
    api = client(db, who, discipline_routes, access_routes)
    for url in (f"/api/discipline/cases/{case.id}", f"/api/discipline/cases/{case.id}/files/case/0",
                f"/api/discipline/cases/{case.id}/access"):
        assert api.get(url).status_code == 404, url
    assert api.put(f"/api/discipline/cases/{case.id}/access", json={"restricted": False, "reason": "Let me in"}
                   ).status_code == 404
    assert [r["id"] for r in api.get("/api/discipline/cases").json()] == [other.id]
    who["u"] = o.harsh
    assert api.get(f"/api/discipline/cases/{case.id}").json()["restricted"] is True
    assert api.get(f"/api/discipline/cases/{case.id}/access").json()["restricted"] is True


def test_a_restricted_grievance_is_gone_for_the_rest_of_the_committee(db, org):
    o = org
    t = grievance(db, o)
    assert helpdesk.can_see(db, o.harsh, t)
    access.save(db, "grievance", t.id, o.hema, True, [o.hema.id], "About a committee member's team")
    assert not helpdesk.can_see(db, o.harsh, t) and not helpdesk.can_see(db, o.boss, t)
    assert helpdesk.can_see(db, o.hema, t) and helpdesk.can_see(db, o.ravi, t)            # the raiser keeps it
    assert [x.id for x in helpdesk.queue(db, o.harsh)] == [] and [x.id for x in helpdesk.queue(db, o.hema)] == [t.id]
    assert {e.id for e in helpdesk.handlers_for(db, t)} == {o.hema.id}
    assert not [i for i in helpdesk.inbox_items(db, o.harsh) if i["id"] == t.id]
    assert helpdesk.ticket_view(db, t, o.hema, full=False)["restricted"] is True
    assert "restricted" not in helpdesk.ticket_view(db, t, o.ravi, full=False)
    helpdesk.reply(db, o.ravi, t, "One more thing", files=[("p.png", b"\x89PNG....")])
    who = {"u": o.harsh}
    api = client(db, who, help_routes, access_routes)
    msg = t.messages[-1]
    for url in (f"/api/help/tickets/{t.id}", f"/api/help/files/{msg.id}/0", f"/api/help/tickets/{t.id}/access"):
        assert api.get(url).status_code == 404, url
    assert api.get("/api/help/tickets", params={"scope": "queue"}).json() == []
    who["u"] = o.hema
    assert api.get(f"/api/help/tickets/{t.id}").status_code == 200


def test_a_restricted_confidential_exit_is_gone_for_other_hr(db, org):
    o = org
    c = exits.start_by_hr(db, o.hema, o.ravi, "termination", "Misconduct", TODAY + timedelta(days=5),
                          confidential=True)
    access.save(db, "exit", c.id, o.hema, True, [o.hema.id, o.harsh.id], "The board asked for need-to-know only")
    who = {"u": o.omar}
    api = client(db, who, exit_routes, access_routes)
    assert api.get(f"/api/exits/{c.id}").status_code == 404 and api.get(f"/api/exits/{c.id}/access").status_code == 404
    assert api.get("/api/exits").json() == []
    who["u"] = o.hema
    listed = api.get("/api/exits").json()
    assert [x["id"] for x in listed] == [c.id] and listed[0]["restricted"] is True
    boss = exits.resign(db, o.boss, "better_pay", None, None)                           # not confidential
    r = api.put(f"/api/exits/{boss.id}/access", json={"restricted": True, "people": [o.hema.id], "reason": "Why not"})
    assert r.status_code == 409


# ─────────────────────────────────────────────────────────────── 12: parties keep access; only the named are told

def test_parties_keep_their_access_and_only_the_named_are_told_and_approve(db, org):
    o = org
    case = raise_case(db, o.boss, o.ravi)                                               # raised by the manager
    access.save(db, "discipline", case.id, o.hema, True, [o.hema.id, o.harsh.id], "Omar is the person's cousin")
    assert discipline.role_of(db, o.boss, case) == "raiser" and discipline.role_of(db, o.omar, case) is None
    discipline.show_cause(db, o.hema, case, {"charges": "Left the line without leave on Monday"})
    assert discipline.mine(db, o.ravi)                                                  # the person: My Cases
    discipline.reply(db, o.ravi, case, {"text": "I was unwell"})
    assert told(db, o.harsh, "Reply received") == 1 and told(db, o.omar, "Reply received") == 0
    discipline.suspend(db, o.hema, case, {"start": TODAY.isoformat()})
    assert told(db, o.harsh, "Subsistence allowance") == 1 and told(db, o.omar, "Subsistence allowance") == 0
    with pytest.raises(HTTPException) as e:
        discipline.approve_suspension(db, o.omar, case)                                 # a Head, but not named
    assert e.value.status_code == 403
    assert not discipline.may_approve(db, o.omar, case, o.hema.id)
    discipline.approve_suspension(db, o.harsh, case)                                    # a named Head approves
    assert case.suspension_approved_by == o.harsh.id
    discipline.decide(db, o.hema, case, {"action": "inquiry", "officer_id": o.officer.id,
                                         "hearing_at": f"{TODAY + timedelta(days=2)}T10:00"})
    assert discipline.role_of(db, o.officer, case) == "officer"                         # the officer by role
    t = grievance(db, o)
    access.save(db, "grievance", t.id, o.hema, True, [o.hema.id], "About a committee member's team")
    before = told(db, o.harsh, "Reply on")
    helpdesk.reply(db, o.ravi, t, "Please hurry")
    assert told(db, o.hema, "Reply on") == 1 and told(db, o.harsh, "Reply on") == before
    c = exits.start_by_hr(db, o.hema, o.boss, "termination", "Misconduct", TODAY + timedelta(days=5),
                          confidential=True)
    access.save(db, "exit", c.id, o.hema, True, [o.hema.id, o.harsh.id], "The board asked for need-to-know only")
    exits.release(db, c, o.hema)
    exits.cancel(db, c, o.hema, "They stay after all")
    assert told(db, o.harsh, "Exit cancelled") == 1 and told(db, o.omar, "Exit cancelled") == 0
    who = {"u": o.boss}                                                                  # the person leaving
    assert client(db, who, exit_routes).get(f"/api/exits/{c.id}").status_code == 200


# ─────────────────────────────────────────────────────────────── 13: audit and evidence pack

def test_audit_rows_about_the_case_show_details_only_to_the_named(db, org):
    o = org
    case = raise_case(db, o.hema, o.ravi)
    access.save(db, "discipline", case.id, o.hema, True, [o.hema.id, o.harsh.id], "Omar is the person's cousin")
    who = {"u": o.omar}
    api = client(db, who, audit_routes)
    rows = [r for r in api.get("/api/audit/logs").json()["logs"] if r["resource_type"] == "discipline_case"]
    assert {r["action"] for r in rows} >= {"discipline_case_raised", "case_access_restricted"}
    assert all(r["details"] == access.MASKED for r in rows)
    who["u"] = o.hema
    mine = {r["action"]: r for r in api.get("/api/audit/logs").json()["logs"] if r["resource_type"] == "discipline_case"}
    assert mine["case_access_restricted"]["details"]["reason"] == "Omar is the person's cousin"
    f, _size, _names = evidence_pack.build(db, o.omar, TODAY - timedelta(days=1), TODAY)
    text = zipfile.ZipFile(f).read("evidence/audit_log.csv").decode("utf-8-sig")
    lines = [r for r in csv.DictReader(io.StringIO(text)) if r["resource_type"] == "discipline_case"]
    assert lines and "cousin" not in text and all("Only the HR people" in r["details"] for r in lines)
    assert all(len(r["row_hash"]) == 64 for r in lines)                                 # §78 H: the hashes too
    f, _size, _names = evidence_pack.build(db, o.hema, TODAY - timedelta(days=1), TODAY)
    assert "cousin" in zipfile.ZipFile(f).read("evidence/audit_log.csv").decode("utf-8-sig")


# ─────────────────────────────────────────────────────────────── 14: only the named change it, with a reason

def test_only_a_named_person_changes_or_lifts_it_with_a_reason(db, org):
    o = org
    case = raise_case(db, o.boss, o.ravi)
    with pytest.raises(HTTPException) as e:
        access.save(db, "discipline", case.id, o.hema, True, [o.hema.id], "")
    assert e.value.detail[0]["loc"][-1] == "reason"
    for people, msg in (([o.harsh.id], "Keep yourself"), ([o.hema.id, o.ravi.id], "Only active people"),
                        ([o.hema.id, o.asha.id], "Only active people")):
        with pytest.raises(HTTPException) as e:
            access.save(db, "discipline", case.id, o.hema, True, people, "Need to know only")
        assert e.value.detail[0]["msg"].startswith(msg)
    access.save(db, "discipline", case.id, o.hema, True, [o.hema.id, o.harsh.id], "Need to know only")
    with pytest.raises(HTTPException) as e:
        access.save(db, "discipline", case.id, o.omar, True, [o.omar.id, o.hema.id], "Me too please")
    assert e.value.status_code == 404
    access.save(db, "discipline", case.id, o.harsh, True, [o.harsh.id], "Hema is on leave for a month")
    assert discipline.role_of(db, o.hema, case) is None
    rows = db.query(AuditLog).filter(AuditLog.action.like("case_access_%")).order_by(AuditLog.id).all()
    assert [r.action for r in rows] == ["case_access_restricted", "case_access_changed"]
    assert rows[1].details == {"kind": "discipline", "case": case.number, "people": [o.harsh.id],
                               "before": sorted([o.hema.id, o.harsh.id]), "reason": "Hema is on leave for a month"}
    assert rows[1].resource_type == "discipline_case" and rows[1].resource_id == str(case.id)
    who = {"u": o.harsh}
    api = client(db, who, discipline_routes, access_routes)
    url = f"/api/discipline/cases/{case.id}/access"
    assert api.put(url, json={"restricted": False}).status_code == 422                 # no reason
    v = api.put(url, json={"restricted": False, "reason": "The inquiry is over"}).json()
    assert v["restricted"] is False and discipline.role_of(db, o.omar, case) == "handler"
    assert db.query(AuditLog).filter_by(action="case_access_lifted").one().details["reason"] == "The inquiry is over"
    c = exits.start_by_hr(db, o.hema, o.boss, "termination", "Misconduct", TODAY + timedelta(days=5),
                          confidential=True)
    with pytest.raises(HTTPException) as e:                                             # an HR Head must be on it
        access.save(db, "exit", c.id, o.asha, True, [o.asha.id], "Only me")
    assert e.value.detail[0]["msg"].startswith("Name at least one HR Head")
    assert access.view(db, "exit", c.id, o.asha)["needs_head"] is True


# ─────────────────────────────────────────────────────────────── 15: never orphaned

def test_nobody_named_active_the_hr_heads_see_it_again(db, org):
    o = org
    case = raise_case(db, o.boss, o.ravi)
    access.save(db, "discipline", case.id, o.harsh, True, [o.harsh.id], "Only Harsh handles it")
    assert discipline.role_of(db, o.hema, case) is None and discipline.role_of(db, o.omar, case) is None
    o.harsh.is_active = False
    db.commit()
    assert discipline.role_of(db, o.hema, case) == "handler" and discipline.role_of(db, o.omar, case) == "handler"
    v = access.view(db, "discipline", case.id, o.hema)
    assert v["restricted"] and v["people"][0]["active"] is False and v["can_change"]
    access.save(db, "discipline", case.id, o.hema, True, [o.hema.id], "Harsh has left")
    assert discipline.role_of(db, o.omar, case) is None


def test_a_released_restricted_exit_stays_out_of_other_hr_reports(db, org):
    from test_report_builder import as_dicts, run
    o = org
    c = exits.start_by_hr(db, o.hema, o.ravi, "termination", "Misconduct", TODAY + timedelta(days=5),
                          confidential=True)
    access.save(db, "exit", c.id, o.hema, True, [o.hema.id, o.harsh.id], "The board asked for need-to-know only")
    exits.release(db, c, o.hema)

    def names(who):
        return [r["employee_name"] for r in as_dicts(run(db, who, {"dataset": "exits", "fields": ["employee_name"]}))]
    assert o.ravi.name in names(o.hema) and o.ravi.name in names(o.harsh)
    assert o.ravi.name not in names(o.omar)
