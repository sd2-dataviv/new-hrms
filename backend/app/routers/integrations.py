"""
Phase 8 B: integrations (HR).

  GET/PUT /integrations/accounting                 ledger names for the payroll journal
  GET     /integrations/journal?entity_id&year&month          the journal (final payroll)
  GET     /integrations/journal.xml / journal.csv            Tally XML / GL CSV
  GET/POST /integrations/api-keys, DELETE /integrations/api-keys/{id}   ERP keys (shown once)
  GET     /integrations/webhook-events
  GET/POST /integrations/webhooks, PUT/DELETE /integrations/webhooks/{id}
  POST    /integrations/webhooks/{id}/test, GET /integrations/webhooks/{id}/deliveries
  §66 phase 6, dead letters (deliveries that failed a day of tries):
  GET     /integrations/webhooks/dead-letters             every webhook's, newest first
  POST    /integrations/webhooks/deliveries/{id}/replay   POST .../dead-letters/replay-all?webhook_id=
  POST    /integrations/webhooks/deliveries/{id}/discard  {reason}
"""
import hashlib
import secrets
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin, require_full_hr
from app.models.employee import Employee
from app.models.integrations import API_SCOPES, ApiKey, Webhook, WebhookDelivery
from app.models.org import LegalEntity
from app.services import accounting, secretbox, webhooks
from app.services.audit_service import log_action

router = APIRouter(prefix="/integrations", tags=["Integrations"])


def require_group_admin(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)) -> Employee:
    """Webhooks and chat channels send every entity's events: Group HR only (as API keys)."""
    from app.services import org_scope
    if not org_scope.is_group_hr(db, current_user):
        raise HTTPException(403, "Webhooks and chat channels reach every entity: only Group HR (an HR Head not "
                                 "limited to some entities) can see or change them")
    return current_user


def _iso(d):
    return d.isoformat() + "Z" if d else None


# ─────────────────────────────────────────────────────────────── accounting

class LedgersIn(BaseModel):
    ledgers: dict[str, str] = {}
    tally_cost_centres: Optional[bool] = None          # Phase 8 D
    cost_category: Optional[str] = Field(None, max_length=100)


def _accounting_view(db: Session) -> dict:
    return {"ledgers": accounting.ledgers(db), "defaults": accounting.DEFAULT_LEDGERS, "labels": accounting.LABELS,
            **accounting.options(db)}


