"""§80 (phase 14), recruitment: the SOP's rating sheet as the default (D0), posting channels by name (D1), the
interview follow-ups and the notice warning for HR (D2), a yes / no hire question (D3), the regret letters' signatory
(D4) and the selection call (D5). Criteria 1-5 and 17 of docs/requirements/sop-details-after-p12.md.

    pytest tests/test_p14_recruitment.py -q -p no:cacheprovider -W ignore::DeprecationWarning
"""
import base64
import io
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException

from app.core import errors
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.rate_limit import limiter
from app.models.app_setting import AppSetting
from app.models.audit_log import AuditLog
from app.models.notification import Notification
from app.models.recruit import Application, ChannelPost, Interview, PanelSheet
from app.services import careers, messaging, recruit_campaigns, recruit_channels, recruit_regret, recruit_reports
from app.services import recruit_applicants as apps_svc
from app.services import recruit_core as rc
from app.services import recruit_interviews as ri
from app.services import recruit_panel as rp
from test_punches import db, make_employee  # noqa: F401  (fixture)
from test_recruit_e import NOW, setup

pytestmark = pytest.mark.unit
TODAY = date.today()
LEGACY = [t["key"] for t in rc.RATING_2026_12["traits"]]
SOP = [t["key"] for t in rc.RATING_DEFAULT["traits"]]


@pytest.fixture(autouse=True)
def sent(monkeypatch, tmp_path):
    out = []
    monkeypatch.setattr(messaging, "notify_phone",
                        lambda db, phone, country, event, **kw: out.append({"phone": phone, "event": event, **kw}))
    monkeypatch.setattr(rc, "FILES_DIR", str(tmp_path / "applicants"))
    from app.services import resume_parse
    monkeypatch.setattr(resume_parse, "queue", lambda db, aid, fid: None)
    return out


def api(db, who):
    from app.routers import interviews, recruit, recruit_campaigns as camp, recruit_channels as chan, recruit_reports
    app = FastAPI()
    app.state.limiter = limiter
    errors.install(app)
    for r in (recruit.router, interviews.router, chan.router, recruit_reports.router, camp.router):
        app.include_router(r, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: who["u"]
    return TestClient(app)


def notes_for(db, emp):
    return db.query(Notification).filter(Notification.employee_id == emp.id).order_by(Notification.id).all()


def joint(db, s):
    s.v.rounds = [{**r, "sheet": "joint"} if i == 0 else r for i, r in enumerate(s.v.rounds)]
    db.commit()


def held(db, s, hours_ago=1):
    iv = Interview(application_id=s.app.id, entity_id=s.ent.id, round_no=1, round_name="Trade test",
                   kind="trade_test", starts_at=NOW - timedelta(hours=hours_ago), minutes=30,
                   interviewer_ids=[s.i1.id, s.i2.id], status="scheduled")
    db.add(iv)
    db.commit()
    return iv


def rated(keys, total):
    """Scores for these traits adding up to total (each 1-5)."""
    n = len(keys)
    base, extra = divmod(total, n)
    return [{"trait": k, "score": base + (1 if i < extra else 0)} for i, k in enumerate(keys)]


def png_signature() -> str:
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (300, 120), (0, 0, 0, 0))
    ImageDraw.Draw(img).line([(20, 90), (120, 30), (200, 95), (280, 40)], fill=(15, 23, 42, 255), width=6)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# ─────────────────────────────────────────────── D0: the SOP's rating sheet, old sheets and saved lists unchanged

def test_d0_the_sop_sheet_is_the_default(db):
    sheet = rc.rating_sheet(db)
    assert [t["label"] for t in sheet["traits"]] == [
        "Education / Technical Qualification", "Job Knowledge", "Work Experience", "Communication Skills",
        "Interest in Position and Organisation", "Motivation to Succeed", "Professional Appearance and Poise",
        "Service Orientation", "Insight / Alertness", "Job Fit / Personality", "Leadership / Supervisory Skills",
        "Problem Solving / Initiative"]
    assert [(b["label"], b["min"], b["max"]) for b in sheet["bands"]] == [
        ("Exceptional", 48, 60), ("Exceeds Expectations", 39, 47), ("Meets Expectations", 30, 38),
        ("Below Expectations", 21, 29), ("Job Fit Not Demonstrated", 12, 20)]
    assert rc.clean_rating_sheet(sheet) == sheet                       # it passes the editor's own checks


