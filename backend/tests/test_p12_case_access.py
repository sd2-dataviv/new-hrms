"""§78 C (ADR 0018): per-case HR access for discipline cases, grievances and confidential exits.

  11  restricted to named HR: other HR get 404 and miss it in lists, exports, files, Inbox, calendar, case history
  12  the parties by role keep their access; notifications and approvals go only to the named people
  13  audit rows and evidence-pack rows about the case show their details only to the named people
  14  only a named person changes or lifts it, each change audited with a reason
  15  nobody named still active: the HR Heads covering the person see it again
      a restricted exit's letters are neither listed nor opened by other HR; the named and the person keep them;
      their audit rows are masked; only the named make new ones; a later exit open to all HR keeps its own letters
      its F&F is listed, opened, made, decided and approved only by the named; the reports, payroll's skip text and
      the audit rows don't tell other HR about it; the audit rows of a restricted discipline case's letters neither
"""
import csv
import io
import json
import zipfile
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.audit_log import AuditLog
from app.models.compliance import FinalSettlement
from app.models.document import Document
from app.models.helpdesk import HelpCategory, HelpCommittee
from app.models.notification import Notification
from app.routers import audit as audit_routes
from app.routers import case_access as access_routes
from app.routers import compliance as compliance_routes
from app.routers import discipline as discipline_routes
from app.routers import documents as document_routes
from app.routers import exits as exit_routes
from app.routers import helpdesk as help_routes
from app.services import case_access as access
from app.services import discipline, evidence_pack, exit_extras, exits, helpdesk, messaging, payroll_service, webhooks
from app.services.audit_service import log_action
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()
FNF = "/api/compliance/settlements"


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


# ─────────────────────────────────────────────────────────────── the exit's letters among the person's documents

def letter_row(db, emp, kind, status="published"):
    from app.services import filestore
    path = f"{document_routes.DOCS_DIR}/{kind}_{emp.id}_v1.pdf"
    filestore.write(path, b"%PDF-1.4 letter", scan=False)
    d = Document(employee_id=emp.id, document_type=kind, filename=f"{kind}_{emp.id}_v1.pdf", file_path=path,
                 html_content="<p>letter</p>", status=status)
    db.add(d)
    db.commit()
    return d