@router.get("/accounting")
def get_accounting(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return _accounting_view(db)


@router.put("/accounting")
def put_accounting(payload: LedgersIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    unknown = set(payload.ledgers) - set(accounting.DEFAULT_LEDGERS)
    if unknown:
        raise HTTPException(422, f"Unknown ledger(s): {', '.join(sorted(unknown))}")
    opts = {k: v for k, v in (("tally_cost_centres", payload.tally_cost_centres),
                              ("cost_category", payload.cost_category)) if v is not None}
    saved = accounting.save_ledgers(db, payload.ledgers, opts)
    log_action(db, "accounting_ledgers_changed", current_user.id, {**saved, **opts}, request=request,
               resource_type="settings")
    return _accounting_view(db)


def _journal(db: Session, entity_id: int, year: int, month: int) -> dict:
    if not (1 <= month <= 12 and 2000 <= year <= 2100):
        raise HTTPException(400, "Give a month 1-12 and a year")
    from app.services import org_scope
    ent = db.get(LegalEntity, entity_id)
    if ent is None:
        raise HTTPException(404, "Entity not found")
    org_scope.ensure_entity(db, entity_id)
    j = accounting.journal(db, ent, year, month)
    if not j["records"] and not j.get("bills") and not j.get("advances") and not j.get("claims_now"):
        raise HTTPException(400, f"No final payroll for {ent.name} in {month:02d}/{year}"
                                 + (f" ({j['drafts']} still draft: finalise them on Payroll → Run payroll)" if j["drafts"] else ""))
    return j


@router.get("/journal")
def journal(entity_id: int, year: int, month: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return _journal(db, entity_id, year, month)


@router.get("/journal.xml")
def journal_xml(entity_id: int, year: int, month: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    j = _journal(db, entity_id, year, month)
    log_action(db, "journal_exported", current_user.id, {"format": "tally", "entity": j["entity"], "year": year,
                                                         "month": month}, request=request, resource_type="payroll")
    o = accounting.options(db)
    return Response(accounting.tally_xml(j, o["tally_cost_centres"], o["cost_category"]), media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="Tally_payroll_{year}_{month:02d}_{entity_id}.xml"'})


@router.get("/journal.csv")
def journal_csv(entity_id: int, year: int, month: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    j = _journal(db, entity_id, year, month)
    log_action(db, "journal_exported", current_user.id, {"format": "csv", "entity": j["entity"], "year": year,
                                                         "month": month}, request=request, resource_type="payroll")
    return Response(accounting.gl_csv(j), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="GL_payroll_{year}_{month:02d}_{entity_id}.csv"'})


# ─────────────────────────────────────────────────────────────── API keys

class KeyIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    scopes: list[str] = Field(..., min_length=1)

    @field_validator("scopes")
    @classmethod
    def known(cls, v):
        bad = [s for s in v if s not in API_SCOPES]
        if bad:
            raise ValueError(f"Unknown scope(s): {', '.join(bad)}; one of {', '.join(API_SCOPES)}")
        return sorted(set(v))


def _key_view(k: ApiKey, names: dict) -> dict:
    return {"id": k.id, "name": k.name, "prefix": k.prefix, "scopes": k.scopes or [], "created_at": _iso(k.created_at),
            "created_by": names.get(k.created_by), "last_used_at": _iso(k.last_used_at),
            "revoked_at": _iso(k.revoked_at)}


def _names(db, ids):
    return {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_([i for i in ids if i] or [-1]))}


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


# 2026-12-08 sweep: a key gets only the scopes its maker holds. Scope: (custom-role area, level, switches)
SCOPE_NEEDS = {
    "employees": ("employees", "view", ("download", "sens_personal")),
    "employees_write": ("employees", "change", ("sens_bank", "sens_tax", "sens_personal")),
    "attendance": ("attendance", "view", ("download",)),
    "leaves": ("leave", "view", ("download",)),
    "payroll": ("payroll", "view", ("download", "sens_pay")),
    "punches_write": ("attendance", "change", ()),
    "leaves_write": ("leave", "change", ()),
}
PAY_SCOPES = ("payroll", "employees_write")          # pay, bank and tax: the pay area


def scope_refusal(user: Employee, scope: str) -> str | None:
    """What this HR user lacks to give a key `scope` (in words), or None. SCIM is checked on its own."""
    from app.core import access_areas as aa
    from app.core.permissions import area_level, has_switch, hr_area_allowed, hr_role_of
    if user is None or user.role != "admin" or not user.is_active:
        return "HR access"
    if scope in PAY_SCOPES and not hr_area_allowed(user, "pay"):
        return "pay, bank and tax"
    if hr_role_of(user) != "custom":
        return None
    need = SCOPE_NEEDS.get(scope)
    if need is None:
        return f"the {scope} scope"
    area, level, switches = need
    if not aa.level_ok(area_level(user, area), level):
        return f"{'changing' if level == 'change' else 'seeing'} {aa.AREAS[area][0]}"
    missing = [aa.SWITCHES[s] for s in switches if not has_switch(user, s)]
    return "; ".join(missing) or None


@router.get("/api-keys")
def list_keys(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    rows = db.query(ApiKey).order_by(ApiKey.revoked_at.isnot(None), ApiKey.created_at.desc()).all()
    names = _names(db, {k.created_by for k in rows})
    return [_key_view(k, names) for k in rows]


@router.post("/api-keys", status_code=201)
def add_key(payload: KeyIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_admin)):
    # Stage 3: a key is not limited by the sub-role or the entities of the HR user who made it, so:
    # pay data only from someone with pay access; SCIM (it manages every person's sign-in) from full
    # Group HR; and no key at all from an HR Head limited to some entities.
    from app.core.dependencies import ensure_may_manage_hr_access
    from app.services import org_scope
    from app.services.audit_service import AUTHZ_DENIED, log_failure
    if "scim" in payload.scopes:
        ensure_may_manage_hr_access(current_user, db, request, reason="scim_key")
    for scope in payload.scopes:
        lacks = scope_refusal(current_user, scope) if scope != "scim" else None
        if lacks:
            log_failure(db, AUTHZ_DENIED, current_user.id, request=request,
                        details={"reason": "api_key_scope", "scope": scope, "lacks": lacks})
            raise HTTPException(403, f"A key can't do more than you: the '{scope}' scope needs {lacks}, "
                                     "which your HR access does not include")
    if not org_scope.is_group_hr(db, current_user):
        raise HTTPException(403, "An API key reaches every entity: only Group HR (an HR Head not limited to "
                                 "some entities) can make one")
    prefix = "hrms_" + secrets.token_hex(4)
    key = f"{prefix}_{secrets.token_urlsafe(32)}"
    k = ApiKey(name=payload.name.strip(), prefix=prefix, key_hash=hash_key(key), scopes=payload.scopes,
               created_by=current_user.id)
    db.add(k)
    db.commit()
    db.refresh(k)
    log_action(db, "api_key_created", current_user.id, {"name": k.name, "prefix": prefix, "scopes": k.scopes},
               request=request, resource_type="api_key", resource_id=k.id)
    return {**_key_view(k, {current_user.id: current_user.name}), "key": key}


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_key(key_id: int, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_admin)):
    k = db.get(ApiKey, key_id)
    if k is None:
        raise HTTPException(404, "Key not found")
    if k.revoked_at is None:
        k.revoked_at = datetime.utcnow()
        db.commit()
        log_action(db, "api_key_revoked", current_user.id, {"name": k.name, "prefix": k.prefix},
                   request=request, resource_type="api_key", resource_id=k.id)
    return Response(status_code=204)


# ─────────────────────────────────────────────────────────────── webhooks

class HookIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    url: str = Field(..., max_length=500)
    events: list[str] = Field(..., min_length=1)

    @field_validator("events")
    @classmethod
    def known(cls, v):
        bad = [e for e in v if e not in webhooks.EVENTS]
        if bad:
            raise ValueError(f"Unknown event(s): {', '.join(bad)}")
        return sorted(set(v))

    @field_validator("url")
    @classmethod
    def safe(cls, v):
        try:
            return webhooks.check_url(v)
        except webhooks.BadUrl as e:
            raise ValueError(str(e))


class HookUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    url: Optional[str] = Field(None, max_length=500)
    events: Optional[list[str]] = None
    is_active: Optional[bool] = None

    @field_validator("events")
    @classmethod
    def known(cls, v):
        return HookIn.known(v) if v is not None else v

    @field_validator("url")
    @classmethod
    def safe(cls, v):
        return HookIn.safe(v) if v is not None else v


def _hook_view(h: Webhook, dead: int = 0) -> dict:
    return {"id": h.id, "name": h.name, "url": h.url, "events": h.events or [], "is_active": h.is_active,
            "created_at": _iso(h.created_at), "last_status": h.last_status,
            "last_delivery_at": _iso(h.last_delivery_at), "failures": h.failures or 0, "dead_letters": dead}


def _hook(db: Session, hook_id: int) -> Webhook:
    h = db.get(Webhook, hook_id)
    if h is None:
        raise HTTPException(404, "Webhook not found")
    return h


@router.get("/webhook-events")
def webhook_events(_: Employee = Depends(require_group_admin)):
    return [{"event": k, "label": v} for k, v in webhooks.EVENTS.items()]


@router.get("/webhooks")
def list_hooks(db: Session = Depends(get_db), _: Employee = Depends(require_group_admin)):
    from sqlalchemy import func
    dead = dict(db.query(WebhookDelivery.webhook_id, func.count(WebhookDelivery.id))
                .filter(WebhookDelivery.state == "dead").group_by(WebhookDelivery.webhook_id).all())
    return [_hook_view(h, dead.get(h.id, 0)) for h in db.query(Webhook).order_by(Webhook.created_at.desc())]


class DiscardIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=300)


def _delivery(db: Session, delivery_id: int) -> WebhookDelivery:
    d = db.get(WebhookDelivery, delivery_id)
    if d is None:
        raise HTTPException(404, "Delivery not found")
    return d


@router.get("/webhooks/dead-letters")
def dead_letters(db: Session = Depends(get_db), _: Employee = Depends(require_group_admin)):
    names = {h.id: h.name for h in db.query(Webhook)}
    rows = (db.query(WebhookDelivery).filter(WebhookDelivery.state == "dead")
            .order_by(WebhookDelivery.dead_at.desc(), WebhookDelivery.id.desc()).limit(200).all())
    return {"total": webhooks.dead_count(db), "rows": [webhooks.delivery_view(d, names.get(d.webhook_id)) for d in rows]}


@router.post("/webhooks/deliveries/{delivery_id}/replay")
def replay_delivery(delivery_id: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_group_admin)):
    return webhooks.delivery_view(webhooks.replay(db, _delivery(db, delivery_id), current_user, request))


@router.post("/webhooks/dead-letters/replay-all")
def replay_all(request: Request, webhook_id: Optional[int] = None, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_group_admin)):
    if webhook_id is not None:
        _hook(db, webhook_id)
    return {"queued": webhooks.replay_all(db, current_user, webhook_id, request)}


@router.post("/webhooks/deliveries/{delivery_id}/discard")
def discard_delivery(delivery_id: int, payload: DiscardIn, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_group_admin)):
    return webhooks.delivery_view(webhooks.discard(db, _delivery(db, delivery_id), current_user, payload.reason,
                                                   request))


@router.post("/webhooks", status_code=201)
def add_hook(payload: HookIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_group_admin)):
    secret = "whsec_" + secrets.token_urlsafe(32)
    h = Webhook(name=payload.name.strip(), url=payload.url, events=payload.events, secret_enc=secretbox.seal(secret),
                created_by=current_user.id)
    db.add(h)
    db.commit()
    db.refresh(h)
    log_action(db, "webhook_created", current_user.id, {"name": h.name, "url": h.url, "events": h.events},
               request=request, resource_type="webhook", resource_id=h.id)
    return {**_hook_view(h), "secret": secret}