def test_d0_a_new_sheet_uses_the_sop_and_a_started_or_signed_one_keeps_the_placeholder(db):
    s = setup(db)
    joint(db, s)
    old = held(db, s, hours_ago=3)
    legacy = [dict(t) for t in rc.RATING_2026_12["traits"]]
    signed = PanelSheet(interview_id=old.id, entity_id=s.ent.id, traits=legacy, ratings=rated(LEGACY, 44),
                        total=44, max_total=60, band="Very Good", recommendation="yes", status="final", version=3,
                        signatures=[{"id": s.i1.id, "name": "Imran", "at": "2026-12-01T10:00:00", "sha256": "x"}])
    db.add(signed)
    db.commit()
    v = rp.sheet_view(db, old, s.i1)
    assert v["status"] == "final" and v["band"] == "Very Good" and v["total"] == 44
    assert [t["key"] for t in v["traits"]] == LEGACY and v["bands"] == rc.RATING_2026_12["bands"]
    draft_iv = held(db, s, hours_ago=2)
    db.add(PanelSheet(interview_id=draft_iv.id, entity_id=s.ent.id, traits=legacy, ratings=[], signatures=[],
                      max_total=60, status="draft", version=1))
    db.commit()
    sh = rp.save_sheet(db, draft_iv, s.i1, ratings=rated(LEGACY, 40), comments=None, recommendation="yes",
                       version=None)
    assert sh.band == "Very Good"                                      # the placeholder's 40-47, as it began
    new_iv = held(db, s, hours_ago=1)
    sh = rp.save_sheet(db, new_iv, s.i1, ratings=rated(SOP, 40), comments=None, recommendation="yes", version=None)
    assert [t["key"] for t in sh.traits] == SOP and sh.band == "Exceeds Expectations"


def test_d0_a_company_that_saved_its_own_list_keeps_it(db):
    s = setup(db)
    joint(db, s)
    own = rc.clean_rating_sheet({"traits": [{"label": "Safety"}, {"label": "Skill"}, {"label": "Attitude"}],
                                 "bands": [{"label": "Hire", "min": 10, "max": 15}, {"label": "No", "min": 3, "max": 9}]})
    rc.save_settings(db, {"rating_sheet": own})
    db.commit()
    assert rc.rating_sheet(db) == own
    assert rc.sheet_bands(db, [dict(t) for t in rc.RATING_2026_12["traits"]]) == own["bands"]
    sh = rp.save_sheet(db, held(db, s), s.i1, ratings=rated([t["key"] for t in own["traits"]], 12), comments=None,
                       recommendation="yes", version=None)
    assert sh.max_total == 15 and sh.band == "Hire"


# ─────────────────────────────────────────────── D1, criterion 1: named channels, their run and the reports

