"""
Phase 17 B: OIDC single sign-on (all under /api, like every router).

Public (the sign-in page, before anyone is signed in):
  GET  /sso/providers                         the active providers: [{id, name, kind}] for the buttons
  GET  /sso/{id}/start?next=&redirect_uri=    {authorize_url}: the SPA sends the browser there
  POST /sso/callback {code, state}            (or GET ?code&state) the provider sent the person back:
                                              the same session /auth/login gives (routers.auth._issue)
HR:
  GET    /sso/admin/providers                 the providers (the client secret only as "set" / "not set")
  POST   /sso/admin/providers                 add one
  PUT    /sso/admin/providers/{id}            change one (an empty client_secret keeps the old one)
  DELETE /sso/admin/providers/{id}
  POST   /sso/admin/providers/{id}/test       fetch discovery + JWKS and say what was found
  GET    /sso/admin/scim                      people the identity provider manages through SCIM
                                              (the blocked ones first)
A refused sign-in (unknown email, inactive, domain not allowed, a bad token, a replayed state, ...)
is audited as sso_login_failed with the reason.

§66 phase 6, SAML 2.0 (a provider with protocol "saml"; start and callback as above):
  GET  /sso/saml/{id}/metadata               the SP metadata for the identity provider (public)
  POST /sso/saml/{id}/acs                    the identity provider posts the answer here (SAMLResponse,
                                              RelayState); checked, then the browser goes to /sso/callback
HR (full Group HR):
  GET  /sso/admin/scim-groups                groups the identity provider pushed, with their HR role
  PUT  /sso/admin/scim-groups/{id}/role      {hr_role | hr_access_role_id, scopes, priority}; DELETE: no role
"""
import inspect
import re
from datetime import datetime
from typing import Optional

import secrets

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import require_admin, require_hr_access_admin
from app.core.errors import AppError
from app.core.rate_limit import limiter
from app.models.employee import Employee
from app.models.integrations import ApiKey
from app.models.sso import PROTOCOLS, PROVIDER_KINDS, ScimLink, SsoProvider
from app.services import secretbox
from app.services import sso as svc
from app.services.audit_service import log_action, log_failure

router = APIRouter(prefix="/sso", tags=["Single sign-on (OIDC, SAML)"])

DOMAIN = re.compile(r"^(?=.{3,253}$)([a-z0-9](-*[a-z0-9])*\.)+[a-z]{2,63}$")
SCIM_PATH = "/api/scim/v2"


def _iso(d):
    return d.isoformat() + "Z" if d else None


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _fail(e: svc.SsoError) -> AppError:
    return AppError(e.status, e.message, code=f"sso_{e.reason}")


# ─────────────────────────────────────────────────────────────── public: the sign-in page

@router.get("/providers")
def public_providers(db: Session = Depends(get_db)):
    try:
        rows = db.query(SsoProvider).filter(SsoProvider.is_active == True).order_by(SsoProvider.name).all()  # noqa: E712
    except Exception:            # not migrated yet: no buttons, never a broken sign-in page
        db.rollback()
        return []
    return [{"id": p.id, "name": p.name, "kind": p.kind, "protocol": p.protocol or "oidc"} for p in rows]


@router.get("/{provider_id}/start")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def start(provider_id: int, request: Request, response: Response, next: Optional[str] = Query(None, max_length=200),
          redirect_uri: Optional[str] = Query(None, max_length=400), db: Session = Depends(get_db)):
    p = db.get(SsoProvider, provider_id)
    if p is None or not p.is_active:
        raise AppError(404, "This sign-in option is not available", code="sso_provider_inactive")
    try:
        uri = svc.redirect_uri_for(redirect_uri)
        browser = secrets.token_urlsafe(32)                 # roadmap 22: binds the sign-in to this browser
        url = svc.start(db, p, uri, next, browser=browser)
        secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        response.set_cookie(svc.BROWSER_COOKIE, browser, max_age=svc.STATE_MINUTES * 60, httponly=True,
                            samesite="lax", secure=secure, path="/api/sso")
        return {"authorize_url": url, "redirect_uri": uri}
    except svc.SsoError as e:
        log_failure(db, "sso_login_failed", None, request=request, resource_type="session",
                    details={"reason": e.reason, "provider": p.name, "provider_id": p.id, "step": "start"})
        raise _fail(e)


class CallbackIn(BaseModel):
    code: Optional[str] = Field(None, max_length=4000)
    state: Optional[str] = Field(None, max_length=200)
    error: Optional[str] = Field(None, max_length=200)
    error_description: Optional[str] = Field(None, max_length=500)