@router.put("/webhooks/{hook_id}")
def update_hook(hook_id: int, payload: HookUpdate, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_group_admin)):
    h = _hook(db, hook_id)
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        if v is not None:
            setattr(h, k, v)
    if data.get("is_active"):
        h.failures = 0
    db.commit()
    log_action(db, "webhook_updated", current_user.id, {"name": h.name, **{k: str(v) for k, v in data.items()}},
               request=request, resource_type="webhook", resource_id=h.id)
    return _hook_view(h)


@router.delete("/webhooks/{hook_id}", status_code=204)
def delete_hook(hook_id: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_group_admin)):
    h = _hook(db, hook_id)
    name = h.name
    db.query(WebhookDelivery).filter(WebhookDelivery.webhook_id == h.id).delete()
    db.delete(h)
    db.commit()
    log_action(db, "webhook_deleted", current_user.id, {"name": name}, request=request, resource_type="webhook",
               resource_id=hook_id)
    return Response(status_code=204)


@router.post("/webhooks/{hook_id}/test")
def test_hook(hook_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_group_admin)):
    return webhooks.send_test(db, _hook(db, hook_id), current_user.name)


# ─────────────────────────────────────────────────────────────── 28 P: Slack / Teams channels (full HR)

class ChannelIn(BaseModel):
    kind: Optional[str] = None
    name: Optional[str] = Field(None, max_length=100)
    url: Optional[str] = Field(None, max_length=600)
    events: Optional[list[str]] = None
    is_active: Optional[bool] = None


