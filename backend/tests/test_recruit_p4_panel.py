"""§70 (gap analysis phase 4): the panel's steps and the offer fallbacks. The booking notice from Hiring Settings,
the panel's pack and reception's schedule, panel replies, the candidate's confirmation and application form, the joint
rating sheet (12 traits, total out of 60, band, every panel member signs), ranked 2nd / 3rd choices with "Offer to the
Next Candidate", the reply deadline in working days and the JD with the offer.

    pytest tests/test_recruit_p4_panel.py -v
"""
import re
from datetime import date, datetime, timedelta

import pytest
from starlette.exceptions import HTTPException

from app.models.audit_log import AuditLog
from app.models.candidate import Candidate
from app.models.notification import Notification
from app.models.recruit import ApplicantFile, Interview, InterviewSlot, PanelSheet, Requisition
from app.routers.interviews import SelectIn
from app.services import candidates as cand
from app.services import recruit_applicants as apps_svc
from app.services import recruit_core as rc
from app.services import recruit_interviews as ri
from app.services import recruit_panel as rp
from test_punches import db, make_employee  # noqa: F401  (fixture)
from test_recruit_e import MON, NOW, client, second, sent, setup  # noqa: F401  (sent: a fixture)

pytestmark = pytest.mark.unit
TRAITS = [t["key"] for t in rc.RATING_DEFAULT["traits"]]


@pytest.fixture(autouse=True)
def files(monkeypatch, tmp_path):
    monkeypatch.setattr(rc, "FILES_DIR", str(tmp_path / "applicants"))
    monkeypatch.setattr(cand, "OFFERS_DIR", str(tmp_path / "offers"))
    from app.services import resume_parse
    monkeypatch.setattr(resume_parse, "queue", lambda db, aid, fid: None)


def api(db, who):
    from app.core.errors import install
    c = client(db, who)
    install(c.app)
    return c


def notes_for(db, emp):
    return db.query(Notification).filter(Notification.employee_id == emp.id).order_by(Notification.id).all()


def joint(db, s):
    s.v.rounds = [{**r, "sheet": "joint", "questions": [{"category": "situational", "text": "A machine jams at 2am?"}]}
                  if i == 0 else r for i, r in enumerate(s.v.rounds)]
    db.commit()


def held(db, s, app=None, hours_ago=1, ids=None):
    """An interview of round 1 that has started."""
    iv = Interview(application_id=(app or s.app).id, entity_id=s.ent.id, round_no=1, round_name="Trade test",
                   kind="trade_test", starts_at=NOW - timedelta(hours=hours_ago), minutes=30,
                   interviewer_ids=ids if ids is not None else [s.i1.id, s.i2.id], status="scheduled")
    db.add(iv)
    db.commit()
    return iv


def all_rated(score=4, **over):
    return [{"trait": k, "score": over.get(k, score)} for k in TRAITS]


# ─────────────────────────────────────────────── criterion 5: the booking notice

def test_a_candidate_books_only_after_the_notice_hr_any_time(db):
    s = setup(db)
    rc.save_settings(db, {"booking_notice_hours": 48})
    soon = InterviewSlot(vacancy_id=s.v.id, entity_id=s.ent.id, round_no=1, starts_at=NOW + timedelta(hours=24),
                         minutes=30, capacity=1, interviewer_ids=[s.i1.id])
    later = InterviewSlot(vacancy_id=s.v.id, entity_id=s.ent.id, round_no=1, starts_at=NOW + timedelta(hours=72),
                          minutes=30, capacity=1, interviewer_ids=[s.i1.id])
    db.add_all([soon, later])
    db.commit()
    assert [x["id"] for x in ri.open_slots(db, s.app)] == [later.id]
    with pytest.raises(HTTPException) as e:
        ri.book(db, s.app, soon.id, by="candidate")
    assert e.value.status_code == 409
    db.rollback()
    iv = ri.schedule(db, s.app, round_no=1, starts_at=NOW + timedelta(hours=20), hr_id=s.hr.id)    # HR agreed by phone
    assert iv.status == "scheduled"


