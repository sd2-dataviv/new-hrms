"""46 A: the selfie of a phone / web / kiosk punch is kept with the punch as proof."""
import asyncio
import io
import os

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image

from app.models.attendance import AttendancePunch
from app.routers import devices, kiosks
from app.routers import face as face_router
from app.services import device_service, face_model, filestore, selfie_photos
from test_kiosk import add_and_pair, seen  # noqa: F401  (fixtures)
from test_punches import (  # noqa: F401  (fixtures)
    KOLKATA, admin, alice, at, clock, db, fence, make_employee, model, office,
)

pytestmark = pytest.mark.unit


def jpeg(w=1600, h=1200):
    out = io.BytesIO()
    Image.new("RGB", (w, h), (200, 150, 120)).save(out, "JPEG", quality=95)
    return out.getvalue()


@pytest.fixture(autouse=True)
def photos(tmp_path, monkeypatch):
    monkeypatch.setattr(device_service, "photo_dir", lambda: str(tmp_path))
    return tmp_path


def selfie(db, user, data, **form):
    defaults = dict(kind="in", lat=None, lng=None, accuracy=None, device_id=None, client_uuid=None,
                    captured_at=None, sent_at=None)
    return asyncio.run(face_router.checkin(request=None, image=UploadFile(file=io.BytesIO(data), filename="me.jpg"),
                                           db=db, current_user=user, **{**defaults, **form}))


def test_a_matched_selfie_is_kept_small_and_encrypted(db, clock, alice, model):
    model.email = alice.email
    clock(at(10))
    selfie(db, alice, jpeg())
    p = db.query(AttendancePunch).one()
    assert p.photo_path and os.path.exists(p.photo_path)
    raw = open(p.photo_path, "rb").read()
    assert not raw.startswith(b"\xff\xd8")                      # encrypted at rest
    img = Image.open(io.BytesIO(filestore.read(p.photo_path)))
    assert max(img.size) <= selfie_photos.MAX_SIDE


def test_turned_off_keeps_no_photo(db, clock, alice, model):
    model.email = alice.email
    clock(at(10))
    selfie_photos.set_keep(db, False)
    db.commit()
    selfie(db, alice, jpeg())
    assert db.query(AttendancePunch).one().photo_path is None


def test_a_refused_punch_leaves_no_file(db, clock, alice, model, photos):
    model.email = "someone.else@example.com"
    clock(at(10))
    with pytest.raises(HTTPException):
        selfie(db, alice, jpeg())
    model.email = alice.email
    selfie(db, alice, jpeg())
    with pytest.raises(HTTPException):                            # a second check-in doesn't fit
        selfie(db, alice, jpeg())
    files = [f for _, _, fs in os.walk(photos) for f in fs]
    assert len(files) == 1 and db.query(AttendancePunch).count() == 1


def test_only_the_person_their_manager_or_hr_open_it(db, clock, admin, alice, model):
    model.email = alice.email
    clock(at(10))
    selfie(db, alice, jpeg())
    pid = db.query(AttendancePunch).one().id
    boss = make_employee(db, "Boss", role="manager")
    alice.reporting_manager_id = boss.id
    db.commit()
    other = make_employee(db, "Other")
    for who in (alice, boss, admin):
        assert devices.punch_photo(pid, request=None, db=db, current_user=who).status_code == 200
    with pytest.raises(HTTPException) as err:
        devices.punch_photo(pid, request=None, db=db, current_user=other)
    assert err.value.status_code == 403


def test_the_kiosk_keeps_the_frame_it_recognised(db, clock, admin, alice, seen):
    kiosk, _ = add_and_pair(db, admin)
    seen(alice.email)
    clock(at(10))
    out = asyncio.run(kiosks.identify(image=UploadFile(file=io.BytesIO(jpeg()), filename="f.jpg"),
                                      lat=None, lng=None, db=db, kiosk=kiosk))
    kiosks.kiosk_punch(kiosks.KioskPunchIn(ticket=out["person"]["ticket"], kind="in"), request=None, db=db, kiosk=kiosk)
    p = db.query(AttendancePunch).one()
    assert p.source == "kiosk" and p.photo_path and os.path.exists(p.photo_path)


def test_a_held_frame_is_only_for_its_own_person(db, alice):
    name = selfie_photos.hold(db, jpeg(), alice.id)
    assert name and selfie_photos.take(db, name, alice.id + 1) is None
    assert selfie_photos.take(db, "../../etc/passwd", alice.id) is None
    assert selfie_photos.take(db, name, alice.id)
