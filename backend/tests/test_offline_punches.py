"""Phase 4 A: offline punches (taken without a connection, sent later).

In-process unit tests like test_punches.py (whose fixtures and helpers they
reuse): in-memory SQLite, the clock pinned, the face model stubbed.

    pytest tests/test_offline_punches.py -v
"""
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.models.attendance import AttendancePunch
from app.models.timesheet import TimesheetSignoff
from app.services import offline_punch, timeguard
from app.services.attendance_punch import fits
from test_punches import (  # noqa: F401  (fixtures)
    FAR, KOLKATA, NEAR, WEDNESDAY, admin, alice, at, checkin, clock, db, fence, model,
)

pytestmark = pytest.mark.unit
IST = ZoneInfo(KOLKATA)


def iso(local: datetime, shift: timedelta = timedelta()) -> str:
    """A local Kolkata time as the phone would send it (ISO with offset)."""
    return (local.replace(tzinfo=IST) + shift).isoformat()


def P(kind, hh, mm=0):
    return SimpleNamespace(kind=kind, punched_at=at(hh, mm), id=None)


def send(db, clock, user, kind, taken: datetime, now: datetime, phone_off: timedelta = timedelta(), **kw):
    """An offline punch taken at `taken` and sent at `now` (local times), from a
    phone whose clock is `phone_off` ahead of the real time."""
    clock(now)
    return checkin(db, user, kind=kind, captured_at=iso(taken, phone_off), sent_at=iso(now, phone_off),
                   client_uuid=kw.pop("client_uuid", f"off-{kind}-{taken:%H%M}"), **kw)


# ── The time an offline punch was taken ──────────────────────────────────────

def test_resolve_keeps_a_correct_clock_and_corrects_a_wrong_one():
    now = datetime(2026, 10, 14, 12, 0, tzinfo=timezone.utc)
    ok = offline_punch.resolve("2026-10-14T09:00:00Z", "2026-10-14T12:00:00Z", now)
    assert ok.at == datetime(2026, 10, 14, 9, 0, tzinfo=timezone.utc) and ok.skew_s == 0 and ok.flags == []
    # The phone is 2 h behind: it said 07:00 / 10:00, which really were 09:00 / 12:00
    off = offline_punch.resolve("2026-10-14T07:00:00Z", "2026-10-14T10:00:00Z", now)
    assert off.at == datetime(2026, 10, 14, 9, 0, tzinfo=timezone.utc) and off.skew_s == 7200
    assert off.flags == [("clock", "Device clock off by 2 h 00 m")]
    # Under 5 minutes off is not worth a flag
    assert offline_punch.resolve("2026-10-14T09:00:00Z", "2026-10-14T11:58:00Z", now).flags == []


@pytest.mark.parametrize("captured, sent, words", [
    ("2026-10-14T12:10:00Z", None, "in the future"),
    ("2026-10-12T11:00:00Z", None, "more than 48 hours ago"),
    ("2026-10-14T09:00:00", None, "UTC offset"),
    ("yesterday", None, "ISO 8601"),
])
def test_resolve_refuses_what_cant_be_trusted(captured, sent, words):
    now = datetime(2026, 10, 14, 12, 0, tzinfo=timezone.utc)
    with pytest.raises(HTTPException) as err:
        offline_punch.resolve(captured, sent, now)
    assert err.value.status_code == 422 and words in err.value.detail


def test_offline_window_follows_the_setting(monkeypatch):
    monkeypatch.setattr(offline_punch.settings, "OFFLINE_PUNCH_HOURS", 24)
    now = datetime(2026, 10, 14, 12, 0, tzinfo=timezone.utc)
    with pytest.raises(HTTPException) as err:
        offline_punch.resolve("2026-10-13T11:00:00Z", None, now)
    assert "more than 24 hours ago" in err.value.detail


# ── Fitting into the day ─────────────────────────────────────────────────────

def test_fits_replays_the_day_in_time_order():
    day = [P("in", 9), P("out", 18)]
    assert fits(day, "break_start", at(13)) and not fits(day, "in", at(12))
    assert fits([P("in", 9), P("break_start", 13), P("out", 18)], "break_end", at(13, 30))
    assert not fits([P("in", 9), P("out", 18)], "break_end", at(13))
    assert fits([], "in", at(9)) and not fits([], "out", at(9))
    assert fits([P("in", 9)], "in", at(8)) is False   # would be in, in
    assert fits([P("out", 18)], "in", at(9))          # an "in" lost before a later out


# ── Through /face/checkin ────────────────────────────────────────────────────

def test_offline_punch_is_recorded_when_it_was_taken(db, clock, alice, model):
    model.email = alice.email
    r = send(db, clock, alice, "in", taken=at(10, 5), now=at(12))
    assert r["punch"] == "in" and r["login_time"].startswith("2026-10-14T10:05")
    assert r["status"] == "present"      # 10:05 is inside the 30-minute grace; sending at 12:00 doesn't make it late
    p = db.query(AttendancePunch).one()
    assert p.offline and p.punched_at == at(10, 5) and p.clock_skew_s == 0 and not p.flagged
    assert r["record"]["offline"] is True


