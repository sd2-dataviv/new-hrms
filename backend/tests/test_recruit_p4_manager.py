"""§70 (gap analysis phase 4): the manager's steps. A requisition's JD and Return for Changes, advert approval, channel
run dates and auto-close, "Screened" instead of shortlisted, HR's pre-screen, the hiring manager's shortlist (and
their delegate) with its working-day SLA, coded reasons on every rejection and the regret letter.

    pytest tests/test_recruit_p4_manager.py -v
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from starlette.exceptions import HTTPException

from app.models.audit_log import AuditLog
from app.models.holiday import Holiday
from app.models.location import Location
from app.models.messaging import MessageLog
from app.models.notification import Notification
from app.models.org import LegalEntity
from app.models.recruit import (ApplicantFile, ChannelPost, MeeraSession, RecruitMessage, RequisitionComment,
                                ShortlistRequest, Vacancy)
from app.models.workflow import ApprovalDelegation, ApprovalReminder
from app.services import careers, meera, messaging, recruit_channels, recruit_regret, recruit_shortlist
from app.services import recruit_applicants as apps_svc
from app.services import recruit_core as rc
from app.services import recruit_vacancies as vac_svc
from test_punches import db, make_employee  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit
TODAY = date.today()


@pytest.fixture(autouse=True)
def quiet(monkeypatch, tmp_path):
    sent = []
    monkeypatch.setattr(messaging, "notify_phone", lambda db, phone, country, event, **kw: sent.append((phone, kw)))
    monkeypatch.setattr(messaging, "settings_of", lambda db: {"provider": "test"})
    monkeypatch.setattr(rc, "FILES_DIR", str(tmp_path / "applicants"))
    from app.services import resume_parse
    monkeypatch.setattr(resume_parse, "queue", lambda db, aid, fid: None)
    return sent


def world(db, **kw):
    ent = LegalEntity(name="Shreeji", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", is_default=True)
    db.add(ent)
    db.flush()
    loc = db.query(Location).first()
    loc.entity_id = ent.id
    hr, hr2 = make_employee(db, "Hr", role="admin"), make_employee(db, "Hrtwo", role="admin")
    boss, other = make_employee(db, "Boss", role="manager"), make_employee(db, "Other", role="manager")
    deputy = make_employee(db, "Deputy")
    v = Vacancy(code="V-0001", entity_id=ent.id, location_id=loc.id, designation="CNC Operator", title="CNC Operator",
                description="Runs CNC machines on the night shift.", openings=2, status="draft",
                hiring_manager_id=boss.id, recruiter_id=hr.id, created_by=hr.id, questions=[], skills=[], rounds=[],
                **kw)
    db.add(v)
    db.commit()
    return SimpleNamespace(ent=ent, loc=loc, hr=hr, hr2=hr2, boss=boss, other=other, deputy=deputy, v=v)


def applicant(db, w, name="Sunil Pawar", phone="+919876543210", email=None, stage="hr_review", v=None):
    a, _ = rc.upsert_applicant(db, w.ent.id, name=name, phone=phone, email=email, consent=True)
    app, _ = rc.apply(db, a, v or w.v, source="careers")
    app.screening = "passed"
    if stage != app.stage:
        rc.move(db, app, stage, by=w.hr.id)
    db.commit()
    return app


def delegate(db, w, start=-1, end=1):
    db.add(ApprovalDelegation(delegator_id=w.boss.id, delegate_id=w.deputy.id, start_date=TODAY + timedelta(days=start),
                              end_date=TODAY + timedelta(days=end)))
    db.commit()


def advert_on(db):
    rc.save_settings(db, {"advert_approval": True})
    db.commit()


def client(db, who):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.core.errors import install
    from app.routers import interviews, recruit
    api = FastAPI()
    install(api)
    api.include_router(recruit.router, prefix="/api")
    api.include_router(interviews.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    return TestClient(api)


def notes_for(db, emp):
    return db.query(Notification).filter(Notification.employee_id == emp.id).order_by(Notification.id).all()


# ─────────────────────────────────────────────── REC-01: the requisition's JD

def test_a_new_position_needs_a_jd_and_the_jd_becomes_the_jobs_description(db):
    w = world(db)
    r = vac_svc.requisition_save(db, w.boss, {"location_id": w.loc.id, "designation": "Welder"})
    with pytest.raises(HTTPException) as e:
        vac_svc.requisition_act(db, w.boss, r, "submit")
    assert e.value.status_code == 422 and "Add a job description for a new position." in str(e.value.detail)
    db.rollback()
    rep = vac_svc.requisition_save(db, w.boss, {"location_id": w.loc.id, "designation": "Fitter",
                                                "reason": "replacement"})
    assert vac_svc.requisition_act(db, w.boss, rep, "submit").status == "pending"          # a replacement: no JD needed
    vac_svc.requisition_save(db, w.boss, {"job_description": "Welds frames on the second shift."}, r)
    vac_svc.requisition_act(db, w.boss, r, "submit")
    vac_svc.requisition_act(db, w.hr, r, "approve")
    v = vac_svc.vacancy_from_requisition(db, w.hr, r, {})
    assert v.description == "Welds frames on the second shift." and v.hiring_manager_id == w.boss.id
    assert vac_svc.requisition_view(db, r)["job_description"] == "Welds frames on the second shift."


def test_hr_returns_a_requisition_with_a_note_and_the_manager_sends_it_again(db):
    w = world(db)
    r = vac_svc.requisition_save(db, w.boss, {"location_id": w.loc.id, "designation": "Welder",
                                             "job_description": "Welds."})
    vac_svc.requisition_act(db, w.boss, r, "submit")
    with pytest.raises(HTTPException) as e:
        vac_svc.requisition_act(db, w.boss, r, "return", "Add the shift")
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        vac_svc.requisition_act(db, w.hr, r, "return", " ")
    assert e.value.status_code == 422
    db.rollback()
    vac_svc.requisition_act(db, w.hr, r, "return", "Add the shift timings")
    assert r.status == "draft"
    c = db.query(RequisitionComment).filter_by(requisition_id=r.id).one()
    assert c.kind == "returned" and c.text == "Add the shift timings" and c.person_id == w.hr.id
    assert [n.title for n in notes_for(db, w.boss)] == [f"Requisition {r.number} returned for changes"]
    assert db.query(AuditLog).filter_by(action="requisition_returned").count() == 1
    vac_svc.requisition_save(db, w.boss, {"job_description": "Welds. Shift 22:00 to 06:00."}, r)
    assert vac_svc.requisition_act(db, w.boss, r, "submit").status == "pending"
    own = vac_svc.requisition_save(db, w.hr, {"location_id": w.loc.id, "designation": "Clerk", "job_description": "x"})
    vac_svc.requisition_act(db, w.hr, own, "submit")
    with pytest.raises(HTTPException) as e:
        vac_svc.requisition_act(db, w.hr, own, "return", "Change it")                     # another HR person decides
    assert e.value.status_code == 403


# ─────────────────────────────────────────────── REC-02: advert approval

def test_with_the_switch_off_a_job_opens_as_today(db):
    w = world(db)
    vac_svc.vacancy_status(db, w.hr, w.v, "open")
    assert w.v.status == "open" and w.v.advert_status == "none"
    assert vac_svc.vacancy_view(db, w.v)["advert"]["required"] is False


def test_opening_waits_for_the_managers_approval_and_asks_once(db):
    w = world(db)
    advert_on(db)
    with pytest.raises(HTTPException) as e:
        vac_svc.vacancy_status(db, w.hr, w.v, "open")
    assert e.value.status_code == 409 and e.value.code == "advert_not_approved"
    assert "Boss has not approved this advert yet" in e.value.detail
    db.rollback()
    assert w.v.advert_status == "waiting" and w.v.status == "draft"
    with pytest.raises(HTTPException):
        vac_svc.vacancy_status(db, w.hr, w.v, "open")                                   # asked already: not again
    db.rollback()
    assert [(n.title, n.link) for n in notes_for(db, w.boss)] == [("Approve the advert: CNC Operator", "/hiring/shortlist")]
    assert [x["kind"] for x in vac_svc.inbox_items(db, w.boss)] == ["advert"]
    vac_svc.advert_decide(db, w.boss, w.v, True)
    assert w.v.advert_status == "approved" and w.v.advert_decided_by == w.boss.id
    assert [n.title for n in notes_for(db, w.hr)] == ["Advert approved: CNC Operator"]
    vac_svc.vacancy_status(db, w.hr, w.v, "open")
    assert w.v.status == "open" and vac_svc.inbox_items(db, w.boss) == []


def test_changes_asked_and_a_change_after_approval_asks_again(db):
    w = world(db)
    advert_on(db)
    vac_svc.advert_ask(db, w.hr, w.v)
    with pytest.raises(HTTPException) as e:
        vac_svc.advert_decide(db, w.boss, w.v, False, "")
    assert e.value.status_code == 422
    db.rollback()
    vac_svc.advert_decide(db, w.boss, w.v, False, "Say it is a night shift job")
    assert w.v.advert_status == "changes" and w.v.advert_note == "Say it is a night shift job"
    vac_svc.vacancy_save(db, w.hr, {"description": "Night shift: runs CNC machines."}, w.v)
    vac_svc.advert_ask(db, w.hr, w.v)
    vac_svc.advert_decide(db, w.boss, w.v, True)
    vac_svc.vacancy_save(db, w.hr, {"description": "Night shift: runs and sets CNC machines."}, w.v)   # a draft: free
    assert vac_svc.advert_view(db, w.v, full=True)["changed"] is True
    with pytest.raises(HTTPException) as e:
        vac_svc.vacancy_status(db, w.hr, w.v, "open")
    assert e.value.code == "advert_changed" and "changed after Boss approved it" in e.value.detail
    db.rollback()
    assert w.v.advert_status == "waiting"


def test_a_live_approved_advert_is_locked_but_its_dates_and_openings_move(db):
    w = world(db)
    advert_on(db)
    vac_svc.advert_ask(db, w.hr, w.v)
    vac_svc.advert_decide(db, w.boss, w.v, True)
    vac_svc.vacancy_status(db, w.hr, w.v, "open")
    with pytest.raises(HTTPException) as e:
        vac_svc.vacancy_save(db, w.hr, {"description": "Other words"}, w.v)
    assert e.value.status_code == 409 and e.value.code == "advert_locked" and "Pause the job" in e.value.detail
    db.rollback()
    vac_svc.vacancy_save(db, w.hr, {"openings": 3, "closes_on": TODAY + timedelta(days=10)}, w.v)   # no date before
    p = ChannelPost(vacancy_id=w.v.id, entity_id=w.ent.id, channel="naukri", status="manual",
                    runs_to=TODAY + timedelta(days=10))
    db.add(p)
    db.commit()
    with pytest.raises(HTTPException) as e:
        vac_svc.vacancy_save(db, w.hr, {"closes_on": TODAY + timedelta(days=20)}, w.v)
    assert e.value.status_code == 422 and "Say why the closing date moves" in str(e.value.detail)
    db.rollback()
    vac_svc.vacancy_save(db, w.hr, {"closes_on": TODAY + timedelta(days=20), "date_reason": "Few applicants"}, w.v)
    last = w.v.date_changes[-1]
    assert last["field"] == "closes_on" and last["reason"] == "Few applicants" and last["by"] == w.hr.id
    assert last["to"] == (TODAY + timedelta(days=20)).isoformat() and p.runs_to == TODAY + timedelta(days=20)
    assert db.query(AuditLog).filter_by(action="vacancy_extended").count() == 1
    assert vac_svc.vacancy_view(db, w.v)["date_changes"][-1]["reason"] == "Few applicants"


def test_only_the_hiring_manager_or_their_delegate_approves(db):
    w = world(db)
    advert_on(db)
    vac_svc.advert_ask(db, w.hr, w.v)
    with pytest.raises(HTTPException) as e:
        vac_svc.advert_decide(db, w.other, w.v, True)
    assert e.value.status_code == 404
    delegate(db, w, start=-5, end=-1)                                                   # over yesterday
    with pytest.raises(HTTPException) as e:
        vac_svc.advert_decide(db, w.deputy, w.v, True)
    assert e.value.status_code == 404
    delegate(db, w)
    assert [a["code"] for a in recruit_shortlist.open_for(db, w.deputy)["adverts"]] == ["V-0001"]
    assert [x["kind"] for x in vac_svc.inbox_items(db, w.deputy)] == ["advert"]
    assert vac_svc.inbox_items(db, w.deputy)[0]["link"] == "/my-hiring"                 # an employee login
    vac_svc.advert_decide(db, w.deputy, w.v, True)
    assert w.v.advert_status == "approved"
    log = db.query(AuditLog).filter_by(action="advert_approved").one()
    assert log.details["for"] == w.boss.id


def test_no_hiring_manager_no_advert_approval(db):
    w = world(db)
    w.v.hiring_manager_id = None
    db.commit()
    advert_on(db)
    with pytest.raises(HTTPException) as e:
        vac_svc.advert_ask(db, w.hr, w.v)
    assert e.value.code == "no_hiring_manager"
    with pytest.raises(HTTPException) as e:
        vac_svc.vacancy_status(db, w.hr, w.v, "open")
    assert e.value.code == "no_hiring_manager"


def test_advert_routes_for_the_manager_and_hr(db):
    w = world(db)
    advert_on(db)
    who = {"u": w.hr}
    c = client(db, who)
    r = c.post(f"/api/recruit/vacancies/{w.v.id}/status", json={"status": "open"})
    assert r.status_code == 409 and r.json()["code"] == "advert_not_approved"
    who["u"] = w.other
    assert c.post(f"/api/recruit/vacancies/{w.v.id}/advert/approve").status_code == 404
    who["u"] = w.boss
    r = c.post(f"/api/recruit/vacancies/{w.v.id}/advert/changes", json={"note": "Add the pay"})
    assert r.status_code == 200 and r.json()["advert"]["status"] == "changes"
    who["u"] = w.hr
    assert c.post(f"/api/recruit/vacancies/{w.v.id}/advert/ask").json()["advert"]["status"] == "waiting"
    who["u"] = w.boss
    assert c.post(f"/api/recruit/vacancies/{w.v.id}/advert/approve").json()["advert"]["status"] == "approved"
    who["u"] = w.hr
    r = c.post(f"/api/recruit/vacancies/{w.v.id}/status", json={"status": "open"})
    assert r.status_code == 200 and r.json()["status"] == "open"


# ─────────────────────────────────────────────── REC-03: channel runs

def test_posts_close_after_their_run_or_the_closing_date_and_the_recruiter_hears_once(db):
    w = world(db, closes_on=TODAY + timedelta(days=30))
    w.v.status = "open"
    p1 = ChannelPost(vacancy_id=w.v.id, entity_id=w.ent.id, channel="naukri", status="manual",
                     runs_to=TODAY - timedelta(days=1))
    p2 = ChannelPost(vacancy_id=w.v.id, entity_id=w.ent.id, channel="indeed", status="manual",
                     runs_to=TODAY + timedelta(days=5))
    db.add_all([p1, p2])
    db.commit()
    assert recruit_channels.close_due_posts(db) == {"posts_closed": 1, "vacancies": 1}
    assert p1.status == "closed" and p2.status == "manual"
    assert [n.title for n in notes_for(db, w.hr)] == ["V-0001: 1 post closed"]
    assert recruit_channels.close_due_posts(db)["posts_closed"] == 0                       # once
    w.v.closes_on = TODAY - timedelta(days=1)
    db.commit()
    assert recruit_channels.close_due_posts(db)["posts_closed"] == 1 and p2.status == "closed"
    assert "closing date" in notes_for(db, w.hr)[-1].message
    assert db.query(AuditLog).filter_by(action="post_closed_auto").count() == 2


def test_run_dates_on_a_post(db):
    w = world(db)
    p = ChannelPost(vacancy_id=w.v.id, entity_id=w.ent.id, channel="naukri", status="manual")
    db.add(p)
    db.commit()
    recruit_channels.update_post(p, {"runs_from": TODAY, "runs_to": TODAY + timedelta(days=14)})
    assert recruit_channels.post_view(p)["runs_to"] == (TODAY + timedelta(days=14)).isoformat()
    with pytest.raises(HTTPException) as e:
        recruit_channels.update_post(p, {"runs_to": TODAY - timedelta(days=1)})
    assert e.value.status_code == 422


# ─────────────────────────────────────────────── criterion 12: a person shortlists

def test_a_passed_screening_is_screened_and_never_shortlisted(db):
    w = world(db)
    w.v.status = "open"
    db.commit()
    app = applicant(db, w, stage="applied")
    assert careers.screen(db, app) == "screened"
    assert app.stage == "hr_review" and app.screening == "passed" and "Screening: passed" in app.summary
    fast = Vacancy(code="V-0002", entity_id=w.ent.id, location_id=w.loc.id, designation="Packer", title="Packer",
                   openings=5, status="open", instant_booking=True, questions=[], skills=[], rounds=[])
    db.add(fast)
    db.commit()
    app2 = applicant(db, w, name="Ravi Kumar", phone="+919811111111", stage="applied", v=fast)
    assert careers.screen(db, app2) == "passed" and app2.stage == "shortlisted"           # the job's own switch


def test_meera_says_the_team_will_review_and_offers_no_times(db):
    w = world(db)
    w.v.status = "open"
    db.commit()
    app = applicant(db, w, stage="applied")
    tn = meera.Turn(db, MeeraSession(entity_id=w.ent.id, language="hi", state={}))
    meera.finish(tn, app)
    assert app.stage == "hr_review" and len(tn.out) == 1 and not tn.out[0]["options"]
    assert "हायरिंग टीम" in tn.out[0]["text"]


# ─────────────────────────────────────────────── REC-05 / 06: the manager's shortlist

def test_pre_screen_then_send_to_the_manager_due_in_working_days(db, monkeypatch):
    w = world(db)
    monday = TODAY - timedelta(days=TODAY.weekday())
    friday = monday + timedelta(days=4)
    db.add(Holiday(name="Festival", date=monday + timedelta(days=7)))                   # next Monday
    db.commit()
    monkeypatch.setattr(recruit_shortlist, "local_now", lambda db, v, now=None: datetime.combine(friday,
                                                                                                datetime.min.time()))
    a1 = applicant(db, w)
    a2 = applicant(db, w, name="Ravi Kumar", phone="+919811111111", stage="applied")
    gone = applicant(db, w, name="Asha Rao", phone="+919822222222", stage="shortlisted")
    recruit_shortlist.prescreen(db, w.hr, a1, "pass", "Spoke for 10 minutes; can join in 15 days")
    assert a1.prescreen["outcome"] == "pass" and a1.prescreen["by"] == w.hr.id
    out = recruit_shortlist.send_to_manager(db, w.hr, w.v, [a1.id, a2.id, gone.id, 99999], "Two good ones")
    # Friday + 2 working days: Saturday, (Sunday off), (Monday a holiday), Tuesday
    assert out["due_on"] == (monday + timedelta(days=8)).isoformat() and out["sent"] == 2
    assert {s["id"]: s["why"] for s in out["skipped"]} == {gone.id: "already shortlisted",
                                                            99999: "not an application for this job"}
    assert a2.stage == "hr_review"
    assert recruit_shortlist.send_to_manager(db, w.hr, w.v, [a1.id], None)["skipped"][0]["why"] == \
        "already with the manager"
    assert [n.title for n in notes_for(db, w.boss)] == ["Shortlist for CNC Operator: 2 applicants"]
    q = recruit_shortlist.open_for(db, w.boss)["requests"]
    assert [r["applicant"]["name"] for r in q] == ["Sunil Pawar", "Ravi Kumar"]
    assert q[0]["prescreen"]["notes"].startswith("Spoke") and q[0]["note"] == "Two good ones"
    assert recruit_shortlist.open_for(db, w.other)["requests"] == []
    assert [x["kind"] for x in vac_svc.inbox_items(db, w.boss)] == ["shortlist"]


def test_the_manager_shortlists_and_rejects_with_a_reason_and_hr_hears_once(db, quiet):
    w = world(db)
    a1, a2 = applicant(db, w), applicant(db, w, name="Ravi Kumar", phone="+919811111111")
    recruit_shortlist.send_to_manager(db, w.hr, w.v, [a1.id, a2.id], None)
    r1, r2 = db.query(ShortlistRequest).order_by(ShortlistRequest.id).all()
    told = len(quiet)
    recruit_shortlist.decide(db, w.boss, r1.id, "shortlist")
    assert a1.stage == "shortlisted" and r1.decision == "shortlist" and r1.decided_by == w.boss.id
    assert [n.title for n in notes_for(db, w.hr)] == []                                  # one still waiting
    with pytest.raises(HTTPException) as e:
        recruit_shortlist.decide(db, w.boss, r2.id, "reject")
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        recruit_shortlist.decide(db, w.boss, r2.id, "reject", "other")                   # other needs the words
    assert e.value.status_code == 422
    db.rollback()
    recruit_shortlist.decide(db, w.boss, r2.id, "reject", "requirements", "No CNC experience")
    assert a2.stage == "rejected" and a2.reason_code == "requirements" and r2.reason_code == "requirements"
    assert len(quiet) == told and a2.told_at is None                                     # the candidate is not told
    assert [n.message for n in notes_for(db, w.hr)] == [
        "Boss decided on every applicant sent for V-0001: 1 shortlisted, 1 not suitable."]
    with pytest.raises(HTTPException) as e:
        recruit_shortlist.decide(db, w.boss, r2.id, "shortlist")
    assert e.value.status_code == 409
    assert vac_svc.vacancy_view(db, w.v)["regrets_to_send"] == 1


def test_another_manager_gets_404_and_nothing_changes(db):
    w = world(db)
    app = applicant(db, w)
    recruit_shortlist.send_to_manager(db, w.hr, w.v, [app.id], None)
    r = db.query(ShortlistRequest).one()
    f, _ = apps_svc.add_file(db, w.hr, app.applicant, "cv.pdf", b"%PDF-1.4 resume", parse_now=False)
    db.commit()
    who = {"u": w.other}
    c = client(db, who)
    assert c.get(f"/api/recruit/applicants/{app.applicant_id}").status_code == 404
    assert c.post(f"/api/recruit/shortlist/{r.id}/decide", json={"decision": "shortlist"}).status_code == 404
    assert c.get(f"/api/recruit/shortlist/{r.id}/files/{f.id}").status_code == 404
    assert c.post(f"/api/recruit/applications/{app.id}/move", json={"stage": "shortlisted"}).status_code == 403
    assert c.get("/api/recruit/shortlist").json()["requests"] == []
    db.expire_all()
    assert app.stage == "hr_review" and r.decision is None
    who["u"] = w.boss
    assert c.get(f"/api/recruit/shortlist/{r.id}/files/{f.id}").status_code == 200
    out = c.post(f"/api/recruit/shortlist/{r.id}/decide", json={"decision": "shortlist"}).json()
    assert out["decision"] == "shortlist" and out["stage"] == "shortlisted"


def test_a_delegate_with_an_employee_login_shortlists_while_the_manager_is_away(db):
    w = world(db)
    app = applicant(db, w)
    delegate(db, w)
    recruit_shortlist.send_to_manager(db, w.hr, w.v, [app.id], None)
    assert {n.employee_id: n.link for n in db.query(Notification).filter(Notification.title.like("Shortlist for%"))} == \
        {w.boss.id: "/hiring/shortlist", w.deputy.id: "/my-hiring"}
    who = {"u": w.deputy}
    c = client(db, who)
    q = c.get("/api/recruit/shortlist").json()
    assert [x["applicant"]["name"] for x in q["requests"]] == ["Sunil Pawar"] and q["reason_codes"]
    r = c.post(f"/api/recruit/shortlist/{q['requests'][0]['id']}/decide",
               json={"decision": "reject", "reason_code": "not_shortlisted"})
    assert r.status_code == 200 and r.json()["decision"] == "reject"
    assert db.query(AuditLog).filter_by(action="shortlist_decided").one().details["for"] == w.boss.id


def test_hr_moving_the_applicant_closes_the_request_and_a_new_send_starts_afresh(db):
    w = world(db)
    app = applicant(db, w)
    recruit_shortlist.send_to_manager(db, w.hr, w.v, [app.id], None)
    apps_svc.move_and_tell(db, w.hr, app, "on_hold")
    r = db.query(ShortlistRequest).one()
    assert r.decision == "hr" and r.decided_by == w.hr.id
    assert recruit_shortlist.open_for(db, w.boss)["requests"] == []
    recruit_shortlist.send_to_manager(db, w.hr, w.v, [app.id], None)
    assert db.query(ShortlistRequest).count() == 2 and app.stage == "hr_review"
    assert len(recruit_shortlist.open_for(db, w.boss)["requests"]) == 1


def test_sla_reminds_the_manager_the_next_working_morning_then_this_companys_hr(db):
    w = world(db)
    app = applicant(db, w)
    other_ent = LegalEntity(name="Gulf Co", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[4],
                          payroll_pack="gulf")
    db.add(other_ent)
    db.commit()
    from app.models.org import HRScope
    gulf_hr = make_employee(db, "Gulfhr", role="admin")
    db.add(HRScope(employee_id=gulf_hr.id, entity_id=other_ent.id))
    delegate(db, w, start=-30, end=30)
    recruit_shortlist.send_to_manager(db, w.hr, w.v, [app.id], None)
    r = db.query(ShortlistRequest).one()
    monday = TODAY - timedelta(days=TODAY.weekday()) - timedelta(days=7)
    r.due_on = monday + timedelta(days=4)                                               # a Friday
    db.commit()
    db.query(Notification).delete()
    db.commit()

    def at(day, hh):                                                                    # site time (IST) -> UTC
        return datetime.combine(day, datetime.min.time()) + timedelta(hours=hh) - timedelta(hours=5, minutes=30)
    saturday, monday2, tuesday = r.due_on + timedelta(days=1), r.due_on + timedelta(days=3), r.due_on + timedelta(days=4)
    assert recruit_shortlist.run_sla(db, at(r.due_on, 18)) == {"shortlist_reminders": 0, "shortlist_escalations": 0}
    assert recruit_shortlist.run_sla(db, at(saturday, 8))["shortlist_reminders"] == 0     # before 09:00
    assert recruit_shortlist.run_sla(db, at(saturday, 10)) == {"shortlist_reminders": 1, "shortlist_escalations": 0}
    assert {n.employee_id for n in db.query(Notification)} == {w.boss.id, w.deputy.id}
    assert recruit_shortlist.run_sla(db, at(saturday, 11))["shortlist_reminders"] == 0    # once
    assert recruit_shortlist.run_sla(db, at(saturday + timedelta(days=1), 10)) == \
        {"shortlist_reminders": 0, "shortlist_escalations": 0}                          # Sunday: off
    assert recruit_shortlist.run_sla(db, at(monday2, 10))["shortlist_escalations"] == 1   # the 2nd working day
    hr_notes = db.query(Notification).filter(Notification.title.like("Manager's shortlist overdue%")).all()
    assert {n.employee_id for n in hr_notes} == {w.hr.id, w.hr2.id}                      # not the Gulf HR, not Boss
    assert "Boss has not decided on 1 applicant" in hr_notes[0].message
    assert recruit_shortlist.run_sla(db, at(tuesday, 10))["shortlist_escalations"] == 0
    assert db.query(ApprovalReminder).filter_by(kind="shortlist").count() == 2


def test_a_decided_request_is_not_chased_and_the_report_counts_on_time(db):
    w = world(db)
    a1, a2 = applicant(db, w), applicant(db, w, name="Ravi Kumar", phone="+919811111111")
    recruit_shortlist.send_to_manager(db, w.hr, w.v, [a1.id, a2.id], None)
    r1, r2 = db.query(ShortlistRequest).order_by(ShortlistRequest.id).all()
    recruit_shortlist.decide(db, w.boss, r1.id, "shortlist")
    r2.due_on = TODAY - timedelta(days=10)
    db.commit()
    rep = recruit_shortlist.sla_report(db)
    assert rep == [{"manager_id": w.boss.id, "manager_name": "Boss", "on_time": 1, "late": 0, "waiting": 1,
                    "overdue": 1, "on_time_pct": 100}]
    recruit_shortlist.run_sla(db, datetime.utcnow().replace(hour=8))                     # 13:30 IST, a weekday or not
    assert db.query(ApprovalReminder).filter_by(item_id=r1.id).count() == 0


# ─────────────────────────────────────────────── REC-10: reasons and the regret letter

def test_every_rejection_needs_a_known_reason(db):
    w = world(db)
    app = applicant(db, w)
    who = {"u": w.hr}
    c = client(db, who)
    r = c.post(f"/api/recruit/applications/{app.id}/move", json={"stage": "rejected"})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "reason_code"
    assert c.post(f"/api/recruit/applications/{app.id}/move",
                  json={"stage": "rejected", "reason_code": "made_up"}).status_code == 422
    r = c.post(f"/api/recruit/interviews/applications/{app.id}/reject", json={"reason": "No"})
    assert r.status_code == 422
    r = c.post(f"/api/recruit/interviews/applications/{app.id}/reject",
               json={"reason": "", "reason_code": "interview", "tell": False})
    assert r.status_code == 200 and r.json()["stage"] == "rejected"
    db.expire_all()
    assert app.reason_code == "interview" and app.regret_sent_at is None
    assert c.get("/api/recruit/lookups").json()["reason_codes"][0]["code"] == "not_shortlisted"


def test_the_regret_letter_goes_once_by_email_with_the_pdf(db):
    w = world(db)
    app = applicant(db, w, phone=None, email="sunil@example.test")
    apps_svc.move_and_tell(db, w.hr, app, "rejected", None, tell=True, reason_code="requirements")
    assert app.regret_sent_at and app.told_at
    log = db.query(MessageLog).filter_by(channel="email").one()
    assert log.status == "test" and log.to == "sunil@example.test"
    m = db.query(RecruitMessage).filter(RecruitMessage.author == "hr").one()
    assert m.meta == {"delivery": "test", "attachments": ["Regret letter V-0001.pdf"]}
    f = db.query(ApplicantFile).filter_by(kind="regret").one()
    assert f.filename == "Regret letter V-0001.pdf" and f.mime == "application/pdf"
    html = recruit_regret.letter_html(db, app, w.hr)
    assert "Sunil Pawar" in html and "CNC Operator" in html and "requirements" not in html.lower()
    assert recruit_regret.send(db, app, w.hr) == "already"
    assert db.query(MessageLog).count() == 1


def test_a_phone_candidate_gets_the_text_and_hr_keeps_the_letter(db, quiet):
    w = world(db)
    app = applicant(db, w)
    from app.services import recruit_interviews as ri
    ri.reject(db, app, reason="", tell=True, user=w.hr, reason_code="interview")
    assert quiet[-1][0] == "+919876543210" and "CNC Operator" in quiet[-1][1]["message"]
    assert db.query(ApplicantFile).filter_by(kind="regret").count() == 1 and app.regret_sent_at


def test_closing_a_job_queues_one_letter_each_and_never_two(db):
    w = world(db)
    w.v.status = "open"
    db.commit()
    a1 = applicant(db, w)
    a2 = applicant(db, w, name="Ravi Kumar", phone=None, email="ravi@example.test")
    erased = applicant(db, w, name="Asha Rao", phone="+919822222222")
    rc.erase(db, erased.applicant, by=w.hr.id)
    db.commit()
    vac_svc.vacancy_status(db, w.hr, w.v, "closed", reject_open=True)
    assert a1.stage == a2.stage == "rejected" and a1.reason_code == "filled" and a1.regret_due_at
    assert a1.regret_sent_at is None                                                   # not inside the request
    assert recruit_regret.send_due(db) == 2 and a1.regret_sent_at and a2.regret_sent_at
    assert recruit_regret.send_due(db) == 0
    vac_svc.vacancy_status(db, w.hr, w.v, "open")
    vac_svc.vacancy_status(db, w.hr, w.v, "closed", reject_open=True)
    assert recruit_regret.send_due(db) == 0 and db.query(ApplicantFile).filter_by(kind="regret").count() == 2


def test_send_regret_letters_for_the_managers_rejections(db):
    w = world(db)
    app = applicant(db, w)
    recruit_shortlist.send_to_manager(db, w.hr, w.v, [app.id], None)
    recruit_shortlist.decide(db, w.boss, db.query(ShortlistRequest).one().id, "reject", "not_shortlisted")
    assert recruit_regret.queue_vacancy(db, w.v, w.hr) == {"queued": 1, "not_reachable": 0}
    assert vac_svc.vacancy_view(db, w.v)["regrets_to_send"] == 0
    assert recruit_regret.send_due(db) == 1 and app.told_at


def test_erasing_an_applicant_clears_the_new_fields(db):
    w = world(db)
    app = applicant(db, w)
    recruit_shortlist.prescreen(db, w.hr, app, "hold", "Asked about the night shift")
    recruit_shortlist.send_to_manager(db, w.hr, w.v, [app.id], "Talk about pay")
    app.form = {"references": [{"name": "A Ref"}]}
    db.commit()
    rc.erase(db, app.applicant, by=w.hr.id)
    db.commit()
    r = db.query(ShortlistRequest).one()
    assert app.prescreen is None and app.form is None and r.note is None and r.decision == "closed"


# ─────────────────────────────────────────────── settings

def test_settings_check_the_bands_and_keep_reasons_in_use(db):
    w = world(db)
    who = {"u": w.hr}
    c = client(db, who)
    s = c.get("/api/recruit/settings").json()
    assert len(s["rating_sheet"]["traits"]) == 12 and s["rating_sheet"]["bands"][0] == {"label": "Exceptional",
                                                                                     "min": 48, "max": 60}
    traits = [{"label": f"Trait {i}"} for i in range(3)]
    bad = c.put("/api/recruit/settings", json={"rating_sheet": {"traits": traits, "bands": [
        {"label": "Good", "min": 10, "max": 15}, {"label": "Weak", "min": 3, "max": 8}]}})
    assert bad.status_code == 422 and "Bands from 3 to 15 with no gap or overlap" in bad.text
    ok = c.put("/api/recruit/settings", json={"rating_sheet": {"traits": traits, "bands": [
        {"label": "Good", "min": 10, "max": 15}, {"label": "Weak", "min": 3, "max": 9}]}, "shortlist_sla_days": 3})
    assert ok.status_code == 200 and ok.json()["shortlist_sla_days"] == 3
    assert [t["key"] for t in ok.json()["rating_sheet"]["traits"]] == ["trait_0", "trait_1", "trait_2"]
    app = applicant(db, w)
    apps_svc.move_and_tell(db, w.hr, app, "rejected", reason_code="no_show")
    codes = [r for r in s["reason_codes"] if r["code"] not in ("no_show",)]
    r = c.put("/api/recruit/settings", json={"reason_codes": codes})
    assert r.status_code == 422 and "no_show" in r.text
    renamed = [{**r, "label": "Absent"} if r["code"] == "no_show" else r for r in s["reason_codes"]]
    r = c.put("/api/recruit/settings", json={"reason_codes": renamed + [{"label": "Salary Too High"}]})
    assert r.status_code == 200 and r.json()["reason_codes"][-1] == {"code": "salary_too_high",
                                                                      "label": "Salary Too High"}


def test_hr_of_another_company_sees_no_shortlist_requests(db):
    from app.models.org import HRScope
    from app.services import org_scope
    w = world(db)
    app = applicant(db, w)
    f, _ = apps_svc.add_file(db, w.hr, app.applicant, "cv.pdf", b"%PDF-1.4 resume", parse_now=False)
    recruit_shortlist.send_to_manager(db, w.hr, w.v, [app.id], None)
    r = db.query(ShortlistRequest).one()
    gulf = LegalEntity(name="Gulf Co", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[4],
                       payroll_pack="gulf")
    db.add(gulf)
    db.flush()
    gulf_hr = make_employee(db, "Gulfhr", role="admin")
    db.add(HRScope(employee_id=gulf_hr.id, entity_id=gulf.id))
    db.commit()
    assert len(recruit_shortlist.open_for(db, w.hr)["requests"]) == 1
    org_scope.apply(db, gulf_hr)
    assert recruit_shortlist.open_for(db, gulf_hr)["requests"] == []
    with pytest.raises(HTTPException) as e:
        recruit_shortlist.file_for(db, gulf_hr, r.id, f.id)
    assert e.value.status_code == 404


def test_can_decide_tells_who_may_press_the_buttons(db):
    w = world(db)
    app = applicant(db, w)
    recruit_shortlist.send_to_manager(db, w.hr, w.v, [app.id], None)
    assert recruit_shortlist.open_for(db, w.boss)["requests"][0]["can_decide"] is True
    assert recruit_shortlist.open_for(db, w.hr2)["requests"][0]["can_decide"] is False    # HR sees, the manager decides
    db.add(ApprovalDelegation(delegator_id=w.boss.id, delegate_id=w.hr2.id, start_date=TODAY - timedelta(days=1),
                              end_date=TODAY + timedelta(days=1)))
    db.commit()
    assert recruit_shortlist.open_for(db, w.hr2)["requests"][0]["can_decide"] is True     # an HR person standing in
