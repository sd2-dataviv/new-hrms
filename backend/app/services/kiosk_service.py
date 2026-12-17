"""
Shared tablet kiosks: pairing, device tokens and the short-lived punch ticket.

Pairing: HR adds a kiosk and gets a 6-digit code (PAIR_MINUTES, once). The
tablet trades it for a device token (POST /kiosk/pair). Only SHA-256 hashes
of the code and the token are stored, so a database leak gives neither.

Punching is two steps so a passer-by is never punched by accident:
  1. /kiosk/identify: the tablet sends a camera frame; the HRMS asks the face
     model who it is and answers with that person's allowed punches and a
     ticket: a JWT (typ "kiosk_ticket", no "sub", so it can't be used as a
     sign-in token) naming the kiosk, the employee and the face score, valid
     TICKET_SECONDS.
  2. /kiosk/punch: the person taps a punch; the ticket proves the face was
     recognised at this kiosk moments ago.
"""
import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Header, HTTPException
import jwt
from jwt import PyJWTError as JWTError
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.employee import Employee
from app.models.kiosk import KioskDevice

PAIR_MINUTES = 10
TICKET_SECONDS = 30
SEEN_EVERY = timedelta(seconds=60)    # how often last_seen_at is written
TICKET_TYP = "kiosk_ticket"


def sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_pair_code(kiosk: KioskDevice) -> str:
    code = f"{secrets.randbelow(1_000_000):06d}"
    kiosk.pair_code_hash = sha(code)
    kiosk.pair_expires_at = utcnow() + timedelta(minutes=PAIR_MINUTES)
    return code


def pair(db: Session, code: str) -> tuple[KioskDevice, str]:
    """The kiosk whose live code this is, now holding a new token (returned once)."""
    code = (code or "").strip()
    kiosk = None
    if len(code) == 6 and code.isdigit():
        kiosk = (db.query(KioskDevice)
                 .filter(KioskDevice.pair_code_hash == sha(code), KioskDevice.revoked_at.is_(None))
                 .first())
    if kiosk is None or kiosk.pair_expires_at is None or kiosk.pair_expires_at < utcnow():
        raise HTTPException(400, "That code is wrong or has expired. Ask HR for a new one.")
    token = secrets.token_urlsafe(32)
    kiosk.token_hash = sha(token)
    kiosk.pair_code_hash = kiosk.pair_expires_at = None
    kiosk.paired_at = kiosk.last_seen_at = utcnow()
    db.commit()
    return kiosk, token


def status_of(k: KioskDevice) -> str:
    if k.revoked_at is not None:
        return "revoked"
    if k.token_hash:
        return "paired"
    if k.pair_expires_at and k.pair_expires_at > utcnow():
        return "waiting"       # a code is live: enter it on the tablet
    return "code_expired"


def view(k: KioskDevice) -> dict:
    return {
        "id": k.id, "name": k.name, "location_id": k.location_id,
        "location": k.location.name if k.location else None,
        "status": status_of(k),
        "pair_expires_at": k.pair_expires_at.isoformat() + "Z" if k.pair_expires_at and status_of(k) == "waiting" else None,
        "paired_at": k.paired_at.isoformat() + "Z" if k.paired_at else None,
        "last_seen_at": k.last_seen_at.isoformat() + "Z" if k.last_seen_at else None,
        "last_lat": k.last_lat, "last_lng": k.last_lng,
        "revoked_at": k.revoked_at.isoformat() + "Z" if k.revoked_at else None,
    }


def current_kiosk(x_kiosk_token: str | None = Header(None), db: Session = Depends(get_db)) -> KioskDevice:
    """The paired kiosk sending this request (header X-Kiosk-Token), else 401."""
    kiosk = None
    if x_kiosk_token:
        kiosk = db.query(KioskDevice).filter(KioskDevice.token_hash == sha(x_kiosk_token)).first()
    if kiosk is None or kiosk.revoked_at is not None:
        raise HTTPException(401, "This kiosk is not paired (or HR unpaired it). Pair it again with a new code.")
    if kiosk.location is None or not kiosk.location.is_active:
        raise HTTPException(403, "This kiosk's site is no longer active. Ask HR to move it to another site.")
    now = utcnow()
    if kiosk.last_seen_at is None or now - kiosk.last_seen_at > SEEN_EVERY:
        kiosk.last_seen_at = now
        db.commit()
    return kiosk


def note_position(db: Session, kiosk: KioskDevice, lat: float | None, lng: float | None) -> None:
    if lat is not None and lng is not None and (kiosk.last_lat, kiosk.last_lng) != (lat, lng):
        kiosk.last_lat, kiosk.last_lng = lat, lng
        db.commit()


# ─────────────────────────────────────────────────────────────── tickets

@dataclass
class Ticket:
    kiosk_id: int
    employee_id: int
    score: float
    liveness: float | None
    photo: str | None = None          # 46 A: the held face frame (selfie_photos.hold)


def issue_ticket(kiosk: KioskDevice, employee: Employee, score: float, liveness: float | None,
                 photo: str | None = None) -> str:
    exp = datetime.now(timezone.utc) + timedelta(seconds=TICKET_SECONDS)
    return jwt.encode({"typ": TICKET_TYP, "kid": kiosk.id, "emp": employee.id, "score": score,
                       "live": liveness, "ph": photo, "exp": exp}, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def read_ticket(token: str, kiosk: KioskDevice) -> Ticket:
    try:
        claims = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        raise HTTPException(401, "Too slow: look at the camera again.")
    if claims.get("typ") != TICKET_TYP or claims.get("kid") != kiosk.id or "sub" in claims:
        raise HTTPException(401, "This ticket is not from this kiosk.")
    return Ticket(kiosk.id, int(claims["emp"]), float(claims.get("score") or 0), claims.get("live"), claims.get("ph"))


# ─────────────────────────────────────────────────────────────── faces

def recognised_employees(db: Session, faces: list[dict], min_score: float) -> list[tuple[Employee, dict]]:
    """The active employees the model recognised (linked face, score >= min_score),
    best match first, each once."""
    by_email = {}
    for f in faces:
        email = ((f.get("employee") or {}).get("email") or "").lower()
        if f.get("recognised") and email and f.get("score", 0) >= min_score:
            if email not in by_email or f["score"] > by_email[email]["score"]:
                by_email[email] = f
    if not by_email:
        return []
    emps = {e.email.lower(): e for e in db.query(Employee).filter(
        func.lower(Employee.email).in_(list(by_email)), Employee.is_active == True).all()}  # noqa: E712
    out = [(emps[m], f) for m, f in by_email.items() if m in emps]
    return sorted(out, key=lambda x: -x[1]["score"])