def _channel(db: Session, cid: int):
    from app.models.integrations import ChatChannel
    c = db.get(ChatChannel, cid)
    if c is None:
        raise HTTPException(404, "Channel not found")
    return c


def _clean_channel(payload: "ChannelIn", c=None) -> dict:
    from app.services import chat_channels
    out = {}
    kind = payload.kind if payload.kind is not None else (c.kind if c else None)
    if kind not in chat_channels.KINDS:
        raise HTTPException(422, [{"loc": ["body", "kind"], "msg": "Slack or Teams", "type": "value_error"}])
    out["kind"] = kind
    if payload.name is not None or c is None:
        name = (payload.name or "").strip()
        if len(name) < 2:
            raise HTTPException(422, [{"loc": ["body", "name"], "msg": "A name, e.g. #hr-alerts", "type": "value_error"}])
        out["name"] = name[:100]
    if payload.url is not None or c is None:
        try:
            out["url_sealed"] = secretbox.seal(chat_channels.check_url(kind, payload.url or ""))
        except webhooks.BadUrl as e:
            raise HTTPException(422, [{"loc": ["body", "url"], "msg": str(e), "type": "value_error"}]) from None
    if payload.events is not None:
        bad = [e for e in payload.events if e not in webhooks.EVENTS]
        if bad or not payload.events:
            raise HTTPException(422, [{"loc": ["body", "events"], "msg": "Choose at least one event from the list",
                                       "type": "value_error"}])
        out["events"] = sorted(set(payload.events))
    elif c is None:
        raise HTTPException(422, [{"loc": ["body", "events"], "msg": "Choose at least one event", "type": "value_error"}])
    if payload.is_active is not None:
        out["is_active"] = payload.is_active
    return out