def test_a_restricted_exits_letters_are_gone_for_other_hr(db, org):
    o = org
    c = exits.start_by_hr(db, o.hema, o.ravi, "termination", "Misconduct", TODAY + timedelta(days=5),
                          confidential=True)
    exits.release(db, c, o.hema)
    exits.make_letters(db, c, o.hema)                                    # relieving and experience, for real
    exit_extras.make_letter(db, c, o.hema, "termination")
    made = {d.document_type for d in db.query(Document).filter(Document.employee_id == o.ravi.id)}
    assert made == {"relieving_letter", "experience_letter", "termination_letter"} <= exit_extras.LETTER_TYPES
    for kind in sorted(exit_extras.LETTER_TYPES - made):
        letter_row(db, o.ravi, kind, "draft" if kind in document_routes.HR_ONLY_TYPES else "published")
    offer = letter_row(db, o.ravi, "offer_letter")                       # not about the exit: stays
    theirs = letter_row(db, o.boss, "relieving_letter")                  # someone else's: stays
    letters = [d for d in db.query(Document).filter(Document.employee_id == o.ravi.id) if d.id != offer.id]
    assert {d.document_type for d in letters} == exit_extras.LETTER_TYPES
    who = {"u": o.omar}
    api = client(db, who, document_routes)

    def listed(url):
        body = api.get(url).json()
        return {d["id"] for d in (body["documents"] if isinstance(body, dict) else body)}
    one, every = f"/api/documents/list/{o.ravi.id}", "/api/documents"
    ids = {d.id for d in letters}
    assert ids < listed(one) and ids < listed(every)                     # before the restriction: any HR
    access.save(db, "exit", c.id, o.hema, True, [o.hema.id, o.harsh.id], "The board asked for need-to-know only")

    assert listed(one) == {offer.id} and listed(every) == {offer.id, theirs.id}
    reg = api.get(every).json()
    assert reg["total"] == 2 and sum(reg["counts"].values()) == 2        # nor do the totals give them away
    for d in letters:
        for url in (f"download/{d.filename}", f"html/{d.filename}", f"{d.id}/verify", f"{d.id}/versions"):
            assert api.get(f"/api/documents/{url}").status_code == 404, url
        for url in ("publish", "archive", "sign", "revoke"):
            r = api.post(f"/api/documents/{d.id}/{url}", json={"reason": "Sent by mistake"})
            assert r.status_code == 404, (d.document_type, url)
    assert api.get(f"/api/documents/download/{offer.filename}").status_code == 200
    assert api.get(f"/api/documents/download/{theirs.filename}").status_code == 200

    for named in (o.hema, o.harsh):
        who["u"] = named
        assert ids < listed(one) and ids < listed(every)
        for d in letters:
            assert api.get(f"/api/documents/download/{d.filename}").status_code == 200, d.document_type
            assert api.get(f"/api/documents/{d.id}/versions").status_code == 200
    who["u"] = o.ravi                                                    # the person: all that was published to them
    assert listed(one) == {d.id for d in letters if d.status == "published"} | {offer.id}
    for d in letters:
        want = 200 if d.status == "published" else 403
        assert api.get(f"/api/documents/download/{d.filename}").status_code == want, d.document_type
    who["u"] = o.boss                                                    # not HR: refused, and the attempt is logged
    assert api.get(f"/api/documents/download/{letters[0].filename}").status_code == 404
    assert db.query(AuditLog).filter_by(action="authorization_denied", performed_by=o.boss.id).count() == 1

    who["u"] = o.omar
    access.save(db, "exit", c.id, o.hema, False, [], "The matter is closed")
    assert ids < listed(one)                                             # lifted: any HR again


def test_hr_leaving_keep_their_own_exit_letters(db, org):
    o = org
    c = exits.start_by_hr(db, o.hema, o.asha, "termination", "Misconduct", TODAY + timedelta(days=5),
                          confidential=True)
    exits.release(db, c, o.hema)
    access.save(db, "exit", c.id, o.hema, True, [o.hema.id], "One of our own team")
    d = letter_row(db, o.asha, "termination_letter")
    who = {"u": o.asha}
    api = client(db, who, document_routes)
    url = f"/api/documents/list/{o.asha.id}"
    assert [x["id"] for x in api.get(url).json()] == [d.id]
    assert api.get(f"/api/documents/download/{d.filename}").status_code == 200
    who["u"] = o.harsh
    assert api.get(url).json() == [] and api.get(f"/api/documents/download/{d.filename}").status_code == 404


def restricted_exit(db, o, emp, last=TODAY + timedelta(days=5)):
    """A termination, released, open only to Hema and Harsh."""
    c = exits.start_by_hr(db, o.hema, emp, "termination", "Misconduct", last, confidential=True)
    exits.release(db, c, o.hema)
    access.save(db, "exit", c.id, o.hema, True, [o.hema.id, o.harsh.id], "The board asked for need-to-know only")
    return c


def exported(db, api, by, url):
    """`by` takes a file away: also the row get_current_user writes (replaced in these tests)."""
    assert api.get(url).status_code == 200
    log_action(db, "hr_export", by.id, {"path": url, "query": ""}, resource_type="export")


def audit_views(db, api, who, user):
    """The audit log, the security events and the evidence pack's two files, as this person sees them."""
    who["u"] = user
    logs = api.get("/api/audit/logs", params={"limit": 200}).json()["logs"]
    events = api.get("/api/audit/security-events").json()["events"]
    f, _size, _names = evidence_pack.build(db, user, TODAY - timedelta(days=1), TODAY + timedelta(days=1))
    z = zipfile.ZipFile(f)
    return logs, events, (z.read("evidence/audit_log.csv") + z.read("evidence/security_events.csv")).decode("utf-8-sig")