def test_offline_breaks_slot_into_a_day_already_recorded(db, clock, alice, model):
    model.email = alice.email
    clock(at(9))
    checkin(db, alice, kind="in")
    send(db, clock, alice, "break_start", taken=at(13), now=at(13, 40), client_uuid="b1-offline")
    clock(at(18))
    checkin(db, alice, kind="out")
    # The break end taken at 13:30 arrives after the punch out
    r = send(db, clock, alice, "break_end", taken=at(13, 30), now=at(18, 5))
    assert r["worked_minutes"] == 9 * 60 - 30 and r["state"] == "out"


def test_offline_punch_that_breaks_the_order_is_refused(db, clock, alice, model):
    model.email = alice.email
    clock(at(9))
    checkin(db, alice, kind="in")
    with pytest.raises(HTTPException) as err:
        send(db, clock, alice, "in", taken=at(10), now=at(11))
    assert err.value.status_code == 409
    assert "Punch in at 10:00 doesn't fit" in err.value.detail and "punched in" in err.value.detail
    assert db.query(AttendancePunch).count() == 1


def test_offline_punch_sent_twice_is_recorded_once(db, clock, alice, model):
    model.email = alice.email
    first = send(db, clock, alice, "in", taken=at(9), now=at(11), client_uuid="same-offline-id")
    again = send(db, clock, alice, "in", taken=at(9), now=at(11, 1), client_uuid="same-offline-id")
    assert not first["duplicate"] and again["duplicate"] and db.query(AttendancePunch).count() == 1


def test_offline_punch_is_judged_by_where_it_was_taken(db, clock, alice, model):
    model.email = alice.email
    fence(db, mode="strict")
    with pytest.raises(HTTPException) as err:
        send(db, clock, alice, "in", taken=at(9), now=at(11), lat=FAR[0], lng=FAR[1], accuracy=10)
    assert err.value.status_code == 403 and model.calls == []
    r = send(db, clock, alice, "in", taken=at(9), now=at(11), lat=NEAR[0], lng=NEAR[1], accuracy=10,
             client_uuid="near-offline")
    assert r["record"]["inside_geofence"]


def test_offline_punch_into_a_signed_off_month_is_refused(db, clock, alice, admin, model):
    model.email = alice.email
    db.add(TimesheetSignoff(employee_id=alice.id, year=2026, month=10, signed_by=admin.id))
    db.commit()
    with pytest.raises(HTTPException) as err:
        send(db, clock, alice, "out", taken=datetime(2026, 10, 31, 18), now=datetime(2026, 11, 1, 9))
    assert err.value.status_code == 409 and "signed off" in err.value.detail


def test_wrong_phone_clock_is_corrected_and_flagged(db, clock, alice, model):
    model.email = alice.email
    # The phone runs 3 h fast: it stamped 13:00 for a punch really taken at 10:00
    r = send(db, clock, alice, "in", taken=at(10), now=at(11), phone_off=timedelta(hours=3))
    p = db.query(AttendancePunch).one()
    assert p.punched_at == at(10) and p.clock_skew_s == -3 * 3600
    assert p.flagged and p.flag_codes == "clock" and "Device clock off by 3 h" in p.flag_reason
    assert r["record"]["flag_codes"] == ["clock"]


def test_flags_of_both_kinds_are_kept_with_their_codes(db, clock, alice, model):
    model.email = alice.email
    fence(db, mode="lenient")
    send(db, clock, alice, "in", taken=at(10), now=at(11), phone_off=timedelta(hours=-1),
         lat=FAR[0], lng=FAR[1], accuracy=10)
    p = db.query(AttendancePunch).one()
    assert p.flag_codes == "geofence,clock"
    rules = {e["rule"] for e in timeguard.find_exceptions(db, None, WEDNESDAY, WEDNESDAY, date(2026, 10, 15))}
    assert {"outside_geofence", "device_clock"} <= rules


def test_timeguard_flags_an_offline_punch_sent_late(db, clock, alice, model):
    model.email = alice.email
    send(db, clock, alice, "in", taken=at(9), now=at(11))
    p = db.query(AttendancePunch).one()
    found = lambda: [e for e in timeguard.find_exceptions(db, None, WEDNESDAY, WEDNESDAY, date(2026, 10, 15))
                     if e["rule"] == "late_sync"]
    assert found() == []                               # 2 h later is fine
    p.created_at = (at(9).replace(tzinfo=IST) + timedelta(hours=13)).astimezone(timezone.utc).replace(tzinfo=None)
    db.commit()
    [exc] = found()
    assert exc["key"] == f"sync:{p.id}" and "sent 13 h later" in exc["detail"] and exc["severity"] == "low"


def test_a_live_punch_is_unchanged(db, clock, alice, model):
    model.email = alice.email
    clock(at(10))
    r = checkin(db, alice, kind="in")
    p = db.query(AttendancePunch).one()
    assert not p.offline and p.captured_at is None and p.clock_skew_s is None and not r["record"]["offline"]
