"""Roadmap 34 E1: phone (web push) notifications for the signed-in person. Logic in services/push.py.

  GET  /push/me            {enabled, public_key, available, devices}
  PUT  /push/me            {enabled}  the person's on / off switch
  POST /push/subscribe     {endpoint, keys: {p256dh, auth}, sync}  this device
  POST /push/unsubscribe   {endpoint}
  POST /push/test          a test message to my devices
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.employee import Employee
from app.services import push as svc

router = APIRouter(prefix="/push", tags=["Push"])


class Keys(BaseModel):
    p256dh: str = Field(..., max_length=200)
    auth: str = Field(..., max_length=100)


class SubscribeIn(BaseModel):
    endpoint: str = Field(..., max_length=1000)
    keys: Keys
    sync: bool = False


class EndpointIn(BaseModel):
    endpoint: str = Field(..., max_length=1000)


class SwitchIn(BaseModel):
    enabled: bool


def _me(db: Session, user: Employee) -> dict:
    return {
        "enabled": bool(user.push_enabled),
        "available": svc.available(),
        "public_key": svc.public_key(db),
        "devices": [{"id": d.id, "user_agent": d.user_agent, "created_at": d.created_at.isoformat() if d.created_at else None,
                     "last_ok_at": d.last_ok_at.isoformat() if d.last_ok_at else None}
                    for d in svc.devices(db, user)],
    }


@router.get("/me")
def my_push(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return _me(db, current_user)


@router.put("/me")
def set_push(body: SwitchIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    svc.set_enabled(db, current_user, body.enabled)
    return _me(db, current_user)


@router.post("/subscribe")
def subscribe(body: SubscribeIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    args = (db, current_user, body.endpoint, body.keys.p256dh, body.keys.auth, request.headers.get("user-agent"))
    try:
        try:
            svc.subscribe(*args, enable=not body.sync)
        except IntegrityError:        # the same device sent twice at once
            db.rollback()
            svc.subscribe(*args, enable=not body.sync)
    except ValueError as err:
        raise HTTPException(422, str(err))
    return _me(db, current_user)


@router.post("/unsubscribe")
def unsubscribe(body: EndpointIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    svc.unsubscribe(db, current_user, body.endpoint)
    return _me(db, current_user)


@router.post("/test")
def test_push(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    if not current_user.push_enabled or not svc.devices(db, current_user):
        raise HTTPException(409, "Turn on phone notifications on this device first")
    svc.send_later([{"employee_id": current_user.id, "key": "test", "title": "", "body": "", "url": "/my-profile"}])
    return {"ok": True}