@router.get("/chat-channels")
def list_channels(db: Session = Depends(get_db), _: Employee = Depends(require_group_admin)):
    from app.models.integrations import ChatChannel
    from app.services import chat_channels
    return [chat_channels.view(c) for c in db.query(ChatChannel).order_by(ChatChannel.name)]


@router.post("/chat-channels", status_code=201)
def add_channel(payload: ChannelIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_full_hr), _g: Employee = Depends(require_group_admin)):
    from app.models.integrations import ChatChannel
    from app.services import chat_channels
    c = ChatChannel(created_by=current_user.id, **_clean_channel(payload))
    db.add(c)
    db.commit()
    log_action(db, "chat_channel_added", current_user.id, {"channel_id": c.id, "kind": c.kind, "name": c.name,
                                                           "events": c.events}, request=request,
               resource_type="integration")
    return chat_channels.view(c)


@router.put("/chat-channels/{cid}")
def edit_channel(cid: int, payload: ChannelIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_full_hr), _g: Employee = Depends(require_group_admin)):
    from app.services import chat_channels
    c = _channel(db, cid)
    for k, v in _clean_channel(payload, c).items():
        setattr(c, k, v)
    db.commit()
    log_action(db, "chat_channel_changed", current_user.id, {"channel_id": c.id, "events": c.events,
                                                             "is_active": c.is_active}, request=request,
               resource_type="integration")
    return chat_channels.view(c)


@router.delete("/chat-channels/{cid}", status_code=204)
def delete_channel(cid: int, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_full_hr), _g: Employee = Depends(require_group_admin)):
    c = _channel(db, cid)
    db.delete(c)
    db.commit()
    log_action(db, "chat_channel_removed", current_user.id, {"channel_id": cid}, request=request,
               resource_type="integration")
    return Response(status_code=204)


@router.post("/chat-channels/{cid}/test")
def test_channel(cid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_group_admin)):
    from datetime import datetime as _dt

    from app.services import chat_channels
    c = _channel(db, cid)
    ok, status = chat_channels.send(c, f"Test message from the HRMS, sent by {current_user.name}.")
    c.last_status, c.last_sent_at = status[:40], _dt.utcnow()
    db.commit()
    return {"ok": ok, "status": status}


@router.get("/webhooks/{hook_id}/deliveries")
def deliveries(hook_id: int, db: Session = Depends(get_db), _: Employee = Depends(require_group_admin)):
    _hook(db, hook_id)
    rows = (db.query(WebhookDelivery).filter(WebhookDelivery.webhook_id == hook_id)
            .order_by(WebhookDelivery.id.desc()).limit(50).all())
    return [webhooks.delivery_view(d) for d in rows]
