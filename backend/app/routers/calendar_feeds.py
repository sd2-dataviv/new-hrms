"""
Roadmap 28 P, part 2: calendar feeds.

The person:  GET /calendar-feeds   POST /calendar-feeds {kind} -> {url} (shown once; the old link stops)
             DELETE /calendar-feeds/{kind}
The calendar app (no sign-in, the secret link): GET /public/calendar/{token}.ics
"""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.rate_limit import limiter
from app.models.employee import Employee
from app.services import calendar_feeds as svc

router = APIRouter(prefix="/calendar-feeds", tags=["Calendar feeds"])
public = APIRouter(prefix="/public/calendar", tags=["Calendar feeds"])


class KindIn(BaseModel):
    kind: str


@router.get("")
def my_feeds(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.mine(db, current_user)


@router.post("", status_code=201)
def new_feed(payload: KindIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    from app.services.audit_service import log_action
    from app.services.password_links import trusted_base
    token = svc.make(db, current_user, payload.kind)
    base = trusted_base(request) or str(request.base_url).rstrip("/")
    log_action(db, "calendar_feed_made", current_user.id, {"kind": payload.kind}, request=request,
               resource_type="employee", resource_id=current_user.id)
    url = f"{base}/api/public/calendar/{token}.ics"
    return {"kind": payload.kind, "url": url, "webcal": url.replace("https://", "webcal://").replace("http://", "webcal://")}


@router.delete("/{kind}")
def stop_feed(kind: str, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    from app.services.audit_service import log_action
    stopped = svc.revoke(db, current_user, kind)
    log_action(db, "calendar_feed_stopped", current_user.id, {"kind": kind, "stopped": stopped}, request=request,
               resource_type="employee", resource_id=current_user.id)
    return {"stopped": stopped}


@public.get("/{token}.ics")
@limiter.limit("120/hour")
def feed(token: str, request: Request, db: Session = Depends(get_db)):
    return Response(svc.ics(db, token), media_type="text/calendar; charset=utf-8",
                    headers={"Cache-Control": "private, max-age=900", "Content-Disposition": "inline; filename=calendar.ics"})