def masked(logs) -> set[str]:
    return {r["action"] for r in logs if r["details"] == access.MASKED
            and r["resource_type"] not in access.RESOURCE.values()}


def naming(logs, text) -> set[str]:
    return {r["action"] for r in logs if text in json.dumps(r["details"])}


def test_audit_rows_about_a_restricted_exits_letters_are_masked(db, org):
    o = org
    c = restricted_exit(db, o, o.ravi)
    exit_extras.make_letter(db, c, o.hema, "termination")
    offer = letter_row(db, o.ravi, "offer_letter")
    who = {"u": o.hema}
    api = client(db, who, document_routes, audit_routes)
    assert api.post("/api/documents/generate", json={"employee_id": o.ravi.id, "document_type": "experience_letter"}
                    ).status_code == 200
    kinds = {d.document_type: d for d in db.query(Document).filter(Document.employee_id == o.ravi.id)}
    made, letter = kinds["experience_letter"], kinds["termination_letter"]
    assert api.post(f"/api/documents/{made.id}/publish").status_code == 200
    for d in (letter, offer):
        exported(db, api, o.hema, f"/api/documents/download/{d.filename}")
    who["u"] = o.boss
    assert api.get(f"/api/documents/download/{letter.filename}").status_code == 404                  # a logged refusal
    logs, events, pack = audit_views(db, api, who, o.omar)
    assert masked(logs) == {"document_generated", "document_published", "document_downloaded", "hr_export",
                            "authorization_denied"}
    assert [e["details"] for e in events] == [access.MASKED]
    for text in (json.dumps(logs), json.dumps(events), pack):
        assert not [t for t in exit_extras.LETTER_TYPES if t in text]
        assert not [f for f in (made.filename, letter.filename) if f in text]
    assert naming(logs, offer.filename) == {"document_downloaded", "hr_export"}                      # the offer letter's stay
    for named in (o.hema, o.harsh):
        logs, events, pack = audit_views(db, api, who, named)
        assert not [r for r in logs + events if r["details"] == access.MASKED]
        assert naming(logs, letter.filename) == {"document_downloaded", "hr_export", "authorization_denied"}
        assert letter.filename in pack


def test_only_the_named_hr_make_a_restricted_exits_letters(db, org):
    o = org
    c = restricted_exit(db, o, o.ravi)
    exits.make_letters(db, c, o.hema)
    who = {"u": o.omar}
    api = client(db, who, document_routes)

    def make(kind, emp=o.ravi):
        return api.post("/api/documents/generate", json={"employee_id": emp.id, "document_type": kind,
                                                         "last_working_day": TODAY.isoformat(), "position": "Operator",
                                                         "start_date": TODAY.isoformat()})

    def rows():
        return [(d.document_type, d.version, d.status) for d in
                db.query(Document).filter(Document.employee_id == o.ravi.id).order_by(Document.id)]
    before = rows()
    assert before == [("relieving_letter", 1, "published"), ("experience_letter", 1, "published")]
    for kind in sorted(exit_extras.LETTER_TYPES):
        r = make(kind)
        assert r.status_code == 403, kind
        assert not [w for w in ("exit", "restrict", "confidential") if w in r.json()["detail"].lower()]   # no reason given
    assert rows() == before                                              # the named HR's letters are still the live ones
    assert make("offer_letter").status_code == 200                       # not an exit's letter
    assert make("experience_letter", o.boss).status_code == 200          # nobody restricted this person's
    who["u"] = o.harsh
    assert make("relieving_letter").status_code == 200                   # named
    assert ("relieving_letter", 1, "archived") in rows() and ("relieving_letter", 2, "draft") in rows()
    restricted_exit(db, o, o.asha)
    who["u"] = o.asha
    assert make("experience_letter", o.asha).status_code == 403          # HR leaving: another HR person makes theirs
    access.save(db, "exit", c.id, o.hema, False, [], "The matter is closed")
    who["u"] = o.omar
    assert make("experience_letter").status_code == 200                  # lifted: any HR again