def _callback(payload: CallbackIn, request: Request, db: Session):
    from app.routers.auth import _issue           # the one place a session is minted (like platform_sso)
    if payload.error:
        # The provider refused (the person cancelled, or the app is not assigned to them there)
        log_failure(db, "sso_login_failed", None, request=request, resource_type="session",
                    details={"reason": "idp_error", "error": payload.error,
                             "description": (payload.error_description or "")[:200]})
        why = payload.error_description or payload.error
        raise AppError(400, f"Your identity provider did not sign you in: {why[:200]}", code="sso_idp_error")
    try:
        emp, provider, next_path, audit = svc.finish(db, payload.code or "", payload.state or "",
                                                     browser=request.cookies.get(svc.BROWSER_COOKIE))
    except svc.SsoError as e:
        details = {"reason": e.reason, **(getattr(e, "audit", None) or {})}
        who = getattr(e, "employee", None)
        log_failure(db, "sso_login_failed", who.id if who else None, request=request, resource_type="session",
                    resource_id=who.id if who else None, details=details)
        raise _fail(e)
    log_action(db, "sso_login", emp.id, audit, request=request, resource_type="session", resource_id=emp.id)
    if emp.role == "admin":                       # 2026-12-08 sweep: HR's two-step rule after the provider too
        from app.routers.auth import second_step
        step = second_step(db, emp, request)
        if step is not None:
            return {**step.model_dump(), "next": next_path, "provider": provider.name}
    # Phase 17 A labels sessions by how they began ("sso"); older _issue() takes no method
    kw = {"method": "sso"} if "method" in inspect.signature(_issue).parameters else {}
    tok = _issue(db, emp, request, **kw)
    body = tok.model_dump() if hasattr(tok, "model_dump") else dict(tok)
    return {**body, "next": next_path, "provider": provider.name}


@router.post("/callback")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def callback(payload: CallbackIn, request: Request, db: Session = Depends(get_db)):
    return _callback(payload, request, db)


def _request_base(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}"


@router.get("/saml/{provider_id}/metadata")
def saml_metadata(provider_id: int, request: Request, db: Session = Depends(get_db)):
    from app.services import saml
    p = db.get(SsoProvider, provider_id)
    if p is None or p.protocol != "saml":
        raise HTTPException(404, "No SAML sign-in here")
    return Response(saml.sp_metadata(p, saml.base_of(None, _request_base(request))),
                    media_type="application/samlmetadata+xml")


@router.post("/saml/{provider_id}/acs")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def saml_acs(provider_id: int, request: Request, SAMLResponse: Optional[str] = Form(None, max_length=400_000),
             RelayState: Optional[str] = Form(None, max_length=200), db: Session = Depends(get_db)):
    """The identity provider posts here (a cross-site form post: no cookie, no sign-in yet). The answer is checked
    and kept for the browser that started the sign-in, which picks it up on /sso/callback."""
    from urllib.parse import urlencode

    from app.services import saml
    try:
        url, _audit = saml.accept(db, provider_id, SAMLResponse, RelayState)
        return RedirectResponse(url, status_code=303)
    except svc.SsoError as e:
        log_failure(db, "sso_login_failed", None, request=request, resource_type="session",
                    details={"reason": e.reason, "step": "saml_acs", "provider_id": provider_id,
                             **(getattr(e, "audit", None) or {})})
        back = getattr(e, "redirect_uri", None)
        if back:
            return RedirectResponse(f"{back}?{urlencode({'error': f'sso_{e.reason}', 'error_description': e.message})}",
                                    status_code=303)
        raise _fail(e)


@router.get("/callback")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def callback_get(request: Request, code: Optional[str] = Query(None, max_length=4000),
                 state: Optional[str] = Query(None, max_length=200), error: Optional[str] = Query(None, max_length=200),
                 error_description: Optional[str] = Query(None, max_length=500), db: Session = Depends(get_db)):
    return _callback(CallbackIn(code=code, state=state, error=error, error_description=error_description), request, db)


# ─────────────────────────────────────────────────────────────── HR: providers

class ProviderIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    kind: str = "generic"
    protocol: str = "oidc"
    issuer: Optional[str] = Field(None, max_length=300)              # OIDC
    client_id: Optional[str] = Field(None, max_length=300)           # OIDC
    # §66 phase 6, SAML: the metadata (XML or its address) fills the three below; else they are typed in
    saml_metadata_xml: Optional[str] = Field(None, max_length=500_000)
    saml_metadata_url: Optional[str] = Field(None, max_length=500)
    saml_entity_id: Optional[str] = Field(None, max_length=300)
    saml_sso_url: Optional[str] = Field(None, max_length=500)
    saml_certs: Optional[list[str]] = Field(None, max_length=2)
    client_secret: Optional[str] = Field(None, max_length=1000)   # None / "" keeps the stored one
    clear_secret: bool = False
    scopes: str = Field(svc.DEFAULT_SCOPES, max_length=300)
    allowed_domains: list[str] = Field(default_factory=list, max_length=50)
    password_off: bool = False
    is_active: bool = True

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        if v not in PROVIDER_KINDS:
            raise ValueError(f"One of {', '.join(PROVIDER_KINDS)}")
        return v

    @field_validator("protocol")
    @classmethod
    def _protocol(cls, v):
        if v not in PROTOCOLS:
            raise ValueError("oidc or saml")
        return v

    @model_validator(mode="after")
    def _needs(self):
        if self.protocol == "oidc":
            for f in ("issuer", "client_id"):
                if not (getattr(self, f) or "").strip():
                    raise ValueError(f"{f}: required for OpenID Connect")
        return self

    @field_validator("issuer")
    @classmethod
    def _issuer(cls, v):
        if v is None or not v.strip():
            return None
        v = v.strip().rstrip("/")
        if "/.well-known/" in v:
            v = v.split("/.well-known/")[0]
        local = re.match(r"^http://(localhost|127\.0\.0\.1)(:\d+)?(/|$)", v)
        if not (v.startswith("https://") or local) or " " in v or len(v) < 12:
            raise ValueError("The issuer is an https:// address, e.g. https://login.microsoftonline.com/<tenant-id>/v2.0")
        if "{" in v or "<" in v:
            raise ValueError("Put your own tenant / organisation in the issuer address")
        return v

    @field_validator("name")
    @classmethod
    def _strip(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("Required")
        return v

    @field_validator("client_id")
    @classmethod
    def _client(cls, v):
        return (v or "").strip() or None

    @field_validator("saml_metadata_url", "saml_sso_url")
    @classmethod
    def _https(cls, v):
        v = (v or "").strip()
        if v and not re.match(r"^https://|^http://(localhost|127\.0\.0\.1)(:\d+)?/", v):
            raise ValueError("An https:// address")
        return v or None

    @field_validator("scopes")
    @classmethod
    def _scopes(cls, v):
        parts = [s for s in re.split(r"[\s,]+", v.strip()) if s]
        if "openid" not in parts:
            raise ValueError("The scopes must include openid")
        if any(not re.match(r"^[\x21\x23-\x5B\x5D-\x7E]+$", s) for s in parts):
            raise ValueError("A scope has a character that is not allowed")
        return " ".join(dict.fromkeys(parts))

    @field_validator("allowed_domains")
    @classmethod
    def _domains(cls, v):
        out = []
        for d in v:
            d = (d or "").strip().lower().lstrip("@")
            if not d:
                continue
            if not DOMAIN.match(d):
                raise ValueError(f"'{d}' is not an email domain like company.com")
            out.append(d)
        return list(dict.fromkeys(out))


def _view(p: SsoProvider, base: str | None = None) -> dict:
    """`base`: the request's address; the SP addresses come from PUBLIC_APP_URL, else from it (the screen falls back
    to the browser's own address, as the sign-in does)."""
    from app.services import saml
    sp_base = saml.base_of(None, base)
    sp = saml.sp_urls(p, sp_base) if p.protocol == "saml" and sp_base else None
    return {"id": p.id, "name": p.name, "kind": p.kind, "protocol": p.protocol or "oidc",
            "issuer": p.issuer, "client_id": p.client_id,
            "saml_entity_id": p.saml_entity_id, "saml_sso_url": p.saml_sso_url,
            "saml_metadata_url": p.saml_metadata_url,
            "saml_certs": [saml.cert_info(c) for c in (p.saml_certs or [])],
            "sp_entity_id": sp[0] if sp else None, "sp_acs_url": sp[1] if sp else None,
            "client_secret": "set" if p.client_secret_enc else "not set", "scopes": p.scopes,
            "allowed_domains": p.allowed_domains or [], "password_off": bool(p.password_off),
            "is_active": bool(p.is_active), "created_at": _iso(p.created_at), "updated_at": _iso(p.updated_at),
            "last_test_at": _iso(p.last_test_at), "last_test_ok": p.last_test_ok,
            "last_test_message": p.last_test_message}


def _audit_view(p: SsoProvider) -> dict:
    v = _view(p)
    return {**{k: v[k] for k in ("name", "kind", "protocol", "issuer", "client_id", "client_secret", "scopes",
                                 "allowed_domains", "password_off", "is_active", "saml_entity_id", "saml_sso_url",
                                 "saml_metadata_url")},
            "saml_certs": [c["fingerprint"] for c in v["saml_certs"]]}


@router.get("/admin/providers")
def list_providers(request: Request, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    rows = db.query(SsoProvider).order_by(SsoProvider.id).all()
    base = (getattr(settings, "PUBLIC_APP_URL", "") or "").strip().rstrip("/")
    return {"providers": [_view(p, _request_base(request)) for p in rows], "kinds": list(PROVIDER_KINDS),
            "protocols": list(PROTOCOLS),
            "redirect_uri": f"{base}/sso/callback" if base else None,
            "scim_base_url": f"{base}{SCIM_PATH}" if base else None, "scim_path": SCIM_PATH,
            "scim_keys": sum(1 for k in db.query(ApiKey).filter(ApiKey.revoked_at.is_(None))
                             if "scim" in (k.scopes or []))}


def _apply(p: SsoProvider, payload: ProviderIn) -> None:
    p.name, p.kind, p.protocol = payload.name, payload.kind, payload.protocol
    if payload.protocol == "saml":
        _apply_saml(p, payload)
    else:
        p.issuer, p.client_id = payload.issuer, payload.client_id
    p.scopes, p.allowed_domains = payload.scopes, payload.allowed_domains
    p.password_off, p.is_active = payload.password_off, payload.is_active
    if payload.client_secret and payload.client_secret.strip():
        p.client_secret_enc = secretbox.seal(payload.client_secret.strip())
    elif payload.clear_secret:
        p.client_secret_enc = None


def _apply_saml(p: SsoProvider, payload: ProviderIn) -> None:
    """The metadata (pasted, or read from its address) wins over typed-in values; certificates are checked."""
    from app.services import saml
    try:
        meta = (saml.read_metadata(xml=payload.saml_metadata_xml) if payload.saml_metadata_xml
                else saml.read_metadata(url=payload.saml_metadata_url)
                if payload.saml_metadata_url and payload.saml_metadata_url != p.saml_metadata_url else None)
    except svc.SsoError as e:
        raise _err("saml_metadata_url" if payload.saml_metadata_url else "saml_metadata_xml", e.message)
    p.saml_metadata_url = payload.saml_metadata_url
    if meta:
        p.saml_entity_id, p.saml_sso_url, p.saml_certs = meta["entity_id"], meta["sso_url"], meta["certs"]
        return
    if payload.saml_entity_id is not None:
        p.saml_entity_id = payload.saml_entity_id.strip() or None
    if payload.saml_sso_url is not None:
        p.saml_sso_url = payload.saml_sso_url
    if payload.saml_certs is not None:
        try:
            p.saml_certs = [saml.clean_cert(c) for c in payload.saml_certs if (c or "").strip()] or None
        except Exception:  # noqa: BLE001
            raise _err("saml_certs", "Paste the identity provider's signing certificate (PEM or base64)")
    if not (p.saml_entity_id and p.saml_sso_url and p.saml_certs):
        raise _err("saml_metadata_url", "Give the identity provider's metadata (address or XML), or its entity id, "
                                        "sign-in address and signing certificate")


def _check_unique(db: Session, payload: ProviderIn, not_id: int | None = None) -> None:
    for p in db.query(SsoProvider).all():
        if p.id == not_id:
            continue
        if p.name.strip().lower() == payload.name.lower():
            raise _err("name", "Another sign-in option has this name")
        if (payload.protocol == "oidc" and p.protocol != "saml" and svc.norm_issuer(p.issuer) == payload.issuer
                and p.client_id == payload.client_id):
            raise _err("client_id", "This issuer and client id are already set up")


@router.post("/admin/providers", status_code=201)
def create_provider(payload: ProviderIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_hr_access_admin)):   # Stage 3
    _check_unique(db, payload)
    p = SsoProvider(created_by=current_user.id, created_at=datetime.utcnow())
    _apply(p, payload)
    db.add(p)
    db.commit()
    db.refresh(p)
    log_action(db, "sso_provider_created", current_user.id, _audit_view(p), request=request,
               resource_type="sso_provider", resource_id=p.id)
    return _view(p, _request_base(request))


@router.put("/admin/providers/{provider_id}")
def update_provider(provider_id: int, payload: ProviderIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_hr_access_admin)):   # Stage 3
    p = db.get(SsoProvider, provider_id)
    if p is None:
        raise HTTPException(404, "Sign-in option not found")
    _check_unique(db, payload, p.id)
    before = _audit_view(p)
    old_secret = p.client_secret_enc
    _apply(p, payload)
    p.updated_at = datetime.utcnow()
    if svc.norm_issuer(before["issuer"]) != (p.issuer or "") or before["saml_entity_id"] != p.saml_entity_id:
        p.last_test_at = p.last_test_ok = p.last_test_message = None
    db.commit()
    db.refresh(p)
    after = _audit_view(p)
    changed = {k: {"from": before[k], "to": after[k]} for k in after if before[k] != after[k]}
    if old_secret != p.client_secret_enc:
        changed["client_secret"] = {"from": before["client_secret"], "to": "changed" if p.client_secret_enc else "not set"}
    log_action(db, "sso_provider_updated", current_user.id, {"name": p.name, "changed": changed}, request=request,
               resource_type="sso_provider", resource_id=p.id)
    return _view(p, _request_base(request))