# ─────────────────────────────────────────────── criterion 6: the pack, reception, the candidate

def test_booking_tells_the_panel_and_reception_and_asks_the_candidate(db, sent):
    s = setup(db)
    desk = make_employee(db, "Desk")
    desk.gate_location_id = s.loc.id
    db.commit()
    iv = ri.schedule(db, s.app, round_no=1, starts_at=NOW + timedelta(days=3), place="Gate 2, Pune plant",
                     hr_id=s.hr.id)
    assert iv.reception_ids == [desk.id]
    for p in (s.i1, s.i2):
        n = notes_for(db, p)
        assert len(n) == 1 and n[0].title.startswith("Interview: Sunil Pawar") and n[0].link == f"/my-interviews/{iv.id}"
    d = notes_for(db, desk)
    assert len(d) == 1 and d[0].title.startswith("Interview visitor: Sunil Pawar") and d[0].link is None
    assert "resume" not in d[0].message and "Gate 2" in d[0].message
    ask = sent[-1]["message"]
    assert "/interview/" in ask and "/interview-form/" in ask and sent[-1]["event"] == "hr_message"
    ri.cancel(db, iv, hr_id=s.hr.id)
    assert notes_for(db, desk)[-1].title.startswith("Interview cancelled") and \
        notes_for(db, s.i1)[-1].title.startswith("Interview cancelled")


def test_the_panel_opens_the_resume_through_its_interview_only(db):
    s = setup(db)
    outsider = make_employee(db, "Outsider")
    f, _ = apps_svc.add_file(db, s.hr, s.a, "cv.pdf", b"%PDF-1.4 resume", parse_now=False)
    s.app.expected_pay, s.app.summary = 26000, "Screening: passed. Expected pay ₹26,000"
    db.commit()
    iv = ri.schedule(db, s.app, round_no=1, starts_at=NOW + timedelta(days=2), hr_id=s.hr.id)
    who = {"u": s.i1}
    c = api(db, who)
    r = c.get(f"/api/recruit/interviews/{iv.id}/files/{f.id}")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert db.query(AuditLog).filter_by(action="applicant_file_opened").one().details["via"] == "interview"
    pack = c.get(f"/api/recruit/interviews/{iv.id}").json()["pack"]
    assert pack["files"][0]["id"] == f.id and "expected_pay" not in pack and "summary" not in pack
    assert pack["pay_visible"] is False and pack["job_description"] is None
    rc.save_settings(db, {"panel_sees_pay": True})
    db.commit()
    assert c.get(f"/api/recruit/interviews/{iv.id}").json()["pack"]["expected_pay"] == 26000
    who["u"] = outsider
    assert c.get(f"/api/recruit/interviews/{iv.id}/files/{f.id}").status_code == 403
    who["u"] = s.i1
    iv.starts_at = NOW - timedelta(days=31)
    db.commit()
    assert c.get(f"/api/recruit/interviews/{iv.id}/files/{f.id}").status_code == 403      # 30 days after it
    iv.starts_at = NOW + timedelta(days=2)
    regret = ApplicantFile(applicant_id=s.a.id, kind="regret", filename="r.pdf", path=f.path, mime="application/pdf")
    db.add(regret)
    db.commit()
    assert c.get(f"/api/recruit/interviews/{iv.id}/files/{regret.id}").status_code == 404
    ri.cancel(db, iv, hr_id=s.hr.id)
    assert c.get(f"/api/recruit/interviews/{iv.id}/files/{f.id}").status_code == 403