def test_a_later_exit_open_to_all_hr_keeps_its_own_letters(db, org):
    o = org
    old = restricted_exit(db, o, o.ravi)
    exits.make_letters(db, old, o.hema)
    exit_extras.make_letter(db, old, o.hema, "termination")
    old.status = "completed"                                             # they left, came back, and resign a year later
    for row in (old, *db.query(Document)):
        row.created_at -= timedelta(days=365)
    db.commit()
    first = {d.id for d in db.query(Document)}
    new = exits.resign(db, o.ravi, "better_pay", None, None)
    exits.approve(db, new, o.omar, TODAY + timedelta(days=60), "waived", None)
    exits.make_letters(db, new, o.omar)
    who = {"u": o.omar}
    api = client(db, who, document_routes)
    assert api.post("/api/documents/generate", json={"employee_id": o.ravi.id, "document_type": "experience_letter"}
                    ).status_code == 200
    again = exit_extras.make_letter(db, old, o.hema, "termination")["document_id"]      # of the old exit, made only now
    second = {d.id for d in db.query(Document)} - first - {again}
    assert len(second) == 4                                              # acknowledgement, relieving, experience twice
    assert {d["id"] for d in api.get(f"/api/documents/list/{o.ravi.id}").json()} == second
    assert {d["id"] for d in api.get("/api/documents").json()["documents"]} == second
    for d in db.query(Document):
        want = 200 if d.id in second else 404
        assert api.get(f"/api/documents/download/{d.filename}").status_code == want, (d.id, d.document_type)
        r = api.get(f"/api/documents/{d.id}/versions")
        assert r.status_code == want and {v["id"] for v in r.json().get("versions", [])} <= second
    refs = access.hidden_refs(db, o.omar)
    assert {int(i) for kind, i in refs if kind == "document"} == first | {again}
    who["u"] = o.harsh
    assert {d["id"] for d in api.get(f"/api/documents/list/{o.ravi.id}").json()} == first | second | {again}


# ─────────────────────────────────────────────────────────────── a restricted exit's F&F, a restricted case's letters

def fnf_body(emp, last=TODAY - timedelta(days=2), **kw):
    return {"employee_id": emp.id, "last_working_day": last.isoformat(), "reason": "termination", **kw}


