"""Roadmap 29 E: interview slots and booking, reminders, scorecards, walk-in drives, the decision.

    pytest tests/test_recruit_e.py -v
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import update
from starlette.exceptions import HTTPException

from app.models.employee import Employee
from app.models.holiday import Holiday
from app.models.leave import LeaveRequest
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.recruit import DriveToken, Interview, InterviewSlot, RecruitLink, Vacancy, WalkInDrive
from app.services import messaging
from app.services import recruit_core as rc
from app.services import recruit_interviews as ri
from test_punches import db, make_employee  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit

_today = date.today()
MON = _today + timedelta(days=(7 - _today.weekday()) % 7 + 14)        # a Monday 2-3 weeks ahead
NOW = datetime.utcnow().replace(microsecond=0)


def utc(day: date, hh: int, mm: int = 0) -> datetime:
    """A time at the site (Asia/Kolkata) as stored (UTC)."""
    return datetime(day.year, day.month, day.day, hh, mm) - timedelta(hours=5, minutes=30)


@pytest.fixture(autouse=True)
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(messaging, "notify_phone",
                        lambda db, phone, country, event, **kw: out.append({"phone": phone, "event": event, **kw}))
    return out


def setup(db, **kw):
    ent = LegalEntity(name="Shreeji", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", is_default=True)
    db.add(ent)
    db.flush()
    loc = db.query(Location).first()
    loc.entity_id = ent.id
    hr = make_employee(db, "Hr", role="admin")
    i1, i2, mgr = make_employee(db, "Imran"), make_employee(db, "Kavya"), make_employee(db, "Manoj")
    v = Vacancy(code="V-0001", entity_id=ent.id, location_id=loc.id, designation="CNC Operator", title="CNC Operator",
                openings=1, status="open", hiring_manager_id=mgr.id,
                questions=[{"id": "night", "text": "Can you work night shift?", "knockout": {"op": "eq", "value": "yes"}},
                           {"id": "note", "text": "Anything else?"}],
                rounds=[{"name": "Trade test", "kind": "trade_test", "minutes": 30, "mode": "in_person",
                         "interviewer_ids": [i1.id, i2.id], "scorecard": ["Machine setup", "Safety"]},
                        {"name": "HR", "kind": "hr", "minutes": 20, "mode": "phone", "interviewer_ids": [hr.id],
                         "scorecard": ["Attitude"]}], **kw)
    db.add(v)
    db.flush()
    a, _ = rc.upsert_applicant(db, ent.id, name="Sunil Pawar", phone="+919876543210", language="hi", consent=True)
    app, _ = rc.apply(db, a, v, source="careers")
    db.commit()
    return SimpleNamespace(ent=ent, loc=loc, hr=hr, i1=i1, i2=i2, mgr=mgr, v=v, a=a, app=app)


def second(db, s, name="Ravi Kumar", phone="+919811111111", **kw):
    a, _ = rc.upsert_applicant(db, s.ent.id, name=name, phone=phone, consent=True, **kw)
    app, _ = rc.apply(db, a, s.v, source=kw.get("source", "careers"))
    db.commit()
    return app


def slots(db, s, start="10:00", end="11:00", capacity=1, day=MON, round_no=1):
    return ri.bulk_slots(db, s.v, round_no=round_no, day=day, day_to=None, start=start, end=end, minutes=30,
                         capacity=capacity, now=NOW)


def client(db, who):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.core.rate_limit import limiter
    from app.routers import interviews as routes
    api = FastAPI()
    api.state.limiter = limiter
    api.include_router(routes.router, prefix="/api")
    api.include_router(routes.public, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    return TestClient(api)


# ─────────────────────────────────────────────── rounds and slots

def test_rounds_criteria_and_next_round(db):
    s = setup(db)
    assert ri.criteria_of(s.v, 1) == ["Machine setup", "Safety", "Can you work night shift?"]
    assert ri.criteria_of(s.v, 2) == ["Attitude", "Can you work night shift?"]
    assert ri.next_round(db, s.app) == 1
    iv = Interview(application_id=s.app.id, entity_id=s.ent.id, round_no=1, round_name="Trade test",
                   starts_at=utc(MON, 10), status="done", result="pass")
    db.add(iv)
    db.flush()
    assert ri.next_round(db, s.app) == 2


def test_bulk_slots_skip_weekend_holiday_and_repeats(db):
    s = setup(db)
    db.add(Holiday(date=MON + timedelta(days=1), name="Local fair", location_id=s.loc.id))
    db.flush()
    made = ri.bulk_slots(db, s.v, round_no=1, day=MON, day_to=MON + timedelta(days=6), start="10:00", end="12:00",
                         minutes=30, capacity=2, now=NOW)
    days = sorted({ri.to_local(x.starts_at, "Asia/Kolkata").date() for x in made})
    assert len(made) == 20 and MON + timedelta(days=1) not in days and MON + timedelta(days=6) not in days
    assert made[0].starts_at == utc(MON, 10) and made[0].interviewer_ids == sorted([s.i1.id, s.i2.id])
    again = ri.bulk_slots(db, s.v, round_no=1, day=MON, day_to=MON, start="10:00", end="12:00", minutes=30, now=NOW)
    assert again == []
    with pytest.raises(HTTPException):
        ri.bulk_slots(db, s.v, round_no=3, day=MON, day_to=None, start="10:00", end="12:00", minutes=30, now=NOW)


def test_suggest_uses_shifts_minus_leave_and_busy_times(db):
    s = setup(db)
    db.add(LeaveRequest(employee_id=s.i2.id, leave_type="casual", start_date=MON + timedelta(days=1),
                        end_date=MON + timedelta(days=1), days_requested=1, status="approved"))
    db.add(LeaveRequest(employee_id=s.i1.id, leave_type="casual", start_date=MON + timedelta(days=2),
                        end_date=MON + timedelta(days=2), days_requested=0.5, half_day="second", status="approved"))
    db.add(LeaveRequest(employee_id=s.i1.id, leave_type="casual", start_date=MON + timedelta(days=3),
                        end_date=MON + timedelta(days=3), days_requested=1, status="rejected"))
    db.add(InterviewSlot(vacancy_id=s.v.id, entity_id=s.ent.id, round_no=1, starts_at=utc(MON, 10), minutes=30,
                         interviewer_ids=[s.i1.id]))
    db.flush()
    got = ri.suggest(db, s.v, round_no=1, day=MON, day_to=MON + timedelta(days=3), minutes=60, now=NOW)
    by_day = {}
    for g in got:
        by_day.setdefault(g["local"][:10], []).append(g["local"][11:])
    assert by_day[MON.isoformat()][0] == "11:00" and len(by_day[MON.isoformat()]) == 8     # 10:00 is busy
    assert (MON + timedelta(days=1)).isoformat() not in by_day                               # on leave
    assert by_day[(MON + timedelta(days=2)).isoformat()] == ["10:00", "11:00", "12:00", "13:00"]   # half day
    assert len(by_day[(MON + timedelta(days=3)).isoformat()]) == 9                           # rejected leave
    assert got[0]["interviewer_ids"] == sorted([s.i1.id, s.i2.id])


# ─────────────────────────────────────────────── booking

def test_booking_is_atomic_counts_capacity_and_rebooking_frees_the_slot(db, sent):
    s = setup(db)
    s1, s2 = slots(db, s)
    other = second(db, s)
    iv = ri.book(db, s.app, s1.id, now=NOW)
    assert iv.round_no == 1 and iv.interviewer_ids == sorted([s.i1.id, s.i2.id]) and iv.booked_by == "candidate"
    assert s.app.stage == "interview" and s1.booked == 1
    assert sent[-1]["event"] == "hr_message" and sent[-1]["lang"] == "hi" and "इंटरव्यू" in sent[-1]["message"]
    with pytest.raises(HTTPException) as e:
        ri.book(db, other, s1.id, now=NOW)
    assert e.value.status_code == 409
    # another booking took the last seat after this session read the slot: the UPDATE re-checks
    db.execute(update(InterviewSlot).where(InterviewSlot.id == s2.id).values(booked=1))
    with pytest.raises(HTTPException):
        ri.book(db, other, s2.id, now=NOW)
    db.execute(update(InterviewSlot).where(InterviewSlot.id == s2.id).values(booked=0))
    db.commit()
    moved = ri.book(db, s.app, s2.id, now=NOW)
    db.refresh(s1)
    db.refresh(s2)
    assert moved.id == iv.id and moved.reschedules == 1 and s1.booked == 0 and s2.booked == 1
    assert moved.starts_at == utc(MON, 10, 30)
    n = len(sent)
    assert ri.book(db, s.app, s2.id, now=NOW).id == iv.id and len(sent) == n               # same slot: nothing new
    ri.book(db, other, s1.id, now=NOW)
    assert ri.open_slots(db, s.app, now=NOW) == []
    assert db.query(Interview).count() == 2


def test_candidate_books_only_the_next_round_and_moves_are_limited(db):
    s = setup(db)
    r2 = slots(db, s, round_no=2)[0]
    with pytest.raises(HTTPException):
        ri.book(db, s.app, r2.id, now=NOW)
    assert ri.book(db, s.app, r2.id, by="hr", hr_id=s.hr.id, now=NOW).round_no == 2     # HR may
    many = ri.bulk_slots(db, s.v, round_no=1, day=MON, day_to=None, start="10:00", end="13:00", minutes=30, now=NOW)
    for x in many[:4]:
        ri.book(db, s.app, x.id, now=NOW)
    with pytest.raises(HTTPException) as e:
        ri.book(db, s.app, many[4].id, now=NOW)
    assert e.value.status_code == 409


def test_public_link_books_cancels_and_refuses_bad_links(db, sent):
    s = setup(db)
    s1, s2 = slots(db, s)
    c = client(db, {"u": s.hr})
    r = c.post(f"/api/recruit/interviews/applications/{s.app.id}/invite")
    assert r.status_code == 200, r.text
    raw = r.json()["link"].rsplit("/", 1)[-1]
    assert "/interview/" in r.json()["link"] and raw in sent[-1]["message"]
    page = c.get(f"/api/public/interview/book/{raw}").json()
    assert page["language"] == "hi" and page["round"]["name"] == "Trade test" and len(page["slots"]) == 2
    assert page["slots"][0]["time"] == "10:00" and page["slots"][0]["label"].startswith("सोम")
    assert "9876543210" not in str(page) and "phone" not in page
    b = c.post(f"/api/public/interview/book/{raw}", json={"slot_id": s1.id})
    assert b.status_code == 200, b.text
    assert c.get(f"/api/public/interview/book/{raw}").json()["current"]["slot_id"] == s1.id
    assert c.post(f"/api/public/interview/book/{raw}/cancel").json()["ok"] is True
    db.refresh(s1)
    assert s1.booked == 0 and db.query(Interview).one().status == "cancelled"
    assert c.get("/api/public/interview/book/not-a-real-token").status_code == 404
    db.query(RecruitLink).update({"expires_at": datetime.utcnow() - timedelta(minutes=1)})
    db.commit()
    assert c.get(f"/api/public/interview/book/{raw}").status_code == 410


# ─────────────────────────────────────────────── reminders

def test_reminders_go_once_at_the_right_times(db, sent):
    s = setup(db)
    s1 = slots(db, s)[0]
    start = s1.starts_at
    iv = ri.book(db, s.app, s1.id, now=start - timedelta(days=3))
    assert iv.reminders == {}
    sent.clear()
    assert ri.send_reminders(db, now=start - timedelta(hours=25)) == 0
    assert ri.send_reminders(db, now=start - timedelta(hours=23)) == 1
    assert ri.send_reminders(db, now=start - timedelta(hours=20)) == 0
    assert ri.send_reminders(db, now=start - timedelta(minutes=90)) == 1
    assert ri.send_reminders(db, now=start - timedelta(minutes=30)) == 0
    assert set(iv.reminders) == {"day", "2h"} and len(sent) == 2 and sent[1]["lang"] == "hi"
    assert "आज 10:00" in sent[1]["message"]
    late = second(db, s)
    s3 = slots(db, s, start="15:00", end="15:30")[0]
    iv2 = ri.book(db, late, s3.id, now=s3.starts_at - timedelta(hours=5))
    assert iv2.reminders == {"day": "skipped"}
    assert ri.send_reminders(db, now=s3.starts_at - timedelta(hours=4)) == 0
    assert ri.send_reminders(db, now=s3.starts_at - timedelta(hours=1)) == 1


# ─────────────────────────────────────────────── scorecards

def test_scorecards_only_by_the_panel_and_side_by_side(db, monkeypatch):
    s = setup(db)
    iv = ri.book(db, s.app, slots(db, s)[0].id, now=NOW)
    monkeypatch.setattr(ri, "utcnow", lambda: utc(MON, 12))       # the interview has started
    who = {"u": s.mgr}
    c = client(db, who)
    card = {"ratings": [{"criterion": "Machine setup", "score": 4}, {"criterion": "safety", "score": 5}],
            "overall": 4, "recommendation": "yes", "submit": True}
    assert c.put(f"/api/recruit/interviews/{iv.id}/scorecard", json=card).status_code == 403
    ro = c.get(f"/api/recruit/interviews/{iv.id}/scorecard").json()          # the hiring manager reads only
    assert ro["read_only"] is True and ro["scorecard"] is None and ro["scorecards"] == []
    who["u"] = make_employee(db, "Stranger")
    assert c.get(f"/api/recruit/interviews/{iv.id}/scorecard").status_code == 403
    who["u"] = s.i1
    assert s.i1.role == "employee"                         # a plain employee on the panel
    got = c.get(f"/api/recruit/interviews/{iv.id}/scorecard").json()
    assert got["criteria"] == ["Machine setup", "Safety", "Can you work night shift?"] and got["scorecard"] is None
    bad = c.put(f"/api/recruit/interviews/{iv.id}/scorecard", json={"ratings": [{"criterion": "Height", "score": 3}]})
    assert bad.status_code == 422
    assert c.put(f"/api/recruit/interviews/{iv.id}/scorecard",
                 json={"ratings": [{"criterion": "Safety", "score": 6}]}).status_code == 422
    r = c.put(f"/api/recruit/interviews/{iv.id}/scorecard", json=card)
    assert r.status_code == 200, r.text
    assert r.json()["scorecard"]["ratings"][1]["criterion"] == "Safety" and r.json()["scorecard"]["submitted_at"]
    assert c.put(f"/api/recruit/interviews/{iv.id}/scorecard", json=card).status_code == 409     # locked once sent
    assert c.get(f"/api/recruit/interviews/applications/{s.app.id}/panel").status_code == 403
    mine = c.get("/api/recruit/interviews", params={"mine": True, "from": MON.isoformat(), "to": MON.isoformat()})
    assert [x["id"] for x in mine.json()] == [iv.id] and mine.json()[0]["my_scorecard"] == "submitted"
    who["u"] = s.i2
    c.put(f"/api/recruit/interviews/{iv.id}/scorecard",
          json={"ratings": [{"criterion": "Machine setup", "score": 2}], "overall": 2, "recommendation": "no",
                "submit": True})
    who["u"] = make_employee(db, "Outsider")
    assert c.get("/api/recruit/interviews", params={"from": MON.isoformat(), "to": MON.isoformat()}).json() == []
    who["u"] = s.mgr                                       # the hiring manager sees the panel
    p = c.get(f"/api/recruit/interviews/applications/{s.app.id}/panel").json()
    assert p["rounds"][0]["local"] == f"{MON.isoformat()}T10:00" and p["rounds"][0]["timezone"] == "Asia/Kolkata"
    ro = c.get(f"/api/recruit/interviews/{iv.id}/scorecard").json()
    assert ro["read_only"] and len(ro["scorecards"]) == 2
    one = c.get(f"/api/recruit/interviews/{iv.id}").json()
    assert len(one["scorecards"]) == 2 and one["criteria"][0] == "Machine setup"
    setup_row = next(m for m in p["matrix"] if m["criterion"] == "Machine setup")
    assert setup_row["average"] == 3.0 and len(p["columns"]) == 2 and p["overall_average"] == 3.0
    assert p["recommendations"]["yes"] == 1 and p["recommendations"]["no"] == 1
    assert len(c.get("/api/recruit/interviews", params={"from": MON.isoformat(), "to": MON.isoformat()}).json()) == 1


# ─────────────────────────────────────────────── the decision

def test_select_makes_the_candidate_with_source_and_referrer_and_fills_the_vacancy(db, sent):
    from app.routers.interviews import SelectIn
    s = setup(db)
    ref = make_employee(db, "Referrer")
    app = second(db, s, name="Asha Rao", phone="+919822222222", referrer_id=ref.id, source="referral", language="hi")
    data = SelectIn(joining_date=MON + timedelta(days=14), pay_basis="monthly").model_dump()
    with pytest.raises(HTTPException) as e:
        ri.select(db, app, data, s.hr)
    assert e.value.status_code == 422 and e.value.detail[0]["loc"][-1] == "monthly_salary"
    data = SelectIn(joining_date=MON + timedelta(days=14), pay_basis="daily", pay_rate=650, tell=True).model_dump()
    s.v.pay_min, s.v.pay_max = 15000, 20000
    c, dup, filled, warning = ri.select(db, app, data, s.hr)
    assert warning is None                                 # 650 a day is about 16,900 a month
    assert c.source == "referral" and c.referred_by_id == ref.id and c.phone == "+919822222222"
    assert c.location_id == s.loc.id and c.designation == "CNC Operator" and c.language == "hi"
    assert c.reporting_manager_id == s.mgr.id and c.status == "selected" and c.pay_rate == 650
    assert app.candidate_id == c.id and app.stage == "selected" and filled and s.v.status == "filled"
    assert sent[-1]["lang"] == "hi" and app.told_at
    with pytest.raises(HTTPException) as e:
        ri.select(db, app, data, s.hr)
    assert e.value.status_code == 409


def test_select_refuses_a_joining_date_before_today(db):
    from app.routers.interviews import SelectIn
    s = setup(db)
    data = SelectIn(joining_date=_today - timedelta(days=1), pay_basis="daily", pay_rate=600).model_dump()
    with pytest.raises(HTTPException) as e:
        ri.select(db, s.app, data, s.hr)
    assert e.value.status_code == 422 and e.value.detail[0]["loc"] == ["body", "joining_date"]
    assert e.value.detail[0]["msg"] == "Choose today or a later day"
    db.refresh(s.app)
    assert s.app.candidate_id is None and s.app.stage != "selected"
    c, _, _, _ = ri.select(db, s.app, {**data, "joining_date": _today}, s.hr)
    assert c.joining_date == _today and s.app.candidate_id == c.id


def test_select_that_fills_the_vacancy_closes_its_posts(db):
    from app.models.recruit import ChannelPost
    from app.routers.interviews import SelectIn
    s = setup(db)
    for ch, st in (("google", "live"), ("apna", "manual"), ("naukri", "draft")):
        db.add(ChannelPost(vacancy_id=s.v.id, entity_id=s.ent.id, channel=ch, status=st, currency="INR"))
    db.commit()
    data = SelectIn(joining_date=MON + timedelta(days=14), pay_basis="daily", pay_rate=600).model_dump()
    _, _, filled, _ = ri.select(db, s.app, data, s.hr)
    st = {p.channel: p.status for p in db.query(ChannelPost).filter(ChannelPost.vacancy_id == s.v.id)}
    assert filled and st == {"google": "closed", "apna": "closed", "naukri": "draft"}


def test_select_maps_sources_and_refuses_a_working_employee(db):
    from app.routers.interviews import SelectIn
    s = setup(db)
    assert ri.candidate_source(db, s.app) == "portal"
    s.app.source = "qr"
    assert ri.candidate_source(db, s.app) == "walk_in"
    s.app.source = "agency"
    assert ri.candidate_source(db, s.app) == "agency"
    s.app.source = "careers"
    worker = make_employee(db, "Worker")
    worker.phone = "+91 98765 43210"
    db.commit()
    data = SelectIn(joining_date=MON, pay_basis="daily", pay_rate=600).model_dump()
    with pytest.raises(HTTPException) as e:
        ri.select(db, s.app, data, s.hr)
    assert e.value.status_code == 409 and getattr(e.value, "code", None) == "already_employee"
    old = Employee(name="Old Hand", email="old@example.test", hashed_password="x", phone="+919833333333",
                   is_active=False)
    db.add(old)
    db.commit()
    back = second(db, s, name="Old Hand", phone="+919833333333")
    s.v.pay_min, s.v.pay_max = 10000, 12000
    c, _, _, warning = ri.select(db, back, data, s.hr)
    assert c.rejoin_of_id == old.id and c.source == "portal"
    assert "above this job's band" in warning and "about ₹15,600 a month" in warning


def test_reject_cancels_interviews_and_tells_politely(db, sent):
    s = setup(db)
    s1 = slots(db, s)[0]
    ri.book(db, s.app, s1.id, now=NOW)
    c = client(db, {"u": s.hr})
    r = c.post(f"/api/recruit/interviews/applications/{s.app.id}/reject", json={"reason": "failed trade test",
                                                                                          "reason_code": "interview"})
    assert r.status_code == 200 and r.json()["stage"] == "rejected" and r.json()["told"]
    db.refresh(s1)
    assert s1.booked == 0 and db.query(Interview).one().status == "cancelled"
    assert s.app.outcome_reason == "failed trade test" and "धन्यवाद" in sent[-1]["message"]


# ─────────────────────────────────────────────── walk-in drives

def test_drive_tokens_checkin_queue_marks_and_no_shows(db, sent):
    s = setup(db)
    c = client(db, {"u": s.hr})
    d = c.post("/api/recruit/interviews/drives", json={"location_id": s.loc.id, "title": "CNC walk-in",
                                                        "vacancy_ids": [s.v.id], "day": MON.isoformat(),
                                                        "capacity": 2, "venue": "Gate 2"})
    assert d.status_code == 201, d.text
    did = d.json()["id"]
    assert d.json()["vacancies"] == [{"id": s.v.id, "code": "V-0001", "title": "CNC Operator"}]
    assert d.json()["timezone"] == "Asia/Kolkata"
    t1 = c.post(f"/api/recruit/interviews/drives/{did}/tokens", json={"application_id": s.app.id}).json()
    assert t1["number"] == 1 and len(t1["code"]) >= 12 and t1["code"] in sent[-1]["message"]
    t2 = c.post(f"/api/recruit/interviews/drives/{did}/tokens",
                json={"name": "Gate Walker", "phone": "+919844444444", "consent": True}).json()
    assert t2["number"] == 2 and t2["application_id"] and t2["stage"] == "applied"
    again = c.post(f"/api/recruit/interviews/drives/{did}/tokens", json={"application_id": s.app.id}).json()
    assert again["id"] == t1["id"]
    full = c.post(f"/api/recruit/interviews/drives/{did}/tokens",
                  json={"name": "Late Comer", "phone": "+919855555555", "consent": True})
    assert full.status_code == 409
    ok = c.post(f"/api/recruit/interviews/drives/{did}/checkin", json={"code": t1["code"]}).json()
    assert ok["status"] == "checked_in" and not ok["already"] and ok["checked_in_local"] and ok["timezone"]
    assert c.post(f"/api/recruit/interviews/drives/{did}/checkin", json={"code": t1["code"]}).json()["already"]
    assert c.post(f"/api/recruit/interviews/drives/{did}/checkin", json={"code": "nope-nope"}).status_code == 404
    q = c.get(f"/api/recruit/interviews/drives/{did}/queue").json()
    assert q["waiting"] == 1 and q["next"] == 1 and q["drive"]["status"] == "running"
    m = c.put(f"/api/recruit/interviews/drive-tokens/{t1['id']}", json={"test_marks": {"marks": 42, "out_of": 50}})
    assert m.json()["status"] == "tested" and m.json()["test_marks"]["marks"] == 42
    pub = c.get(f"/api/public/interview/token/{t2['code']}").json()
    assert pub["number"] == 2 and pub["drive"]["venue"] == "Gate 2" and "9844444444" not in str(pub)
    assert ri.close_drives(db, now=utc(MON, 23)) == {"drives": 0, "no_shows": 0}
    assert ri.close_drives(db, now=utc(MON + timedelta(days=1), 0, 1)) == {"drives": 1, "no_shows": 1}
    assert db.query(DriveToken).filter_by(number=2).one().status == "no_show"
    assert db.get(WalkInDrive, did).status == "done"


def test_interviews_show_in_the_interviewers_calendar(db):
    from app.services import calendar_feeds
    s = setup(db)
    iv = ri.book(db, s.app, slots(db, s)[0].id, now=NOW)
    ev = calendar_feeds._interviews(db, s.i1, MON - timedelta(days=1), MON + timedelta(days=1), NOW)
    assert len(ev) == 1 and f"DTSTART:{MON:%Y%m%d}T100000" in ev[0] and "Trade test" in "".join(ev[0])
    assert calendar_feeds._interviews(db, s.mgr, MON - timedelta(days=1), MON + timedelta(days=1), NOW) == []
    assert iv.id


# ─────────────────────────────────────────────── public polish: languages, QR

def test_public_booking_label_and_errors_in_the_asked_language(db, sent):
    s = setup(db)
    s1, s2 = slots(db, s)
    c = client(db, {"u": s.hr})
    raw = c.post(f"/api/recruit/interviews/applications/{s.app.id}/invite").json()["link"].rsplit("/", 1)[-1]
    b = c.post(f"/api/public/interview/book/{raw}?lang=ar", json={"slot_id": s1.id})
    assert b.status_code == 200, b.text
    iv = b.json()["interview"]
    assert iv["label"].startswith("الاثنين") and iv["local"].endswith("T10:00") and iv["timezone"] == "Asia/Kolkata"
    assert c.post(f"/api/public/interview/book/{raw}", json={"slot_id": s2.id}).json()["interview"]["label"].startswith("सोम")
    assert c.get(f"/api/public/interview/book/{raw}?lang=en").json()["current"]["label"].startswith("Mon")
    r = c.post(f"/api/public/interview/book/{raw}?lang=en", json={"slot_id": 99999})
    assert r.status_code == 404 and r.json()["detail"][0]["msg"] == "This time is not open any more. Please pick another one."
    r = c.get("/api/public/interview/book/not-a-real-token", headers={"Accept-Language": "ar"})
    assert r.status_code == 404 and r.json()["detail"].startswith("هذا الرابط") and r.headers["X-Reason"] == "invalid"
    assert c.post(f"/api/public/interview/book/{raw}/cancel?lang=en").json()["ok"]
    assert c.post(f"/api/public/interview/book/{raw}/cancel?lang=en").json()["detail"] == "You have no interview booked"
    assert c.post(f"/api/public/interview/book/{raw}/cancel").json()["detail"] == "आपका कोई इंटरव्यू तय नहीं है"
    db.query(RecruitLink).update({"expires_at": datetime.utcnow() - timedelta(minutes=1)})
    db.commit()
    r = c.get(f"/api/public/interview/book/{raw}?lang=hi")
    assert r.status_code == 410 and "समय खत्म" in r.json()["detail"] and r.headers["X-Reason"] == "expired"


def test_drive_token_qr_png(db, sent):
    s = setup(db)
    c = client(db, {"u": s.hr})
    d = c.post("/api/recruit/interviews/drives", json={"location_id": s.loc.id, "title": "CNC walk-in",
                                                        "vacancy_ids": [s.v.id], "day": MON.isoformat(), "capacity": 5})
    tok = c.post(f"/api/recruit/interviews/drives/{d.json()['id']}/tokens", json={"application_id": s.app.id}).json()
    pub = c.get(f"/api/public/interview/token/{tok['code']}").json()
    assert pub["qr"].endswith(f"/api/public/interview/token/{tok['code']}/qr.png")
    r = c.get(f"/api/public/interview/token/{tok['code']}/qr.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content.startswith(b"\x89PNG")
    bad = c.get("/api/public/interview/token/nope-nope/qr.png", headers={"Accept-Language": "hi"})
    assert bad.status_code == 404 and bad.json()["detail"] == "यह टोकन सही नहीं है"
    assert c.get("/api/public/interview/token/nope-nope?lang=ar").json()["detail"] == "هذا الرمز غير صالح"


def test_marking_a_token_checked_in_by_hand_starts_the_drive_and_vacancy_shows_its_timezone(db):
    from app.services import recruit_vacancies
    s = setup(db)
    c = client(db, {"u": s.hr})
    did = c.post("/api/recruit/interviews/drives", json={"location_id": s.loc.id, "title": "Second drive",
                                                          "day": MON.isoformat()}).json()["id"]
    tok = c.post(f"/api/recruit/interviews/drives/{did}/tokens", json={"application_id": s.app.id,
                                                                        "notify": False}).json()
    r = c.put(f"/api/recruit/interviews/drive-tokens/{tok['id']}", json={"status": "checked_in"}).json()
    assert r["status"] == "checked_in" and r["checked_in_at"] and r["checked_in_label"]
    assert db.get(WalkInDrive, did).status == "running"
    assert recruit_vacancies.vacancy_view(db, s.v)["timezone"] == "Asia/Kolkata"
    assert recruit_vacancies.vacancy_view(db, s.v, brief=True)["timezone"] == "Asia/Kolkata"
