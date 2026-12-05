"""Phase 4 B + C: tablet kiosks and liveness (anti-spoofing).

In-process unit tests like test_punches.py (fixtures reused): in-memory
SQLite, the clock pinned, the face model replaced by a fake whose answer each
test sets (who is in the picture, their score and liveness).

    pytest tests/test_kiosk.py -v
"""
import asyncio
import io
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException, UploadFile
from jose import jwt

from app.core.config import settings
from app.core.dependencies import get_current_user
from app.models.attendance import AttendancePunch
from app.models.kiosk import KioskDevice
from app.models.location import Location
from app.models.notification import Notification
from app.routers import attendance_webhook, kiosks
from app.services import face_model, kiosk_service, liveness, timeguard
from test_punches import (  # noqa: F401  (fixtures)
    FAR, KOLKATA, NEAR, SITE, WEDNESDAY, admin, alice, at, checkin, clock, db, fence, make_employee, office,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def seen(monkeypatch):
    """seen(email, score, live) sets who the fake face model sees (email None = nobody)."""
    state = {"faces": []}

    def set_seen(email, score=0.9, live=None):
        face = {"label": email, "score": score, "recognised": True, "employee": {"email": email, "name": email}}
        if live is not None:
            face["liveness"] = {"score": live, "real": live >= 0.8}
        state["faces"] = [face] if email else []

    monkeypatch.setattr(face_model, "recognize", lambda db, photo: {"faces": state["faces"]})
    return set_seen


def frame():
    return UploadFile(file=io.BytesIO(b"jpeg"), filename="f.jpg")


def add_and_pair(db, admin, name="Gate tablet", location=None):
    loc = location or office(db)
    out = kiosks.add_kiosk(kiosks.KioskIn(name=name, location_id=loc.id), request=None, db=db, current_user=admin)
    kiosk, token = kiosk_service.pair(db, out["pair_code"])
    return kiosk, token


def identify(db, kiosk, lat=None, lng=None):
    return asyncio.run(kiosks.identify(image=frame(), lat=lat, lng=lng, db=db, kiosk=kiosk))


def tap(db, kiosk, ticket, kind, gps=None, **kw):
    body = kiosks.KioskPunchIn(ticket=ticket, kind=kind, **({"lat": gps[0], "lng": gps[1], "accuracy": 10} if gps else {}), **kw)
    return kiosks.kiosk_punch(body, request=None, db=db, kiosk=kiosk)


# ── Pairing ──────────────────────────────────────────────────────────────────

def test_pairing_code_works_once_and_only_its_hash_is_kept(db, admin):
    out = kiosks.add_kiosk(kiosks.KioskIn(name="Gate", location_id=office(db).id), request=None, db=db,
                           current_user=admin)
    code = out["pair_code"]
    assert len(code) == 6 and code.isdigit() and out["status"] == "waiting"
    k = db.get(KioskDevice, out["id"])
    assert k.pair_code_hash == kiosk_service.sha(code) and code not in (k.pair_code_hash or "")

    kiosk, token = kiosk_service.pair(db, code)
    assert kiosk.id == k.id and kiosk.token_hash == kiosk_service.sha(token) and kiosk_service.status_of(kiosk) == "paired"
    with pytest.raises(HTTPException) as err:
        kiosk_service.pair(db, code)
    assert err.value.status_code == 400 and "wrong or has expired" in err.value.detail


def test_an_expired_or_wrong_code_is_refused(db, admin):
    out = kiosks.add_kiosk(kiosks.KioskIn(name="Gate", location_id=office(db).id), request=None, db=db,
                           current_user=admin)
    k = db.get(KioskDevice, out["id"])
    k.pair_expires_at = kiosk_service.utcnow() - timedelta(seconds=1)
    db.commit()
    for code in (out["pair_code"], "123456" if out["pair_code"] != "123456" else "654321", "abc"):
        with pytest.raises(HTTPException):
            kiosk_service.pair(db, code)


def test_token_opens_the_kiosk_until_revoked_or_paired_again(db, admin):
    kiosk, token = add_and_pair(db, admin)
    assert kiosk_service.current_kiosk(x_kiosk_token=token, db=db).id == kiosk.id
    for bad in (None, "nope"):
        with pytest.raises(HTTPException) as err:
            kiosk_service.current_kiosk(x_kiosk_token=bad, db=db)
        assert err.value.status_code == 401

    again = kiosks.new_code(kiosk.id, request=None, db=db, current_user=admin)      # pair again: old tablet out
    with pytest.raises(HTTPException):
        kiosk_service.current_kiosk(x_kiosk_token=token, db=db)
    _, token2 = kiosk_service.pair(db, again["pair_code"])
    assert kiosk_service.current_kiosk(x_kiosk_token=token2, db=db).id == kiosk.id

    kiosks.revoke_kiosk(kiosk.id, request=None, db=db, current_user=admin)
    with pytest.raises(HTTPException) as err:
        kiosk_service.current_kiosk(x_kiosk_token=token2, db=db)
    assert err.value.status_code == 401 and "unpaired" in err.value.detail


def test_a_ticket_is_not_a_sign_in_token_and_belongs_to_one_kiosk(db, admin, alice):
    kiosk, _ = add_and_pair(db, admin)
    other, _ = add_and_pair(db, admin, name="Back door")
    ticket = kiosk_service.issue_ticket(kiosk, alice, 0.9, None)
    with pytest.raises(HTTPException) as err:
        get_current_user(request=None, token=ticket, db=db)
    assert err.value.status_code == 401
    with pytest.raises(HTTPException):
        kiosk_service.read_ticket(ticket, other)
    signin = jwt.encode({"sub": str(alice.id), "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
                        settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    with pytest.raises(HTTPException):
        kiosk_service.read_ticket(signin, kiosk)
    assert kiosk_service.read_ticket(ticket, kiosk).employee_id == alice.id


# ── Recognise, then tap ──────────────────────────────────────────────────────

def test_identify_then_tap_records_a_kiosk_punch(db, clock, admin, alice, seen):
    kiosk, _ = add_and_pair(db, admin)
    clock(at(9, 50))
    seen(alice.email)
    who = identify(db, kiosk)
    person = who["person"]
    assert person["name"] == "Alice" and person["allowed"] == ["in"] and person["ticket"]
    assert db.query(AttendancePunch).count() == 0          # identifying records nothing

    r = tap(db, kiosk, person["ticket"], "in")
    p = db.query(AttendancePunch).one()
    assert r["punch"] == "in" and p.source == "kiosk" and p.kiosk_id == kiosk.id and p.location_id == kiosk.location_id
    assert p.face_score == 0.9 and not p.flagged and p.device_id == f"kiosk-{kiosk.id}"


def test_nobody_or_a_stranger_gets_no_ticket(db, admin, seen):
    kiosk, _ = add_and_pair(db, admin)
    seen(None)
    assert identify(db, kiosk) == {"faces": 0, "person": None, "message": None}
    seen("stranger@nowhere.test")
    r = identify(db, kiosk)
    assert r["person"] is None and "not recognised" in r["message"]
    seen("x@y.z", score=0.3)
    assert identify(db, kiosk)["person"] is None


def test_one_punch_a_minute_per_person(db, clock, admin, alice, seen):
    kiosk, _ = add_and_pair(db, admin)
    seen(alice.email)
    clock(at(9, 50))
    tap(db, kiosk, identify(db, kiosk)["person"]["ticket"], "in")
    again = identify(db, kiosk)["person"]
    assert again["allowed"] == [] and again["ticket"] is None and "Punch in at 09:50 recorded" in again["message"]
    ticket = kiosk_service.issue_ticket(kiosk, alice, 0.9, None)
    with pytest.raises(HTTPException) as err:
        tap(db, kiosk, ticket, "out")
    assert err.value.status_code == 429
    clock(at(9, 52))
    assert identify(db, kiosk)["person"]["allowed"] == ["break_start", "out"]


def test_a_punch_that_does_not_fit_is_refused(db, clock, admin, alice, seen):
    kiosk, _ = add_and_pair(db, admin)
    clock(at(9, 50))
    with pytest.raises(HTTPException) as err:
        tap(db, kiosk, kiosk_service.issue_ticket(kiosk, alice, 0.9, None), "out")
    assert err.value.status_code == 409


def test_the_tablets_own_gps_is_checked_against_its_site(db, clock, admin, alice, seen):
    fence(db, mode="strict")
    kiosk, _ = add_and_pair(db, admin)
    clock(at(9, 50))
    ticket = kiosk_service.issue_ticket(kiosk, alice, 0.9, None)
    with pytest.raises(HTTPException) as err:
        tap(db, kiosk, ticket, "in", gps=FAR)
    assert err.value.status_code == 403 and "kiosk is not at its site" in err.value.detail
    r = tap(db, kiosk, ticket, "in", gps=NEAR)
    assert r["record"]["inside_geofence"]
    assert (db.get(KioskDevice, kiosk.id).last_lat, db.get(KioskDevice, kiosk.id).last_lng) == NEAR


def test_staff_of_another_site_are_recorded_but_flagged(db, clock, admin, seen):
    pune = Location(name="Pune", timezone=KOLKATA, is_active=True)
    db.add(pune)
    db.commit()
    kiosk, _ = add_and_pair(db, admin, name="Pune gate", location=pune)
    bob = make_employee(db, "Bob")          # works at Head Office (the default)
    clock(at(9, 50))
    r = tap(db, kiosk, kiosk_service.issue_ticket(kiosk, bob, 0.9, None), "in")
    assert r["record"]["flagged"] and r["record"]["flag_codes"] == ["other_site"]
    assert "Pune gate kiosk (Pune), not at Head Office" in r["record"]["flag_reason"]
    rules = {e["rule"] for e in timeguard.find_exceptions(db, None, WEDNESDAY, WEDNESDAY, date(2026, 10, 15))}
    assert "other_site" in rules


def test_offline_kiosk_photo_is_a_sighting_when_it_was_taken(db, clock, admin, alice, seen):
    kiosk, _ = add_and_pair(db, admin)
    seen(alice.email)
    clock(at(12))
    taken = at(9, 55).replace(tzinfo=timezone(timedelta(hours=5, minutes=30))).isoformat()
    r = asyncio.run(kiosks.kiosk_offline(request=None, image=frame(), captured_at=taken, sent_at=None,
                                         client_uuid="kiosk-offline-1", lat=None, lng=None, accuracy=None,
                                         db=db, kiosk=kiosk))
    p = db.query(AttendancePunch).one()
    assert r["punch"] == "check_in" and p.kind == "sighting" and p.offline and p.punched_at == at(9, 55)
    assert p.source == "kiosk"
    seen(None)
    with pytest.raises(HTTPException) as err:
        asyncio.run(kiosks.kiosk_offline(request=None, image=frame(), captured_at=taken, sent_at=None,
                                         client_uuid="kiosk-offline-2", lat=None, lng=None, accuracy=None,
                                         db=db, kiosk=kiosk))
    assert err.value.status_code == 422


# ── Liveness ─────────────────────────────────────────────────────────────────

def test_liveness_scores_and_modes(db):
    assert liveness.score_of({"liveness": {"score": 0.91234}}) == 0.912
    assert liveness.score_of({"liveness": 0.5}) == 0.5 and liveness.score_of({}) is None
    assert liveness.get_config(db) == {"mode": "flag", "threshold": 0.8}
    assert liveness.judge(db, None).flags == [] and not liveness.judge(db, None).blocked
    assert liveness.judge(db, 0.85).flags == []
    assert liveness.judge(db, 0.3).flags == [("liveness", "Possible photo or screen (liveness 0.30)")]
    liveness.save_config(db, mode="block", threshold=0.6)
    assert liveness.judge(db, 0.5).blocked and liveness.judge(db, 0.65).flags == []
    liveness.save_config(db, mode="off")
    assert liveness.judge(db, 0.1) == liveness.Verdict()


def test_a_spoofed_selfie_is_flagged_and_hr_alerted(db, clock, admin, alice, seen):
    seen(alice.email, live=0.2)
    clock(at(9, 50))
    r = checkin(db, alice, kind="in")
    p = db.query(AttendancePunch).one()
    assert p.liveness_score == 0.2 and p.flag_codes == "liveness" and r["record"]["liveness_score"] == 0.2
    assert db.query(Notification).filter_by(employee_id=admin.id).filter(
        Notification.title.like("Face spoofing alert%")).count() == 1
    rules = {e["rule"]: e for e in timeguard.find_exceptions(db, None, WEDNESDAY, WEDNESDAY, date(2026, 10, 15))}
    assert rules["spoof_suspected"]["severity"] == "high"


def test_block_mode_refuses_a_spoof_everywhere(db, clock, admin, alice, seen):
    liveness.save_config(db, mode="block")
    seen(alice.email, live=0.2)
    clock(at(9, 50))
    with pytest.raises(HTTPException) as err:
        checkin(db, alice, kind="in")
    assert err.value.status_code == 403 and "photo or a screen" in err.value.detail

    kiosk, _ = add_and_pair(db, admin)
    person = identify(db, kiosk)["person"]
    assert person["allowed"] == [] and person["ticket"] is None and "photo or a screen" in person["message"]
    with pytest.raises(HTTPException):
        tap(db, kiosk, kiosk_service.issue_ticket(kiosk, alice, 0.9, 0.2), "in")
    assert db.query(AttendancePunch).count() == 0
    assert db.query(Notification).filter(Notification.title.like("Face spoofing alert%")).count() >= 2

    seen(alice.email, live=0.95)
    assert checkin(db, alice, kind="in")["record"]["liveness_score"] == 0.95


def test_cctv_sighting_follows_liveness_too(db, clock, admin, monkeypatch):
    monkeypatch.setattr(attendance_webhook, "WEBHOOK_SECRET", "s3cret")
    cam = make_employee(db, "Cam")
    cam.email = "cam@company.com"       # the webhook wants a deliverable-looking address
    db.commit()
    clock(at(9, 50))
    hook = lambda live: attendance_webhook.user_detected(
        attendance_webhook.DetectedUser(email=cam.email, liveness=live), db=db, x_webhook_secret="s3cret")
    liveness.save_config(db, mode="block")
    r = hook(0.1)
    assert r["refused"] and not r["recorded"] and db.query(AttendancePunch).count() == 0
    liveness.save_config(db, mode="flag")
    hook(0.1)
    assert db.query(AttendancePunch).one().flag_codes == "liveness"