def test_a_panel_member_who_cannot_come_says_so_and_hr_hears(db):
    s = setup(db)
    s.v.recruiter_id = s.hr.id
    db.commit()
    iv = ri.schedule(db, s.app, round_no=1, starts_at=NOW + timedelta(days=2), hr_id=s.hr.id)
    who = {"u": s.i1}
    c = api(db, who)
    assert c.post(f"/api/recruit/interviews/{iv.id}/reply", json={"reply": "yes"}).json()["panel_replies"][
        str(s.i1.id)]["reply"] == "yes"
    who["u"] = s.i2
    r = c.post(f"/api/recruit/interviews/{iv.id}/reply", json={"reply": "no", "note": "On leave that day"})
    assert r.status_code == 200
    assert notes_for(db, s.hr)[-1].message.startswith("Kavya can't make the Trade test interview")
    who["u"] = s.mgr
    assert c.post(f"/api/recruit/interviews/{iv.id}/reply", json={"reply": "yes"}).status_code == 403
    ri.reschedule(db, iv, interviewer_ids=[s.i1.id], hr_id=s.hr.id)
    assert list(iv.panel_replies) == [str(s.i1.id)]                                    # the removed member's reply goes


def test_the_candidate_confirms_and_fills_the_application_form(db, sent):
    s = setup(db)
    s.a.education = [{"degree": "ITI Fitter", "institute": "ITI Pune", "year": "2018"}]
    db.commit()
    iv = ri.schedule(db, s.app, round_no=1, starts_at=NOW + timedelta(days=2), hr_id=s.hr.id)
    msg = sent[-1]["message"]
    book = re.search(r"/interview/([\w-]+)", msg).group(1)
    form = re.search(r"/interview-form/([\w-]+)", msg).group(1)
    c = api(db, {"u": s.hr})
    r = c.post(f"/api/public/interview/book/{book}/confirm")
    assert r.status_code == 200 and iv.confirmed_at is not None
    assert c.get(f"/api/public/interview/book/{book}").json()["current"]["confirmed"] is True
    f = c.get(f"/api/public/interview/form/{form}").json()
    assert f["name"] == "Sunil Pawar" and f["education"][0]["degree"] == "ITI Fitter" and f["submitted_at"] is None
    body = {"city": "Pune", "education": f["education"], "employers": [{"name": "Tata", "title": "Operator"}],
            "references": [{"name": "R Shah", "relation": "Supervisor", "phone": "+919800000000"}],
            "typed_name": "Sunil Pawar"}
    assert c.post(f"/api/public/interview/form/{form}", json=body).status_code == 422            # no declaration
    assert c.post(f"/api/public/interview/form/{form}", json={**body, "declaration": True}).status_code == 200
    db.expire_all()
    assert s.app.form["references"][0]["name"] == "R Shah" and s.app.form_submitted_at
    assert s.a.employers[0]["name"] == "Tata" and s.a.city == "Pune"
    who = {"u": s.i1}
    pack = api(db, who).get(f"/api/recruit/interviews/{iv.id}").json()["pack"]
    assert pack["form"]["references"][0]["relation"] == "Supervisor" and "ip" not in pack["form"]
    rc.erase(db, s.a, by=s.hr.id)
    db.commit()
    assert c.get(f"/api/public/interview/form/{form}").status_code == 404


# ─────────────────────────────────────────────── criterion 7: the joint rating sheet

def test_the_joint_sheet_totals_out_of_60_and_is_final_when_the_whole_panel_signs(db):
    s = setup(db)
    s.v.recruiter_id = s.hr.id
    joint(db, s)
    iv = held(db, s)
    v = rp.sheet_view(db, iv, s.i1)
    assert len(v["traits"]) == 12 and v["max_total"] == 60 and v["status"] == "draft" and not v["can_sign"]
    with pytest.raises(HTTPException) as e:
        rp.sign(db, iv, s.i1, None)
    assert e.value.status_code == 409
    sh = rp.save_sheet(db, iv, s.i1, ratings=all_rated(4, presentation=5), comments="Strong on setup",
                       recommendation="yes", version=None)
    assert (sh.total, sh.band, sh.max_total) == (49, "Exceptional", 60)
    with pytest.raises(HTTPException) as e:
        rp.save_sheet(db, iv, s.i1, ratings=[{"trait": "presentation", "score": 6}], comments=None,
                      recommendation=None, version=sh.version)
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        rp.save_sheet(db, iv, s.i2, ratings=all_rated(3), comments=None, recommendation="no", version=1)
    assert e.value.status_code == 409 and e.value.code == "sheet_changed"
    db.rollback()
    with pytest.raises(HTTPException) as e:
        rp.sign(db, iv, s.hr, sh.version)                                              # HR fills, never signs
    assert e.value.status_code == 403
    rp.sign(db, iv, s.i1, sh.version)
    v = rp.sheet_view(db, iv, s.i2)
    assert v["status"] == "draft" and [p["signed"] for p in v["panel"]] == [True, False] and v["can_sign"]
    rp.sign(db, iv, s.i2, v["version"])
    assert sh.status == "final" and sh.finalised_at
    assert notes_for(db, s.hr)[-1].title == "Rating sheet final: Sunil Pawar"
    with pytest.raises(HTTPException) as e:
        rp.save_sheet(db, iv, s.i1, ratings=all_rated(3), comments=None, recommendation="no", version=None)
    assert e.value.status_code == 409
    panel = ri.panel(db, s.app)
    assert panel["rounds"][0]["sheet"] == {"status": "final", "total": 49, "max_total": 60, "band": "Exceptional",
                                           "signed": 2, "panel": 2}
    assert panel["missing"] == []                                                      # no individual cards needed