def test_criterion_1_named_channels_run_seven_days_and_count_by_name(db, monkeypatch):
    monkeypatch.setattr(careers, "verify_otp", lambda *a, **k: True)
    s = setup(db)
    hr = s.hr
    s.v.recruiter_id = hr.id
    db.commit()
    who = {"u": hr}
    c = api(db, who)
    bad = c.put("/api/recruit/settings", json={"posting_channels": [{"name": "Gleaner", "kind": "newspaper"},
                                                                    {"name": "gleaner", "kind": "newspaper"}]})
    assert bad.status_code == 422 and "Each channel once" in bad.text
    bad = c.put("/api/recruit/settings", json={"posting_channels": [{"name": "Radio", "kind": "radio"}]})
    assert bad.status_code == 422
    r = c.put("/api/recruit/settings", json={"posting_channels": [
        {"name": "Sunday Gleaner", "kind": "newspaper", "run_days": 7}, {"name": "caribbeanjobs.com", "kind": "job_board"}]})
    assert r.status_code == 200 and r.json()["posting_channels"] == [
        {"name": "Sunday Gleaner", "kind": "newspaper", "run_days": 7},
        {"name": "caribbeanjobs.com", "kind": "job_board", "run_days": 7}]
    camp = recruit_campaigns.save(db, hr, {"name": "January Push", "starts_on": TODAY - timedelta(days=1),
                                           "ends_on": TODAY + timedelta(days=30), "vacancy_ids": [s.v.id],
                                           "channel_budget": {"sunday gleaner": 5000, "apna": 1000}})
    assert camp.channel_budget == {"Sunday Gleaner": 5000.0, "apna": 1000.0}
    with pytest.raises(HTTPException) as e:
        recruit_campaigns.save(db, hr, {"channel_budget": {"Daily Observer": 10}}, camp)
    assert e.value.status_code == 422
    db.rollback()
    assert c.post(f"/api/recruit/channels/vacancies/{s.v.id}/post", json={"names": ["Observer"]}).status_code == 422
    r = c.post(f"/api/recruit/channels/vacancies/{s.v.id}/post",
               json={"channels": ["other"], "names": ["sunday gleaner", "caribbeanjobs.com"]})
    assert r.status_code == 200, r.text
    posts = {p["channel_name"]: p for p in r.json()["posts"]}
    assert set(posts) == {"Sunday Gleaner", "caribbeanjobs.com", None}          # a plain "other" post as well
    g = posts["Sunday Gleaner"]
    assert g["channel"] == "other" and g["status"] == "manual" and g["meta"]["kind"] == "newspaper"
    assert (g["runs_from"], g["runs_to"]) == (TODAY.isoformat(), (TODAY + timedelta(days=6)).isoformat())
    assert g["kit"]["link"].endswith(f"src=post-{g['id']}") and g["kit"]["channel_name"] == "Sunday Gleaner"
    assert db.query(ChannelPost).filter_by(vacancy_id=s.v.id, channel="other").count() == 3
    again = c.post(f"/api/recruit/channels/vacancies/{s.v.id}/post", json={"names": ["Sunday Gleaner"]}).json()
    assert again["posts"][0]["id"] == g["id"] and again["posts"][0]["runs_to"] == g["runs_to"]   # live: run kept
    listed = c.get(f"/api/recruit/channels/vacancies/{s.v.id}/posts").json()
    assert [x["name"] for x in listed["named_channels"]] == ["Sunday Gleaner", "caribbeanjobs.com"]
    job = c.put(f"/api/recruit/channels/posts/{posts['caribbeanjobs.com']['id']}",
                json={"runs_to": (TODAY + timedelta(days=13)).isoformat()})               # extended
    assert job.status_code == 200
    c.put(f"/api/recruit/channels/posts/{g['id']}", json={"cost": 3000, "currency": "INR"})
    # an applicant from the newspaper's QR / link
    out = careers.apply_form(db, s.ent.id, name="Ravi Kumar", phone="98765 00011", code=None, email=None,
                             vacancy_code=s.v.code, answers={"night": "yes"}, consent=True, pool_consent=False,
                             language="en", src=f"post-{g['id']}")
    assert out["new"]
    app = db.query(Application).filter(Application.vacancy_id == s.v.id).order_by(Application.id.desc()).first()
    assert (app.source, app.channel_post_id, app.campaign_id) == ("other", g["id"], camp.id)
    counts = {p["channel_name"]: p["applicants"] for p in c.get(f"/api/recruit/channels/vacancies/{s.v.id}/posts")
              .json()["posts"]}
    assert counts["Sunday Gleaner"] == 1
    assert recruit_channels.tracked_post(db, s.v, "post-999999") is None
    src = {r["source"]: r for r in recruit_reports.sources(db, vacancy_id=s.v.id)["rows"]}
    assert src["Sunday Gleaner"]["applicants"] == 1 and src["careers"]["applicants"] == 1
    cost = recruit_reports.cost(db, vacancy_id=s.v.id)["rows"][0]
    assert cost["by_channel"] == {"Sunday Gleaner": 3000.0}
    n = recruit_campaigns.numbers(db, camp)
    row = next(x for x in n["channels"] if x["channel"] == "Sunday Gleaner")
    assert (row["budget"], row["spend"], row["left"]) == (5000.0, 3000.0, 2000.0)
    assert {x["source"]: x["applications"] for x in n["by_source"]}["Sunday Gleaner"] == 1
    # the run: the newspaper ends after 7 days, the extended job board stays live
    assert recruit_channels.close_due_posts(db, TODAY + timedelta(days=6))["posts_closed"] == 0
    assert recruit_channels.close_due_posts(db, TODAY + timedelta(days=7))["posts_closed"] == 1
    status = {p.channel_name: p.status for p in db.query(ChannelPost).filter_by(vacancy_id=s.v.id)}
    assert status["Sunday Gleaner"] == "closed" and status["caribbeanjobs.com"] == "manual"
    note = notes_for(db, hr)[-1]
    assert "Sunday Gleaner" in note.message


