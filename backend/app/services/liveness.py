"""
Liveness (anti-spoofing): is the face a real person, or a photo / a screen
held up to the camera?

The face model (../Attendence, with LIVENESS=1) returns, per face,
`liveness: {"score": 0..1, "real": bool}`. A model without the check returns
none, and then nothing here applies: the punch simply has no liveness score.

HR chooses what a score under the threshold does (app_settings, on the Face
Attendance page):
  off    ignore it (the score is still stored)
  flag   record the punch, flagged "possible photo or screen", and alert HR
  block  refuse the punch, and alert HR
"""
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.services import notification_service

MODE_KEY, THRESHOLD_KEY = "liveness_mode", "liveness_threshold"
MODES = ("off", "flag", "block")
DEFAULT_MODE, DEFAULT_THRESHOLD = "flag", 0.80
BLOCK_TEXT = "This looks like a photo or a screen, not a live face. Look into the camera yourself."


@dataclass
class Verdict:
    blocked: bool = False
    flags: list = field(default_factory=list)
    message: str | None = None


def _get(db: Session, key: str) -> str | None:
    row = db.get(AppSetting, key)
    return row.value if row else None


def get_config(db: Session) -> dict:
    mode = _get(db, MODE_KEY) or DEFAULT_MODE
    try:
        threshold = float(_get(db, THRESHOLD_KEY) or DEFAULT_THRESHOLD)
    except ValueError:
        threshold = DEFAULT_THRESHOLD
    return {"mode": mode if mode in MODES else DEFAULT_MODE, "threshold": threshold}


def save_config(db: Session, mode: str | None = None, threshold: float | None = None) -> dict:
    for key, value in ((MODE_KEY, mode), (THRESHOLD_KEY, None if threshold is None else f"{threshold:.2f}")):
        if value is None:
            continue
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    db.commit()
    return get_config(db)


def score_of(face: dict | None) -> float | None:
    """The model's liveness score for one face, or None when it didn't check."""
    live = (face or {}).get("liveness")
    if isinstance(live, dict):
        live = live.get("score")
    try:
        return None if live is None else round(float(live), 3)
    except (TypeError, ValueError):
        return None


def judge(db: Session, score: float | None) -> Verdict:
    if score is None:
        return Verdict()
    cfg = get_config(db)
    if cfg["mode"] == "off" or score >= cfg["threshold"]:
        return Verdict()
    if cfg["mode"] == "block":
        return Verdict(blocked=True, message=BLOCK_TEXT)
    return Verdict(flags=[("liveness", f"Possible photo or screen (liveness {score:.2f})")])


def alert_hr(db: Session, employee: Employee, what: str) -> None:
    """Tell every HR Head about a face that failed the check (flagged or refused)."""
    for (hr_id,) in db.query(Employee.id).filter(Employee.role == "admin", Employee.is_active == True).all():  # noqa: E712
        notification_service.notify(db, hr_id, f"Face spoofing alert: {employee.name}", what,
                                    category="attendance", link="/timesheets", commit=False)
    db.commit()