def test_a_restricted_exits_fnf_is_only_for_the_named_hr(db, org):
    from app.services import report_reconcile
    from app.services.salary_holds import SettledMonth
    from test_report_builder import as_dicts
    o, last = org, TODAY - timedelta(days=2)
    c = restricted_exit(db, o, o.ravi, last)
    who = {"u": o.omar}
    api = client(db, who, compliance_routes, exit_routes)
    theirs = api.post(FNF, json=fnf_body(o.boss)).json()["id"]                          # nobody restricted this one
    fnf = db.get(FinalSettlement, exits.make_settlement(db, c, o.hema, "Clearance is open")["settlement_id"])

    def listed():
        return {s["id"] for s in api.get(FNF).json()}

    def pending(user):
        return {r["employee_name"]: r["settlement"] for r in as_dicts(report_reconcile.run(db, user, "pending_fnf", {}))}

    def payroll_says() -> str:
        with pytest.raises(SettledMonth) as e:
            payroll_service.compute_payroll(db, o.ravi.id, last.month, last.year)
        return str(e.value)
    assert listed() == {theirs} and o.ravi.name not in pending(o.omar)
    unknown = api.get(f"{FNF}/9999.xlsx").json()
    for r in (api.get(f"{FNF}/{fnf.id}.xlsx"), api.post(f"{FNF}/{fnf.id}/approve"),
              api.post(f"{FNF}/{fnf.id}/leave-decision", json={"choice": "waive", "reason": "Let it go"}),
              api.post(f"{FNF}/{fnf.id}/loan-decision", json={"loan_id": 1, "choice": "waive", "reason": "Let it go"})):
        assert r.status_code == 404 and r.json() == unknown, r.request.url               # as if it did not exist
    for url in (f"{FNF}/preview", FNF):
        r = api.post(url, json=fnf_body(o.ravi, notes="Mine"))
        assert r.status_code == 403, url
        assert not [w for w in ("exit", "restrict", "confidential") if w in r.json()["detail"].lower()]
    db.refresh(fnf)
    assert fnf.status == "draft" and fnf.notes.startswith(f"From exit #{c.id}") and db.query(FinalSettlement).count() == 2
    said = payroll_says()                                                               # every payroll HR reads this
    assert said and not [w for w in ("full & final", "#", str(last.year)) if w in said]
    assert api.get(f"{FNF}/{theirs}.xlsx").status_code == 200 and api.post(f"{FNF}/{theirs}/approve").status_code == 200

    for named in (o.hema, o.harsh):
        who["u"] = named
        assert listed() == {theirs, fnf.id} and pending(named)[o.ravi.name] == "Draft, not approved"
        assert api.get(f"{FNF}/{fnf.id}.xlsx").status_code == 200
        assert api.post(f"{FNF}/preview", json=fnf_body(o.ravi)).status_code == 200
    assert api.post(FNF, json=fnf_body(o.ravi, notes="Checked")).json()["id"] == fnf.id   # Harsh saves it again
    assert api.post(f"{FNF}/{fnf.id}/approve").status_code == 200
    who["u"] = o.ravi                                                                    # the person: on their own exit
    assert api.get("/api/exits/me").json()["exit"]["settlement"]["status"] == "approved"
    who["u"] = o.omar
    assert listed() == {theirs} and api.post(FNF, json=fnf_body(o.ravi)).status_code == 403
    access.save(db, "exit", c.id, o.hema, False, [], "The matter is closed")             # lifted: any pay HR again
    assert listed() == {theirs, fnf.id} and api.get(f"{FNF}/{fnf.id}.xlsx").status_code == 200
    assert f"full & final #{fnf.id} (approved)" in payroll_says()


def test_hr_leaving_do_not_see_their_own_restricted_fnf_in_compliance(db, org):
    o = org
    c = exits.start_by_hr(db, o.hema, o.omar, "termination", "Misconduct", TODAY - timedelta(days=2), confidential=True)
    exits.make_settlement(db, c, o.hema, "Settle before telling")
    access.save(db, "exit", c.id, o.hema, True, [o.hema.id, o.harsh.id], "One of our own team")
    who = {"u": o.omar}
    api = client(db, who, compliance_routes)
    assert api.get(FNF).json() == [] and api.post(f"{FNF}/preview", json=fnf_body(o.omar)).status_code == 403
    who["u"] = o.harsh
    assert [s["employee_id"] for s in api.get(FNF).json()] == [o.omar.id]


def test_a_later_exit_open_to_all_hr_keeps_its_own_fnf(db, org):
    o = org
    old = restricted_exit(db, o, o.ravi, TODAY - timedelta(days=2))
    first = db.get(FinalSettlement, exits.make_settlement(db, old, o.hema, "Never approved")["settlement_id"])
    old.status = "completed"                                             # they left, came back, and resign a year later
    old.created_at -= timedelta(days=365)
    first.created_at -= timedelta(days=365)
    db.commit()
    new = exits.resign(db, o.ravi, "better_pay", None, None)
    exits.approve(db, new, o.omar, TODAY + timedelta(days=60), "waived", None)
    who = {"u": o.omar}
    api = client(db, who, compliance_routes)

    def listed():
        return {s["id"] for s in api.get(FNF).json()}
    assert listed() == set()
    kept = (first.reason, first.total, first.notes, first.last_working_day)
    mine = api.post(FNF, json={**fnf_body(o.ravi), "reason": "resignation"}).json()["id"]
    db.refresh(first)
    assert mine != first.id and kept == (first.reason, first.total, first.notes, first.last_working_day)   # not written over
    assert listed() == {mine} and api.get(f"{FNF}/{first.id}.xlsx").status_code == 404
    first.status = "approved"
    db.commit()
    r = api.post(FNF, json={**fnf_body(o.ravi), "reason": "resignation"})
    assert r.status_code == 201 and r.json()["id"] == mine               # nor does its approval stop, or show in, this one
    late = exits.make_settlement(db, new, o.omar, "Clearance is open")["settlement_id"]                 # kept by the new exit
    db.get(FinalSettlement, late).created_at = old.created_at
    db.commit()
    assert listed() == {mine, late}
    who["u"] = o.harsh
    assert listed() == {first.id, mine, late}