def test_a_change_after_a_signature_clears_it_and_a_panel_change_reopens(db):
    s = setup(db)
    joint(db, s)
    iv = held(db, s)
    sh = rp.save_sheet(db, iv, s.i1, ratings=all_rated(3), comments=None, recommendation="yes", version=None)
    rp.sign(db, iv, s.i1, sh.version)
    sh = rp.save_sheet(db, iv, s.hr, ratings=all_rated(3, teamwork=2), comments=None, recommendation="yes",
                       version=sh.version)
    assert sh.signatures == [] and db.query(AuditLog).filter_by(action="panel_sheet_unsigned").count() == 1
    rp.sign(db, iv, s.i1, sh.version)
    rp.sign(db, iv, s.i2, sh.version)
    assert sh.status == "final"
    new = make_employee(db, "Neha")
    iv.starts_at = NOW + timedelta(hours=1)                                            # still to come: it can change
    db.commit()
    ri.reschedule(db, iv, interviewer_ids=[s.i1.id, new.id], hr_id=s.hr.id)
    db.refresh(sh)
    assert sh.status == "draft" and [x["id"] for x in sh.signatures] == [s.i1.id]       # Kavya's signature went
    assert notes_for(db, new)[-1].link == f"/my-interviews/{iv.id}"                   # the new member gets the pack
    ri.reschedule(db, iv, interviewer_ids=[s.i1.id], hr_id=s.hr.id)
    db.refresh(sh)
    assert sh.status == "final"                                                         # the rest had all signed


def test_the_sheet_waits_for_the_start_and_a_panel(db):
    s = setup(db)
    joint(db, s)
    soon = held(db, s, hours_ago=-2)
    with pytest.raises(HTTPException) as e:
        rp.save_sheet(db, soon, s.i1, ratings=all_rated(), comments=None, recommendation="yes", version=None)
    assert e.value.status_code == 409 and "opens when the interview starts" in e.value.detail
    nobody = held(db, s, app=second(db, s), ids=[])
    with pytest.raises(HTTPException) as e:
        rp.save_sheet(db, nobody, s.hr, ratings=all_rated(), comments=None, recommendation="yes", version=None)
    assert e.value.detail == "Add the panel first"
    plain = Interview(application_id=s.app.id, entity_id=s.ent.id, round_no=2, round_name="HR", kind="hr",
                      starts_at=NOW - timedelta(hours=1), interviewer_ids=[s.hr.id])
    db.add(plain)
    db.commit()
    with pytest.raises(HTTPException) as e:
        rp.sheet_view(db, plain, s.hr)
    assert e.value.status_code == 409