# ─────────────────────────────────────────────── D2, criterion 2: the panel's reply-by time

def test_criterion_2_an_unanswered_panel_member_and_hr_are_reminded_and_shown_not_confirmed(db):
    s = setup(db)
    s.v.recruiter_id = s.hr.id
    db.commit()
    iv = ri.schedule(db, s.app, round_no=1, starts_at=NOW + timedelta(days=3), hr_id=s.hr.id)
    due = rp.reply_by(db, iv)
    assert abs((due - (iv.starts_at - timedelta(days=2))).total_seconds()) < 1
    assert rp.follow_ups(db, NOW)["panel_reminders"] == 0 and rp.not_confirmed(db, iv, NOW) == []
    rp.reply(db, s.i1, iv, "yes", None)
    later = due + timedelta(minutes=5)
    before_i1, before_hr = len(notes_for(db, s.i1)), len(notes_for(db, s.hr))
    out = rp.follow_ups(db, later)
    assert out["panel_reminders"] == 1
    assert notes_for(db, s.i2)[-1].title.startswith("Please confirm: interview")
    assert notes_for(db, s.i2)[-1].link == f"/my-interviews/{iv.id}"
    assert len(notes_for(db, s.i1)) == before_i1
    hr_note = notes_for(db, s.hr)
    assert len(hr_note) == before_hr + 1 and hr_note[-1].title.startswith("Panel not confirmed: Sunil Pawar")
    assert "Kavya" in hr_note[-1].message
    assert rp.follow_ups(db, later + timedelta(hours=1))["panel_reminders"] == 0           # once
    assert db.query(AuditLog).filter_by(action="interview_panel_reminded").one().details == {"panel": [s.i2.id]}
    view = rp.follow_view(db, iv, later)
    assert view["not_confirmed"] == [s.i2.id] and view["panel_reply_by"]
    rp.reply(db, s.i2, iv, "no", "On leave")
    assert rp.not_confirmed(db, iv, later) == []


def test_d2_the_candidate_is_reminded_to_confirm_and_to_fill_the_form(db, sent):
    s = setup(db)
    iv = ri.schedule(db, s.app, round_no=1, starts_at=NOW + timedelta(days=3), hr_id=s.hr.id)
    asked = len(sent)
    assert rp.follow_ups(db, NOW + timedelta(hours=1)) == {"panel_reminders": 0, "confirm_reminders": 0,
                                                            "form_reminders": 0}
    out = rp.follow_ups(db, iv.created_at + timedelta(days=1, minutes=1))                  # the form was due
    assert out["form_reminders"] == 1 and "/interview-form/" in sent[-1]["message"]
    assert "आवेदन फ़ॉर्म" in sent[-1]["message"]                                           # in their language
    close = iv.starts_at - timedelta(hours=23)
    out = rp.follow_ups(db, close)
    assert out["confirm_reminders"] == 1 and "/interview/" in sent[-1]["message"]
    assert sent[-1]["message"].startswith("याद दिलाना")
    db.refresh(iv)
    assert iv.reminders["confirm"] and iv.reminders["day"] == "merged" and iv.reminders["form"]
    assert ri.send_reminders(db, close) == 0                                                # no second message
    assert len(sent) == asked + 2
    assert rp.follow_ups(db, close + timedelta(minutes=30)) == {"panel_reminders": 0, "confirm_reminders": 0,
                                                                "form_reminders": 0}


