"""Phase 4 A: offline punches over HTTP against the running stack with the face
stub (docker-compose.e2e.yml).

    HR_API_URL=http://localhost:8031 pytest tests/test_offline_api.py

Each test gets its own site and new employee (test_punches_api fixtures), so
the demo accounts' attendance is untouched. Times are relative to now.
"""
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from conftest import auth
from test_punches_api import NEAR, punch, site, state, worker  # noqa: F401  (fixtures)

IST = ZoneInfo("Asia/Kolkata")


def utc(minutes_ago: float = 0, shift: timedelta = timedelta()) -> datetime:
    return datetime.now(timezone.utc) - timedelta(minutes=minutes_ago) + shift


def offline(client, who, kind, taken: datetime, sent: datetime | None = None, cid=None, **extra):
    return punch(client, who, kind, at=NEAR, captured_at=taken.isoformat(),
                 sent_at=(sent or datetime.now(timezone.utc)).isoformat(),
                 client_uuid=cid or uuid.uuid4().hex, **extra)


def test_offline_punch_is_recorded_at_the_time_it_was_taken(client, worker):
    taken = utc(20)
    r = offline(client, worker, "in", taken)
    assert r.status_code == 200, r.text
    rec = r.json()["record"]
    assert rec["offline"] is True and rec["time"] == taken.astimezone(IST).strftime("%H:%M")
    assert not rec["flagged"]
    p = next(p for p in state(client, worker)["punches"] if p["id"] == rec["id"])
    assert p["offline"] is True


def test_sent_twice_is_recorded_once(client, worker):
    cid = uuid.uuid4().hex
    first = offline(client, worker, "in", utc(10), cid=cid)
    again = offline(client, worker, "in", utc(10), cid=cid)
    assert first.status_code == again.status_code == 200
    assert again.json()["duplicate"] and again.json()["record"]["id"] == first.json()["record"]["id"]
    assert len([p for p in state(client, worker)["punches"] if p["kind"] == "in"]) == 1


def test_a_wrong_phone_clock_is_corrected_and_flagged(client, admin_token, worker):
    two_h = timedelta(hours=2)
    taken = utc(15)
    r = offline(client, worker, "in", taken + two_h, sent=utc(0, two_h))
    assert r.status_code == 200, r.text
    rec = r.json()["record"]
    assert rec["time"] == taken.astimezone(IST).strftime("%H:%M")     # the real time, not the phone's
    assert rec["flagged"] and rec["flag_codes"] == ["clock"] and "Device clock off by 2 h" in rec["flag_reason"]

    day = r.json()["date"]
    exc = client.get(f"/api/timeguard/exceptions?start={day}&end={day}&status=open",
                     headers=auth(admin_token)).json()["exceptions"]
    assert any(e["rule"] == "device_clock" and e["employee_id"] == worker["id"] for e in exc)


def test_too_old_or_in_the_future_is_refused(client, worker):
    old = offline(client, worker, "in", utc(49 * 60))
    assert old.status_code == 422 and "more than 48 hours ago" in old.json()["detail"]
    future = offline(client, worker, "in", utc(-30))
    assert future.status_code == 422 and "in the future" in future.json()["detail"]
    assert state(client, worker)["punches"] == []


def test_one_that_no_longer_fits_the_day_is_refused(client, worker):
    assert punch(client, worker, "in", at=NEAR).status_code == 200
    late = offline(client, worker, "in", utc(5))
    assert late.status_code == 409 and "doesn't fit the punches already recorded" in late.json()["detail"]


def test_punch_state_says_how_long_a_punch_may_wait(client, worker):
    assert state(client, worker)["offline_hours"] == 48