def test_sheet_routes(db):
    s = setup(db)
    joint(db, s)
    iv = held(db, s)
    who = {"u": s.i1}
    c = api(db, who)
    v = c.get(f"/api/recruit/interviews/{iv.id}/sheet").json()
    assert v["can_edit"] and not v["can_sign"]
    r = c.put(f"/api/recruit/interviews/{iv.id}/sheet", json={"ratings": all_rated(5), "recommendation": "strong_yes",
                                                             "version": v["version"]})
    assert r.status_code == 200 and r.json()["total"] == 60 and r.json()["band"] == "Exceptional"
    assert c.put(f"/api/recruit/interviews/{iv.id}/sheet",
                 json={"ratings": [{"trait": "teamwork", "score": 7}]}).status_code == 422
    r = c.post(f"/api/recruit/interviews/{iv.id}/sheet/sign", json={"version": r.json()["version"]})
    assert r.status_code == 200 and r.json()["signatures"][0]["id"] == s.i1.id
    who["u"] = make_employee(db, "Stranger")
    assert c.get(f"/api/recruit/interviews/{iv.id}/sheet").status_code == 403
    pack = api(db, {"u": s.i1}).get(f"/api/recruit/interviews/{iv.id}").json()["pack"]
    assert pack["sheet"] == "joint" and pack["questions"][0]["category"] == "situational"


# ─────────────────────────────────────────────── criteria 9 and 10: the next candidate, working days, the JD

def selected(db, s, app=None, pay=22000, days=20):
    data = SelectIn(joining_date=date.today() + timedelta(days=days), pay_basis="monthly",
                    monthly_salary=pay).model_dump()
    return ri.select(db, app or s.app, data, s.hr)[0]


def test_ranked_choices_one_per_rank(db):
    s = setup(db)
    two, three = second(db, s), second(db, s, name="Asha Rao", phone="+919822222222")
    ri.reserve(db, two, 2, s.hr)
    with pytest.raises(HTTPException) as e:
        ri.reserve(db, three, 2, s.hr)
    assert e.value.status_code == 409 and "Ravi Kumar is already the 2nd choice" in e.value.detail
    ri.reserve(db, three, 3, s.hr)
    c1 = selected(db, s)
    with pytest.raises(HTTPException) as e:
        ri.reserve(db, s.app, 2, s.hr)
    assert e.value.status_code == 409
    assert [a.id for a in cand.reserves(db, s.v)] == [two.id, three.id]
    assert ri.panel(db, two)["application"]["reserve_rank"] == 2 and c1.status == "selected"


def test_a_decline_offers_the_job_to_the_next_candidate_with_the_same_terms(db):
    s = setup(db)
    req = Requisition(number="RQ-0001", entity_id=s.ent.id, location_id=s.loc.id, designation="CNC Operator",
                      status="approved", job_description="Sets and runs CNC lathes.")
    db.add(req)
    db.flush()
    s.v.requisition_id = req.id
    db.commit()
    two = second(db, s)
    ri.reserve(db, two, 2, s.hr)
    c1 = selected(db, s, pay=24000)
    assert s.v.status == "filled" and req.status == "filled"
    o = cand.make_offer(db, c1, s.hr, None, None)
    o.status = "sent"
    db.commit()
    raw = cand.new_link(db, c1, "offer", o, o.expires_at)
    db.commit()
    cand.decline(db, cand.link(db, raw, "offer"), "Took another job")
    assert "Offer to the next candidate: Ravi Kumar." in notes_for(db, s.hr)[-1].message
    assert cand.view(c1)["next_choice"] == {"application_id": two.id, "name": "Ravi Kumar", "rank": 2,
                                            "has_phone": True}
    out = cand.offer_next(db, c1, s.hr)
    c2 = db.get(Candidate, out["candidate"]["id"])
    assert c1.status == "dropped" and c1.drop_reason == "Declined the offer" and s.app.stage == "withdrawn"
    assert c2.name == "Ravi Kumar" and c2.monthly_salary == 24000 and c2.joining_date == c1.joining_date
    assert two.stage == "selected" and two.reserve_rank is None and two.candidate_id == c2.id
    assert s.v.status == "filled" and out["vacancy_status"] == "filled"            # filled again by Ravi
    assert db.query(AuditLog).filter_by(action="offer_next").one().details["to"] == c2.id
    with pytest.raises(HTTPException) as e:
        cand.offer_next(db, c2, s.hr)
    assert e.value.status_code == 409


