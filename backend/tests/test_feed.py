"""Phase 16 B: the company feed (audience, pinned order, cursor, reactions, comments, reports and moderation,
read counts, WhatsApp only when ticked, praise merged in), celebrations (birthdays without the year, work
anniversaries, welcomes, manager reminders, switches, inactive people), awards (nominations by the manager,
HR picks, the post and the certificate), the create_post contract for 16 A, and the date of birth (backfill,
the hire, HR's edit).

    pytest tests/test_feed.py -v
"""
import importlib.util
import json
import os
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import app.models.feed  # noqa: F401  (registered for create_all until models/__init__ imports it)
from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.document import Document
from app.models.employee import Employee
from app.models.feed import Award, AwardNomination, FeedComment, FeedPost, PostRead
from app.models.location import Location
from app.models.notification import Notification
from app.models.okr import Feedback
from app.services import feed as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date(2026, 11, 16)
JPG = b"\xff\xd8\xff\xe0" + b"2" * 200


@pytest.fixture(autouse=True)
def _files(tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "FILES_DIR", str(tmp_path / "feed"))
    from app.routers import documents
    monkeypatch.setattr(documents, "DOCS_DIR", str(tmp_path))


@pytest.fixture
def wa(monkeypatch):
    """WhatsApp messages that would go out (never a real one)."""
    sent = []
    from app.services import messaging

    def fake(db, emp, event, **params):
        sent.append((emp.id, event, params.get("message")))
        return object()
    monkeypatch.setattr(messaging, "notify_employee", fake)
    return sent