def test_d2_a_confirmed_candidate_with_a_form_gets_nothing_and_zero_days_turn_it_off(db, sent):
    s = setup(db)
    iv = ri.schedule(db, s.app, round_no=1, starts_at=NOW + timedelta(days=3), hr_id=s.hr.id)
    rp.confirm(db, s.app)
    s.app.form_submitted_at = datetime.utcnow()
    db.commit()
    out = rp.follow_ups(db, iv.starts_at - timedelta(hours=2))
    assert (out["confirm_reminders"], out["form_reminders"]) == (0, 0)
    rc.save_settings(db, {"panel_confirm_days": 0, "candidate_confirm_days": 0, "form_due_days": 0})
    db.commit()
    assert rp.reply_by(db, iv) is None and rp.form_due(db, iv) is None
    assert rp.follow_ups(db, iv.starts_at - timedelta(hours=1))["panel_reminders"] == 0


# ─────────────────────────────────────────────── D2, criterion 3: the notice when HR schedules

def test_criterion_3_hr_inside_the_notice_is_warned_and_may_go_on_with_a_reason(db):
    s = setup(db)
    rc.save_settings(db, {"booking_notice_hours": 48})
    db.commit()
    who = {"u": s.hr}
    c = api(db, who)
    tz = ri.vacancy_tz(db, s.v)
    at = ri.to_local(NOW + timedelta(hours=20), tz).replace(second=0).isoformat()
    r = c.post("/api/recruit/interviews", json={"application_id": s.app.id, "round_no": 1, "starts_at": at})
    assert r.status_code == 409 and r.json()["code"] == "short_notice" and "48 hours" in r.json()["detail"]
    assert db.query(Interview).count() == 0
    r = c.post("/api/recruit/interviews", json={"application_id": s.app.id, "round_no": 1, "starts_at": at,
                                                "notice_reason": "  "})
    assert r.status_code == 409
    r = c.post("/api/recruit/interviews", json={"application_id": s.app.id, "round_no": 1, "starts_at": at,
                                                "notice_reason": "Agreed with the candidate by phone"})
    assert r.status_code == 201, r.text
    log = db.query(AuditLog).filter_by(action="interview_short_notice").one()
    assert log.details["reason"] == "Agreed with the candidate by phone" and log.details["notice_hours"] == 48
    assert log.performed_by == s.hr.id and str(log.resource_id) == str(r.json()["id"])
    iid = r.json()["id"]
    sooner = ri.to_local(NOW + timedelta(hours=10), tz).replace(second=0).isoformat()
    r = c.put(f"/api/recruit/interviews/{iid}", json={"starts_at": sooner})
    assert r.status_code == 409 and r.json()["code"] == "short_notice"
    r = c.put(f"/api/recruit/interviews/{iid}", json={"starts_at": sooner, "notice_reason": "Panel only free then"})
    assert r.status_code == 200 and db.query(AuditLog).filter_by(action="interview_short_notice").count() == 2
    later = ri.to_local(NOW + timedelta(days=5), tz).replace(second=0).isoformat()
    assert c.put(f"/api/recruit/interviews/{iid}", json={"starts_at": later}).status_code == 200   # outside: no ask


# ─────────────────────────────────────────────── D3, criterion 4: "would you hire?" as yes / no

