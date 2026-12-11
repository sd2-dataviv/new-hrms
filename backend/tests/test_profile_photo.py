"""The profile photo: cleaned (upright, square, 512 px, no EXIF), encrypted, replaced, removed, who sees it.

    pytest tests/test_profile_photo.py -v
"""
import io
import os

import pytest
from fastapi import HTTPException
from PIL import Image

from app.services import filestore, profile_changes, profile_photo, retention
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def _img(w, h, fmt="JPEG", mode="RGB", exif=None) -> bytes:
    im = Image.new(mode, (w, h), (200, 30, 30, 0) if mode == "RGBA" else (200, 30, 30))
    out = io.BytesIO()
    kw = {"exif": exif} if exif is not None else {}
    im.save(out, fmt, **kw)
    return out.getvalue()


@pytest.fixture
def photos(monkeypatch, tmp_path):
    monkeypatch.setattr(profile_photo, "PHOTO_DIR", str(tmp_path))
    return tmp_path


def test_clean_makes_a_square_jpeg_without_exif():
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"                 # the camera's make
    exif[0x0112] = 6                            # turned: shown upright after
    out = Image.open(io.BytesIO(profile_photo.clean(_img(1200, 800, exif=exif))))
    assert out.format == "JPEG" and out.size == (512, 512)
    assert len(out.getexif()) == 0
    small = Image.open(io.BytesIO(profile_photo.clean(_img(300, 200))))
    assert small.size == (200, 200)             # never made bigger
    clear = Image.open(io.BytesIO(profile_photo.clean(_img(200, 200, "PNG", "RGBA"))))
    assert clear.mode == "RGB" and clear.getpixel((5, 5)) == (255, 255, 255)   # see-through becomes white


@pytest.mark.parametrize("data, status", [
    (b"", 422), (b"hello, not a photo", 415), (None, 415), (b"\xff\xd8" + b"x" * (5 * 1024 * 1024), 413),
], ids=["empty", "text", "gif", "over-5mb"])
def test_clean_refuses_what_is_not_a_photo(data, status):
    if data is None:
        data = _img(200, 200, "GIF", "P")
    with pytest.raises(HTTPException) as e:
        profile_photo.clean(data)
    assert e.value.status_code == status


def test_too_small_says_so():
    with pytest.raises(HTTPException) as e:
        profile_photo.clean(_img(60, 60))
    assert e.value.status_code == 422 and "too small" in str(e.value.detail)


def test_save_encrypts_replaces_and_removes(db, photos):
    ravi = make_employee(db, "Ravi")
    assert profile_photo.version(ravi) is None
    profile_photo.save(db, ravi, _img(600, 600))
    first = profile_photo.path(ravi)
    with open(first, "rb") as f:
        assert f.read(len(filestore.MAGIC)) == filestore.MAGIC        # encrypted at rest
    assert Image.open(io.BytesIO(filestore.read(first))).size == (512, 512)
    assert isinstance(profile_photo.version(ravi), int)
    profile_photo.save(db, ravi, _img(400, 400))
    assert not os.path.exists(first) and os.path.exists(profile_photo.path(ravi))   # the old one is gone
    second = profile_photo.path(ravi)
    profile_photo.remove(db, ravi)
    assert ravi.photo_path is None and profile_photo.version(ravi) is None and not os.path.exists(second)


def test_who_sees_a_photo(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi, sita = make_employee(db, "Ravi"), make_employee(db, "Sita")
    assert profile_photo.can_see(sita, ravi) and profile_photo.can_see(ravi, ravi)
    ravi.is_active = False
    db.commit()
    assert not profile_photo.can_see(sita, ravi)              # a leaver's photo: HR and themselves
    assert profile_photo.can_see(hr, ravi) and profile_photo.can_see(ravi, ravi)


def test_directory_my_profile_and_leaving(db, photos):
    ravi, sita = make_employee(db, "Ravi"), make_employee(db, "Sita")
    profile_photo.save(db, ravi, _img(300, 300))
    v = profile_photo.version(ravi)
    cards = {c["id"]: c for c in profile_changes.directory(db, sita)}
    assert cards[ravi.id]["photo"] == v and cards[sita.id]["photo"] is None
    assert profile_changes.my_profile(db, ravi)["employee"]["photo"] == v
    p = profile_photo.path(ravi)
    counts = retention.anonymise(db, ravi)
    assert counts["files"] >= 1 and ravi.photo_path is None and not os.path.exists(p)


def test_my_data_has_my_photo(db, photos):
    from app.services import privacy
    ravi = make_employee(db, "Ravi")
    profile_photo.save(db, ravi, _img(300, 300))
    _, files = privacy.my_data_sections(db, ravi)
    assert ("files/profile/photo.jpg", profile_photo.path(ravi)) in files
