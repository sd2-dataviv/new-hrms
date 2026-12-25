"""
Phase 5 (ONB-05, acceptance 4): an outside vendor's journey step, from the link e-mailed to them (no login).

  GET  /public/task/{token}          the step and the joiner (name, designation, site, joining day), its state
  POST /public/task/{token}/done     {note}  marked done once; 410 when the link expired, was replaced or is closed
"""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rate_limit import limiter
from app.services import journey_links as svc

public = APIRouter(prefix="/public/task", tags=["Vendor task links"])


class DoneIn(BaseModel):
    note: str = Field(..., max_length=500)


@public.get("/{token}")
@limiter.limit("60/minute")
def view(token: str, request: Request, db: Session = Depends(get_db)):
    return svc.page(db, token)


@public.post("/{token}/done")
@limiter.limit("20/minute")
def done(token: str, payload: DoneIn, request: Request, db: Session = Depends(get_db)):
    return svc.done(db, token, payload.note, request)