@router.delete("/admin/providers/{provider_id}", status_code=204)
def delete_provider(provider_id: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_hr_access_admin)):   # Stage 3
    p = db.get(SsoProvider, provider_id)
    if p is None:
        raise HTTPException(404, "Sign-in option not found")
    view = _audit_view(p)
    from app.models.sso import SsoIdentity, SsoLoginState
    db.query(SsoLoginState).filter(SsoLoginState.provider_id == p.id).delete(synchronize_session=False)
    db.query(SsoIdentity).filter(SsoIdentity.provider_id == p.id).delete(synchronize_session=False)
    db.delete(p)
    db.commit()
    log_action(db, "sso_provider_deleted", current_user.id, view, request=request, resource_type="sso_provider",
               resource_id=provider_id)
    return None


@router.post("/admin/providers/{provider_id}/test")
def test_provider(provider_id: int, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_admin)):
    p = db.get(SsoProvider, provider_id)
    if p is None:
        raise HTTPException(404, "Sign-in option not found")
    out = svc.test_provider(db, p)
    log_action(db, "sso_provider_tested", current_user.id, {"name": p.name, "ok": out["ok"],
                                                             "message": out["message"][:200]},
               request=request, resource_type="sso_provider", resource_id=p.id)
    return {**out, "provider": _view(p, _request_base(request))}


