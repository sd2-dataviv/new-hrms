"""Roadmap 38 C-D: statutory presets (India, UAE, Saudi), eligibility checks with HR's logged override, the event
date, the shorter entitlement, holidays inside a leave, the team calendar's hidden types and WhatsApp naming HR's
types in the person's language. On test_timesheets' fixtures (clock at 18 Nov 2026; Boss manages Alice).

    pytest tests/test_leave_presets_38cd.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.mcp.titles import TITLES
from app.models.audit_log import AuditLog
from app.models.holiday import Holiday
from app.models.leave import LeaveRequest
from app.models.org import LegalEntity
from app.routers import leave_types as LT
from app.routers import leaves as L
from app.schemas.leave import DecisionIn, LeaveRequestCreate
from app.services import leave_eligibility, leave_policy, leave_presets, leave_types
from app.services import wa_selfservice as wa
from test_timesheets import admin, alice, bob, boss, clock, db, emp, no_llm  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

MON = date(2026, 12, 14)                 # a Monday ahead of the pinned clock (18 Nov 2026)
PACK = {"IN": "india", "AE": "uae", "SA": "ksa", "JM": "jamaica"}


def entity(db, country, name=None, default=True):
    e = LegalEntity(name=name or f"ABC {country}", country=country, currency="INR", timezone="Asia/Kolkata",
                    weekend_days=[6], payroll_pack=PACK[country], registration={}, rules={}, is_default=default)
    db.add(e)
    db.commit()
    return e


def preset(db, admin, key, ent):
    return LT.add_preset(key, request=None, payload=LT.PresetIn(entity_id=ent.id), db=db, current_user=admin)


def ask(db, who, kind, start=MON, end=None, by=None, **kw):
    if by is not None:
        kw["employee_id"] = who.id
    return L.request_leave(LeaveRequestCreate(leave_type=kind, start_date=start, end_date=end or start, **kw),
                           request=None, db=db, current_user=by or who)


def approve(db, req, by, note=None):
    return L.approve_leave(req.id, request=None, payload=DecisionIn(note=note), db=db, current_user=by)


def problems(err) -> dict:
    return {".".join(e["loc"][1:]): e["msg"] for e in err.value.detail}


def overrides(db):
    return [a.details for a in db.query(AuditLog).filter_by(action="leave_eligibility_override").order_by(AuditLog.id)]


# ── The presets ──────────────────────────────────────────────────────────────

def test_each_preset_has_its_statutory_rules(db):
    got = {p["key"]: p for p in leave_presets.listing(db)["presets"]}
    assert set(got) == {"maternity_in", "paternity_in", "bereave_in", "maternity_ae", "paternity_ae",
                        "bereave_spouse_ae", "bereave_family_ae", "maternity_sa", "paternity_sa", "bereave_sa",
                        "marriage_sa", "hajj_sa", "maternity_jm"}
    rule = lambda k, *f: tuple(got[k].get(x) for x in f)  # noqa: E731
    assert rule("maternity_in", "days", "day_basis", "gender", "event", "worked_days_12m", "reduced_days") == \
           (182, "calendar", "female", "delivery", 80, 84)
    assert rule("maternity_ae", "days", "day_basis", "pay", "pay_tiers") == (60, "calendar", "half", [{"days": 45, "share": 1}])
    assert rule("maternity_sa", "days", "day_basis", "gender") == (84, "calendar", "female")
    assert [got[k]["days"] for k in ("paternity_in", "paternity_ae", "paternity_sa")] == [5, 5, 3]
    assert all(got[k]["gender"] == "male" and got[k]["event"] == "birth" for k in ("paternity_in", "paternity_ae", "paternity_sa"))
    assert [got[k]["days"] for k in ("bereave_in", "bereave_spouse_ae", "bereave_family_ae", "bereave_sa")] == [3, 5, 3, 5]
    assert rule("marriage_sa", "days", "event") == (5, "marriage")
    assert rule("hajj_sa", "days", "times_per_service", "min_service_days", "needs_hr") == (15, 1, 730, True)
    assert rule("maternity_jm", "days", "pay", "pay_tiers", "min_service_days") == \
           (84, "unpaid", [{"days": 56, "share": 1}], 364)                 # §79: 12 weeks, 8 paid
    for p in got.values():
        assert p["note"] and len(p["names"]) == 10 and p["over_balance"] == "refuse" and p["added"] == []


@pytest.mark.parametrize("key", [p["key"] for p in leave_presets.PRESETS])
def test_each_preset_adds_for_a_company_of_its_country(db, admin, key):
    p = leave_presets.BY_KEY[key]
    ent = entity(db, p["country"])
    out = preset(db, admin, key, ent)
    assert (out["code"], out["preset"], out["advisor"], out["entity_id"]) == (key, key, True, ent.id)
    assert out["names"] == p["names"] and out["kind"] == "per_event" and out["days"] == p["rules"]["days"]
    assert leave_types.get(db, key).active


def test_a_preset_once_per_company_and_only_in_its_country(db, admin):
    dubai, abu = entity(db, "AE", "Dubai FZE"), entity(db, "AE", "Abu Dhabi LLC", default=False)
    india = entity(db, "IN", "Pune Pvt Ltd", default=False)
    preset(db, admin, "maternity_ae", dubai)
    with pytest.raises(HTTPException) as err:
        preset(db, admin, "maternity_ae", dubai)
    assert err.value.status_code == 409
    with pytest.raises(HTTPException) as err:
        preset(db, admin, "maternity_ae", india)
    assert err.value.status_code == 422 and "IN" in problems(err)["entity_id"]
    assert preset(db, admin, "maternity_ae", abu)["code"] == "maternity_ae_2"
    with pytest.raises(HTTPException) as err:
        preset(db, admin, "nope", dubai)
    assert err.value.status_code == 404
    added = {p["key"]: p["added"] for p in LT.presets(db=db, _=admin)["presets"]}["maternity_ae"]
    assert {(a["entity_id"], a["code"]) for a in added} == {(dubai.id, "maternity_ae"), (abu.id, "maternity_ae_2")}
    assert any(t["advisor"] for t in leave_types.hr_list(db, admin)["types"])


def test_the_rules_hr_sets_by_hand_are_checked(db, admin):
    base = {"code": "family", "names": {"en": "Family Leave"}, "kind": "per_event", "days": 5}
    for extra, field in (({"reduced_days": 5}, "reduced_days"), ({"min_service_days": 0}, "min_service_days"),
                         ({"times_per_service": 21}, "times_per_service"), ({"worked_days_12m": 400}, "worked_days_12m"),
                         ({"gender": "other"}, "gender"), ({"event": "party"}, "event"), ({"holidays": "maybe"}, "holidays")):
        with pytest.raises(HTTPException) as err:
            leave_types.save(db, admin, {**base, **extra})
        assert field in problems(err), extra
    with pytest.raises(HTTPException) as err:
        leave_types.save(db, admin, {**base, "kind": "yearly", "reduced_days": 2})
    assert "per-event" in problems(err)["reduced_days"]
    lt = leave_types.save(db, admin, {**base, "reduced_days": 3, "gender": "female", "event": "adoption", "holidays": "skipped"})
    assert (lt.reduced_days, lt.gender, lt.event, lt.holidays, lt.skips_holidays, lt.preset) == \
           (3, "female", "adoption", "skipped", True, None)
    with pytest.raises(HTTPException):
        leave_types.save(db, admin, {"gender": "female"}, "casual")      # a built-in keeps its rules


# ── The event date ───────────────────────────────────────────────────────────

def test_uae_maternity_needs_the_delivery_date_in_its_window(db, admin, alice):
    preset(db, admin, "maternity_ae", entity(db, "AE"))
    alice.gender = "female"
    db.commit()
    end = MON + timedelta(days=59)
    with pytest.raises(HTTPException) as err:
        ask(db, alice, "maternity_ae", MON, end)
    assert "Delivery Date" in problems(err)["event_date"] or "delivery" in problems(err)["event_date"].lower()
    with pytest.raises(HTTPException) as err:
        ask(db, alice, "maternity_ae", MON, end, event_date=MON + timedelta(days=120))
    assert "starts from" in problems(err)["start_date"]
    with pytest.raises(HTTPException) as err:
        ask(db, alice, "maternity_ae", MON, end + timedelta(days=1), event_date=MON + timedelta(days=14))
    assert err.value.status_code == 400 and "up to 60" in err.value.detail
    req = ask(db, alice, "maternity_ae", MON, end, event_date=MON + timedelta(days=14))
    assert (req.days_requested, req.event_date, req.is_lop, req.eligibility) == (60, MON + timedelta(days=14), False, None)
    assert leave_types.get(db, "maternity_ae").pay_tiers == ((45.0, 1.0),)
    assert leave_policy.needs_hr(req, db)                         # the preset sends it to HR after the manager


def test_a_type_without_an_event_ignores_the_date(db, alice):
    req = ask(db, alice, "casual", event_date=MON)
    assert req.event_date is None and req.eligibility is None


# ── Gender: a warning; HR approves or files past it with a reason, logged ──────

def test_gender_warns_and_hr_approves_with_a_logged_reason(db, admin, boss, alice):
    preset(db, admin, "maternity_ae", entity(db, "AE"))
    alice.gender = "male"
    db.commit()
    hints = {t["code"]: t["eligibility"] for t in LT.list_types(employee_id=None, every=False, db=db, current_user=alice)}
    assert [(h["check"], h["warning"], h["need"]) for h in hints["maternity_ae"]] == [("gender", True, "female")]
    req = ask(db, alice, "maternity_ae", MON, MON + timedelta(days=9), event_date=MON)
    assert [w["check"] for w in req.eligibility["warnings"]] == ["gender"] and "override" not in req.eligibility
    assert leave_policy.needs_hr(req, db)
    approve(db, req, boss)
    assert req.status == "pending_hr"
    with pytest.raises(HTTPException) as err:
        approve(db, req, admin)
    assert "approve it anyway" in problems(err)["note"]
    db.refresh(req)
    assert req.status == "pending_hr"
    approve(db, req, admin, note="Profile gender is wrong; checked")
    assert req.status == "approved" and req.eligibility["override"]["checks"] == ["gender"]
    assert leave_eligibility.open_warnings(req) == []
    log = overrides(db)[-1]
    assert (log["when"], log["leave_id"], log["reason"], log["by"]) == ("approved", req.id, "Profile gender is wrong; checked", admin.id)


def test_hr_filing_past_the_gender_warning_needs_a_reason(db, admin, alice):
    preset(db, admin, "paternity_ae", entity(db, "AE"))
    alice.gender = "female"
    db.commit()
    with pytest.raises(HTTPException) as err:
        ask(db, alice, "paternity_ae", event_date=MON, by=admin)
    assert "give the reason" in problems(err)["override_reason"]
    with pytest.raises(HTTPException) as err:
        ask(db, alice, "paternity_ae", event_date=MON, override_reason="Partner")      # not HR: no override
    assert "Only HR" in problems(err)["override_reason"]
    req = ask(db, alice, "paternity_ae", event_date=MON, by=admin, override_reason="Same-sex couple, policy 4.2")
    assert req.eligibility["override"]["reason"] == "Same-sex couple, policy 4.2"
    assert not leave_policy.needs_hr(req, db)
    assert overrides(db)[-1]["when"] == "filed" and overrides(db)[-1]["checks"] == ["gender"]


def test_no_gender_on_the_profile_is_no_warning(db, admin, alice):
    preset(db, admin, "maternity_sa", entity(db, "SA"))
    req = ask(db, alice, "maternity_sa", MON, MON + timedelta(days=4), event_date=MON + timedelta(days=3))
    assert req.eligibility is None


# ── Service, times in service (Hajj once), days worked ───────────────────────

def test_hajj_needs_two_years_and_is_once_in_service(db, admin, bob):
    preset(db, admin, "hajj_sa", entity(db, "SA"))
    bob.join_date = datetime(2025, 6, 1)
    db.commit()
    with pytest.raises(HTTPException) as err:
        ask(db, bob, "hajj_sa", MON, MON + timedelta(days=14))
    assert "2 years" in problems(err)["start_date"]
    hint = {t["code"]: t["eligibility"] for t in LT.list_types(employee_id=None, every=False, db=db, current_user=bob)}
    assert [(h["check"], h["warning"], h["need"]) for h in hint["hajj_sa"]] == [("service", False, 730)]
    bob.join_date = datetime(2023, 1, 1)
    db.commit()
    first = ask(db, bob, "hajj_sa", MON, MON + timedelta(days=14))
    assert first.days_requested == 15 and first.eligibility is None
    approve(db, first, admin)
    assert first.status == "approved"
    later = date(2027, 6, 7)
    with pytest.raises(HTTPException) as err:
        ask(db, bob, "hajj_sa", later, later + timedelta(days=9))
    assert "once in service" in problems(err)["leave_type"]
    hint = {t["code"]: t["eligibility"] for t in LT.list_types(employee_id=None, every=False, db=db, current_user=bob)}
    assert [h["check"] for h in hint["hajj_sa"]] == ["times"]
    with pytest.raises(HTTPException) as err:                    # HR without a reason: told how to go past it
        ask(db, bob, "hajj_sa", later, later + timedelta(days=9), by=admin)
    assert "override_reason" in problems(err) and "leave_type" in problems(err)
    req = ask(db, bob, "hajj_sa", later, later + timedelta(days=9), by=admin, override_reason="Royal decree exception")
    assert req.eligibility["override"]["checks"] == ["times"] and overrides(db)[-1]["when"] == "filed"


def test_a_cancelled_hajj_does_not_count(db, admin, bob):
    preset(db, admin, "hajj_sa", entity(db, "SA"))
    bob.join_date = datetime(2023, 1, 1)
    db.commit()
    first = ask(db, bob, "hajj_sa", MON, MON + timedelta(days=14))
    L.cancel_leave(first.id, request=None, payload=DecisionIn(), db=db, current_user=bob)
    assert ask(db, bob, "hajj_sa", date(2027, 6, 7), date(2027, 6, 16)).status == "pending"


def test_india_maternity_needs_80_days_worked_and_has_the_shorter_entitlement(db, admin, alice):
    from app.models.attendance import AttendanceLog
    preset(db, admin, "maternity_in", entity(db, "IN"))
    alice.gender = "female"
    db.commit()
    birth = MON + timedelta(days=30)
    with pytest.raises(HTTPException) as err:
        ask(db, alice, "maternity_in", MON, MON + timedelta(days=83), event_date=birth)
    assert "80 days worked" in problems(err)["leave_type"]
    for i in range(80):
        d = date(2026, 11, 17) - timedelta(days=i)
        db.add(AttendanceLog(employee_id=alice.id, date=d, login_time=datetime.combine(d, datetime.min.time()).replace(hour=10),
                             active_minutes=0, idle_minutes=0))
    db.commit()
    assert leave_eligibility.worked_days(db, alice.id, birth) == 80
    with pytest.raises(HTTPException) as err:                    # the third child: 12 weeks
        ask(db, alice, "maternity_in", MON, MON + timedelta(days=84), event_date=birth, reduced_reason="third_child")
    assert err.value.status_code == 400 and "up to 84" in err.value.detail
    req = ask(db, alice, "maternity_in", MON, MON + timedelta(days=83), event_date=birth, reduced_reason="third_child")
    assert (req.days_requested, req.reduced_reason) == (84, "third_child")


def test_a_shorter_entitlement_only_where_the_type_has_one(db, alice):
    with pytest.raises(HTTPException) as err:
        ask(db, alice, "casual", reduced_reason="adoption")
    assert "no shorter entitlement" in problems(err)["reduced_reason"]


# ── Holidays inside a leave ──────────────────────────────────────────────────

def test_holidays_inside_follow_the_type(db, admin, alice):
    db.add(Holiday(name="Founders' Day", date=MON + timedelta(days=2)))
    db.commit()
    leave_types.save(db, admin, {"code": "family", "names": {"en": "Family Leave"}, "kind": "per_event", "days": 5,
                                 "holidays": "skipped"})
    leave_types.save(db, admin, {"code": "study", "names": {"en": "Study Leave"}, "kind": "per_event", "days": 5})
    assert ask(db, alice, "family", MON, MON + timedelta(days=4)).days_requested == 4
    later = MON + timedelta(days=14)
    db.add(Holiday(name="Another", date=later + timedelta(days=2)))
    db.commit()
    assert ask(db, alice, "study", later, later + timedelta(days=4)).days_requested == 5        # charged: as before
    jan = date(2027, 1, 11)
    db.add(Holiday(name="Third", date=jan + timedelta(days=2)))
    db.commit()
    assert ask(db, alice, "casual", jan, jan + timedelta(days=4)).days_requested == 4         # a built-in skips them (42)


# ── The team calendar ────────────────────────────────────────────────────────

def test_team_calendar_shows_a_hidden_type_as_on_leave(db, admin, boss, alice):
    carol = emp(db, "Carol", manager=boss)
    leave_types.save(db, admin, {"code": "medical", "names": {"en": "Medical Leave"}, "kind": "yearly", "days": 10,
                                 "hide_from_team": True})
    hidden = ask(db, alice, "medical", MON, MON + timedelta(days=1), reason="surgery")
    approve(db, hidden, boss)
    seen = ask(db, carol, "casual", MON + timedelta(days=3))
    approve(db, seen, boss)
    ask(db, carol, "casual", MON + timedelta(days=7))                       # waiting: not on the calendar

    def cal(who):
        return {i["id"]: i for i in L.team_calendar(month="2026-12", db=db, current_user=who)["items"]}

    to_carol = cal(carol)
    assert set(to_carol) == {hidden.id, seen.id}
    assert (to_carol[hidden.id]["leave_type"], to_carol[hidden.id]["type_name"]) == (None, "On Leave")
    assert to_carol[seen.id]["type_name"] == "Casual Leave" and to_carol[seen.id]["mine"]
    assert "reason" not in to_carol[hidden.id]
    assert cal(alice)[hidden.id]["type_name"] == "Medical Leave"
    assert cal(boss)[hidden.id]["leave_type"] == "medical"
    assert L.team_calendar(month="2027-01", db=db, current_user=carol)["items"] == []
    with pytest.raises(HTTPException):
        L.team_calendar(month="2026-13", db=db, current_user=carol)


# ── WhatsApp names HR's types in the person's language ───────────────────────

PHONE = "+919876543210"


def wa_say(db, text=None, option=None):
    return wa.handle(db, PHONE, text, option, None, provider="test")


@pytest.mark.parametrize("lang,word,ev", [("hi", "विवाह अवकाश", "निधन"), ("ar", "إجازة زواج", "الوفاة")])
def test_whatsapp_lists_a_custom_type_in_hindi_and_arabic(db, admin, bob, clock, lang, word, ev):
    bob.phone, bob.whatsapp_opt_in, bob.language = "98765 43210", True, lang
    wa.save_settings(db, {"enabled": True})
    leave_types.save(db, admin, {"code": "marriage", "names": {"en": "Marriage Leave", "hi": "विवाह अवकाश",
                                                                "ar": "إجازة زواج"}, "kind": "yearly", "days": 3})
    leave_types.save(db, admin, {"code": "bereave", "names": {"en": "Bereavement Leave"}, "kind": "per_event",
                                 "days": 3, "event": "death", "half_day_allowed": False})
    db.commit()
    assert word in wa_say(db, option="m:balance")[0]["text"]
    lst = wa_say(db, option="m:apply")[0]
    titles = {o[0]: o[1] for o in lst["options"]}
    assert titles["lt:marriage"] == word and titles["lt:casual"] != "Casual Leave"
    assert titles["lt:bereave"] == "Bereavement Leave"                # no name in that language: English
    asked = wa_say(db, option="lt:bereave")[0]["text"]
    assert asked == wa._t(lang, "ev:death") and ev in asked
    assert wa_say(db, "someday")[0]["text"] == wa._t(lang, "bad_event")
    wa_say(db, "16 Nov")
    out = wa_say(db, "18 Nov")[0]                                       # whole days only: no half-day question
    assert [o[0] for o in out["options"]] == ["rs:skip"]
    wa_say(db, option="rs:skip")
    assert wa_say(db, option="cf:yes")[0]["text"]
    req = db.query(LeaveRequest).filter_by(employee_id=bob.id).one()
    assert (req.leave_type, req.event_date, req.start_date) == ("bereave", date(2026, 11, 16), date(2026, 11, 18))


def test_every_language_has_the_event_questions():
    for lang in wa.T:
        for k in ("ev:delivery", "ev:birth", "ev:adoption", "ev:death", "ev:marriage", "bad_event"):
            assert wa.T[lang].get(k), (lang, k)


# ── The AI tools ─────────────────────────────────────────────────────────────

def test_the_ai_knows_the_types():
    from app.ai import agent
    assert len(TITLES["list_leave_types"]) == 10 and all(TITLES["list_leave_types"])
    assert "list_leave_types" in agent.EMPLOYEE_TOOLS
