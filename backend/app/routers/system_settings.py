"""Roadmap 57: Central Settings, the system console's Settings tab (root only, for the whole install).

  GET/PUT /api/system/settings/ai, POST .../ai/test                 the AI server, its key and models
  GET/POST /api/system/settings/face-servers, PUT/DELETE .../{id}   face models; POST .../{id}/secret | check
  GET/PUT /api/system/settings/messaging, POST .../messaging/test   WhatsApp / SMS providers and their keys
  GET     /api/system/settings/messaging/dlt-templates.xlsx         the texts to register on DLT (India)
  GET/PUT /api/system/settings/whatsapp-link                       incoming WhatsApp: verify token, app secret
  GET/PUT/DELETE /api/system/settings/email, POST .../email/test    the mail server (DELETE: back to .env)
  GET/PUT /api/system/settings/alerts                               where IT alerts go
  GET/PUT /api/system/settings/scanner                              the virus scanner
  GET     /api/system/settings/backup                               the backups' state (key and schedule: server)
Keys and passwords are never returned (set, or the last 4 characters). Tests send no employee data.
Every change is audited with its section, never the secret. HR sees the state on its own pages.
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.models.system_user import SystemUser
from app.routers import ai_settings, devices, messaging as messaging_router, wa_selfservice
from app.services import central_settings, messaging, monitoring, system_root
from app.services.central_settings import Actor

router = APIRouter(prefix="/system/settings", tags=["System settings"])
Root = system_root.current


def _root(root: SystemUser) -> Actor:
    return Actor(root, root=True)


# ─────────────────────────────────────────────────────────────── the AI server

class AIServerIn(BaseModel):
    url: Optional[str] = Field(default=None, max_length=300)        # "" = back to OLLAMA_URL in .env
    api_key: Optional[str] = Field(default=None, max_length=300)    # omit to keep; "" = none
    model: Optional[str] = Field(default=None, max_length=200)      # "" = Auto
    ocr_model: Optional[str] = Field(default=None, max_length=200)  # "" = Auto


@router.get("/ai")
def get_ai(refresh: bool = False, db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return ai_settings._view(db, refresh, root=True)


@router.put("/ai")
def put_ai(payload: AIServerIn, request: Request, db: Session = Depends(get_db), root: SystemUser = Depends(Root)):
    changed = ai_settings.save(db, ai_settings.AISettingsIn(**payload.model_dump(exclude_unset=True)), _root(root),
                               request)
    return ai_settings._view(db, refresh=changed, root=True)


@router.post("/ai/test")
def test_ai(db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return ai_settings.test_model(db, None)


# ─────────────────────────────────────────────────────────────── face models

@router.get("/face-servers")
def list_face_servers(db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return devices.server_list(db, root=True)


@router.post("/face-servers", status_code=201)
def add_face_server(payload: devices.ServerIn, request: Request, db: Session = Depends(get_db),
                    root: SystemUser = Depends(Root)):
    return devices.add(db, payload, _root(root), request)


@router.put("/face-servers/{server_id}")
def update_face_server(server_id: int, payload: devices.ServerUpdate, request: Request,
                       db: Session = Depends(get_db), root: SystemUser = Depends(Root)):
    return devices.update(db, server_id, payload, _root(root), request)


@router.post("/face-servers/{server_id}/secret")
def face_server_secret(server_id: int, request: Request, db: Session = Depends(get_db),
                       root: SystemUser = Depends(Root)):
    return devices.new_secret(db, server_id, _root(root), request)


@router.post("/face-servers/{server_id}/check")
def check_face_server(server_id: int, db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return devices.check(db, server_id)


@router.delete("/face-servers/{server_id}", status_code=204)
def delete_face_server(server_id: int, request: Request, db: Session = Depends(get_db),
                       root: SystemUser = Depends(Root)):
    devices.remove(db, server_id, _root(root), request)
    return Response(status_code=204)


# ─────────────────────────────────────────────────────────────── WhatsApp / SMS

@router.get("/messaging")
def get_messaging(db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return messaging_router._view(db, root=True)


@router.put("/messaging")
def put_messaging(payload: messaging_router.SettingsIn, request: Request, db: Session = Depends(get_db),
                  root: SystemUser = Depends(Root)):
    messaging_router.save(db, payload, _root(root), request)
    return messaging_router._view(db, root=True)


@router.get("/messaging/dlt-templates.xlsx")
def messaging_dlt_templates(db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return messaging_router.dlt_templates(db, None)


class PhoneTestIn(BaseModel):
    phone: str = Field(..., min_length=8, max_length=20)     # with the country code: +9198...
    channel: Optional[Literal["whatsapp", "sms"]] = None


@router.post("/messaging/test")
def test_messaging(payload: PhoneTestIn, request: Request, db: Session = Depends(get_db),
                   root: SystemUser = Depends(Root)):
    phone = payload.phone.strip().replace(" ", "")
    if not phone.startswith("+") or not phone[1:].isdigit():
        raise AppError(422, [{"loc": ["body", "phone"], "msg": "Type the number with its country code, like "
                              "+919876543210", "type": "value_error"}], "invalid")
    if messaging.settings_of(db)["provider"] == "off" and not messaging.phone_channels(db):
        raise AppError(400, "Messaging is off: choose Test mode or a provider first", "messaging_off")
    if payload.channel and not messaging.provider_for(db, payload.channel):
        raise AppError(400, "SMS is not set up yet" if payload.channel == "sms" else "WhatsApp is not set up yet",
                       "channel_not_set")
    log = messaging.notify_phone(db, phone, None, "test", background=False, channel=payload.channel,
                                 name="System Admin")
    if log is None:
        raise AppError(400, "This number can't be used", "bad_number")
    db.refresh(log)
    _root(root).audit(db, "central_settings_tested", {"section": "messaging", "status": log.status},
                      request=request, resource_type="message", resource_id=log.id)
    return {"ok": log.status in ("sent", "delivered", "read", "test"), "status": log.status,
            "channel": log.channel, "provider": log.provider, "error": log.error}


class WaLinkIn(BaseModel):
    app_secret: Optional[str] = Field(None, max_length=200)
    new_verify_token: bool = False


@router.get("/whatsapp-link")
def get_whatsapp_link(request: Request, db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return wa_selfservice.link_view(db, request)


@router.put("/whatsapp-link")
def put_whatsapp_link(payload: WaLinkIn, request: Request, db: Session = Depends(get_db),
                      root: SystemUser = Depends(Root)):
    return wa_selfservice.save_link(db, _root(root), payload.app_secret, payload.new_verify_token, request)


# ─────────────────────────────────────────────────────────────── e-mail (SMTP)

class EmailIn(BaseModel):
    host: str = Field(..., min_length=3, max_length=253)
    port: int = Field(587, ge=1, le=65535)
    user: str = Field(..., min_length=1, max_length=254)
    password: Optional[str] = Field(None, max_length=256)    # omit to keep the saved one (same server and user)
    from_name: str = Field("HR Manager", max_length=80)
    security: Literal["starttls", "ssl"] = "starttls"


@router.get("/email")
def get_email(db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return central_settings.smtp_view(db)


@router.put("/email")
def put_email(payload: EmailIn, request: Request, db: Session = Depends(get_db), root: SystemUser = Depends(Root)):
    return central_settings.save_smtp(db, _root(root), payload.model_dump(exclude={"password"}), payload.password,
                                      request)


@router.delete("/email")
def email_back_to_env(request: Request, db: Session = Depends(get_db), root: SystemUser = Depends(Root)):
    return central_settings.use_env_smtp(db, _root(root), request)


class EmailTestIn(BaseModel):
    to: EmailStr


@router.post("/email/test")
def test_email(payload: EmailTestIn, request: Request, db: Session = Depends(get_db),
               root: SystemUser = Depends(Root)):
    return central_settings.send_test(db, _root(root), str(payload.to), request)


# ─────────────────────────────────────────────────────────────── alerts to IT

class AlertsIn(BaseModel):
    it_email: Optional[EmailStr] = None      # none: alerts in the app only
    use_env: bool = False                    # back to IT_ALERT_EMAIL in .env


@router.get("/alerts")
def get_alerts(db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return central_settings.alerts_view(db)


@router.put("/alerts")
def put_alerts(payload: AlertsIn, request: Request, db: Session = Depends(get_db), root: SystemUser = Depends(Root)):
    it_email = None if payload.use_env else str(payload.it_email or "")
    return central_settings.save_alerts(db, _root(root), it_email, request)


# ─────────────────────────────────────────────────────────────── the virus scanner

class ScannerIn(BaseModel):
    host: str = Field("", max_length=253)    # "" = uploads are not scanned
    port: int = Field(3310, ge=1, le=65535)
    use_env: bool = False                    # back to CLAMAV_HOST / CLAMAV_PORT in .env


@router.get("/scanner")
def get_scanner(db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return central_settings.scanner_view(db)


@router.put("/scanner")
def put_scanner(payload: ScannerIn, request: Request, db: Session = Depends(get_db), root: SystemUser = Depends(Root)):
    return central_settings.save_scanner(db, _root(root), None if payload.use_env else payload.host,
                                         payload.port, request)


# ─────────────────────────────────────────────────────────────── backups

@router.get("/backup")
def get_backup(db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return monitoring.backup_state(db)
