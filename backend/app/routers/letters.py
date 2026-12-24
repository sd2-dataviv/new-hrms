"""
48 A5: the letters a company's authorised signatory has to sign (any signed-in person; only their own).

  GET  /letters/to-sign
  GET  /letters/{id}              the letter and what to know before signing
  POST /letters/{id}/sign         {drawing}
  POST /letters/{id}/send-back    {note}
"""
from typing import Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.candidate import Offer
from app.models.employee import Employee
from app.services import candidates, signatories
from app.services.audit_service import log_action

router = APIRouter(prefix="/letters", tags=["Letters to sign"])


class SignIn(BaseModel):
    drawing: Optional[str] = Field(None, max_length=420_000)


class SendBackIn(BaseModel):
    note: str = Field("", max_length=300)


def _view(db: Session, o: Offer, full: bool = False) -> dict:
    t, c = o.terms or {}, o.candidate
    sign = t.get("sign") or {}
    by = signatories.person(db, sign.get("asked_by"))
    out = {"id": o.id, "kind": o.kind, "what": signatories.what(o), "candidate": c.name, "designation": c.designation,
           "joining_date": c.joining_date.isoformat() if c.joining_date else None, "ref_no": candidates.ref_of(o),
           "company": t.get("company"), "signatory": t.get("signatory"), "asked_by": by.name if by else None,
           "asked_at": sign.get("asked_at"), "override": signatories.override_text(db, o),
           "above_band": signatories.band_text(o),
           "status": sign.get("status") if o.status in ("draft", "sent", "accepted") else o.status}
    if full:
        out["html"] = o.html
    return out


@router.get("/to-sign")
def to_sign(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return [_view(db, o) for o in signatories.waiting_for(db, user)]


@router.get("/{oid}")
def letter(oid: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return _view(db, signatories.for_person(db, user, oid), full=True)


@router.post("/{oid}/sign")
def sign(oid: int, payload: SignIn, request: Request, db: Session = Depends(get_db),
         user: Employee = Depends(get_current_user)):
    o = signatories.for_person(db, user, oid)
    signatories.sign(db, o, user, candidates.drawing_bytes(payload.drawing))
    log_action(db, "letter_signed_for_company", user.id, {"candidate": o.candidate.name, "ref": candidates.ref_of(o),
                                                          "authority": o.terms["signatory"]["authority"],
                                                          "override": o.terms["sign"]["override_seen"]},
               request=request, resource_type="offer", resource_id=o.id)
    return _view(db, o)


@router.post("/{oid}/send-back")
def send_back(oid: int, payload: SendBackIn, request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(get_current_user)):
    o = signatories.for_person(db, user, oid)
    signatories.send_back(db, o, user, payload.note)
    log_action(db, "letter_sent_back", user.id, {"candidate": o.candidate.name, "note": payload.note}, request=request,
               resource_type="offer", resource_id=o.id)
    return _view(db, o)
