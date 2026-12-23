"""
WhatsApp / SMS settings and log for HR (Phase 7 B).

  GET  /messaging/settings     the channel, events and which channels are ready (no secrets; the providers'
                               numbers and accounts only for the root, roadmap 57)
  PUT  /messaging/settings     Group HR: the channel and events. Providers, keys and templates are the
                               root's (System Console -> Settings: save() is shared); tokens are sealed
  POST /messaging/test         send the test message to one employee (consent not needed: HR's own check)
  GET  /messaging/log          what was sent (or recorded in test mode), newest first
"""
import re
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.core.langs import LANGS
from app.models.employee import Employee
from app.models.messaging import MessageLog
from app.services import central_settings, messaging, org_scope
from app.services.audit_service import log_action
from app.services.central_settings import Actor

router = APIRouter(prefix="/messaging", tags=["Messaging"])


class MetaIn(BaseModel):
    phone_number_id: Optional[str] = Field(None, max_length=40)
    api_version: Optional[str] = Field(None, max_length=10)


class TwilioIn(BaseModel):
    account_sid: Optional[str] = Field(None, max_length=40)
    from_sms: Optional[str] = Field(None, max_length=20)
    from_whatsapp: Optional[str] = Field(None, max_length=30)
    content_sids: Optional[dict[str, str]] = None     # Phase 9: {"payslip_ready:hi": "HX..."}

    @field_validator("content_sids")
    @classmethod
    def sids(cls, v):
        import re
        if v is None:
            return v
        out = {}
        for k, sid in v.items():
            event, _, lang = k.partition(":")
            if event not in messaging.EVENT_PARAMS or lang not in LANGS:
                raise ValueError(f"content_sids: '{k}' is not event:language (en / hi / ar / ...)")
            sid = (sid or "").strip()
            if sid and not re.fullmatch(r"HX[0-9a-fA-F]{32}", sid):
                raise ValueError(f"content_sids: {k} must be a Content SID like HX + 32 hex characters")
            if sid:
                out[k] = sid
        return out


class AndroidIn(BaseModel):
    """Roadmap 23: the SMS phone (SMS Gateway for Android): its address and the app's username."""
    url: Optional[str] = Field(None, max_length=200)
    username: Optional[str] = Field(None, max_length=80)
    limit_minute: Optional[int] = Field(None, ge=1, le=120)
    limit_day: Optional[int] = Field(None, ge=1, le=5000)

    @field_validator("url")
    @classmethod
    def http_url(cls, v):
        v = (v or "").strip().rstrip("/")
        if v and not v.startswith(("http://", "https://")):
            raise ValueError("The phone's address starts with http:// (e.g. http://192.168.1.50:8080)")
        return v


class GenericIn(BaseModel):
    method: Optional[Literal["GET", "POST"]] = None
    url: Optional[str] = Field(None, max_length=500)
    body: Optional[str] = Field(None, max_length=2000)
    content_type: Optional[Literal["json", "form"]] = None
    success_text: Optional[str] = Field(None, max_length=100)

    @field_validator("url")
    @classmethod
    def https_url(cls, v):
        v = (v or "").strip()
        if v and not v.startswith(("https://", "http://")):
            raise ValueError("The address starts with https://")
        return v


class IndiaIn(BaseModel):
    """Roadmap 24: an Indian SMS aggregator with DLT."""
    mode: Optional[Literal["msg91", "generic"]] = None
    pe_id: Optional[str] = Field(None, max_length=40)
    header: Optional[str] = Field(None, max_length=11)
    templates: Optional[dict[str, str]] = None            # {"login_code:hi": "<template id>"}
    generic: Optional[GenericIn] = None

    @field_validator("templates")
    @classmethod
    def known_templates(cls, v):
        if v is None:
            return v
        out = {}
        for k, tid in v.items():
            event, _, lang = k.partition(":")
            if event not in messaging.DLT_EVENTS or lang not in LANGS:
                raise ValueError(f"templates: '{k}' is not a code message and language (e.g. login_code:hi)")
            out[k] = (tid or "").strip()[:60]
        return out