def test_criterion_4_with_the_yes_no_setting_only_yes_or_no_can_be_chosen(db):
    s = setup(db)
    joint(db, s)
    iv = held(db, s)
    assert rp.sheet_view(db, iv, s.i1)["recommendations"] == ["strong_yes", "yes", "no", "strong_no"]
    who = {"u": s.hr}
    c = api(db, who)
    assert c.put("/api/recruit/settings", json={"hire_question": "maybe"}).status_code == 422
    assert c.put("/api/recruit/settings", json={"hire_question": "yes_no"}).json()["hire_question"] == "yes_no"
    assert rp.sheet_view(db, iv, s.i1)["recommendations"] == ["yes", "no"]
    with pytest.raises(HTTPException) as e:
        rp.save_sheet(db, iv, s.i1, ratings=rated(SOP, 50), comments=None, recommendation="strong_yes", version=None)
    assert e.value.status_code == 422
    db.rollback()
    assert rp.save_sheet(db, iv, s.i1, ratings=rated(SOP, 50), comments=None, recommendation="yes",
                         version=None).recommendation == "yes"
    s.v.rounds = [{**r, "sheet": "individual"} for r in s.v.rounds]
    db.commit()
    iv2 = Interview(application_id=s.app.id, entity_id=s.ent.id, round_no=2, round_name="HR", kind="hr",
                    starts_at=NOW - timedelta(hours=1), minutes=20, interviewer_ids=[s.hr.id], status="scheduled")
    db.add(iv2)
    db.commit()
    with pytest.raises(HTTPException):
        ri.save_scorecard(db, iv2, s.hr, ratings=[], overall=4, recommendation="strong_no", note=None, submit=True)
    db.rollback()
    assert ri.save_scorecard(db, iv2, s.hr, ratings=[], overall=4, recommendation="no", note=None,
                             submit=True).recommendation == "no"
    assert c.get(f"/api/recruit/interviews/{iv2.id}").json()["recommendations"] == ["yes", "no"]


# ─────────────────────────────────────────────── D4, criterion 5: the regret letters' signatory

def test_criterion_5_the_letter_carries_the_signatorys_name_title_and_saved_signature(db, sent):
    s = setup(db)
    boss = make_employee(db, "Hrboss", role="admin")
    boss.designation = "Vice President, People"
    other_hr = make_employee(db, "Hrclerk", role="admin")
    staff = make_employee(db, "Fitter")
    db.commit()
    who = {"u": s.hr}
    c = api(db, who)
    assert recruit_regret.signatory(db) is None
    html = recruit_regret.letter_html(db, s.app, s.hr)
    assert "<b>Hr</b>" in html and "Human Resources" in html and "data:image/png" not in html      # today's rule
    bad = c.put("/api/recruit/settings", json={"regret_signatory": {"person_id": staff.id}})
    assert bad.status_code == 422 and "Their title" in bad.text                   # §81: anyone, with a title
    r = c.put("/api/recruit/settings", json={"regret_signatory": {"person_id": boss.id, "title": "HR Manager"}})
    assert r.status_code == 200
    assert r.json()["regret_signatory"] == {"person_id": boss.id, "name": "Hrboss", "title": "HR Manager",
                                            "has_signature": False, "signed_at": None, "active": True}
    drawing = png_signature()
    who["u"] = other_hr
    r = c.put("/api/recruit/regret-signature", json={"drawing": drawing})
    assert r.status_code == 403 and r.json()["code"] == "not_the_signatory"
    who["u"] = boss
    r = c.put("/api/recruit/regret-signature", json={"drawing": drawing})
    assert r.status_code == 200 and r.json()["has_signature"] is True
    assert c.get("/api/recruit/regret-signature").content.startswith(b"\x89PNG")
    html = recruit_regret.letter_html(db, s.app, s.hr)
    assert "<b>Hrboss</b>" in html and "HR Manager" in html and "data:image/png;base64," in html
    assert "<b>Hr</b>" not in html
    rc.move(db, s.app, "rejected", reason_code="interview")
    db.commit()
    assert recruit_regret.send(db, s.app, s.hr) == "sent"
    assert db.query(AuditLog).filter_by(action="regret_sent").one().details["signatory"] == boss.id
    who["u"] = s.hr
    r = c.put("/api/recruit/settings", json={"regret_signatory": {"person_id": other_hr.id, "title": "HR Officer"}})
    assert r.json()["regret_signatory"]["has_signature"] is False                 # a signature stays with its person
    r = c.put("/api/recruit/settings", json={"regret_signatory": {"person_id": None}})
    assert r.json()["regret_signatory"] is None and recruit_regret.signatory(db) is None


