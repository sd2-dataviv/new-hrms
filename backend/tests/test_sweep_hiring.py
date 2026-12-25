"""QA sweep, hiring: careers apply, money fields, referrals, interviews, walk-ins, joiners, vacancies.

    pytest tests/test_sweep_hiring.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.models.agency import Agency
from app.models.audit_log import AuditLog
from app.models.candidate import Candidate
from app.models.recruit import Applicant, Application, Referral
from app.services import careers, messaging, referrals
from app.services import recruit_applicants as apps_svc
from app.services import recruit_core as rc
from app.services import recruit_interviews as ri
from test_punches import db, make_employee  # noqa: F401  (fixture)
from test_recruit_d import allow_resend, api, last_code, world  # noqa: F401  (fixtures)
from test_recruit_e import MON, NOW, second, sent, setup, slots, utc  # noqa: F401  (sent: autouse)
from test_recruit_e import client as iv_client

pytestmark = pytest.mark.unit
NOTIFY_PHONE = messaging.notify_phone          # the real one: the code goes out through the message log


@pytest.fixture
def otp_off(monkeypatch):
    from app.services import candidates
    monkeypatch.setattr(candidates, "otp_required", lambda db: False)


def form(world, phone, **kw):
    return {**dict(name="Ravi Kumar", phone=phone, email=None, vacancy_code=world["cnc"].code,
                   answers={"night": "yes", "years": "3"}, consent=True, pool_consent=False, language="en", src=None),
            **kw}


def select_data(day=None):
    from app.routers.interviews import SelectIn
    return SelectIn(joining_date=day or MON + timedelta(days=14), pay_basis="daily", pay_rate=650).model_dump()


# ─────────────────────────────────────────────── QA-01 / QA-32: the public apply form

def test_qa01_an_email_alone_never_reaches_someone_elses_record(db, world, otp_off):
    ent = world["ent"].id
    first = careers.apply_form(db, ent, code=None, **form(world, "+919876500021", name="Asha Rao",
                                                          email="asha@example.com", expected_pay=20000))
    assert first["status_token"]                                   # a new person gets their own link
    victim = db.query(Applicant).one()
    out = careers.apply_form(db, ent, code=None, **form(world, "+919876500022", name="Mallory Ray",
                                                        email="ASHA@example.com", expected_pay=99999))
    assert db.query(Applicant).count() == 2
    db.refresh(victim)
    assert victim.name == "Asha Rao" and victim.phone.endswith("9876500021")
    assert db.query(Application).filter_by(applicant_id=victim.id).one().expected_pay == 20000
    assert careers.link_view(db, out["status_token"])["name"] == "Mallory Ray"


def test_qa01_a_known_phone_without_a_code_gets_no_link_and_changes_nothing(db, world, otp_off):
    ent = world["ent"].id
    careers.apply_form(db, ent, code=None, **form(world, "+919876500031", email="ravi@example.com", expected_pay=21000))
    a, app = db.query(Applicant).one(), db.query(Application).one()
    out = careers.apply_form(db, ent, code=None, **form(world, "+919876500031", name="Someone Else",
                                                        email="x@example.com", expected_pay=99999,
                                                        answers={"night": "yes", "years": "9"}))
    assert "status_token" not in out and "status_url" not in out
    assert out["message"].startswith("We have your application")
    db.refresh(a)
    db.refresh(app)
    assert a.name == "Ravi Kumar" and a.email == "ravi@example.com"
    assert app.expected_pay == 21000 and app.answers.get("years") not in (9, "9")
    other = careers.apply_form(db, ent, code=None, **form(world, "+919876500031", vacancy_code=world["welder"].code))
    assert other["new"] and "status_token" not in other and db.query(Applicant).count() == 1


def test_qa01_a_verified_phone_still_gets_its_link(db, world, monkeypatch):
    monkeypatch.setattr(messaging, "notify_phone", NOTIFY_PHONE)
    ent, phone = world["ent"].id, "+919876500035"
    careers.send_otp(db, ent, phone)
    careers.apply_form(db, ent, code=last_code(db), **form(world, phone))
    allow_resend(db, phone, ent)
    careers.send_otp(db, ent, phone)
    out = careers.apply_form(db, ent, code=last_code(db), **form(world, phone, vacancy_code=world["welder"].code))
    assert out["status_token"] and db.query(Applicant).count() == 1


def test_qa32_a_name_that_is_a_formula_is_refused(db, world, otp_off):
    with pytest.raises(HTTPException) as e:
        careers.apply_form(db, world["ent"].id, code=None,
                           **form(world, "+919876500041", name='=HYPERLINK("http://x","Click")'))
    assert e.value.detail[0]["loc"] == ["body", "name"] and "can't start" in e.value.detail[0]["msg"]


# ─────────────────────────────────────────────── QA-02: money is finite and bounded

@pytest.mark.parametrize("bad", ["inf", "Infinity", "NaN", 1e12])
def test_qa02_money_fields_refuse_infinity_and_huge_values(bad):
    from app.routers.recruit import ApplicantIn, ApplicationIn, VacancyIn
    for model, field in ((VacancyIn, "pay_min"), (VacancyIn, "pay_target"), (VacancyIn, "pay_max"),
                         (VacancyIn, "referral_bonus"), (ApplicantIn, "current_pay"), (ApplicantIn, "expected_pay"),
                         (ApplicationIn, "expected_pay")):
        with pytest.raises(ValidationError) as e:
            model.model_validate({field: bad})
        assert any(err["loc"] == (field,) for err in e.value.errors()), (model.__name__, field)


def test_qa02_the_careers_form_refuses_an_infinite_expected_pay(db, world, api):
    c, _ = api
    r = c.post(f"/api/public/careers/{world['ent'].id}/apply",
               data={"name": "Ravi Kumar", "phone": "9876500051", "vacancy": world["cnc"].code, "consent": "true",
                     "expected_pay": "inf"})
    assert r.status_code == 422 and any(d["loc"][-1] == "expected_pay" for d in r.json()["detail"])


# ─────────────────────────────────────────────── QA-40: HR messages and notes

def test_qa40_blank_messages_are_refused_and_notes_are_audited(db, world, api):
    c, _ = api
    a, _ = rc.upsert_applicant(db, world["ent"].id, name="Asha Rao", phone="+919876500061", consent=True)
    db.commit()
    assert c.post(f"/api/recruit/conversations/{a.id}/note", json={"text": "   "}).status_code == 422
    assert c.post(f"/api/recruit/conversations/{a.id}/send", json={"text": " \n "}).status_code == 422
    r = c.post(f"/api/recruit/conversations/{a.id}/note", json={"text": "  Will come on Monday  "})
    assert r.status_code == 200 and r.json()["text"] == "Will come on Monday"
    assert db.query(AuditLog).filter_by(action="recruit_note_added").count() == 1


# ─────────────────────────────────────────────── QA-05: referrals

def test_qa05_no_referral_for_someone_who_already_applied(db, world):
    v, emp = world["cnc"], make_employee(db, "Priya")
    a, _ = rc.upsert_applicant(db, v.entity_id, name="Kiran Rao", phone="+919811000071", consent=True)
    rc.apply(db, a, v, source="careers")
    db.commit()
    with pytest.raises(HTTPException) as e:
        referrals.refer(db, emp, vacancy_id=v.id, name="Kiran Rao", phone="9811000071")
    assert e.value.status_code == 409 and "Already applied" in e.value.detail
    assert db.query(Referral).count() == 0
    r = referrals.refer(db, emp, vacancy_id=world["welder"].id, name="Kiran Rao", phone="9811000071")
    assert r.applicant_id == a.id                                  # another job is still a referral


# ─────────────────────────────────────────────── QA-10 / QA-11: moving and selecting

def test_qa10_a_selected_application_is_not_rejected_by_a_move(db):
    s = setup(db)
    ri.select(db, s.app, select_data(), s.hr)
    with pytest.raises(HTTPException) as e:
        apps_svc.move_and_tell(db, s.hr, s.app, "rejected", tell=True)
    assert e.value.status_code == 409 and "drop the joiner" in e.value.detail
    db.get(Candidate, s.app.candidate_id).status = "dropped"
    db.commit()
    assert apps_svc.move_and_tell(db, s.hr, s.app, "rejected", reason_code="other",
                                  reason="Joiner dropped")["stage"] == "rejected"


def test_qa10_a_move_to_rejected_cancels_interviews_and_frees_the_seat(db):
    s = setup(db)
    sl = slots(db, s)[0]
    iv = ri.book(db, s.app, sl.id, now=NOW)
    apps_svc.move_and_tell(db, s.hr, s.app, "rejected", reason_code="not_shortlisted")
    db.refresh(iv)
    db.refresh(sl)
    assert iv.status == "cancelled" and sl.booked == 0


def test_qa11_select_refuses_a_filled_closed_or_full_vacancy(db):
    s = setup(db)
    ri.select(db, s.app, select_data(), s.hr)
    assert s.v.status == "filled"
    app2 = second(db, s)
    with pytest.raises(HTTPException) as e:
        ri.select(db, app2, select_data(), s.hr)
    assert e.value.status_code == 409 and "filled" in e.value.detail
    s.v.status = "open"
    db.commit()
    with pytest.raises(HTTPException) as e:
        ri.select(db, app2, select_data(), s.hr)
    assert e.value.status_code == 409 and "openings" in e.value.detail
    s.v.openings = 2
    db.commit()
    _, _, filled, _ = ri.select(db, app2, select_data(), s.hr)
    assert filled and s.v.status == "filled"


# ─────────────────────────────────────────────── QA-26 / QA-27 / QA-28: interviews

def test_qa26_a_future_interview_is_not_marked_done_or_no_show(db, monkeypatch):
    s = setup(db)
    iv = ri.book(db, s.app, slots(db, s)[0].id, now=NOW)
    for status in ("done", "no_show"):
        with pytest.raises(HTTPException) as e:
            ri.set_status(db, iv, status, result="pass", send=False)
        assert e.value.status_code == 409
    monkeypatch.setattr(ri, "utcnow", lambda: utc(MON, 11))
    assert ri.set_status(db, iv, "done", result="pass", send=False).status == "done"


def test_qa27_the_scorecard_opens_at_the_start_and_locks_once_sent(db, monkeypatch):
    s = setup(db)
    iv = ri.book(db, s.app, slots(db, s)[0].id, now=NOW)
    card = dict(ratings=[{"criterion": "Safety", "score": 4}], overall=4, recommendation="yes", note=None)
    with pytest.raises(HTTPException) as e:
        ri.save_scorecard(db, iv, s.i1, submit=False, **card)
    assert e.value.status_code == 409
    monkeypatch.setattr(ri, "utcnow", lambda: utc(MON, 11))
    ri.save_scorecard(db, iv, s.i1, submit=False, **card)
    ri.save_scorecard(db, iv, s.i1, submit=True, **{**card, "overall": 5})
    with pytest.raises(HTTPException) as e:
        ri.save_scorecard(db, iv, s.i1, submit=False, **{**card, "overall": 1})
    assert e.value.status_code == 409 and ri.my_card(db, iv, s.i1).overall == 5


def test_qa28_an_interviewer_is_not_booked_twice_at_once(db):
    s = setup(db)
    app2 = second(db, s)
    at = utc(MON, 15)
    ri.schedule(db, s.app, round_no=1, starts_at=at, minutes=30, interviewer_ids=[s.i1.id], now=NOW, send=False)
    with pytest.raises(HTTPException) as e:
        ri.schedule(db, app2, round_no=1, starts_at=at + timedelta(minutes=15), minutes=30,
                    interviewer_ids=[s.i1.id, s.i2.id], now=NOW, send=False)
    assert e.value.status_code == 409 and "Imran" in e.value.detail and "Kavya" not in e.value.detail
    later = ri.schedule(db, app2, round_no=1, starts_at=at + timedelta(minutes=30), minutes=30,
                        interviewer_ids=[s.i1.id], now=NOW, send=False)          # back to back is fine
    with pytest.raises(HTTPException) as e:
        ri.reschedule(db, later, starts_at=at, now=NOW, send=False)
    assert e.value.status_code == 409


def test_qa28_people_on_one_slot_share_it_but_a_clash_with_a_typed_time_is_refused(db):
    s = setup(db)
    sl = slots(db, s, start="10:00", end="10:30", capacity=2)[0]
    ri.book(db, s.app, sl.id, now=NOW)
    ri.book(db, second(db, s), sl.id, now=NOW)                     # the same slot is not a clash
    app3 = second(db, s, name="Asha Rao", phone="+919822222244")
    with pytest.raises(HTTPException) as e:
        ri.schedule(db, app3, round_no=1, starts_at=utc(MON, 10, 15), minutes=30, interviewer_ids=[s.i2.id],
                    now=NOW, send=False)
    assert e.value.status_code == 409 and "Kavya" in e.value.detail


def test_qa28_the_booking_page_hides_times_when_the_interviewers_are_busy(db):
    s = setup(db)
    ten, half = slots(db, s, start="10:00", end="11:00")
    ri.schedule(db, second(db, s), round_no=1, starts_at=utc(MON, 10, 15), minutes=15, interviewer_ids=[s.i2.id],
                now=NOW, send=False)
    offered = [x["id"] for x in ri.open_slots(db, s.app, now=NOW)]
    assert offered == [half.id]                                     # 10:00 would be refused (Kavya is busy)
    assert ri.book(db, s.app, half.id, now=NOW).slot_id == half.id

def test_qa37_an_interview_is_at_most_a_year_ahead(db):
    s = setup(db)
    with pytest.raises(HTTPException) as e:
        ri.schedule(db, s.app, round_no=1, starts_at=NOW + timedelta(days=400), minutes=30,
                    interviewer_ids=[s.i1.id], now=NOW, send=False)
    assert e.value.detail[0]["loc"][-1] == "starts_at"


# ─────────────────────────────────────────────── QA-29 / QA-37: walk-in drives

def test_qa29_qa37_walk_in_day_bounds_closed_jobs_and_erased_people(db):
    s = setup(db)
    c = iv_client(db, {"u": s.hr})
    body = {"location_id": s.loc.id, "title": "CNC walk-in", "vacancy_ids": [s.v.id]}
    for bad in (date.today() - timedelta(days=1), date.today() + timedelta(days=400)):
        r = c.post("/api/recruit/interviews/drives", json={**body, "day": bad.isoformat()})
        assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "day"
    d = c.post("/api/recruit/interviews/drives", json={**body, "day": MON.isoformat()})
    assert d.status_code == 201, d.text
    did = d.json()["id"]
    s.v.status = "closed"
    db.commit()
    r = c.post(f"/api/recruit/interviews/drives/{did}/tokens",
               json={"name": "Walk In", "phone": "+919833000077", "consent": True})
    assert r.status_code == 409 and r.json()["detail"][0]["loc"][-1] == "vacancy_id"
    s.a.erased_at = datetime.utcnow()
    db.commit()
    r = c.post(f"/api/recruit/interviews/drives/{did}/tokens", json={"applicant_id": s.a.id})
    assert r.status_code == 409


# ─────────────────────────────────────────────── QA-21 / QA-22 / QA-23: joiners

def cand_client(db, hr):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import candidates as routes
    from app.routers import hiring as hiring_routes
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")
    app.include_router(hiring_routes.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: hr
    return TestClient(app)


def joiner(db, **kw):
    from app.models.location import Location
    loc = db.query(Location).first()
    c = Candidate(name="Ravi Kumar", phone="+919876500091", location_id=loc.id, designation="Welder",
                  pay_basis="daily", pay_rate=650, joining_date=date.today() + timedelta(days=10), **kw)
    db.add(c)
    db.commit()
    return c


def test_qa21_the_joining_day_is_at_most_a_year_ahead(db):
    s = setup(db)
    with pytest.raises(HTTPException) as e:
        ri.select(db, s.app, select_data(date.today() + timedelta(days=400)), s.hr)
    assert e.value.detail[0]["loc"][-1] == "joining_date"
    from app.services import hiring
    c = joiner(db, status="accepted")
    with pytest.raises(HTTPException) as e:
        hiring.postpone(db, c, date.today() + timedelta(days=400), "Notice period", s.hr)
    assert e.value.detail[0]["loc"][-1] == "joining_date"


def test_qa22_qa23_terms_lock_after_acceptance_and_names_are_trimmed(db):
    hr = make_employee(db, "Hr", role="admin")
    c = joiner(db)
    api = cand_client(db, hr)
    r = api.put(f"/api/candidates/{c.id}", json={"name": "   "})
    assert r.status_code == 422
    assert api.put(f"/api/candidates/{c.id}", json={"pay_rate": 700}).status_code == 200      # before the offer
    c.status = "accepted"
    db.commit()
    r = api.put(f"/api/candidates/{c.id}", json={"pay_rate": 800})
    assert r.status_code == 409 and "pay rate" in r.json()["detail"]
    assert api.put(f"/api/candidates/{c.id}", json={"pay_rate": 700, "notes": "Bring the ID"}).status_code == 200
    db.refresh(c)
    assert c.pay_rate == 700 and c.notes == "Bring the ID"


# ─────────────────────────────────────────────── QA-19 / QA-20 / QA-37: vacancies, agency links, requisitions

def test_qa19_a_stale_vacancy_edit_is_refused(db, world):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import recruit as routes
    from app.services import recruit_vacancies as vs
    hr = make_employee(db, "Hr", role="admin")
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: hr
    c = TestClient(app)
    v = world["welder"]
    r = c.put(f"/api/recruit/vacancies/{v.id}", json={"openings": 2}, headers={"If-Match": '"2000-01-01T00:00:00Z"'})
    assert r.status_code == 412
    r = c.put(f"/api/recruit/vacancies/{v.id}", json={"openings": 2}, headers={"If-Match": f'"{vs.iso(v.updated_at)}"'})
    assert r.status_code == 200, r.text
    assert c.put(f"/api/recruit/vacancies/{v.id}", json={"openings": 3}).status_code == 200     # no header: as before


def test_qa20_a_switched_off_agencys_link_stops_working(db, world):
    from app.services import recruit_channels as ch
    ag = Agency(name="Alpha Staffing")
    db.add(ag)
    db.commit()
    link = ch.agency_link(db, world["cnc"], ag)
    db.commit()
    assert ch.open_agency(db, link["token"])[1].id == world["cnc"].id
    ag.is_active = False
    db.commit()
    with pytest.raises(HTTPException) as e:
        ch.open_agency(db, link["token"])
    assert e.value.status_code == 410


def test_qa37_requisition_needed_by_is_not_past_or_far(db, world):
    from app.services import recruit_vacancies as vs
    hr = make_employee(db, "Hr", role="admin")
    base = {"location_id": world["pune"].id, "designation": "Welder"}
    for bad in (date.today() - timedelta(days=1), date.today() + timedelta(days=800)):
        with pytest.raises(HTTPException) as e:
            vs.requisition_save(db, hr, {**base, "needed_by": bad})
        assert e.value.detail[0]["loc"][-1] == "needed_by"
    r = vs.requisition_save(db, hr, {**base, "needed_by": date.today() + timedelta(days=30)})
    assert r.needed_by == date.today() + timedelta(days=30)


# ─────────────────────────────────────────────── security sweep and API fuzz: M15, L7, L8

def recruit_client(db, hr, *routers):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.core.rate_limit import limiter
    limiter.reset()
    app = FastAPI()
    app.state.limiter = limiter
    for r in routers:
        app.include_router(r, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: hr
    return TestClient(app)


def test_m15_an_offer_outside_the_hr_scope_is_not_found(db, world):
    from app.models.candidate import Offer
    from app.models.employee import Employee
    from app.models.org import HRScope
    from app.routers import candidates as routes
    from app.services import org_scope
    gulf_hr, group_hr = make_employee(db, "Gulf Hr", role="admin"), make_employee(db, "Group Hr", role="admin")
    india_hr = make_employee(db, "India Hr", role="admin")
    db.add_all([HRScope(employee_id=gulf_hr.id, entity_id=world["gulf"].id),
                HRScope(employee_id=india_hr.id, entity_id=world["ent"].id)])
    c = Candidate(name="Ravi Kumar", phone="+919876500095", location_id=world["pune"].id, designation="Welder",
                  pay_basis="daily", pay_rate=650, joining_date=date.today() + timedelta(days=10))
    db.add(c)
    db.flush()
    o = Offer(candidate_id=c.id, html="<p>Pay: 650 a day</p>", html_sha256="0" * 64,
              expires_at=datetime.utcnow() + timedelta(days=7))
    db.add(o)
    db.commit()
    oid, ids = o.id, (gulf_hr.id, group_hr.id, india_hr.id)
    try:
        for hid, seen in zip(ids, (False, True, True)):           # India Hr: scoped, at the joiner's own site
            db.info.pop(org_scope.SCOPE_KEY, None)
            db.expunge_all()
            hr = db.get(Employee, hid)
            org_scope.apply(db, hr)
            if seen:
                assert "650" in routes.preview_offer(oid, db, hr)["html"]
                continue
            for fn in (routes.preview_offer, routes.offer_pdf):
                with pytest.raises(HTTPException) as e:
                    fn(oid, db, hr)
                assert e.value.status_code == 404 and e.value.detail == "Offer not found"
    finally:
        db.info.pop(org_scope.SCOPE_KEY, None)


def test_l7_the_plan_upload_is_capped_and_must_be_an_xlsx(db, monkeypatch):
    from app.routers import manpower as mp
    c = recruit_client(db, make_employee(db, "Hr", role="admin"), mp.router)
    xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    r = c.post("/api/manpower/plans/1/import", files={"file": ("plan.xlsx", b"Department,Site\nWeld,Pune", xlsx)})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "file"
    r = c.post("/api/manpower/plans/999999/import", files={"file": ("plan.xlsx", b"PK\x03\x04" + b"0" * 50, xlsx)})
    assert r.status_code == 404                                   # reached: not taken by /plans/{pid}/{action}
    monkeypatch.setattr(mp, "MAX_FILE", 10)
    r = c.post("/api/manpower/plans/1/import", files={"file": ("plan.xlsx", b"PK\x03\x04" + b"0" * 50, xlsx)})
    assert r.status_code == 413


def _agency_setup(db, world):
    from app.routers import recruit_channels as rcr
    from app.services import recruit_channels as ch
    ag = Agency(name="Alpha Staffing")
    db.add(ag)
    db.commit()
    link = ch.agency_link(db, world["cnc"], ag)
    db.commit()
    return ch, ag, link, recruit_client(db, make_employee(db, "Hr", role="admin"), rcr.router, rcr.public)


def test_l8_agency_links_expire_and_old_ones_keep_working(db, world):
    from app.models.recruit import ChannelPost
    ch, ag, link, _ = _agency_setup(db, world)
    assert link["expires_at"][:10] == (datetime.utcnow() + timedelta(days=ch.AGENCY_LINK_DAYS)).date().isoformat()
    p = db.query(ChannelPost).filter_by(vacancy_id=world["cnc"].id, channel="agency").one()

    def set_expiry(value):
        meta = dict(p.meta)
        links = [dict(x) for x in meta["links"]]
        links[-1].pop("expires_at", None)
        if value:
            links[-1]["expires_at"] = value
        p.meta = {**meta, "links": links}
        db.commit()
    set_expiry((datetime.utcnow() - timedelta(minutes=1)).isoformat())
    with pytest.raises(HTTPException) as e:
        ch.open_agency(db, link["token"])
    assert e.value.status_code == 410 and "expired" in e.value.detail
    set_expiry(None)                                              # a link made before expiry existed
    assert ch.open_agency(db, link["token"])[1].id == world["cnc"].id


def test_l8_the_agency_never_learns_who_the_company_already_knows(db, world):
    ch, ag, link, c = _agency_setup(db, world)
    url = f"/api/public/hiring/agency/{link['token']}"
    known, _ = rc.upsert_applicant(db, world["ent"].id, name="Asha Rao", phone="+919876500061", source="careers")
    db.commit()
    worker = make_employee(db, "Worker")
    worker.phone = "+919876500062"
    db.commit()
    new = c.post(url, data={"name": "Mohan Lal", "phone": "9876500063", "consent": "true"})
    one = c.post(url, data={"name": "Asha R", "phone": "9876500061", "consent": "true"})
    two = c.post(url, data={"name": "Worker Name", "phone": "9876500062", "consent": "true"})
    assert new.status_code == one.status_code == two.status_code == 200
    assert "touch" not in one.text + two.text
    subs = {s["name"]: s["where"] for s in two.json()["submissions"]}
    assert subs == {"Mohan Lal": "Received", "Asha R": "Received", "Worker Name": "Received"}
    db.refresh(known)
    assert known.name == "Asha Rao" and known.agency_id is None
    assert db.query(Application).filter_by(applicant_id=known.id).count() == 0
    from app.models.recruit import RecruitMessage
    assert db.query(RecruitMessage).filter(RecruitMessage.applicant_id == known.id,
                                           RecruitMessage.body.like("%Alpha Staffing%")).count() == 1
    assert db.query(AuditLog).filter_by(action="agency_submission_held").count() == 2
    assert c.post(url, data={"name": "Asha R", "phone": "9876500061", "consent": "true"}).status_code == 409


def test_fuzz_applicant_paging_and_the_template_company_are_bounded(db, world):
    from app.routers import recruit as routes
    c = recruit_client(db, make_employee(db, "Hr", role="admin"), routes.router)
    assert c.get("/api/recruit/applicants", params={"offset": 99_999_999_999}).status_code == 422
    assert c.get("/api/recruit/applicants", params={"offset": 1_000_000}).status_code == 200
    assert c.get("/api/recruit/applicants", params={"vacancy_id": 99_999_999_999}).status_code == 422
    body = {"name": "Welder", "designation": "Welder"}
    for bad in (999_999, 10 ** 12):
        r = c.post("/api/recruit/templates", json={**body, "entity_id": bad})
        assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "entity_id"
    r = c.post("/api/recruit/templates", json={**body, "entity_id": world["ent"].id})
    assert r.status_code == 200 and r.json()["entity_id"] == world["ent"].id