def test_audit_rows_about_a_restricted_exits_fnf_are_masked(db, org):
    o = org
    restricted_exit(db, o, o.ravi, TODAY - timedelta(days=2))
    who = {"u": o.hema}
    api = client(db, who, compliance_routes, audit_routes)
    ids = {}
    for emp in (o.ravi, o.boss):
        extra = [{"label": "Settled by hand", "amount": 1000 + emp.id}]
        s = api.post(FNF, json=fnf_body(emp, extra_items=extra)).json()
        ids[emp.id] = s["id"]
        exported(db, api, o.hema, f"{FNF}/{s['id']}.xlsx")
        assert api.post(f"{FNF}/{s['id']}/approve").status_code == 200
    rows = {"settlement_saved", "settlement_approved"}

    def of(logs, emp):
        return {r["action"] for r in logs if r["resource_type"] == "final_settlement"
                and isinstance(r["details"], dict) and r["details"].get("employee_id") == emp.id}
    logs, _events, pack = audit_views(db, api, who, o.omar)
    assert masked(logs) == rows | {"hr_export"} and of(logs, o.ravi) == set()
    assert of(logs, o.boss) == rows and naming(logs, f"{FNF}/{ids[o.boss.id]}.xlsx") == {"hr_export"}
    for text in (json.dumps(logs), pack):
        assert f"{FNF}/{ids[o.ravi.id]}.xlsx" not in text and f"{FNF}/{ids[o.boss.id]}.xlsx" in text
    for named in (o.hema, o.harsh):
        logs, _events, pack = audit_views(db, api, who, named)
        assert masked(logs) == set() and of(logs, o.ravi) == rows and f"{FNF}/{ids[o.ravi.id]}.xlsx" in pack


def test_audit_rows_about_a_restricted_discipline_cases_letters_are_masked(db, org):
    o = org
    case, other = raise_case(db, o.hema, o.ravi), raise_case(db, o.hema, o.boss)
    for x in (case, other):
        discipline.show_cause(db, o.hema, x, {"charges": "Left the line without leave on Monday"})
    letters = {d.employee_id: d for d in db.query(Document).filter(Document.document_type == "discipline_letter")}
    letter, open_one = letters[o.ravi.id], letters[o.boss.id]
    access.save(db, "discipline", case.id, o.hema, True, [o.hema.id, o.harsh.id], "Omar is the person's cousin")
    who = {"u": o.hema}
    api = client(db, who, document_routes, audit_routes)
    for d in (letter, open_one):
        exported(db, api, o.hema, f"/api/documents/download/{d.filename}")
    rows = {"document_downloaded", "hr_export"}
    logs, _events, pack = audit_views(db, api, who, o.omar)
    assert masked(logs) == rows and naming(logs, letter.filename) == set() and letter.filename not in pack
    assert naming(logs, open_one.filename) == rows and open_one.filename in pack          # nobody restricted this case
    for named in (o.hema, o.harsh):
        logs, _events, pack = audit_views(db, api, who, named)
        assert masked(logs) == set() and naming(logs, letter.filename) == rows and letter.filename in pack
