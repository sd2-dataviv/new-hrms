"""Face attendance choices HR makes on the Face Attendance page (app_settings; .env only the default).

  unknown_faces(db)     "domain": a face the model knows but no employee has is kept for review only
                        when its e-mail is on one of this company's domains (a model shared by several
                        HRMS sends everyone's); "off": never kept
  photo_days(db)        face pictures kept this many days (0 = kept)
"""
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.app_setting import AppSetting

UNKNOWN_KEY, DAYS_KEY = "face_unknown_faces", "face_photo_days"
UNKNOWN_MODES = ("domain", "off")


def _get(db: Session, key: str) -> str | None:
    row = db.get(AppSetting, key)
    return row.value if row else None


def _put(db: Session, key: str, value: str) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value


def unknown_faces(db: Session) -> str:
    value = _get(db, UNKNOWN_KEY) or settings.MODEL_LINK_UNMATCHED
    return value if value in UNKNOWN_MODES else "domain"


def photo_days(db: Session) -> int:
    try:
        return int(_get(db, DAYS_KEY) or settings.FACE_PHOTO_RETENTION_DAYS)
    except ValueError:
        return settings.FACE_PHOTO_RETENTION_DAYS


def save(db: Session, unknown: str | None = None, days: int | None = None) -> None:
    if unknown is not None:
        _put(db, UNKNOWN_KEY, unknown)
    if days is not None:
        _put(db, DAYS_KEY, str(days))


def view(db: Session) -> dict:
    return {"unknown_faces": unknown_faces(db), "photo_days": photo_days(db)}
