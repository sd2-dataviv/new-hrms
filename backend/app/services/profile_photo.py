"""
The profile photo: the person's own picture (from the camera or a file), shown wherever their avatar is.

  save(db, emp, data, by)    checked, turned upright, cut square, 512 px, JPEG without EXIF (no location),
                             encrypted at rest; the old one is deleted
  remove(db, emp)            the photo goes (the person, or HR for a wrong picture)
  version(emp)               a number that changes with each new photo (the avatar's cache key), or None
  can_see(viewer, emp)       colleagues see active people's photos; a leaver's only HR and themselves

Not used for face attendance: that has its own enrolment.
"""
from __future__ import annotations

import io
import os
import secrets
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000
MIN_SIDE = 96
SIDE = 512
PHOTO_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "photos")


def _err(msg: str, status: int = 422) -> HTTPException:
    from app.services.profile_changes import _err as field_err
    return field_err("photo", msg) if status == 422 else HTTPException(status, msg)


def clean(data: bytes) -> bytes:
    """A JPEG, square, at most 512 px, upright, without EXIF; refuses what is not a photo."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    if not data:
        raise _err("The file is empty")
    if len(data) > MAX_BYTES:
        raise _err("The photo is over 5 MB. Take it again, or choose a smaller one.", 413)
    try:
        im = Image.open(io.BytesIO(data))
        if im.format not in ("JPEG", "PNG", "WEBP"):
            raise _err("A photo (JPG, PNG, WebP), please", 415)
        if im.width * im.height > MAX_PIXELS:
            raise _err("The photo is too large. Take it again, or choose a smaller one.", 413)
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        else:
            im = im.convert("RGB")
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise _err("A photo (JPG, PNG, WebP), please", 415) from None
    side = min(im.size)
    if side < MIN_SIDE:
        raise _err(f"The photo is too small: at least {MIN_SIDE} × {MIN_SIDE} pixels")
    left, top = (im.width - side) // 2, (im.height - side) // 2
    im = im.crop((left, top, left + side, top + side))
    if side > SIDE:
        im = im.resize((SIDE, SIDE), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85, optimize=True)       # a new file: no EXIF, so no location or device
    return out.getvalue()


def path(emp: Employee) -> str | None:
    return os.path.join(PHOTO_DIR, os.path.basename(emp.photo_path)) if emp.photo_path else None


def version(emp: Employee | None) -> int | None:
    if emp is None or not emp.photo_path or not emp.photo_at:
        return None
    return int(emp.photo_at.timestamp())


def _delete(stored: str | None) -> None:
    if stored:
        try:
            os.remove(os.path.join(PHOTO_DIR, os.path.basename(stored)))
        except OSError:
            pass


def save(db: Session, emp: Employee, data: bytes) -> Employee:
    from app.services import filestore
    jpeg = clean(data)
    os.makedirs(PHOTO_DIR, exist_ok=True)
    stored = f"p{emp.id}-{secrets.token_hex(8)}.jpg"
    filestore.write(os.path.join(PHOTO_DIR, stored), jpeg, scan=False)
    old = emp.photo_path
    emp.photo_path, emp.photo_at = stored, datetime.utcnow()
    db.commit()
    _delete(old)
    return emp


def remove(db: Session, emp: Employee) -> Employee:
    old = emp.photo_path
    emp.photo_path, emp.photo_at = None, None
    db.commit()
    _delete(old)
    return emp


def can_see(viewer: Employee, emp: Employee) -> bool:
    if viewer.id == emp.id or viewer.role == "admin":
        return True
    return bool(viewer.is_active and emp.is_active)
