"""AI-3 (2026-11-26): the HRMS side of outside AI apps on /mcp: the consent page, "Connected apps", and HR's
list of apps (approve, block, allow changes) and settings. The OAuth protocol itself is on /mcp/* (app/mcp/auth.py)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import ensure_may_manage_hr_access, get_current_user
from app.models.employee import Employee
from app.services import mcp_oauth as svc

router = APIRouter(prefix="/oauth", tags=["AI apps (MCP OAuth)"])


def _hr(request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)) -> Employee:
    """2026-12-08 sweep: an AI app acts for people, so (as HR access) full Group HR only."""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Only HR can manage AI apps")
    ensure_may_manage_hr_access(user, db, request, reason="ai_apps")
    return user


def _do(fn, *a, **k):
    try:
        return fn(*a, **k)
    except svc.OAuthRefused as e:
        raise HTTPException(status_code=e.status if e.status != 400 else 422, detail=str(e))


class AllowBody(BaseModel):
    approve_app: bool = False


@router.get("/requests/{rid}")
def consent_view(rid: str, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return _do(svc.request_view, db, user, rid)


@router.post("/requests/{rid}/allow")
def consent_allow(rid: str, body: AllowBody, request: Request, db: Session = Depends(get_db),
                  user: Employee = Depends(get_current_user)):
    return {"redirect": _do(svc.allow, db, user, rid, body.approve_app, request=request)}


@router.post("/requests/{rid}/deny")
def consent_deny(rid: str, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return {"redirect": _do(svc.deny, db, user, rid, request=request)}


@router.get("/connected")
def my_connected_apps(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return {"apps": svc.grants_of(db, user.id), "mcp_url": svc.resource_url(), "may_connect": svc.may_connect(db, user)}


@router.delete("/connected/{grant_id}")
def disconnect(grant_id: int, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    _do(svc.disconnect, db, user, grant_id, request=request)
    return {"ok": True}


# ─────────────────────────────────────────────────────────────── HR

class ClientChange(BaseModel):
    status: str | None = None
    allow_write: bool | None = None


class SettingsChange(BaseModel):
    who_can_connect: str | None = None
    registration_open: bool | None = None


@router.get("/apps")
def apps(db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    return {"apps": svc.list_clients(db), "connections": svc.grants_of(db), "settings": svc.get_settings(db),
            "mcp_url": svc.resource_url()}


@router.put("/apps/{client_id}")
def change_app(client_id: str, body: ClientChange, request: Request, db: Session = Depends(get_db),
               user: Employee = Depends(_hr)):
    c = _do(svc.set_client, db, user, client_id, body.status, body.allow_write, request=request)
    return {"id": c.id, "status": c.status, "allow_write": c.allow_write}


@router.put("/settings")
def change_settings(body: SettingsChange, request: Request, db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    return _do(svc.put_settings, db, user, body.model_dump(exclude_none=True), request=request)


@router.post("/disconnect-all")
def disconnect_all(request: Request, db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    return {"disconnected": svc.disconnect_all(db, user, request=request)}
