"""Roadmap 28 L: self-service on WhatsApp: the Meta / Twilio webhooks (public, signed) and HR's set-up.
Roadmap 57: the Meta link (verify token, app secret) is the root's, under System Console -> Settings."""
import hmac
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings as app_settings
from app.core.database import get_db
from app.core.dependencies import require_admin, require_full_hr, require_group_hr
from app.models.employee import Employee
from app.models.messaging import MessageLog
from app.services import central_settings, messaging, wa_media
from app.services import wa_selfservice as svc
from app.services.audit_service import log_action

router = APIRouter(prefix="/messaging", tags=["Messaging"])
META_PATH, TWILIO_PATH = "/api/messaging/whatsapp/webhook", "/api/messaging/whatsapp/twilio"


def _addresses(request: Request | None = None) -> dict:
    base = (app_settings.PUBLIC_APP_URL or (str(request.base_url) if request else "")).rstrip("/")
    return {"meta_webhook": base + META_PATH, "twilio_webhook": base + TWILIO_PATH}


SERVER_FIELDS = ("app_secret", "new_verify_token")


def _view(db: Session) -> dict:
    cfg = svc.settings_of(db)
    cfg.pop("verify_token", None)
    return {**cfg, "has_app_secret": bool(svc.app_secret(db)), "managed": True,
            "provider": messaging.settings_of(db).get("provider"), "features_all": list(svc.FEATURES)}


def link_view(db: Session, request: Request | None = None) -> dict:
    """The root's view of the link: both webhook addresses, the verify token, whether the app secret is saved."""
    if not svc.settings_of(db).get("verify_token"):
        svc.save_settings(db, {})
    cfg = svc.settings_of(db)
    return {"verify_token": cfg["verify_token"], "has_app_secret": bool(svc.app_secret(db)), "enabled": cfg["enabled"],
            "provider": messaging.settings_of(db).get("provider"), **_addresses(request)}


def save_link(db: Session, actor: central_settings.Actor, app_secret: str | None, new_verify_token: bool,
              request: Request | None = None) -> dict:
    app_secret = (app_secret or "").strip() or None
    if app_secret:
        actor.not_own({"Meta app secret": app_secret})
    svc.save_settings(db, {"new_verify_token": new_verify_token}, app_secret=app_secret)
    actor.audit(db, "central_settings_changed", {"section": "whatsapp_link", "app_secret": bool(app_secret),
                                                 "new_verify_token": bool(new_verify_token)}, request)
    return link_view(db, request)


class SettingsIn(BaseModel):
    enabled: Optional[bool] = None
    features: Optional[dict[str, bool]] = None
    keep_days: Optional[int] = None
    app_secret: Optional[str] = Field(None, max_length=200)
    new_verify_token: bool = False


class TestIn(BaseModel):
    employee_id: int
    text: Optional[str] = Field(None, max_length=1000)
    option_id: Optional[str] = Field(None, max_length=200)


