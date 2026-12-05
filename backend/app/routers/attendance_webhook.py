"""
Face-detection webhook receiver.

The attendance model (a separate computer-vision service) POSTs a `user_detected`
event here whenever a registered person is recognized on camera. We map them to
an HR employee by **email** (creating the employee if they don't exist yet) and
mark them **present** for today.

Secured by a shared secret (`ATTENDANCE_WEBHOOK_SECRET` env var) sent in the
`X-Webhook-Secret` header, so only the attendance model can call it.

`seen_at` is set when the model identified someone only after they had walked
past (from the face pictures it kept): the punch is then stamped at that time.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.services import device_service
from app.services.face_events import CLOCK_DRIFT, MAX_SEEN_AGE  # noqa: F401  (kept importable from here)

router = APIRouter(prefix="/attendance", tags=["Attendance"])

def _seen_at(value: str | None) -> datetime | None:
    """`seen_at` as an aware datetime (None = now); 422 if unusable (services/face_events.py)."""
    from app.services import face_events
    try:
        return face_events.parse_seen_at(value)
    except face_events.SeenAtError as err:
        raise HTTPException(422, str(err))


WEBHOOK_SECRET = settings.ATTENDANCE_WEBHOOK_SECRET

class DetectedUser(BaseModel):
    """Payload emitted by the attendance model on a confident recognition."""
    email: EmailStr
    name: str | None = None
    user_id: str | None = None
    confidence: float | None = None
    timestamp: str | None = None
    seen_at: str | None = None        # identified later: when they were on camera
    liveness: float | None = None     # the model's anti-spoof score (LIVENESS=1); None = not checked
    # Phase 7 A (newer face models): which camera saw them, and the face picture (base64 JPEG)
    camera_id: str | None = None
    camera_name: str | None = None
    photo: str | None = None


@router.post("/detected")
def user_detected(
    payload: DetectedUser,
    db: Session = Depends(get_db),
    x_webhook_secret: str | None = Header(default=None),
):
    # 1) Authenticate: the default model's ATTENDANCE_WEBHOOK_SECRET, or a face server's own secret
    known, server = device_service.server_for_secret(db, x_webhook_secret, WEBHOOK_SECRET)
    if not known:
        raise HTTPException(status_code=401, detail="Invalid webhook secret")
    seen_at = _seen_at(payload.seen_at)   # before anyone is auto-created
    from app.services import face_events
    return face_events.process(db, server, {**payload.model_dump(), "score": payload.confidence},
                               via="webhook", seen_at=seen_at)