def test_no_ranked_choice_left_sends_the_job_back_to_shortlisting(db):
    s = setup(db)
    c1 = selected(db, s)
    c1.status = "expired"
    db.commit()
    assert cand.view(c1)["next_choice"] is None
    out = cand.offer_next(db, c1, s.hr)
    assert out == {"no_reserve": True, "vacancy_status": "paused"} and c1.drop_reason == "Offer lapsed"


def test_a_reserve_without_a_phone_needs_one_first(db):
    s = setup(db)
    a, _ = rc.upsert_applicant(db, s.ent.id, name="Mail Only", email="mail@example.test", consent=True)
    two, _ = rc.apply(db, a, s.v, source="careers")
    db.commit()
    ri.reserve(db, two, 2, s.hr)
    c1 = selected(db, s)
    c1.status = "declined"
    db.commit()
    assert cand.view(c1)["next_choice"]["has_phone"] is False
    with pytest.raises(HTTPException) as e:
        cand.offer_next(db, c1, s.hr)
    assert e.value.status_code == 422 and "phone" in str(e.value.detail)
    db.rollback()
    out = cand.offer_next(db, c1, s.hr, phone="+919833333333")
    assert out["candidate"]["phone"].endswith("9833333333")


def test_a_dropped_joiner_frees_the_opening(db):
    s = setup(db)
    s.v.openings = 2
    db.commit()
    c1 = selected(db, s)
    cand.drop(db, c1, "Changed their mind", s.hr)
    assert s.v.status == "open"
    selected(db, s, app=second(db, s))
    assert s.v.status == "open"                                                         # 1 of 2 taken, not 2


def test_the_offer_counts_working_days_and_carries_the_approved_jd(db):
    from zoneinfo import ZoneInfo
    s = setup(db)
    s.v.description = "Runs the CNC lathe on the night shift."
    db.commit()
    c1 = selected(db, s, days=40)
    o = cand.make_offer(db, c1, s.hr, None, None)                                       # Hiring Settings: 3
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    end = o.expires_at.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo("Asia/Kolkata")).date()
    assert end == rc.working_days_after(db, s.ent.id, s.loc.id, today, 3)
    assert end.weekday() != 6                                                           # never a Sunday (weekend)
    assert "Annexure: Job Description" in o.html and "Runs the CNC lathe on the night shift." in o.html
    rc.save_settings(db, {"offer_attach_jd": False})
    db.commit()
    assert "Annexure" not in cand.make_offer(db, c1, s.hr, None, 5).html


def test_reception_follows_a_move_to_an_open_time_and_the_booking_page_gives_the_form(db, sent):
    s = setup(db)
    desk = make_employee(db, "Desk")
    iv = ri.schedule(db, s.app, round_no=1, starts_at=NOW + timedelta(days=2), hr_id=s.hr.id, reception_ids=[])
    slot = InterviewSlot(vacancy_id=s.v.id, entity_id=s.ent.id, round_no=1, starts_at=NOW + timedelta(days=4),
                         minutes=30, capacity=1, interviewer_ids=[s.i1.id])
    db.add(slot)
    db.commit()
    iv = ri.reschedule(db, iv, slot_id=slot.id, hr_id=s.hr.id, reception_ids=[desk.id])
    assert iv.slot_id == slot.id and iv.reception_ids == [desk.id]
    book = re.search(r"/interview/([\w-]+)", sent[-1]["message"]).group(1)
    c = api(db, {"u": s.hr})
    page = c.get(f"/api/public/interview/book/{book}").json()
    assert page["form_submitted"] is False
    path = c.post(f"/api/public/interview/book/{book}/form").json()["path"]
    assert path.startswith("/interview-form/")
    assert c.get(f"/api/public/interview/form/{path.rsplit('/', 1)[1]}").json()["name"] == "Sunil Pawar"


def test_the_joiner_says_whether_it_came_from_a_vacancy(db):
    s = setup(db)
    c1 = selected(db, s)
    c1.status = "declined"
    db.commit()
    v = cand.view(c1)
    assert v["next_choice"] is None and v["from_vacancy"] is True
