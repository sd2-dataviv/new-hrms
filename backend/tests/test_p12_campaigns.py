"""§78 K (phase 12): recruitment campaigns. HR makes one with dates, a budget per channel, vacancies and an owner
(35); applications to its vacancies while it runs count for it (36); its numbers: spend against budget per channel,
applications by source, shortlisted, hired, cost per hire (37); a later end date needs a reason and is kept (38); the
10-minute job starts and ends campaigns, closes the live posts and tells the owner (39); By Campaign in the reports.

    pytest tests/test_p12_campaigns.py -q -p no:cacheprovider -W ignore::DeprecationWarning
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import errors
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.rate_limit import limiter
from app.models.agency import Agency
from app.models.audit_log import AuditLog
from app.models.candidate import Candidate
from app.models.notification import Notification
from app.models.org import LegalEntity
from app.models.recruit import Application, ChannelPost, Interview
from app.models.recruit_campaign import RecruitCampaign, RecruitCampaignVacancy
from app.routers import recruit_campaigns as camp_routes
from app.routers import recruit_reports as report_routes
from app.services import recruit_campaigns as svc
from app.services import recruit_channels as ch
from app.services import recruit_core as rc
from app.services import recruit_interviews
from test_punches import db, make_employee  # noqa: F401  (fixture)
from test_recruit_fg import _entity, _vacancy

pytestmark = pytest.mark.unit
TODAY = date.today()


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setattr(rc, "FILES_DIR", str(tmp_path / "applicants"))


def _client(db, who):
    api = FastAPI()
    api.state.limiter = limiter
    errors.install(api)
    for r in (camp_routes.router, report_routes.router):
        api.include_router(r, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    return TestClient(api)


def _campaign(db, hr, vacancies, start=-2, end=10, **kw):
    data = {"name": kw.pop("name", "Diwali Hiring"), "starts_on": TODAY + timedelta(days=start),
            "ends_on": TODAY + timedelta(days=end), "vacancy_ids": [v.id for v in vacancies], **kw}
    return svc.save(db, hr, data)


def _apply(db, v, n, source="careers", **kw):
    a, _ = rc.upsert_applicant(db, v.entity_id, name=f"Person {n}", phone=f"+9198700000{n:02d}", source=source,
                               agency_id=kw.pop("agency_id", None))
    app, _ = rc.apply(db, a, v, source=source)
    for k, val in kw.items():
        setattr(app, k, val)
    db.commit()
    return app


# ─────────────────────────────────────────────────────────────── 35: making a campaign

def test_hr_makes_a_campaign_with_dates_budgets_vacancies_and_an_owner(db):
    v1, v2 = _vacancy(db, "Welder"), _vacancy(db, "Fitter")
    hr, owner = make_employee(db, "Hr", role="admin"), make_employee(db, "Owner", role="admin")
    who = {"user": hr}
    c = _client(db, who)
    body = {"name": "Diwali Hiring", "purpose": "Forty operators before the season",
            "starts_on": str(TODAY), "ends_on": str(TODAY + timedelta(days=30)), "budget": 50000,
            "channel_budget": {"naukri": 20000, "apna": 10000}, "vacancy_ids": [v1.id, v2.id], "owner_id": owner.id}
    r = c.post("/api/recruit/campaigns", json=body)
    assert r.status_code == 201, r.text
    got = r.json()
    assert (got["status"], got["owner_name"], got["currency"], got["close_posts"]) == ("running", "Owner", "INR", True)
    assert sorted(x["code"] for x in got["vacancies"]) == sorted([v1.code, v2.code])
    assert got["numbers"]["budget"] == 50000 and got["channel_budget"] == {"naukri": 20000, "apna": 10000}
    bad = [({"name": ""}, "name"), ({"ends_on": str(TODAY - timedelta(days=1))}, "ends_on"),
           ({"channel_budget": {"tiktok": 5}}, "channel_budget"),
           ({"channel_budget": {"naukri": 40000, "apna": 20000}}, "channel_budget")]
    for change, field in bad:
        r = c.post("/api/recruit/campaigns", json={**body, **change})
        assert r.status_code == 422 and r.json()["errors"][0]["field"] == field, change
    other = LegalEntity(name="Gulf Co", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[4],
                        payroll_pack="uae")
    db.add(other)
    db.commit()
    r = c.post("/api/recruit/campaigns", json={**body, "entity_id": other.id})
    assert r.status_code == 422 and "another company" in r.json()["errors"][0]["message"]
    assert c.get("/api/recruit/campaigns", params={"vacancy_id": v2.id}).json()[0]["name"] == "Diwali Hiring"
    who["user"] = make_employee(db, "Mgr", role="manager")
    assert c.get("/api/recruit/campaigns").status_code == 403
    assert db.query(AuditLog).filter_by(action="campaign_saved").count() == 1


# ─────────────────────────────────────────────────────────────── 36: applications that count

def test_applications_while_it_runs_count_for_it_and_the_latest_started_wins(db):
    v1, v2 = _vacancy(db, "Welder"), _vacancy(db, "Fitter")
    hr = make_employee(db, "Hr", role="admin")
    first = _campaign(db, hr, [v1], start=-5, name="Season")
    later = _campaign(db, hr, [v1], start=-1, name="Weekend Push")
    planned = _campaign(db, hr, [v2], start=3, name="Next Week")
    assert (first.status, later.status, planned.status) == ("running", "running", "planned")
    assert _apply(db, v1, 1).campaign_id == later.id                      # the latest started
    assert _apply(db, v2, 2).campaign_id is None                          # not started yet
    svc.cancel(db, hr, later)
    assert _apply(db, v1, 3).campaign_id == first.id
    assert _apply(db, _vacancy(db, "Painter"), 4).campaign_id is None


# ─────────────────────────────────────────────────────────────── 37: the numbers

def test_spend_against_budget_applications_by_source_shortlisted_hired_and_cost_per_hire(db):
    v = _vacancy(db)
    hr = make_employee(db, "Hr", role="admin")
    c = _campaign(db, hr, [v], start=-10, end=20, budget=12000, channel_budget={"naukri": 800, "apna": 2000})
    for channel, cost, day in (("naukri", 1000, -5), ("apna", 500, -3), ("workindia", 300, -40)):
        p = ch._post_row(db, v, channel)
        p.status, p.cost, p.runs_from = "manual", cost, TODAY + timedelta(days=day)
    ag = Agency(name="Gamma")
    db.add(ag)
    db.flush()
    link = ch._post_row(db, v, "agency")
    link.meta = {"links": [{"agency_id": ag.id, "agency": "Gamma", "token_sha256": "x", "fee": 4000}]}
    _apply(db, v, 1)
    _apply(db, v, 2, "naukri", stage="shortlisted")
    rejected = _apply(db, v, 3, "naukri", stage="rejected")
    db.add(Interview(application_id=rejected.id, entity_id=v.entity_id, round_name="Technical", status="done",
                     starts_at=datetime.utcnow() - timedelta(days=1), interviewer_ids=[hr.id]))
    hired = _apply(db, v, 4, "agency", agency_id=ag.id, stage="selected")
    cand = Candidate(name="Person 4", phone="+919870000004", location_id=v.location_id, designation="CNC",
                     joining_date=TODAY, status="hired")
    db.add(cand)
    db.flush()
    hired.candidate_id = cand.id
    db.commit()
    n = svc.numbers(db, c)
    assert (n["applications"], n["shortlisted"], n["hired"]) == (4, 3, 1)
    assert n["spend"] == 5500 and n["cost_per_hire"] == 5500 and n["budget"] == 12000 and n["left"] == 6500
    rows = {r["channel"]: r for r in n["channels"]}
    assert (rows["naukri"]["spend"], rows["naukri"]["over"]) == (1000, True)          # over its 800
    assert (rows["apna"]["budget"], rows["apna"]["left"]) == (2000, 1500)
    assert rows["agency"]["spend"] == 4000 and "workindia" not in rows               # posted before the campaign
    src = {r["source"]: r for r in n["by_source"]}
    assert src["naukri"] == {"source": "naukri", "applications": 2, "shortlisted": 2, "hired": 0}
    assert src["agency"]["hired"] == 1 and src["careers"]["applications"] == 1


# ─────────────────────────────────────────────────────────────── 38: a later end date

def test_a_later_end_date_needs_a_reason_and_the_history_is_kept(db):
    from fastapi import HTTPException
    v = _vacancy(db)
    hr = make_employee(db, "Hr", role="admin")
    c = _campaign(db, hr, [v], start=-2, end=5)
    with pytest.raises(HTTPException) as e:
        svc.save(db, hr, {"ends_on": TODAY + timedelta(days=15)}, c)
    assert e.value.status_code == 422 and e.value.detail[0]["loc"] == ["body", "date_reason"]
    db.rollback()
    svc.save(db, hr, {"ends_on": TODAY + timedelta(days=15), "date_reason": "Few welders so far"}, c)
    svc.save(db, hr, {"ends_on": TODAY + timedelta(days=12)}, c)                     # earlier: no reason needed
    hist = c.date_changes
    assert [(h["field"], h["reason"], h["by_name"]) for h in hist] == [("ends_on", "Few welders so far", "Hr"),
                                                                       ("ends_on", None, "Hr")]
    assert hist[0]["from"] == str(TODAY + timedelta(days=5)) and hist[0]["to"] == str(TODAY + timedelta(days=15))
    assert db.query(AuditLog).filter_by(action="campaign_extended").one().details["reason"] == "Few welders so far"
    svc.cancel(db, hr, c)
    with pytest.raises(HTTPException) as e:
        svc.save(db, hr, {"name": "Again"}, c)
    assert e.value.status_code == 409


# ─────────────────────────────────────────────────────────────── 39: the end, by the 10-minute job

def test_the_job_ends_it_closes_the_live_posts_and_tells_the_owner(db):
    v1, v2, v3 = _vacancy(db, "Welder"), _vacancy(db, "Fitter"), _vacancy(db, "Painter")
    hr, owner = make_employee(db, "Hr", role="admin"), make_employee(db, "Owner", role="admin")
    ending = _campaign(db, hr, [v1, v2], start=-10, end=5, name="Season", owner_id=owner.id)
    _campaign(db, hr, [v2], start=-1, end=30, name="Fitters Drive")                      # v2 stays wanted
    keep = _campaign(db, hr, [v3], start=-10, end=5, name="Painters", close_posts=False)
    soon = _campaign(db, hr, [v3], start=2, end=30, name="Later")
    posts = {}
    for v in (v1, v2, v3):
        for channel in ("apna", "google"):
            p = ch._post_row(db, v, channel)
            p.status, p.posted_at = ("manual" if channel == "apna" else "live"), datetime.utcnow()
            posts[(v.id, channel)] = p
    db.commit()
    out = svc.run_due(db, TODAY + timedelta(days=3))                                    # the later one starts
    assert (out["campaigns_started"], out["campaigns_ended"], soon.status) == (1, 0, "running")
    out = svc.run_due(db, TODAY + timedelta(days=6))
    assert (out["campaigns_ended"], out["campaign_posts_closed"]) == (2, 1)
    assert (ending.status, keep.status) == ("ended", "ended") and ending.ended_at is not None
    assert posts[(v1.id, "apna")].status == "closed" and posts[(v1.id, "google")].status == "live"
    assert posts[(v2.id, "apna")].status == "manual"                                    # in another running campaign
    assert posts[(v3.id, "apna")].status == "manual"                                    # this one keeps its posts
    told = db.query(Notification).filter_by(employee_id=owner.id).one()
    assert told.title == "Campaign ended: Season" and "1 live post closed" in told.message
    assert "another running campaign" in told.message and told.link == f"/hiring/campaigns/{ending.id}"
    assert db.query(Notification).filter_by(employee_id=hr.id, title="Campaign ended: Painters").count() == 1
    ended = db.query(AuditLog).filter_by(action="campaign_ended", resource_id=str(ending.id)).one()
    assert ended.details["posts_closed"] == [f"{v1.id}:apna"] and ended.details["kept_for_other_campaigns"] == [v2.id]
    assert svc.run_due(db, TODAY + timedelta(days=6))["campaigns_ended"] == 0           # once
    assert {"campaigns_started", "campaigns_ended"} <= set(recruit_interviews.run(db))  # in the 10-minute job


# ─────────────────────────────────────────────────────────────── By Campaign

def test_by_campaign_in_the_hiring_reports(db):
    v = _vacancy(db)
    hr = make_employee(db, "Hr", role="admin")
    c = _campaign(db, hr, [v], start=-3, end=3, budget=1000)
    _apply(db, v, 1)
    who = {"user": hr}
    cl = _client(db, who)
    r = cl.get("/api/recruit/reports/campaigns")
    assert r.status_code == 200
    row = r.json()["rows"][0]
    assert (row["campaign_id"], row["applications"], row["budget"], row["status"]) == (c.id, 1, 1000, "running")
    assert cl.get("/api/recruit/reports/campaigns", params={"to": str(TODAY - timedelta(days=10))}).json()["rows"] == []
    csv_text = cl.get("/api/recruit/reports/campaigns", params={"format": "csv"}).content.decode("utf-8-sig")
    assert csv_text.splitlines()[0].startswith("campaign_id,name,status,starts_on")
    assert db.query(RecruitCampaignVacancy).count() == 1 and db.query(Application).one().campaign_id == c.id
    assert db.query(RecruitCampaign).count() == 1 and _entity(db).id == c.entity_id
    assert db.query(ChannelPost).count() == 0
