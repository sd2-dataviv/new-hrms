"""46 A: the selfie of a phone / web / kiosk punch, kept with the punch as proof (like a CCTV punch's face).

  keep(db)                       on unless HR turned it off (Face Attendance page)
  save(db, data, emp_id, tag)    the photo's path, or None (off / not a JPEG)
  hold(db, data, emp_id)         kiosk: the recognised frame until the punch; its name goes in the ticket
  take(name, emp_id)             kiosk: the held frame for the punch, None if gone or not this person's

Deleted with the punch photos after the retention period (services/retention.py).
"""
from __future__ import annotations

import os
import re
import time

from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.services import device_service

KEEP_KEY = "selfie_photo_keep"
HOLD_SECONDS = 600
MAX_SIDE = 640
_HELD = re.compile(r"^held_(\d+)_[0-9a-f]{16}\.jpg$")


def keep(db: Session) -> bool:
    row = db.get(AppSetting, KEEP_KEY)
    return (row.value if row else "on") != "off"


def set_keep(db: Session, on: bool | None) -> None:
    if on is None:
        return
    row = db.get(AppSetting, KEEP_KEY)
    value = "on" if on else "off"
    if row is None:
        db.add(AppSetting(key=KEEP_KEY, value=value))
    else:
        row.value = value


def small(data: bytes | None) -> bytes | None:
    """A JPEG at most MAX_SIDE px a side (a phone's full-size selfie is too big to keep); None if not an image."""
    if not data:
        return None
    import io
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError):
        return None
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=80)
    return out.getvalue()


def save(db: Session, data: bytes | None, emp_id: int, tag: str = "selfie") -> str | None:
    if not keep(db):
        return None
    return device_service.save_photo_bytes(small(data), f"{tag}_{emp_id}")


def discard(path: str | None) -> None:
    if path:
        try:
            os.remove(path)
        except OSError:
            pass


def _held_dir() -> str:
    d = os.path.join(device_service.photo_dir(), "held")
    os.makedirs(d, exist_ok=True)
    return d


def _sweep(folder: str) -> None:
    cutoff = time.time() - HOLD_SECONDS
    for name in os.listdir(folder):
        p = os.path.join(folder, name)
        try:
            if os.path.getmtime(p) < cutoff:
                os.remove(p)
        except OSError:
            pass


def hold(db: Session, data: bytes | None, emp_id: int) -> str | None:
    data = small(data) if keep(db) else None
    if not data or len(data) > device_service.MAX_PHOTO_BYTES:
        return None
    import secrets
    from app.services import filestore
    folder = _held_dir()
    _sweep(folder)
    name = f"held_{emp_id}_{secrets.token_hex(8)}.jpg"
    filestore.write(os.path.join(folder, name), data)
    return name


def take(db: Session, name: str | None, emp_id: int) -> str | None:
    """Moves a held kiosk frame into the punch-photo folder; its new path."""
    m = _HELD.match(name or "")
    if not m or int(m.group(1)) != emp_id or not keep(db):
        return None
    src = os.path.join(_held_dir(), name)
    if not os.path.exists(src):
        return None
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    folder = os.path.join(device_service.photo_dir(), f"{now:%Y%m}")
    os.makedirs(folder, exist_ok=True)
    dst = os.path.join(folder, f"kiosk_{emp_id}_{now:%d%H%M%S}_{name[-20:-4]}.jpg")
    os.replace(src, dst)
    return dst