@router.get("/admin/scim")
def scim_people(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    rows = (db.query(ScimLink, Employee).join(Employee, Employee.id == ScimLink.employee_id)
            .order_by(ScimLink.blocked_at.is_(None), ScimLink.blocked_at.desc(), Employee.name).limit(500).all())
    keys = {k.id: k.name for k in db.query(ApiKey)}
    return [{"employee_id": e.id, "name": e.name, "email": e.email, "employee_code": e.employee_code,
             "external_id": link.external_id, "api_key": keys.get(link.api_key_id), "blocked_at": _iso(link.blocked_at),
             "is_active": bool(e.is_active), "updated_at": _iso(link.updated_at or link.created_at)} for link, e in rows]


# ─────────────────────────────────────────────────────────────── §66 phase 6: SCIM groups -> HR roles

class GroupRoleIn(BaseModel):
    hr_role: Optional[str] = Field(None, max_length=12)
    hr_access_role_id: Optional[int] = None
    scopes: list[dict] = Field(default_factory=list, max_length=50)
    priority: int = 100


def _group(db: Session, group_id: int):
    from app.models.sso import ScimGroup
    g = db.get(ScimGroup, group_id)
    if g is None:
        raise HTTPException(404, "Group not found")
    return g


@router.get("/admin/scim-groups")
def scim_groups(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    from app.models.sso import ScimGroup, ScimGroupRole
    from app.services import org_scope, scim_groups as sg
    names = org_scope.scope_names(db)
    roles = {r.group_id: r for r in db.query(ScimGroupRole)}
    return [sg.role_view(db, g, roles.get(g.id), names) for g in db.query(ScimGroup).order_by(ScimGroup.display_name)]


@router.put("/admin/scim-groups/{group_id}/role")
def save_group_role(group_id: int, payload: GroupRoleIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_hr_access_admin)):
    from app.services import scim_groups as sg
    return sg.save_role(db, current_user, _group(db, group_id), payload.model_dump(), request)


@router.delete("/admin/scim-groups/{group_id}/role")
def drop_group_role(group_id: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_hr_access_admin)):
    from app.services import scim_groups as sg
    return sg.drop_role(db, current_user, _group(db, group_id), request)