def world(db):
    """HR at the head office; Pune and Dubai plants; Boss manages Ravi and Sita (Pune) and Ali (Dubai)."""
    pune = Location(name="Pune Plant", timezone="Asia/Kolkata", is_active=True)
    dubai = Location(name="Dubai Plant", timezone="Asia/Dubai", is_active=True)
    asm = Department(name="Assembly")
    paint = Department(name="Paint shop")
    db.add_all([pune, dubai, asm, paint])
    db.flush()
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    other = make_employee(db, "Other", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    sita = make_employee(db, "Sita", manager=boss)
    ali = make_employee(db, "Ali", manager=boss)
    for e, loc, dep in ((boss, pune, asm), (ravi, pune, asm), (sita, pune, paint), (ali, dubai, asm), (other, pune, paint)):
        e.location_id, e.department_id, e.department = loc.id, dep.id, dep.name
    ravi.designation = "Fitter"
    db.commit()
    return dict(hr=hr, boss=boss, other=other, ravi=ravi, sita=sita, ali=ali, pune=pune, dubai=dubai, asm=asm, paint=paint)


def keys(out):
    return [i["key"] for i in out["items"]]


def post_for(db, w, audience, text="Shift change on Monday", pinned=False):
    return svc.announce(db, w["hr"], {"text": text, "audience": audience, "pinned": pinned})["post"]


# ─────────────────────────────────────────────────────────────── the stream

def test_a_site_only_post_is_not_seen_at_another_site(db, wa):
    w = world(db)
    p = post_for(db, w, {"location_ids": [w["pune"].id]})
    assert f"post-{p.id}" in keys(svc.stream(db, w["ravi"]))
    assert f"post-{p.id}" not in keys(svc.stream(db, w["ali"]))
    with pytest.raises(HTTPException) as e:
        svc.open_post(db, w["ali"], p.id)
    assert e.value.status_code == 404
    assert f"post-{p.id}" in keys(svc.stream(db, w["hr"]))                # HR sees every post in their scope
    # site AND department: Assembly at Pune only
    q = post_for(db, w, {"location_ids": [w["pune"].id], "department_ids": [w["asm"].id]})
    assert f"post-{q.id}" in keys(svc.stream(db, w["ravi"]))
    assert f"post-{q.id}" not in keys(svc.stream(db, w["sita"]))          # Paint shop
    assert f"post-{q.id}" not in keys(svc.stream(db, w["ali"]))           # Dubai
    # no site = the default site (Head Office)
    head = db.query(Location).filter_by(is_default=True).one()
    r = post_for(db, w, {"location_ids": [head.id]})
    nobody = make_employee(db, "Nosite")
    assert f"post-{r.id}" in keys(svc.stream(db, nobody))
    with pytest.raises(HTTPException) as e:                                   # an unknown site
        svc.announce(db, w["hr"], {"text": "Hello all", "audience": {"location_ids": [9999]}})
    assert e.value.detail[0]["loc"] == ["body", "audience", "location_ids"]
    with pytest.raises(HTTPException) as e:
        svc.announce(db, w["ravi"], {"text": "Hello all"})
    assert e.value.status_code == 403


def test_pinned_first_then_newest_with_a_cursor(db, wa):
    w = world(db)
    base = datetime(2026, 11, 1, 9)
    posts = []
    for i in range(5):
        p = svc.create_post(db, w["hr"], "announcement", f"Post {i}", None, pinned=(i == 0))
        p.created_at = base + timedelta(hours=i)
        posts.append(p)
    db.commit()
    first = svc.stream(db, w["ravi"], limit=2)
    assert keys(first) == [f"post-{posts[0].id}", f"post-{posts[4].id}"]      # pinned (the oldest) on top, then the newest
    assert first["items"][0]["pinned"] is True and first["next"]
    second = svc.stream(db, w["ravi"], limit=2, cursor=first["next"])
    assert keys(second) == [f"post-{posts[3].id}", f"post-{posts[2].id}"] and second["next"]   # pinned not again
    third = svc.stream(db, w["ravi"], limit=2, cursor=second["next"])
    assert keys(third) == [f"post-{posts[1].id}"] and third["next"] is None
    only_pinned = svc.stream(db, w["ravi"], limit=1)                          # a page of pinned posts only
    assert keys(only_pinned) == [f"post-{posts[0].id}"]
    assert keys(svc.stream(db, w["ravi"], limit=1, cursor=only_pinned["next"])) == [f"post-{posts[4].id}"]
    with pytest.raises(HTTPException):
        svc.stream(db, w["ravi"], cursor="not-a-cursor")


def test_praise_is_merged_in_read_only(db, wa):
    w = world(db)
    p = svc.create_post(db, w["hr"], "announcement", "Canteen opens at 8", None)
    p.created_at = datetime(2026, 11, 2, 9)
    pub = Feedback(from_id=w["ravi"].id, to_id=w["sita"].id, kind="praise", text="Great help on line 3", is_public=True,
                   created_at=datetime(2026, 11, 3, 9))
    private = Feedback(from_id=w["ravi"].id, to_id=w["sita"].id, kind="praise", text="Thanks quietly", is_public=False,
                       created_at=datetime(2026, 11, 4, 9))
    sugg = Feedback(from_id=w["ravi"].id, to_id=w["sita"].id, kind="suggestion", text="Label the bins", is_public=False,
                    created_at=datetime(2026, 11, 5, 9))
    db.add_all([pub, private, sugg])
    db.commit()
    out = svc.stream(db, w["ali"])                                            # another site still sees public praise
    assert keys(out) == [f"praise-{pub.id}", f"post-{p.id}"]
    item = out["items"][0]
    assert item["read_only"] and not item["can_react"] and not item["can_comment"]
    assert item["author"]["name"] == "Ravi" and item["subject"]["name"] == "Sita"
    assert [i["key"] for i in svc.stream(db, w["ali"], kind="praise")["items"]] == [f"praise-{pub.id}"]


# ─────────────────────────────────────────────────────────────── reactions, comments, moderation

def test_one_reaction_of_each_kind_per_person(db, wa):
    w = world(db)
    p = post_for(db, w, None)
    svc.react(db, w["ravi"], p.id, "like")
    out = svc.react(db, w["ravi"], p.id, "like")                              # twice: still one
    assert out["reactions"]["like"] == 1 and out["my_reactions"] == ["like"]
    out = svc.react(db, w["ravi"], p.id, "party")
    assert out["reactions"] == {"like": 1, "clap": 0, "heart": 0, "party": 1}
    assert svc.react(db, w["sita"], p.id, "like")["reactions"]["like"] == 2
    assert svc.unreact(db, w["ravi"], p.id, "like")["my_reactions"] == ["party"]
    with pytest.raises(HTTPException) as e:
        svc.react(db, w["ravi"], p.id, "angry")
    assert e.value.status_code == 422


def test_a_reported_comment_goes_to_hr_who_hides_it_audited(db, wa):
    w = world(db)
    p = post_for(db, w, None)
    c = svc.add_comment(db, w["ravi"], p.id, "This is rude")
    assert db.query(Notification).filter_by(employee_id=w["hr"].id, title="Ravi commented").count() == 1   # the author
    with pytest.raises(HTTPException) as e:
        svc.report_comment(db, w["ravi"], c.id, None)                         # your own: delete it instead
    assert e.value.status_code == 409
    svc.report_comment(db, w["sita"], c.id, "Not nice")
    items = [i for i in svc.inbox_items(db, w["hr"]) if i["kind"] == "feed_report"]
    assert len(items) == 1 and items[0]["id"] == c.id
    assert [a["action"] for a in items[0]["actions"]] == ["hide", "keep"]
    assert items[0]["actions"][0]["path"] == f"/api/feed/comments/{c.id}/hide"
    assert svc.inbox_items(db, w["sita"]) == []                               # only HR
    with pytest.raises(HTTPException):
        svc.set_comment_hidden(db, w["sita"], c.id, True)
    svc.set_comment_hidden(db, w["hr"], c.id, True)
    assert [i for i in svc.inbox_items(db, w["hr"]) if i["kind"] == "feed_report"] == []
    assert db.query(AuditLog).filter_by(action="feed_comment_hidden").count() == 1
    assert svc.open_post(db, w["sita"], p.id)["comments"] == []               # gone for everyone else
    hr_view = svc.open_post(db, w["hr"], p.id)["comments"]
    assert hr_view[0]["hidden"] is True                                       # HR sees it, marked
    # another one: HR keeps it, the report is closed (audited too)
    c2 = svc.add_comment(db, w["ravi"], p.id, "Well done team")
    svc.report_comment(db, w["ali"], c2.id, None)
    svc.keep_comment(db, w["hr"], c2.id)
    assert db.get(FeedComment, c2.id).reported is False and not db.get(FeedComment, c2.id).hidden
    assert db.query(AuditLog).filter_by(action="feed_comment_report_dismissed").count() == 1
    # HR hides a whole post (audited): nobody else sees it
    svc.set_post_hidden(db, w["hr"], p.id, True, "Out of date")
    assert f"post-{p.id}" not in keys(svc.stream(db, w["ravi"]))
    assert svc.stream(db, w["hr"])["items"][0]["hidden"] is True
    assert db.query(AuditLog).filter_by(action="feed_post_hidden").count() == 1
    with pytest.raises(HTTPException):
        svc.add_comment(db, w["hr"], p.id, "Still here")                       # no comments on a hidden post


def test_the_author_deletes_their_own_comment(db, wa):
    w = world(db)
    p = post_for(db, w, None)
    c = svc.add_comment(db, w["ravi"], p.id, "Happy to help")
    with pytest.raises(HTTPException) as e:
        svc.delete_comment(db, w["sita"], c.id)
    assert e.value.status_code == 403
    with pytest.raises(HTTPException):
        svc.add_comment(db, w["ravi"], p.id, "   ")                          # empty
    svc.delete_comment(db, w["ravi"], c.id)
    assert db.get(FeedComment, c.id) is None


# ─────────────────────────────────────────────────────────────── announcements

def test_read_count(db, wa):
    w = world(db)
    p = post_for(db, w, {"location_ids": [w["pune"].id], "department_ids": [w["asm"].id]})   # Boss and Ravi
    view = lambda: next(i for i in svc.stream(db, w["hr"])["items"] if i["key"] == f"post-{p.id}")   # noqa: E731
    assert view()["reads"] == {"read": 0, "total": 2}                         # HR (head office) is not in it
    svc.stream(db, w["ravi"])
    svc.stream(db, w["ravi"])                                                  # twice: one read
    svc.stream(db, w["sita"])                                                  # not in the audience: not counted
    assert view()["reads"] == {"read": 1, "total": 2}
    svc.open_post(db, w["boss"], p.id)                                         # opened = read
    assert view()["reads"] == {"read": 2, "total": 2}
    assert db.query(PostRead).count() == 2
    assert svc.readers(db, w["hr"], p.id)["not_read"] == []
    assert svc.stream(db, w["ravi"])["items"][0]["reads"] is None              # only HR sees the count


def test_whatsapp_only_when_hr_ticks_it_and_always_in_the_app(db, wa):
    w = world(db)
    out = svc.announce(db, w["hr"], {"title": "Diwali", "text": "Plant closed on Friday", "audience": {"location_ids": [w["pune"].id]}})
    assert wa == [] and out["reached"] == 4                                    # boss, other, ravi, sita
    assert db.query(Notification).filter_by(title="Announcement: Diwali").count() == 4
    assert db.query(Notification).filter_by(employee_id=w["ali"].id).count() == 0
    out = svc.announce(db, w["hr"], {"text": "Bus at 7", "audience": {"location_ids": [w["pune"].id]}, "whatsapp": True})
    assert sorted(i for i, _, _ in wa) == sorted(e.id for e in (w["boss"], w["other"], w["ravi"], w["sita"]))
    assert {ev for _, ev, _ in wa} == {"hr_message"} and wa[0][2] == "Bus at 7"
    assert out["post"].whatsapp is True and db.query(AuditLog).filter_by(action="feed_announcement_posted").count() == 2


def test_the_photo_is_checked_by_its_content(db, wa):
    w = world(db)
    with pytest.raises(HTTPException) as e:
        svc.announce(db, w["hr"], {"text": "See the photo"}, ("x.jpg", b"not really a photo"))
    assert e.value.status_code == 415
    with pytest.raises(HTTPException) as e:
        svc.announce(db, w["hr"], {"text": "See the photo"}, ("big.jpg", b"\xff\xd8" + b"0" * (8 * 1024 * 1024)))
    assert e.value.status_code == 413
    p = svc.announce(db, w["hr"], {"text": "See the photo"}, ("line3.jpg", JPG))["post"]
    assert p.image_type == "image/jpeg" and os.path.exists(svc.image_path(p))
    assert svc.open_post(db, w["ravi"], p.id)["image"]["url"] == f"/api/feed/posts/{p.id}/image"


def test_create_post_contract_for_surveys(db):
    w = world(db)
    p = svc.create_post(db, None, "survey_result", "Pulse survey: 82% feel safe at work", None, {"survey_id": 7})
    assert isinstance(p, FeedPost) and p.id and p.author_id is None and p.audience is None and not p.pinned
    view = svc.stream(db, w["ali"])["items"][0]
    assert view["kind"] == "survey_result" and view["ref"] == {"survey_id": 7} and view["author"] is None
    q = svc.create_post(db, w["hr"], "survey_result", "Pune results", {"location_ids": [w["pune"].id]}, pinned=True)
    assert q.pinned and q.audience == {"location_ids": [w["pune"].id]}
    with pytest.raises(HTTPException):
        svc.create_post(db, None, "gossip", "x")


# ─────────────────────────────────────────────────────────────── celebrations

def test_birthday_day_and_month_only_never_the_year_and_once(db):
    w = world(db)
    ravi = w["ravi"]
    ravi.date_of_birth = date(1990, 11, 16)
    db.commit()
    out = svc.run_daily(db, TODAY)
    assert out["birthdays"] == 1
    p = db.query(FeedPost).filter_by(kind="birthday").one()
    assert p.subject_id == ravi.id and p.audience == {"location_ids": [w["pune"].id], "department_ids": [w["asm"].id]}
    views = svc.stream(db, w["boss"])
    dump = json.dumps(views) + p.text + json.dumps(p.ref)
    assert "1990" not in dump and "36" not in p.text                         # never the year, never the age
    assert "Happy birthday" in p.text
    assert f"post-{p.id}" not in keys(svc.stream(db, w["sita"]))              # another department
    assert db.query(Notification).filter_by(employee_id=ravi.id, title="Happy birthday, Ravi! 🎂").count() == 1
    assert svc.run_daily(db, TODAY)["birthdays"] == 0                         # posted once
    svc.save_settings(db, ravi, {"show_birthday": False})
    assert svc.run_daily(db, date(2027, 11, 16))["birthdays"] == 0            # switched off
    assert db.query(AuditLog).filter_by(action="feed_celebrations_changed").count() == 1
    assert svc.my_settings(ravi) == {"show_birthday": False, "show_work_anniversary": True,
                                     "has_date_of_birth": True, "has_join_date": False}


def test_leap_day_birthdays_and_anniversary_years():
    assert svc.same_day(date(2000, 2, 29), date(2027, 2, 28))
    assert not svc.same_day(date(2000, 2, 29), date(2028, 2, 28))             # 2028 has its own 29 Feb
    assert svc.same_day(date(2000, 2, 29), date(2028, 2, 29))
    assert svc.years_on(date(2021, 11, 16), TODAY) == 5
    assert svc.years_on(TODAY, TODAY) == 0 and svc.years_on(date(2021, 11, 15), TODAY) == 0


def test_work_anniversary_and_the_welcome(db):
    w = world(db)
    w["ravi"].join_date = datetime(2021, 11, 16)
    w["sita"].join_date = datetime(2025, 11, 16)
    w["boss"].join_date = datetime(2020, 11, 16)
    w["boss"].show_work_anniversary = False
    new = make_employee(db, "Neha")
    new.join_date, new.designation, new.location_id = datetime.combine(TODAY, time.min), "Welder", w["pune"].id
    new.department_id, new.department = w["asm"].id, "Assembly"
    db.commit()
    out = svc.run_daily(db, TODAY)
    assert out["anniversaries"] == 2 and out["welcomes"] == 1
    texts = {p.subject_id: p for p in db.query(FeedPost).filter_by(kind="anniversary")}
    assert "5 years" in texts[w["ravi"].id].text and texts[w["ravi"].id].ref["years"] == 5
    assert "1 year " in texts[w["sita"].id].text and w["boss"].id not in texts
    welcome = db.query(FeedPost).filter_by(kind="welcome").one()
    assert welcome.subject_id == new.id
    assert all(x in welcome.text for x in ("Neha", "Welder", "Assembly", "Pune Plant"))
    assert db.query(FeedPost).filter_by(kind="anniversary", subject_id=new.id).count() == 0
    assert svc.run_daily(db, TODAY) == {"birthdays": 0, "anniversaries": 0, "welcomes": 0, "reminders": 0}


def test_the_manager_is_reminded_the_day_before(db):
    w = world(db)
    w["ravi"].date_of_birth = date(1995, 11, 17)
    w["sita"].join_date = datetime(2023, 11, 17)
    w["ali"].date_of_birth = date(1995, 11, 17)
    w["ali"].show_birthday = False
    db.commit()
    assert svc.run_daily(db, TODAY)["reminders"] == 2
    titles = {n.title for n in db.query(Notification).filter_by(employee_id=w["boss"].id)}
    assert "Tomorrow: Ravi's birthday" in titles and "Tomorrow: Sita's work anniversary" in titles
    assert not any("Ali" in t for t in titles)                                # switched off
    assert svc.run_daily(db, TODAY)["reminders"] == 0                         # once
    assert db.query(FeedPost).count() == 0                                    # nothing posted a day early


def test_inactive_people_are_never_celebrated(db):
    w = world(db)
    w["ravi"].date_of_birth = date(1990, 11, 16)
    w["ravi"].join_date = datetime(2020, 11, 16)
    w["ravi"].is_active = False
    w["sita"].date_of_birth = date(1990, 11, 17)
    w["sita"].is_active = False
    db.commit()
    assert svc.run_daily(db, TODAY) == {"birthdays": 0, "anniversaries": 0, "welcomes": 0, "reminders": 0}


def test_the_site_local_date_is_used(db, monkeypatch):
    from zoneinfo import ZoneInfo

    from app.services import location_service
    w = world(db)
    w["ravi"].date_of_birth = date(1990, 11, 16)                               # Pune (UTC+5:30)
    w["ali"].date_of_birth = date(1990, 11, 16)                                # Dubai (UTC+4)
    db.commit()
    # 19:00 UTC on 15 Nov: 00:30 on the 16th in Pune, still 23:00 on the 15th in Dubai
    monkeypatch.setattr(location_service, "utc_now", lambda: datetime(2026, 11, 15, 19, 0, tzinfo=ZoneInfo("UTC")))
    assert svc.run_daily(db)["birthdays"] == 1
    assert db.query(FeedPost).filter_by(kind="birthday").one().subject_id == w["ravi"].id
    # 21:00 UTC: 01:00 on the 16th in Dubai too
    monkeypatch.setattr(location_service, "utc_now", lambda: datetime(2026, 11, 15, 21, 0, tzinfo=ZoneInfo("UTC")))
    assert svc.run_daily(db)["birthdays"] == 1
    assert {p.subject_id for p in db.query(FeedPost).filter_by(kind="birthday")} == {w["ravi"].id, w["ali"].id}


# ─────────────────────────────────────────────────────────────── awards

def test_awards_manager_nominates_hr_picks_post_and_certificate(db):
    w = world(db)
    with pytest.raises(HTTPException) as e:
        svc.create_award(db, w["boss"], {"location_id": w["pune"].id, "period": "2026-11"})
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        svc.create_award(db, w["hr"], {"location_id": w["pune"].id, "period": "Nov"})
    assert e.value.detail[0]["loc"][-1] == "period"
    a = svc.create_award(db, w["hr"], {"location_id": w["pune"].id, "period": "2026-11"})
    assert a.name == "Employee of the month" and a.status == "open"
    assert db.query(Notification).filter_by(employee_id=w["boss"].id, title="Nominate for Employee of the month").count() == 1
    assert db.query(Notification).filter_by(employee_id=w["other"].id).count() == 0   # nobody of theirs to nominate
    items = [i for i in svc.inbox_items(db, w["boss"]) if i["kind"] == "award_nomination"]
    assert len(items) == 1 and items[0]["actions"] == [] and items[0]["subtitle"] == "Pune Plant · November 2026"
    with pytest.raises(HTTPException) as e:
        svc.nominate(db, w["other"], a.id, w["ravi"].id, "Fixed the press in record time")   # not Ravi's manager
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        svc.nominate(db, w["boss"], a.id, w["ali"].id, "Always on time, every shift")        # works in Dubai
    assert e.value.detail[0]["loc"][-1] == "nominee_id"
    with pytest.raises(HTTPException) as e:
        svc.nominate(db, w["boss"], a.id, w["ravi"].id, "Good")                               # say why
    assert e.value.detail[0]["loc"][-1] == "reason"
    svc.nominate(db, w["boss"], a.id, w["ravi"].id, "Fixed the press in record time")
    with pytest.raises(HTTPException) as e:
        svc.nominate(db, w["boss"], a.id, w["ravi"].id, "Fixed the press in record time")
    assert e.value.status_code == 409
    assert [i for i in svc.inbox_items(db, w["boss"]) if i["kind"] == "award_nomination"] == []   # done
    assert [e["name"] for e in [svc._emp(x) for x in svc.eligible(db, w["boss"], a)]] == ["Ravi", "Sita"]
    assert svc.award_view(db, a, w["boss"])["nominations"][0]["reason"] == "Fixed the press in record time"
    assert svc.award_view(db, a, w["sita"])["nominations"] == []               # not theirs to see
    with pytest.raises(HTTPException) as e:
        svc.pick_winner(db, w["hr"], a.id, w["sita"].id)                       # not nominated
    assert e.value.detail[0]["loc"][-1] == "nominee_id"
    with pytest.raises(HTTPException):
        svc.pick_winner(db, w["boss"], a.id, w["ravi"].id)                     # HR picks
    svc.pick_winner(db, w["hr"], a.id, w["ravi"].id)
    a = db.get(Award, a.id)
    assert a.status == "decided" and a.winner_id == w["ravi"].id and a.citation == "Fixed the press in record time"
    post = db.get(FeedPost, a.post_id)
    assert post.kind == "award" and post.audience == {"location_ids": [w["pune"].id]} and "November 2026" in post.text
    assert f"post-{post.id}" in keys(svc.stream(db, w["sita"])) and f"post-{post.id}" not in keys(svc.stream(db, w["ali"]))
    doc = db.get(Document, a.document_id)
    assert doc.document_type == "award_certificate" and doc.status == "published" and doc.employee_id == w["ravi"].id
    assert doc.signed_by == w["hr"].id and "Employee of the month" in doc.html_content
    with pytest.raises(HTTPException):
        svc.nominate(db, w["boss"], a.id, w["sita"].id, "Kept the paint line clean")   # closed
    # December: a second certificate; November's stays published
    b = svc.create_award(db, w["hr"], {"location_id": w["pune"].id, "period": "2026-12"})
    svc.nominate(db, w["boss"], b.id, w["ravi"].id, "Trained three new joiners")
    svc.pick_winner(db, w["hr"], b.id, w["ravi"].id, "Trained three new joiners well")
    assert db.get(Document, a.document_id).status == "published"
    assert db.query(AwardNomination).count() == 2


# ─────────────────────────────────────────────────────────────── the date of birth

def _migration():
    path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "alembic", "versions", "e0f2a4b6c8d9_feed_celebrations.py")
    spec = importlib.util.spec_from_file_location("feed_migration", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_date_of_birth_backfill_from_pre_boarding(db):
    from app.models.candidate import Candidate
    from app.models.preboarding import Preboarding
    m = _migration()
    assert m.revision == "e0f2a4b6c8d9" and m.down_revision == "d8e0f2a4b6c7"
    assert m.dob_of({"personal": {"dob": "1990-05-14"}}) == "1990-05-14"
    assert m.dob_of(json.dumps({"personal": {"dob": "1990-05-14T00:00:00"}})) == "1990-05-14"
    assert m.dob_of({"personal": {}}) is None and m.dob_of({"personal": {"dob": "14/05/1990"}}) is None
    assert m.dob_of({"personal": {"dob": "2999-01-01"}}) is None and m.dob_of(None) is None
    w = world(db)
    w["sita"].date_of_birth = date(1988, 1, 2)                                 # HR typed it: kept
    db.commit()
    for e, dob in ((w["ravi"], "1990-05-14"), (w["sita"], "1991-03-03"), (w["ali"], None)):
        c = Candidate(name=e.name, phone="+919800000001", location_id=w["pune"].id, designation="Fitter",
                      joining_date=TODAY, employee_id=e.id, status="joined")
        db.add(c)
        db.flush()
        db.add(Preboarding(candidate_id=c.id, sections={}, data={"personal": {"dob": dob} if dob else {}}))
    db.commit()
    assert m.backfill(db.connection()) == 1
    db.commit()
    db.expire_all()
    assert db.get(Employee, w["ravi"].id).date_of_birth == date(1990, 5, 14)
    assert db.get(Employee, w["sita"].id).date_of_birth == date(1988, 1, 2)
    assert db.get(Employee, w["ali"].id).date_of_birth is None


def test_the_hire_copies_the_date_of_birth(db, monkeypatch):
    from app.models.preboarding import Preboarding
    from app.services import hiring
    from test_hiring import no_face
    from test_hiring import setup as hire_setup
    hr, boss, ent, loc, c = hire_setup(db)
    pb = db.query(Preboarding).filter_by(candidate_id=c.id).one()
    pb.data = {**pb.data, "personal": {**pb.data["personal"], "dob": "1999-08-21"}}
    db.commit()
    no_face(monkeypatch)
    emp = db.get(Employee, hiring.hire(db, c.id, hr)["employee_id"])
    assert emp.date_of_birth == date(1999, 8, 21) and emp.show_birthday is True


def test_hr_edits_the_date_of_birth(db):
    from app.routers import employees
    from app.schemas.employee import EmployeeUpdate
    w = world(db)
    out = employees.update_employee(w["ravi"].id, EmployeeUpdate(date_of_birth=date(1992, 4, 1)), db, w["hr"], None)
    assert out["date_of_birth"] == date(1992, 4, 1) and out["show_birthday"] is True
    employees.update_employee(w["ravi"].id, EmployeeUpdate(date_of_birth=date(1970, 1, 1)), db, w["ravi"], None)
    assert db.get(Employee, w["ravi"].id).date_of_birth == date(1992, 4, 1)   # the person can't change it
    with pytest.raises(ValidationError):
        EmployeeUpdate(date_of_birth=date.today() + timedelta(days=1))
    with pytest.raises(ValidationError):
        EmployeeUpdate(date_of_birth=date.today() - timedelta(days=365))


# ─────────────────────────────────────────────────────────────── the routes (signatures, multipart, the Inbox paths)

def test_the_routes(db, wa):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import feed as feed_router
    w = world(db)
    who = {"user": w["hr"]}
    api = FastAPI()
    api.include_router(feed_router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    c = TestClient(api)
    r = c.post("/api/feed/announcements", data={"title": "Safety week", "text": "Helmets on, always",
                                                "audience": json.dumps({"location_ids": [w["pune"].id]}),
                                                "pinned": "true", "whatsapp": "false"},
               files={"image": ("helmet.jpg", JPG, "image/jpeg")})
    assert r.status_code == 201, r.text
    post = r.json()
    assert post["pinned"] and post["reached"] == 4 and post["reads"] == {"read": 0, "total": 4} and post["image"]
    r = c.post("/api/feed/announcements", data={"text": "x"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "text"]
    assert c.get("/api/feed/meta").json()["locations"]
    who["user"] = w["ravi"]
    assert c.post("/api/feed/announcements", data={"text": "Not HR"}).status_code == 403
    feed = c.get("/api/feed").json()
    assert feed["items"][0]["id"] == post["id"] and feed["next"] is None
    assert c.get(f"/api/feed/posts/{post['id']}/image").content == JPG
    assert c.post(f"/api/feed/posts/{post['id']}/reactions", json={"kind": "clap"}).json()["reactions"]["clap"] == 1
    assert c.delete(f"/api/feed/posts/{post['id']}/reactions/clap").json()["reactions"]["clap"] == 0
    com = c.post(f"/api/feed/posts/{post['id']}/comments", json={"text": "Noted"}).json()
    assert com["mine"] and com["can_delete"]
    who["user"] = w["sita"]
    assert c.post(f"/api/feed/comments/{com['id']}/report").status_code == 200          # no body is fine
    assert c.put("/api/feed/me/settings", json={"show_work_anniversary": False}).json()["show_work_anniversary"] is False
    assert c.get("/api/feed/me/settings").json()["show_birthday"] is True
    who["user"] = w["hr"]
    item = next(i for i in svc.inbox_items(db, w["hr"]) if i["kind"] == "feed_report")
    a = item["actions"][0]
    assert c.request(a["method"], a["path"], json={}).json()["hidden"] is True
    assert c.get(f"/api/feed/posts/{post['id']}/reads").json()["read"] == 1             # Ravi saw it
    assert c.post(f"/api/feed/posts/{post['id']}/unpin").json()["pinned"] is False
    aw = c.post("/api/awards", json={"location_id": w["pune"].id, "period": "2026-11"}).json()
    who["user"] = w["boss"]
    assert [e["name"] for e in c.get(f"/api/awards/{aw['id']}/eligible").json()] == ["Ravi", "Sita"]
    r = c.post(f"/api/awards/{aw['id']}/nominations", json={"nominee_id": w["sita"].id, "reason": "Kept the paint line spotless"})
    assert r.status_code == 201 and r.json()["nominations"][0]["nominee"]["name"] == "Sita"
    assert [x["id"] for x in c.get("/api/awards").json()] == [aw["id"]]
    who["user"] = w["hr"]
    done = c.post(f"/api/awards/{aw['id']}/winner", json={"nominee_id": w["sita"].id}).json()
    assert done["status"] == "decided" and done["winner"]["name"] == "Sita" and done["document_id"]
    who["user"] = w["ravi"]
    assert c.get("/api/awards").json()[0]["winner"]["name"] == "Sita"                     # the site sees the winner