class SettingsIn(BaseModel):
    provider: Optional[Literal["off", "test", "meta", "twilio"]] = None
    sms_via: Optional[Literal["provider", "android", "india", "off"]] = None       # roadmap 23 / 24
    india: Optional[IndiaIn] = None
    india_key: Optional[str] = Field(None, max_length=300)                       # write-only
    android: Optional[AndroidIn] = None
    android_password: Optional[str] = Field(None, max_length=200)                # write-only
    channel: Optional[Literal["whatsapp", "sms"]] = None
    events: Optional[dict[str, bool]] = None
    templates: Optional[dict[str, str]] = None
    meta: Optional[MetaIn] = None
    twilio: Optional[TwilioIn] = None
    meta_token: Optional[str] = Field(None, max_length=600)      # write-only
    twilio_token: Optional[str] = Field(None, max_length=100)    # write-only

    @field_validator("events", "templates")
    @classmethod
    def known(cls, v):
        if v is not None:
            bad = [k for k in v if k not in messaging.EVENTS]
            if bad:
                raise ValueError(f"Unknown event(s): {', '.join(bad)}")
        return v


def _report_url(cfg: dict) -> str | None:
    """Roadmap 24: where the aggregator sends delivery reports (it must reach this server)."""
    from app.core.config import settings
    secret = (cfg.get("india") or {}).get("report_secret")
    base = (settings.PUBLIC_APP_URL or "").strip().rstrip("/")
    return f"{base}/api/messaging/sms-report/{secret}" if secret and base else (
        f"/api/messaging/sms-report/{secret}" if secret else None)


SERVER_FIELDS = ("provider", "sms_via", "india", "india_key", "android", "android_password", "templates", "meta",
                 "twilio", "meta_token", "twilio_token")


def _view(db: Session, root: bool = False) -> dict:
    cfg = messaging.settings_of(db)
    state = {"provider": cfg["provider"], "sms_via": cfg.get("sms_via"), "channel": cfg["channel"],
             "events": cfg["events"], "event_labels": messaging.EVENT_LABELS, "event_params": messaging.EVENT_PARAMS,
             "has_meta_token": messaging.has_secret(db, messaging.META_TOKEN),
             "has_twilio_token": messaging.has_secret(db, messaging.TWILIO_TOKEN),
             "has_android_password": messaging.has_secret(db, messaging.ANDROID_PASSWORD),
             "has_india_key": messaging.has_secret(db, messaging.INDIA_KEY),
             "channels_ready": {c: messaging.provider_for(db, c, cfg) for c in ("whatsapp", "sms")}}
    if not root:
        return {**state, "managed": True}
    return {**cfg, **state, "dlt_rows": messaging.dlt_rows(), "report_url": _report_url(cfg)}


def _group_hr(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)) -> Employee:
    if not org_scope.is_group_hr(db, current_user):
        raise HTTPException(403, "Only Group HR can change the messaging settings")
    return current_user


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return _view(db)


@router.put("/settings")
def put_settings(payload: SettingsIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(_group_hr)):
    central_settings.root_only([f for f in SERVER_FIELDS if getattr(payload, f) is not None])
    save(db, payload, Actor(current_user), request)
    return _view(db)


def save(db: Session, payload: SettingsIn, actor: Actor, request: Request | None = None) -> None:
    actor.not_own({"Meta access token": payload.meta_token, "Twilio auth token": payload.twilio_token,
                   "SMS gateway password": payload.android_password, "SMS provider key": payload.india_key})
    data = {k: v for k, v in payload.model_dump(exclude_unset=True, exclude={
        "meta_token", "twilio_token", "android_password", "india_key"}).items() if v is not None}
    if data.get("india") is not None:
        india = {k: v for k, v in data["india"].items() if v is not None}
        if isinstance(india.get("generic"), dict):
            india["generic"] = {k: v for k, v in india["generic"].items() if v is not None}
        data["india"] = india
    if data.get("android") is not None:
        data["android"] = {k: v for k, v in data["android"].items() if v is not None}
    for k in ("meta", "twilio"):
        if k in data and data[k] is not None:
            data[k] = {kk: (vv if isinstance(vv, dict) else (vv or "").strip())    # content_sids is a dict
                       for kk, vv in data[k].items() if vv is not None}
    messaging.save_settings(db, data, meta_token=payload.meta_token, twilio_token=payload.twilio_token,
                            android_password=payload.android_password, india_key=payload.india_key)
    actor.audit(db, "messaging_settings_changed",
                {**{k: v for k, v in data.items() if k not in ("templates",)},
                 "meta_token_changed": bool(payload.meta_token), "twilio_token_changed": bool(payload.twilio_token),
                 "android_password_changed": bool(payload.android_password),
                 "india_key_changed": bool(payload.india_key)},
                request=request, resource_type="settings")