def test_d4_the_signatory_removes_their_signature_and_a_leaver_falls_back(db):
    s = setup(db)
    boss = make_employee(db, "Hrboss", role="admin")
    rc.save_settings(db, {"regret_signatory": rc.clean_regret_signatory(db, {"person_id": boss.id, "title": "HR Manager"})})
    db.commit()
    who = {"u": boss}
    c = api(db, who)
    c.put("/api/recruit/regret-signature", json={"drawing": png_signature()})
    r = c.delete("/api/recruit/regret-signature")
    assert r.status_code == 200 and r.json()["has_signature"] is False
    assert db.query(AuditLog).filter_by(action="regret_signature_removed").count() == 1
    boss.is_active = False
    db.commit()
    assert recruit_regret.signatory(db) is None
    assert "<b>Hr</b>" in recruit_regret.letter_html(db, s.app, s.hr)


# ─────────────────────────────────────────────── D5: the selection call

def test_d5_hr_records_the_call_to_the_selected_applicant(db):
    s = setup(db)
    caller = make_employee(db, "Recruiter", role="admin")
    who = {"u": s.hr}
    c = api(db, who)
    url = f"/api/recruit/applications/{s.app.id}/selection-call"
    body = {"called_on": TODAY.isoformat(), "called_by": caller.id, "feedback": "Told them they did well on setup."}
    assert c.post(url, json=body).status_code == 409                                  # not selected yet
    rc.move(db, s.app, "selected", by=s.hr.id)
    db.commit()
    assert c.post(url, json={**body, "called_on": (TODAY + timedelta(days=1)).isoformat()}).status_code == 422
    assert c.post(url, json={**body, "feedback": " "}).status_code == 422
    assert c.post(url, json={**body, "called_by": 999999}).status_code == 422
    r = c.post(url, json=body)
    assert r.status_code == 200, r.text
    call = r.json()["selection_call"]
    assert call["on"] == TODAY.isoformat() and call["by"] == caller.id and call["by_name"] == "Recruiter"
    assert call["feedback"] == "Told them they did well on setup." and call["recorded_by"] == s.hr.id
    assert c.get(f"/api/recruit/applications/{s.app.id}").json()["selection_call"]["by_name"] == "Recruiter"
    log = db.query(AuditLog).filter_by(action="selection_call_recorded").one()
    assert log.performed_by == s.hr.id and log.details["by"] == caller.id and log.details["changed"] is False


# ─────────────────────────────────────────────── criterion 17: without the HR permission nothing changes

def test_criterion_17_without_hr_nothing_changes(db):
    s = setup(db)
    rc.move(db, s.app, "selected", by=s.hr.id)
    rc.save_settings(db, {"posting_channels": [{"name": "Sunday Gleaner", "kind": "newspaper", "run_days": 7}]})
    db.commit()
    before = db.get(AppSetting, rc.KEY).value
    mgr = make_employee(db, "Boss", role="manager")
    assistant = make_employee(db, "Helper", role="admin")
    assistant.hr_role = "assistant"
    db.commit()
    who = {"u": mgr}
    c = api(db, who)
    tz = ri.vacancy_tz(db, s.v)
    at = ri.to_local(NOW + timedelta(days=4), tz).replace(second=0).isoformat()
    calls = [("put", "/api/recruit/settings", {"hire_question": "yes_no", "posting_channels": []}),
             ("post", f"/api/recruit/channels/vacancies/{s.v.id}/post", {"names": ["Sunday Gleaner"]}),
             ("post", f"/api/recruit/applications/{s.app.id}/selection-call",
              {"called_on": TODAY.isoformat(), "called_by": mgr.id, "feedback": "Well done"}),
             ("put", "/api/recruit/regret-signature", {"drawing": png_signature()}),
             ("post", "/api/recruit/interviews", {"application_id": s.app.id, "round_no": 1, "starts_at": at,
                                                  "notice_reason": "Because"})]
    for method, url, body in calls:
        assert getattr(c, method)(url, json=body).status_code == 403, url
    assert c.delete("/api/recruit/regret-signature").status_code == 403
    who["u"] = assistant
    assert c.put("/api/recruit/settings", json={"hire_question": "yes_no"}).status_code == 403
    db.expire_all()
    assert db.get(AppSetting, rc.KEY).value == before
    assert db.query(ChannelPost).count() == 0 and db.query(Interview).count() == 0
    assert db.get(Application, s.app.id).selection_call is None