@router.get("/self-service")
def get_settings(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return _view(db)


@router.put("/self-service")
def put_settings(body: SettingsIn, request: Request, db: Session = Depends(get_db),
                 user: Employee = Depends(require_group_hr)):                    # company-wide: Group HR only
    central_settings.root_only(body.app_secret or body.new_verify_token)
    svc.save_settings(db, body.model_dump(exclude=set(SERVER_FIELDS)))
    log_action(db, "whatsapp_selfservice_settings", user.id, {"enabled": body.enabled, "features": body.features},
               request=request, resource_type="whatsapp")
    return _view(db)


@router.post("/self-service/test")
def test_chat(body: TestIn, db: Session = Depends(get_db), user: Employee = Depends(require_full_hr)):
    """HR types as an employee; the replies come back here. A dry run: nothing is approved, applied or saved."""
    emp = db.get(Employee, body.employee_id)
    if emp is None:
        raise HTTPException(404, "No such employee")
    phone = f"test-{emp.id}"
    replies = svc.handle(db, phone, body.text, body.option_id, provider="test", as_employee=emp)
    return _test_out(db, phone, emp, replies)


@router.post("/self-service/test-file")
async def test_file(employee_id: int = Form(...), text: str = Form(""), file: UploadFile = File(...),
                    db: Session = Depends(get_db), user: Employee = Depends(require_full_hr)):
    """HR's test chat: a photo / file as the employee would send it on WhatsApp."""
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(404, "No such employee")
    data = await file.read(wa_media.MAX_BYTES + 1)
    phone = f"test-{emp.id}"
    media = {"provider": "inline", "data": data, "filename": file.filename, "caption": text[:1000]}
    replies = await run_in_threadpool(svc.handle, db, phone, text[:1000], None, None, "test", emp, media)
    return _test_out(db, phone, emp, replies)


def _test_out(db: Session, phone: str, emp: Employee, replies: list[dict]) -> list[dict]:
    svc.log_test(db, phone, replies, emp.id, svc._lang(emp))
    return [{"kind": r["kind"], "text": r.get("text"), "button": r.get("button"),
             "options": [{"id": o[0], "title": o[1], "description": o[2]} for o in r.get("options") or []],
             "filename": r.get("filename"), "size": len(r["pdf"]) if r.get("pdf") else None} for r in replies]


@router.get("/self-service/conversations")
def conversations(limit: int = 300, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    rows = (db.query(MessageLog).filter((MessageLog.direction == "in") | (MessageLog.event == "selfservice_reply"))
            .order_by(MessageLog.id.desc()).limit(max(1, min(limit, 1000))).all())
    by: dict[str, dict] = {}
    for m in rows:
        c = by.setdefault(m.to, {"phone": m.to, "employee_id": m.employee_id,
                                 "employee": m.employee.name if m.employee else None, "messages": []})
        if c["employee_id"] is None and m.employee_id:
            c["employee_id"], c["employee"] = m.employee_id, m.employee.name if m.employee else None
        c["messages"].append({"id": m.id, "direction": m.direction, "body": m.body, "status": m.status,
                              "provider": m.provider, "error": m.error,
                              "at": m.created_at.isoformat() + "Z" if m.created_at else None})
    for c in by.values():
        c["messages"].reverse()
    return list(by.values())


# ─────────────────────────────────────────────────────────────── the webhooks (no sign-in: signed)

@router.get("/whatsapp/webhook")
def meta_verify(request: Request, db: Session = Depends(get_db)):
    q = request.query_params
    token = svc.settings_of(db).get("verify_token")
    if q.get("hub.mode") == "subscribe" and token and hmac.compare_digest(str(q.get("hub.verify_token") or "").encode(),
                                                                       str(token).encode()):
        return PlainTextResponse(q.get("hub.challenge") or "")
    raise HTTPException(403, "Verification failed")


@router.post("/whatsapp/webhook")
async def meta_webhook(request: Request, db: Session = Depends(get_db)):
    raw = await request.body()
    if not svc.verify_meta(raw, request.headers.get("x-hub-signature-256"), svc.app_secret(db)):
        raise HTTPException(403, "Bad signature")
    try:
        import json
        payload = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(400, "Not JSON") from None
    msgs, stats = svc.parse_meta(payload)
    if stats:
        svc.statuses(db, stats)
    if not svc.settings_of(db)["enabled"]:
        return {"ok": True}
    test = messaging.settings_of(db).get("provider") == "test"
    for m in msgs:
        replies = await run_in_threadpool(svc.handle, db, m["from"], m["text"], m["option"], m["id"],
                                          "test" if test else "meta", None, m.get("media"))
        if replies:
            people = [e for e in svc.find_people(db, m["from"]) if e.is_active]
            emp = people[0] if len(people) == 1 else None
            if test:                                       # the test provider: recorded, nothing sent
                svc.log_test(db, m["from"], replies, emp.id if emp else None, svc._lang(emp))
            else:
                svc.send_meta_later(m["from"], replies, emp.id if emp else None, svc._lang(emp))
    return {"ok": True}


@router.post("/whatsapp/twilio")
async def twilio_webhook(request: Request, db: Session = Depends(get_db)):
    form = {k: v for k, v in (await request.form()).items()}
    url = (app_settings.PUBLIC_APP_URL.rstrip("/") + TWILIO_PATH) if app_settings.PUBLIC_APP_URL else str(request.url)
    if not svc.verify_twilio(url, form, request.headers.get("x-twilio-signature"),
                             messaging._secret(db, messaging.TWILIO_TOKEN)):
        raise HTTPException(403, "Bad signature")
    empty = '<?xml version="1.0" encoding="UTF-8"?><Response></Response>'
    if not svc.settings_of(db)["enabled"]:
        return Response(empty, media_type="application/xml")
    phone = "+" + str(form.get("From") or "").replace("whatsapp:", "").strip().lstrip("+")
    replies = await run_in_threadpool(svc.handle, db, phone, form.get("Body"), form.get("ButtonPayload") or None,
                                      form.get("MessageSid"), "twilio", None, wa_media.from_twilio(form))
    people = [e for e in svc.find_people(db, phone) if e.is_active]
    emp = people[0] if len(people) == 1 else None
    return Response(svc.twiml(db, phone, replies, emp.id if emp else None, svc._lang(emp)) if replies else empty,
                    media_type="application/xml")


@router.get("/whatsapp/file/{token}")
def payslip_file(token: str, db: Session = Depends(get_db)):
    got = svc.open_file(db, token)
    if got is None:
        raise HTTPException(404, "This link has expired")
    pdf, name = got
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})
