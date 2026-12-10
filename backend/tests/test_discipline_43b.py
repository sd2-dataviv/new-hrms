"""Roadmap 43 B: disciplinary cases: who raises and who sees (audited), the show-cause and the reply, letters in
three languages, minor penalties and the appeal, the inquiry before a major penalty, suspension (punches and gate
passes refused; the subsistence allowance after an HR Head's approval), UAE fines, termination, the daily job."""
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import create_access_token
from app.models.audit_log import AuditLog
from app.models.compliance import PayDeduction
from app.models.discipline import DisciplineCase, DisciplinePenalty
from app.models.document import Document
from app.models.exit import ExitCase
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.pay_inputs import PayDayAdjustment
from app.services import discipline as svc
from app.services import discipline_letters as letters
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


@pytest.fixture(autouse=True)
def _files(tmp_path, monkeypatch):
    from app.routers import documents
    monkeypatch.setattr(documents, "DOCS_DIR", str(tmp_path / "docs"))
    monkeypatch.setattr(svc, "FILES_DIR", str(tmp_path / "disc"))
    (tmp_path / "docs").mkdir()


@pytest.fixture
def org(db):
    hr = make_employee(db, "Hema", role="admin")
    hr2 = make_employee(db, "Harsh", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    other = make_employee(db, "Om")
    for e in (ravi, other):
        e.monthly_salary, e.employee_code, e.designation, e.department = 30000, f"P{e.id}", "Operator", "Production"
    db.commit()
    return {"hr": hr, "hr2": hr2, "boss": boss, "ravi": ravi, "other": other}


def raise_case(db, by, emp, **kw):
    data = {"employee_id": emp.id, "category": "misconduct", "incident_date": (TODAY - timedelta(days=2)).isoformat(),
            "place": "Line 2", "description": "Shouted at the supervisor and left the line", **kw}
    return svc.create(db, by, data, [("photo.png", b"\x89PNG....")])


def to_decision(db, org, case):
    svc.show_cause(db, org["hr"], case, {"charges": "Left the line without leave on Monday", "shared": [0]})
    svc.reply(db, org["ravi"], case, {"text": "I was unwell"})
    return case


def test_who_raises_and_who_sees(db, org):
    with pytest.raises(HTTPException) as e:
        raise_case(db, org["boss"], org["other"])                      # not in their team
    assert e.value.status_code == 403
    with pytest.raises(HTTPException):
        raise_case(db, org["ravi"], org["other"])                      # an employee raises nothing
    case = raise_case(db, org["boss"], org["ravi"])
    assert case.raised_as == "manager" and case.stage == "review" and case.number.startswith(f"DC-{TODAY.year}-")
    assert case.files[0]["name"] == "photo.png"
    from starlette.requests import Request
    req = Request({"type": "http", "headers": [], "client": ("10.0.0.5", 1), "method": "GET", "path": "/"})
    full, role = svc.get_case(db, org["hr"], case.id, request=req, roles=svc.STAFF)
    assert role == "handler"
    assert db.query(AuditLog).filter(AuditLog.action == "discipline_case_viewed").count() == 1
    assert svc.role_of(db, org["boss"], case) == "raiser"
    assert set(svc.status_view(db, case)) >= {"stage_label", "number"} and "description" not in svc.status_view(db, case)
    for who in ("boss", "other", "ravi"):
        with pytest.raises(HTTPException) as e:
            svc.get_case(db, org[who], case.id)
        assert e.value.status_code == 404
    assert svc.mine(db, org["ravi"]) == []                             # not told yet
    org["hr2"].hr_role = "assistant"                                   # Full HR only
    db.commit()
    assert svc.role_of(db, org["hr2"], case) is None


def test_show_cause_reply_letters(db, org):
    case = raise_case(db, org["hr"], org["ravi"])
    with pytest.raises(HTTPException):
        svc.decide(db, org["hr"], case, {"action": "accept"})          # no notice yet
    svc.show_cause(db, org["hr"], case, {"charges": "Left the line without leave on Monday", "shared": [0]})
    assert case.stage == "show_cause" and case.reply_due == TODAY + timedelta(days=7)
    doc = db.query(Document).filter(Document.document_type == "discipline_letter").one()
    assert doc.status == "published" and doc.is_confidential and doc.employee_id == org["ravi"].id
    assert svc.can_read_letter(db, org["hr"], doc) and svc.can_read_letter(db, org["ravi"], doc)
    assert not svc.can_read_letter(db, org["other"], doc)
    with pytest.raises(HTTPException):
        svc.decide(db, org["hr"], case, {"action": "accept"})          # the reply is not due yet
    assert not svc._can(db, case, "handler", org["hr"])["decide"]
    mine = svc.mine(db, org["ravi"])
    assert len(mine) == 1 and mine[0]["can_reply"] and mine[0]["evidence"] == [{"index": 0, "name": "photo.png"}]
    assert [i["title"] for i in svc.inbox_items(db, org["ravi"])][0].startswith("Reply to notice")
    svc.reply(db, org["ravi"], case, {"text": "I was unwell"}, [("note.pdf", b"%PDF-1.4 x")])
    assert case.stage == "decision" and svc._can(db, case, "handler", org["hr"])["decide"]
    with pytest.raises(HTTPException):
        svc.reply(db, org["ravi"], case, {"text": "again"})
    ev = next(e for e in case.events if e.kind == "show_cause")
    svc.acknowledge(db, org["ravi"], case, ev.id)
    assert ev.acknowledged_at is not None
    assert any(i["title"].startswith("Reply in") for i in svc.inbox_items(db, org["hr"]))
    svc.decide(db, org["hr"], case, {"action": "accept"})
    assert case.stage == "closed" and case.outcome == "reply_accepted"
    for lang in ("en", "hi", "ar"):
        data = letters.pdf(db, case, "show_cause", lang, org["hr"], {"charges": "x"})
        assert data.startswith(b"%PDF") and len(data) > 1000
    org["ravi"].language = "mr"
    assert letters.lang_for(org["ravi"]) == "hi"


def test_minor_penalty_and_appeal(db, org):
    case = to_decision(db, org, raise_case(db, org["hr"], org["ravi"]))
    with pytest.raises(HTTPException) as e:
        svc.give_penalty(db, org["hr"], case, {"kind": "suspension", "days": 2, "start": TODAY.isoformat(),
                                               "reason": "Left the line twice this month"})
    assert e.value.status_code == 409                                  # a major penalty needs an inquiry
    svc.decide(db, org["hr"], case, {"action": "penalty", "kind": "written_warning", "reason": "Left the line twice",
                                     "appeal_authority_id": org["hr2"].id})
    p = case.penalties[0]
    assert case.stage == "penalty" and p.expires_on > TODAY + timedelta(days=360) and case.appeal_due > TODAY
    assert svc.active_warnings(db, org["ravi"].id) == [p]
    assert not svc.active_warnings(db, org["ravi"].id, today=p.expires_on + timedelta(days=1))
    assert svc.role_of(db, org["hr2"], case) == "handler"
    svc.appeal(db, org["ravi"], case, {"text": "I had told my supervisor before leaving"})
    assert case.stage == "appeal"
    svc.decide_appeal(db, org["hr2"], case, {"result": "set_aside", "text": "The supervisor confirms it"})
    assert case.stage == "closed" and case.outcome == "set_aside" and p.status == "cancelled"
    assert svc.active_warnings(db, org["ravi"].id) == []


def test_inquiry_then_major_penalty_and_suspension_blocks(db, org):
    from app.services import gate
    case = to_decision(db, org, raise_case(db, org["hr"], org["ravi"]))
    at = datetime.combine(TODAY + timedelta(days=2), datetime.min.time()).replace(hour=11)
    svc.decide(db, org["hr"], case, {"action": "inquiry", "officer_id": org["boss"].id, "hearing_at": at.isoformat(),
                                     "where": "Conference room", "co_worker": "Sunil"})
    assert case.stage == "inquiry" and svc.role_of(db, org["boss"], case) == "officer"
    assert svc.hearings_for(db, org["ravi"], TODAY, TODAY + timedelta(days=5))[0]["case"] == case.number
    data = {"kind": "suspension", "days": 3, "start": (TODAY + timedelta(days=1)).isoformat(),
            "reason": "Proved at the inquiry: left the line twice"}
    with pytest.raises(HTTPException):
        svc.give_penalty(db, org["hr"], case, data)                    # findings first
    svc.minutes(db, org["boss"], case, {"text": "Heard Ravi and two witnesses", "proved": "proved"}, kind="findings")
    with pytest.raises(HTTPException) as e:
        svc.give_penalty(db, org["hr"], case, {**data, "days": 5})     # India: at most 4 days
    assert e.value.status_code == 422
    svc.give_penalty(db, org["hr"], case, data)
    day = TODAY + timedelta(days=2)
    assert svc.suspended_on(db, org["ravi"].id, day) and not svc.suspended_on(db, org["ravi"].id, TODAY)
    with pytest.raises(HTTPException):
        gate.request_pass(db, org["ravi"], {"kind": "personal", "day": day.isoformat(), "out_time": "11:00",
                                            "back_time": "12:00", "reason": "Bank"})


def test_suspension_subsistence_after_hr_head(db, org):
    case = to_decision(db, org, raise_case(db, org["hr"], org["ravi"]))
    start = TODAY - timedelta(days=6)
    svc.suspend(db, org["hr"], case, {"start": start.isoformat()})
    assert svc.suspended_on(db, org["ravi"].id, TODAY)
    assert svc.sync_subsistence(db, case) == 0                         # not approved yet
    mine, theirs = (svc.case_view(db, case, "handler", org[k])["can"] for k in ("hr", "hr2"))
    assert mine["awaiting_head"] and not mine["approve_suspension"] and theirs["approve_suspension"]
    with pytest.raises(HTTPException) as e:
        svc.approve_suspension(db, org["hr"], case)                    # who suspended: another HR Head approves
    assert e.value.status_code == 403
    svc.approve_suspension(db, org["hr2"], case)
    lines = [p for p in case.penalties if p.kind == "subsistence"]
    from app.services import attendance_status
    absent = sum(1 for d, (st, _) in attendance_status.statuses_for_range_many(
        db, [org["ravi"]], start, TODAY)[org["ravi"].id].items() if st.status == "absent")
    assert absent > 0 and sum(p.days for p in lines) == pytest.approx(absent * 0.5)
    adj = db.query(PayDayAdjustment).filter(PayDayAdjustment.employee_id == org["ravi"].id).all()
    assert sum(a.days for a in adj) == pytest.approx(absent * 0.5) and adj[0].source == "discipline"
    assert svc.sync_subsistence(db, case) == 0                         # nothing new: no double counting
    svc.end_suspension(db, org["hr"], case, {"end": TODAY.isoformat()})
    assert not svc.suspended_on(db, org["ravi"].id, TODAY + timedelta(days=1))


def test_uae_fine_statement_cap_and_approval(db, org):
    ent = LegalEntity(name="Dubai", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae")
    db.add(ent)
    db.flush()
    loc = Location(name="Jebel Ali", timezone="Asia/Dubai", is_active=True, entity_id=ent.id)
    db.add(loc)
    db.flush()
    org["ravi"].location_id = loc.id
    db.commit()
    case = raise_case(db, org["hr"], org["ravi"])
    assert case.country == "AE"
    svc.show_cause(db, org["hr"], case, {"charges": "Damaged the forklift by careless driving", "reply_days": 1})
    case.reply_due = TODAY - timedelta(days=1)                         # no reply came
    db.commit()
    fine = {"kind": "fine", "amount": 400, "reason": "Damage seen on camera, admitted to the supervisor"}
    with pytest.raises(HTTPException) as e:
        svc.decide(db, org["hr"], case, {"action": "penalty", **fine})
    assert "statement" in str(e.value.detail)
    svc.statement(db, org["hr"], case, {"text": "Says the brakes were weak"})
    with pytest.raises(HTTPException) as e:
        svc.give_penalty(db, org["hr"], case, {**fine, "kind": "oral_warning"})
    assert e.value.status_code == 422                                  # not on the UAE list
    with pytest.raises(HTTPException):
        svc.give_penalty(db, org["hr"], case, {**fine, "amount": 6000})  # over 5 days' pay (30000 / 30 x 5)
    svc.give_penalty(db, org["hr"], case, fine)
    p = case.penalties[0]
    assert p.status == "proposed" and not db.query(PayDeduction).count()
    assert [svc.case_view(db, case, "handler", org[k])["penalties"][0]["can_approve"] for k in ("hr", "hr2")] == [False, True]
    with pytest.raises(HTTPException):
        svc.decide_penalty(db, org["hr"], p, True, {})
    svc.decide_penalty(db, org["hr2"], p, True, {})
    d = db.query(PayDeduction).one()
    assert (d.kind, d.amount, d.source) == ("fine", 400, "discipline") and p.pay_ref["id"] == d.id


def test_termination_opens_an_exit_and_the_daily_job(db, org):
    case = to_decision(db, org, raise_case(db, org["hr"], org["ravi"]))
    svc.decide(db, org["hr"], case, {"action": "inquiry", "officer_id": org["boss"].id,
                                     "hearing_at": datetime.combine(TODAY, datetime.min.time()).replace(hour=23).isoformat()})
    svc.minutes(db, org["hr"], case, {"text": "Theft proved on camera", "proved": "proved"}, kind="findings")
    svc.give_penalty(db, org["hr"], case, {"kind": "termination", "last_day": (TODAY + timedelta(days=3)).isoformat(),
                                           "reason": "Theft of copper wire, proved at the inquiry"})
    ex = db.query(ExitCase).filter(ExitCase.employee_id == org["ravi"].id).one()
    assert ex.kind == "termination" and case.outcome == "terminated"
    case.appeal_due = TODAY - timedelta(days=1)
    db.commit()
    n = svc.daily(db)
    db.refresh(case)
    assert n["closed"] == 1 and case.stage == "closed" and case.outcome == "terminated"


def test_close_withdrawn_and_stop_increment(db, org):
    case = raise_case(db, org["hr"], org["ravi"])
    svc.review(db, org["hr"], case, {"action": "counsel", "text": "Talked about leaving the line"})
    assert case.stage == "closed" and case.outcome == "counselled"
    assert not db.query(Document).count()                              # no letter unless asked
    c2 = to_decision(db, org, raise_case(db, org["hr"], org["ravi"]))
    svc.decide(db, org["hr"], c2, {"action": "inquiry", "officer_id": org["boss"].id,
                                   "hearing_at": datetime.combine(TODAY, datetime.min.time()).replace(hour=23).isoformat()})
    svc.minutes(db, org["boss"], c2, {"text": "Proved", "proved": "proved"}, kind="findings")
    svc.give_penalty(db, org["hr"], c2, {"kind": "stop_increment", "months": 12, "reason": "Repeated absence proved"})
    assert org["ravi"].id in svc.increment_stopped(db)
    c3 = to_decision(db, org, raise_case(db, org["hr"], org["ravi"]))
    svc.close(db, org["hr"], c3, {"outcome": "withdrawn", "text": "The complaint was withdrawn"})
    assert c3.outcome == "withdrawn" and c3.events[-1].document_id is not None


def test_router_raise_and_my_cases(db, org):
    from app.routers import discipline as router
    api = FastAPI()
    api.include_router(router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    c = TestClient(api)
    h = lambda u: {"Authorization": f"Bearer {create_access_token({'sub': str(u.id)})}"}  # noqa: E731
    import json
    r = c.post("/api/discipline/cases", headers=h(org["boss"]),
               data={"data": json.dumps({"employee_id": org["ravi"].id, "category": "lateness",
                                         "incident_date": TODAY.isoformat(), "description": "Late five days running"})})
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "raiser" and "description" not in r.json()
    cid = r.json()["id"]
    assert c.get(f"/api/discipline/cases/{cid}", headers=h(org["other"])).status_code == 404
    r = c.post(f"/api/discipline/cases/{cid}/show-cause", headers=h(org["hr"]),
               json={"charges": "Late on five days running this week"})
    assert r.status_code == 200 and r.json()["stage"] == "show_cause"
    assert c.get("/api/discipline/mine/count", headers=h(org["ravi"])).json() == {"count": 1}
    r = c.post(f"/api/discipline/mine/{cid}/reply", headers=h(org["ravi"]), data={"data": json.dumps({"text": "Bus late"})})
    assert r.status_code == 200 and r.json()["stage"] == "decision"
    assert c.post(f"/api/discipline/mine/{cid}/reply", headers=h(org["other"]),
                  data={"data": json.dumps({"text": "x"})}).status_code == 404
    assert c.get("/api/discipline/cases.xlsx", headers=h(org["hr"])).status_code == 200
    assert len(c.get("/api/discipline/cases", headers=h(org["hr"])).json()) == 1
    assert c.get("/api/discipline/cases", headers=h(org["boss"])).json() == []


def test_the_person_is_told_in_their_language(db, org):
    from app.models.notification import Notification
    org["ravi"].language = "hi"
    db.commit()
    case = raise_case(db, org["hr"], org["ravi"])
    svc.show_cause(db, org["hr"], case, {"charges": "Left the line without leave on Monday"})
    n = db.query(Notification).filter(Notification.employee_id == org["ravi"].id).one()
    assert n.title == "HR का पत्र" and case.number in n.message and n.link == "/my-cases"


def test_suspended_no_punches_and_the_hooks(db, org):
    from types import SimpleNamespace
    from app.services import attendance_punch as ap
    from app.services import calendar_feeds, inbox, pay_revision
    case = to_decision(db, org, raise_case(db, org["hr"], org["ravi"]))
    at = datetime.combine(TODAY + timedelta(days=1), datetime.min.time()).replace(hour=11)
    svc.decide(db, org["hr"], case, {"action": "inquiry", "officer_id": org["boss"].id, "hearing_at": at.isoformat(),
                                     "where": "Conference room"})
    feed = calendar_feeds.ics(db, calendar_feeds.make(db, org["ravi"], "mine"))
    assert f"Hearing\\, case {case.number}" in feed or f"Hearing, case {case.number}" in feed
    assert "Conference room" in feed
    assert case.number in calendar_feeds.ics(db, calendar_feeds.make(db, org["boss"], "mine"))
    assert case.number not in calendar_feeds.ics(db, calendar_feeds.make(db, org["other"], "mine"))

    assert ap.record_punch(db, ap.punch_context(db, org["ravi"]), "in")
    svc.suspend(db, org["hr"], case, {"start": TODAY.isoformat()})
    with pytest.raises(ValueError, match="suspended"):
        ap.record_punch(db, ap.punch_context(db, org["ravi"]), "out")
    assert ap.record_sighting(db, org["ravi"])["recorded"] is False

    kinds = {(i["kind"], i["title"].split(":")[0]) for i in inbox.items_for(db, org["hr"]) if i["kind"].startswith("discipline")}
    assert ("discipline", "Subsistence allowance to approve") in kinds
    assert any(i["kind"] == "discipline_mine" for i in inbox.items_for(db, org["ravi"]))
    assert not any(i["kind"].startswith("discipline") for i in inbox.items_for(db, org["other"]))

    svc.minutes(db, org["boss"], case, {"text": "Proved", "proved": "proved"}, kind="findings")
    svc.give_penalty(db, org["hr"], case, {"kind": "stop_increment", "months": 6, "reason": "Proved at the inquiry"})
    rev = SimpleNamespace(filters={}, exclude_notice=True, entity_id=None,
                          currency=pay_revision._currency_of_entity(db, pay_revision._entity_map(db)(org["other"])))
    names = {e.name for e in pay_revision.eligible(db, rev)}
    assert "Om" in names and "Ravi" not in names


def test_data_export_only_what_the_person_was_told(db, org):
    from app.services import privacy
    svc.note(db, org["hr"], case := raise_case(db, org["hr"], org["ravi"]), {"text": "Staff only: check CCTV"})
    data, _ = privacy.my_data_sections(db, org["ravi"])
    assert data["requests.json"]["discipline_cases"] == []                      # not told yet
    svc.show_cause(db, org["hr"], case, {"charges": "Left the line without leave on Monday"})
    out = privacy.my_data_sections(db, org["ravi"])[0]["requests.json"]["discipline_cases"]
    assert [c["number"] for c in out] == [case.number]
    assert "description" not in out[0] and "witnesses" not in out[0]
    assert {e["kind"] for e in out[0]["events"]} == {"show_cause"}            # no note, no "raised"


def test_letters_only_for_the_person_and_the_case_staff(db, org):
    from app.routers import documents
    api = FastAPI()
    api.include_router(documents.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    c = TestClient(api)
    h = lambda u: {"Authorization": f"Bearer {create_access_token({'sub': str(u.id)})}"}  # noqa: E731
    case = raise_case(db, org["hr"], org["ravi"])
    svc.show_cause(db, org["hr"], case, {"charges": "Left the line without leave on Monday"})
    doc = db.query(Document).filter(Document.document_type == "discipline_letter").one()
    assert c.get(f"/api/documents/download/{doc.filename}", headers=h(org["ravi"])).status_code == 200
    assert c.get(f"/api/documents/download/{doc.filename}", headers=h(org["hr"])).status_code == 200
    for who in ("other", "boss"):
        assert c.get(f"/api/documents/download/{doc.filename}", headers=h(org[who])).status_code == 404
    assert [d["id"] for d in c.get(f"/api/documents/list/{org['ravi'].id}", headers=h(org["ravi"])).json()] == [doc.id]
    assert c.get(f"/api/documents/list/{org['ravi'].id}", headers=h(org["hr"])).json() == []
    assert c.get("/api/documents", headers=h(org["hr"])).json()["documents"] == []
    org["hr2"].hr_role = "assistant"                                    # not Employment Relations: no letter
    db.commit()
    assert c.get(f"/api/documents/download/{doc.filename}", headers=h(org["hr2"])).status_code == 404


def test_english_inside_an_arabic_letter_stays_left_to_right(db, org):
    case = raise_case(db, org["hr"], org["ravi"], clause="4.2 Leaving the workplace")
    _, ar = letters.body(case, "show_cause", "ar", {"charges": "Left Line 2 for an hour."})
    assert "‎4.2 Leaving the workplace‎" in ar and "‎Left Line 2 for an hour.‎" in ar
    _, en = letters.body(case, "show_cause", "en", {"charges": "Left Line 2 for an hour."})
    assert "‎" not in en
    assert letters._ltr("غادر الخط", "ar") == "غادر الخط"
    assert "‎" not in letters.body(case, "show_cause", "hi", {"charges": "x y z"})[1]


def test_arabic_letters_count_days_right(db, org):
    assert [letters._ar_days(n) for n in (1, 2, 7, 15)] == ["يوم واحد", "يومان", "7 أيام", "15 يومًا"]
    case = raise_case(db, org["hr"], org["ravi"])
    _, ar = letters.body(case, "penalty", "ar", {"days": 15, "penalty": "x"})
    assert "خلال 15 يومًا إلى" in ar
    assert "for 3 days" in letters.penalty_text("en", "suspension", days=3, start=TODAY, end=TODAY)