class TestIn(BaseModel):
    employee_id: int
    channel: Optional[Literal["whatsapp", "sms"]] = None      # roadmap 23: "Send test SMS" / "Send test WhatsApp"


SIGN_IN_CODES = ("login_code", "reset_code", "candidate_otp", "applicant_otp", "sign_code")  # one person's own codes: never readable by another


def _log_view(m: MessageLog) -> dict:
    masked = m.to[:3] + "•" * (len(m.to) - 7) + m.to[-4:] if len(m.to) > 7 else m.to     # +91••••••3210
    body = m.body
    if m.event in SIGN_IN_CODES and body:
        body = re.sub(r"\b\d{4,8}\b", "••••••", body)
    return {"id": m.id, "employee_id": m.employee_id, "employee_name": m.employee.name if m.employee else None,
            "candidate_id": m.candidate_id,
            "channel": m.channel, "to": masked, "event": m.event, "language": m.language, "template": m.template,
            "body": body, "status": m.status, "provider": m.provider, "error": m.error,
            "created_at": m.created_at.isoformat() if m.created_at else None,
            "sent_at": m.sent_at.isoformat() if m.sent_at else None}


@router.post("/test")
def send_test(payload: TestIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_admin)):
    emp = db.get(Employee, payload.employee_id)
    if emp is None:
        raise HTTPException(404, "Employee not found")
    if not emp.phone:
        raise HTTPException(400, f"{emp.name} has no phone number (Employees page)")
    if messaging.settings_of(db)["provider"] == "off" and not messaging.phone_channels(db):   # roadmap 23
        raise HTTPException(400, "Messaging is off: choose Test mode or a provider first")
    if payload.channel and not messaging.provider_for(db, payload.channel):
        raise HTTPException(400, "SMS is not set up: ask your system admin (System Console → Settings)"
                            if payload.channel == "sms" else
                            "WhatsApp is not set up: ask your system admin (System Console → Settings)")
    log = messaging.notify_employee(db, emp, "test", background=False, channel=payload.channel)
    if log is None:
        raise HTTPException(400, f"{emp.name}'s phone number can't be used (save it with the country code)")
    log_action(db, "messaging_test_sent", current_user.id, {"employee_id": emp.id, "status": log.status},
               request=request, resource_type="message", resource_id=log.id)
    db.refresh(log)
    return _log_view(log)


@router.get("/log")
def message_log(status: Optional[str] = None, event: Optional[str] = None, candidate_id: Optional[int] = None,
                db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    q = db.query(MessageLog).options(joinedload(MessageLog.employee))
    if candidate_id:
        q = q.filter(MessageLog.candidate_id == candidate_id)
    if status:
        q = q.filter(MessageLog.status == status)
    if event:
        q = q.filter(MessageLog.event == event)
    return [_log_view(m) for m in q.order_by(MessageLog.id.desc()).limit(300)]


# ─────────────────────────────────────────────────────────────── roadmap 24: DLT

@router.get("/dlt-templates.xlsx")
def dlt_templates(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    """The exact texts to register on DLT (one row per code message and language)."""
    from fastapi.responses import Response
    from app.services import excel
    cfg = messaging.settings_of(db)
    book = excel.Book()
    rows = [[r["label"], r["event"], r["language"], "Unicode" if r["unicode"] else "Plain",
             "Service Implicit", r["text"], ", ".join(r["vars"]),
             messaging.india_template(cfg, r["event"], r["language"]) or ""] for r in messaging.dlt_rows()]
    book.sheet("DLT templates", ["Message", "Key", "Language", "Type", "DLT category", "Template text (register exactly)",
                                 "Values, in order", "Template ID (once approved)"], rows,
               note="Register each text on your DLT portal exactly as shown: {#var#} is where the code goes. "
                    "Hindi and Arabic are Unicode templates. Then type each approved template ID on the Messaging page.")
    return Response(book.bytes(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="dlt-templates.xlsx"'})


@router.post("/sms-report/{secret}")
async def sms_report(secret: str, request: Request, db: Session = Depends(get_db)):
    """The aggregator's delivery reports (public; the secret in the address is the check). Always 200
    for a known secret, so the aggregator never pauses the webhook over one odd report."""
    import hmac as _hmac
    want = (messaging.settings_of(db).get("india") or {}).get("report_secret") or ""
    if not want or not _hmac.compare_digest(want.encode(), (secret or "").encode()):        # bytes: any text
        raise HTTPException(404, "Not found")
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001
        form = await request.form()
        payload = dict(form)
    return {"updated": messaging.india_report(db, payload)}
