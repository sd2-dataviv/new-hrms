"""Roadmap 20: the system console (/api/system/*) and the public "set your password" link endpoints.

The system root runs the installation: companies (legal entities), factories (sites) and the Admins
(HR Heads) of those companies, and other roots. It sees no employee data: no lists of people (other
than the Admins), attendance, pay or documents. Every action is in the audit log with its
system_user_id.

  /api/system/auth/*                 sign-in: password, then a code to the email (or the authenticator)
  /api/system/me, /me/app/*          the root's own account; the optional authenticator app
  /api/system/overview               55: the install's health and each company's state (counts only)
  /api/system/companies              legal entities
  /api/system/companies/{id}/limits 56 C2: employees, sites, HR accounts (blank = no limit)
  /api/system/companies/{id}/ai     60: the company's AI policy (changes, pay) and its own AI server (+ /test)
  /api/system/company-kinds          50 E: kinds of company and the modules each switches off
  /api/system/factories              sites under a company
  /api/system/admins                 HR Heads: one or more companies, or Group (all)
  /api/system/roots                  other system roots
  /api/system/audit                  what roots did
  /api/auth/password-link            the /set-password page (public): view, set, "send me a new link"
"""
from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.langs import Lang
from app.core.permissions import HR_ROLE_LABELS
from app.core.rate_limit import limiter
from app.core.security import hash_password, verify_password
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.location import Location
from app.models.org import HRScope, LegalEntity
from app.models.security import LoginEvent
from app.models.system_user import SystemUser
from app.core.versioning import version_of
from app.routers.locations import PunchFields
from app.routers.org import COUNTRIES, EntityIn, EntityUpdate, change_entity, make_entity
from app.services import (ai_policy, company_kind, company_limits, company_profile, office_mode, password_links,
                          system_root)
from app.services.audit_service import log_action

router = APIRouter(prefix="/system", tags=["System root"])
links_router = APIRouter(prefix="/auth/password-link", tags=["Set password"])

Root = system_root.current


def _audit(db: Session, root: SystemUser, action: str, details: dict, request: Request,
           resource_type: str | None = None, resource_id=None) -> None:
    log_action(db, action, None, details, request=request, resource_type=resource_type, resource_id=resource_id,
               system_user_id=root.id)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


# ─────────────────────────────────────────────────────────────── sign-in

class LoginIn(BaseModel):
    email: str = Field(..., max_length=120)
    password: str = Field(..., max_length=200)


class VerifyIn(BaseModel):
    challenge_token: str
    code: str = Field(..., max_length=12)


class MethodIn(BaseModel):
    challenge_token: str
    method: Literal["email", "app"]


@router.post("/auth/login")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def root_login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    """A right password -> {challenge_token, method (email / app), code_to, resend_after}."""
    return system_root.login(db, payload.email, payload.password, request)


@router.post("/auth/method")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def root_method(payload: MethodIn, request: Request, db: Session = Depends(get_db)):
    """Switch between the email code and the authenticator, or "Send a new code" (method email)."""
    return system_root.switch_method(db, payload.challenge_token, payload.method)


@router.post("/auth/verify")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def root_verify(payload: VerifyIn, request: Request, db: Session = Depends(get_db)):
    """The 2-step code -> {access_token (15 minutes), expires_in, name, email}."""
    return system_root.verify(db, payload.challenge_token, payload.code, request)


@router.post("/auth/refresh")
def root_refresh(request: Request, root: SystemUser = Depends(Root)):
    """A new 15-minute token while the console is in use (up to 8 hours from the sign-in)."""
    return system_root.refresh(root, request)


@router.post("/auth/logout", status_code=204)
def root_logout(request: Request, db: Session = Depends(get_db), root: SystemUser = Depends(Root)):
    system_root.sign_out(db, root)
    _audit(db, root, "system_logout", {}, request, "system_user", root.id)


# ─────────────────────────────────────────────────────────────── my account

def _root_view(db: Session, u: SystemUser, me: SystemUser | None = None) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "is_active": u.is_active, "app": bool(u.mfa_secret),
            "last_login_at": _iso(u.last_login_at), "created_at": _iso(u.created_at),
            "is_me": bool(me and me.id == u.id), **password_links.status_of(db, u)}


@router.get("/me")
def root_me(db: Session = Depends(get_db), root: SystemUser = Depends(Root)):
    return {**_root_view(db, root, root), "email_ready": password_links.email_ready(),
            "public_url_set": bool((settings.PUBLIC_APP_URL or "").strip())}


class AppConfirmIn(BaseModel):
    setup_token: str
    code: str = Field(..., max_length=12)


class PasswordIn(BaseModel):
    password: str = Field(..., max_length=200)


@router.post("/me/app/start")
def root_app_start(db: Session = Depends(get_db), root: SystemUser = Depends(Root)):
    """The authenticator app (optional): the QR code and the secret, shown once."""
    if root.mfa_secret:
        raise HTTPException(409, "The authenticator app is already set up. Remove it first to move it to a new phone.")
    return system_root.app_setup_start(db, root)


@router.post("/me/app/confirm")
def root_app_confirm(payload: AppConfirmIn, request: Request, db: Session = Depends(get_db),
                     root: SystemUser = Depends(Root)):
    system_root.app_setup_confirm(db, root, payload.setup_token, payload.code)
    _audit(db, root, "system_mfa_app_on", {}, request, "system_user", root.id)
    return _root_view(db, root, root)


@router.post("/me/app/disable")
def root_app_disable(payload: PasswordIn, request: Request, db: Session = Depends(get_db),
                     root: SystemUser = Depends(Root)):
    """Back to codes by email only, with the password again."""
    if not verify_password(payload.password, root.hashed_password):
        raise HTTPException(422, [{"loc": ["body", "password"], "msg": "That is not your password.", "type": "value_error"}])
    root.mfa_secret = root.mfa_last_step = None
    db.commit()
    _audit(db, root, "system_mfa_app_off", {}, request, "system_user", root.id)
    return _root_view(db, root, root)


# ─────────────────────────────────────────────────────────────── companies

def _company_view(db: Session, e: LegalEntity) -> dict:
    from app.routers.org import COUNTRIES
    factories = db.query(Location.id).filter(Location.entity_id == e.id, Location.is_active == True).count()  # noqa: E712
    admins = db.query(HRScope.employee_id).filter(HRScope.entity_id == e.id).distinct().count()
    return {"id": e.id, "name": e.name, "legal_name": e.legal_name, "country": e.country,
            "country_name": COUNTRIES.get(e.country, {}).get("name", e.country), "currency": e.currency,
            "timezone": e.timezone, "weekend_days": e.weekend_days or [], "payroll_pack": e.payroll_pack,
            "address": e.address, "is_default": e.is_default, "is_active": e.is_active,
            "registration": e.registration or {}, "version": version_of(e),
            "pay_mode": office_mode.pay_mode_of(e), "go_live": office_mode.go_live_iso(e),
            "needs_check_pay": office_mode.needs_check_pay_of(e),
            "kind": company_kind.kind_of(e), "modules_off": company_kind.off_of(e),
            "factories": factories, "admins": admins,
            "setup_done": (e.rules or {}).get("setup_done"),                        # 53
            "profile_preset": ((e.rules or {}).get("profile") or {}).get("preset"),
            "limits": company_limits.usage(db, e),                                   # 56 C2
            "ai": ai_policy.view(e)}                                                 # 60


@router.get("/overview")
def root_overview(db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    from app.services import system_overview
    return system_overview.view(db)


@router.get("/countries")
def root_countries(_: SystemUser = Depends(Root)):
    from app.routers.org import COUNTRIES
    return [{"code": k, "name": v["name"], "currency": v["currency"], "timezone": v["timezone"],
             "weekend": v["weekend"]} for k, v in COUNTRIES.items()]


@router.get("/company-kinds")
def root_company_kinds(_: SystemUser = Depends(Root)):
    """50 E: the kinds of company, the modules and each kind's preset (modules off) and pay mode."""
    return company_kind.catalog()


# ─────────────────────────────────────────────────────────────── 53: the setup checklist

class ProfileIn(BaseModel):
    profile: dict = Field(default_factory=dict)
    on: list[str] = Field(default_factory=list, max_length=60)
    off: list[str] = Field(default_factory=list, max_length=60)


def _company(db: Session, company_id: int) -> LegalEntity:
    e = db.get(LegalEntity, company_id)
    if e is None:
        raise HTTPException(404, "Company not found")
    return e


@router.get("/profile-catalog")
def root_profile_catalog(_: SystemUser = Depends(Root)):
    return company_profile.catalog()


@router.post("/companies/{company_id}/profile/preview")
def root_profile_preview(company_id: int, payload: ProfileIn, db: Session = Depends(get_db),
                         _: SystemUser = Depends(Root)):
    e = _company(db, company_id)
    return company_profile.preview(payload.profile, e.country, payload.on, payload.off)


@router.get("/companies/{company_id}/profile")
def root_profile(company_id: int, db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return company_profile.view(_company(db, company_id))


@router.put("/companies/{company_id}/profile")
def root_set_profile(company_id: int, payload: ProfileIn, request: Request, db: Session = Depends(get_db),
                     root: SystemUser = Depends(Root)):
    e = _company(db, company_id)
    change = company_profile.apply(e, payload.profile, payload.on, payload.off)
    db.commit()
    _audit(db, root, "company_setup_saved", {"name": e.name, **change}, request, "legal_entity", e.id)
    return company_profile.view(e)


@router.get("/companies")
def root_companies(db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    rows = db.query(LegalEntity).order_by(LegalEntity.is_default.desc(), LegalEntity.name).all()
    return [_company_view(db, e) for e in rows]


@router.post("/companies", status_code=201)
def root_add_company(data: EntityIn, request: Request, db: Session = Depends(get_db),
                     root: SystemUser = Depends(Root)):
    if db.query(LegalEntity).filter(LegalEntity.name.ilike(data.name.strip())).first():
        raise HTTPException(400, f"A company called {data.name} already exists")
    if data.go_live is None:                               # 45 E: it starts using HR Manager today
        from app.services import location_service
        data.go_live = location_service.now_in(data.timezone or COUNTRIES.get(data.country, {}).get(
            "timezone") or location_service.FALLBACK_TIMEZONE).date()
    if data.kind is None:                                  # 50 E: all features unless chosen
        data.kind = "all"
    e = make_entity(db, data)
    _audit(db, root, "entity_created", {"name": e.name, "country": e.country, "currency": e.currency,
                                        "kind": company_kind.kind_of(e), "modules_off": company_kind.off_of(e)},
           request, "legal_entity", e.id)
    return _company_view(db, e)


@router.put("/companies/{company_id}")
def root_change_company(company_id: int, payload: EntityUpdate, request: Request, db: Session = Depends(get_db),
                        root: SystemUser = Depends(Root)):
    e = db.get(LegalEntity, company_id)
    if e is None:
        raise HTTPException(404, "Company not found")
    changes = change_entity(db, e, payload)
    _audit(db, root, "entity_updated", {k: str(v) for k, v in changes.items()}, request, "legal_entity", e.id)
    return _company_view(db, e)


class LimitsIn(BaseModel):
    employees: Optional[int] = Field(None, ge=1, le=company_limits.MAX["employees"])
    sites: Optional[int] = Field(None, ge=1, le=company_limits.MAX["sites"])
    hr: Optional[int] = Field(None, ge=1, le=company_limits.MAX["hr"])


@router.put("/companies/{company_id}/limits")
def root_company_limits(company_id: int, payload: LimitsIn, request: Request, db: Session = Depends(get_db),
                        root: SystemUser = Depends(Root)):
    """56 C2: blank = no limit; below today's count is allowed (nobody is removed, new ones are refused)."""
    e = db.get(LegalEntity, company_id)
    if e is None:
        raise HTTPException(404, "Company not found")
    before = company_limits.limits_of(e)
    after = company_limits.set_limits(e, payload.model_dump())
    db.commit()
    if after != before:
        _audit(db, root, "company_limits_changed", {"company": e.name, "before": before, "after": after},
               request, "legal_entity", e.id)
    return _company_view(db, e)


class CompanyAiIn(BaseModel):
    changes: Optional[bool] = None                                 # the assistant may offer changes
    pay: Optional[bool] = None                                     # it may answer about pay
    url: Optional[str] = Field(None, max_length=300)               # "" = the central server
    api_key: Optional[str] = Field(None, max_length=300)           # omit to keep; "" = none
    model: Optional[str] = Field(None, max_length=200)             # "" = Auto


def _company(db: Session, company_id: int) -> LegalEntity:
    e = db.get(LegalEntity, company_id)
    if e is None:
        raise HTTPException(404, "Company not found")
    return e


@router.put("/companies/{company_id}/ai")
def root_company_ai(company_id: int, payload: CompanyAiIn, request: Request, db: Session = Depends(get_db),
                    root: SystemUser = Depends(Root)):
    """60: each company's AI policy and own AI server; the model, when given, must be one the server can use."""
    from app.services import ai_model
    e = _company(db, company_id)
    url = payload.url.strip().rstrip("/") if payload.url is not None else None
    if url and not url.startswith(("http://", "https://")):
        raise HTTPException(400, "The AI server address must start with http:// or https://")
    if payload.model and (url or ai_policy.server_of(e)):
        old = ai_policy.server_of(e) or {}
        target = url or old.get("url")
        key = payload.api_key if payload.api_key is not None else (old.get("api_key", "") if target == old.get("url") else "")
        try:
            found = next((m for m in ai_model.list_models(target, key or "", force=True) if m["name"] == payload.model), None)
        except ai_model.AIUnavailable as err:
            raise HTTPException(400, str(err))
        if found is None or not found["usable"]:
            raise HTTPException(400, f"{payload.model} is not a model on that server that can chat with tools")
    changes = ai_policy.save(e, payload.changes, payload.pay, url, payload.api_key, payload.model)
    db.commit()
    if changes:
        _audit(db, root, "company_ai_changed", {"company": e.name, **changes}, request, "legal_entity", e.id)
    return _company_view(db, e)


@router.post("/companies/{company_id}/ai/test")
def root_company_ai_test(company_id: int, db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    """Does this company's AI server (or the central one) answer, and with which model."""
    from app.services import ai_model
    e = _company(db, company_id)
    try:
        choice = ai_model.choose(db, force=True, entity=e)
    except ai_model.AIUnavailable as err:
        return {"ok": False, "error": str(err), "own": ai_policy.server_of(e) is not None}
    return {"ok": True, "model": choice.model, "auto": choice.auto, "own": ai_policy.server_of(e) is not None}


# ─────────────────────────────────────────────────────────────── factories

class FactoryIn(PunchFields):
    company_id: int
    name: str = Field(..., min_length=1, max_length=100)
    timezone: Optional[str] = None          # default: the company's
    state: Optional[str] = Field(None, max_length=40)
    is_factory: bool = False                # 45 C: an office or a factory (Factories Act rules)


class FactoryUpdate(PunchFields):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    timezone: Optional[str] = None
    state: Optional[str] = Field(None, max_length=40)
    is_active: Optional[bool] = None
    is_factory: Optional[bool] = None


def _factory_view(db: Session, loc: Location) -> dict:
    e = db.get(LegalEntity, loc.entity_id) if loc.entity_id else None
    return {"id": loc.id, "name": loc.name, "timezone": loc.timezone, "state": loc.state,
            "company_id": loc.entity_id, "company": e.name if e else None,
            "is_active": loc.is_active, "is_default": loc.is_default, "is_factory": bool(loc.is_factory),
            "punch_method": loc.punch_method or "face", "office_ips": loc.office_ips or []}


@router.get("/factories")
def root_factories(company_id: Optional[int] = None, db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    q = db.query(Location)
    if company_id:
        q = q.filter(Location.entity_id == company_id)
    return [_factory_view(db, loc) for loc in q.order_by(Location.name).all()]


@router.post("/factories", status_code=201)
def root_add_factory(payload: FactoryIn, request: Request, db: Session = Depends(get_db),
                     root: SystemUser = Depends(Root)):
    from app.routers.locations import _check_tz, _make_default, _name_taken
    from app.services import location_service
    e = db.get(LegalEntity, payload.company_id)
    if e is None or not e.is_active:
        raise HTTPException(400, "Choose an active company")
    if _name_taken(db, payload.name):
        raise HTTPException(400, "A factory or site with this name already exists")
    try:
        tz = _check_tz(payload.timezone or e.timezone)
    except ValueError as err:
        raise HTTPException(422, [{"loc": ["body", "timezone"], "msg": str(err), "type": "value_error"}])
    loc = Location(name=payload.name.strip(), timezone=tz, is_active=True, is_default=False, radius_m=200,
                   geofence_mode="off", geofence_applies_to="both", entity_id=e.id,
                   state=(payload.state or "").strip() or None, is_factory=payload.is_factory,
                   punch_method=payload.punch_method or ("face" if payload.is_factory else "button"),
                   office_ips=payload.office_ips)
    db.add(loc)
    db.flush()
    if location_service.default_location(db) is None:
        _make_default(db, loc)
    db.commit()
    db.refresh(loc)
    _audit(db, root, "location_created", {"name": loc.name, "company": e.name}, request, "location", loc.id)
    return _factory_view(db, loc)


@router.put("/factories/{factory_id}")
def root_change_factory(factory_id: int, payload: FactoryUpdate, request: Request, db: Session = Depends(get_db),
                        root: SystemUser = Depends(Root)):
    from app.routers.locations import _check_tz, _name_taken
    loc = db.get(Location, factory_id)
    if loc is None:
        raise HTTPException(404, "Factory not found")
    data = payload.model_dump(exclude_unset=True)
    if data.get("punch_method", "") is None or data.get("is_factory", "") is None:
        data = {k: v for k, v in data.items() if not (k in ("punch_method", "is_factory") and v is None)}
    if data.get("name") and _name_taken(db, data["name"], exclude_id=loc.id):
        raise HTTPException(400, "A factory or site with this name already exists")
    if data.get("is_active") is False and loc.is_default:
        raise HTTPException(400, "The default site can't be turned off")
    if "timezone" in data:
        try:
            data["timezone"] = _check_tz(data["timezone"])
        except ValueError as err:
            raise HTTPException(422, [{"loc": ["body", "timezone"], "msg": str(err), "type": "value_error"}])
    for k, v in data.items():
        setattr(loc, k, v.strip() if isinstance(v, str) else v)
    db.commit()
    _audit(db, root, "location_updated", {k: str(v) for k, v in data.items()}, request, "location", loc.id)
    return _factory_view(db, loc)


# ─────────────────────────────────────────────────────────────── admins (HR Heads)

class AdminIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    hr_role: Literal["full", "assistant", "payroll", "auditor"] = "full"
    company_ids: list[int] = []            # empty + group = all companies
    group: bool = False
    language: Lang = "en"
    join_date: Optional[date] = None       # default: today in the company's timezone

    @field_validator("name")
    @classmethod
    def clean_name(cls, v):
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Write the name")
        return v


class AdminUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    hr_role: Optional[Literal["full", "assistant", "payroll", "auditor"]] = None
    company_ids: Optional[list[int]] = None
    group: Optional[bool] = None


def _admin_q(db: Session):
    return db.query(Employee).execution_options(skip_scope=True).filter(Employee.role == "admin")


def _admin_or_404(db: Session, admin_id: int) -> Employee:
    emp = _admin_q(db).filter(Employee.id == admin_id).first()
    if emp is None:
        raise HTTPException(404, "Admin not found")
    return emp


def _admin_view(db: Session, emp: Employee) -> dict:
    rows = db.query(HRScope).filter(HRScope.employee_id == emp.id).all()
    ids = sorted({r.entity_id for r in rows})
    names = {e.id: e.name for e in db.query(LegalEntity).filter(LegalEntity.id.in_(ids or [-1]))}
    last = (db.query(LoginEvent.at).filter(LoginEvent.employee_id == emp.id, LoginEvent.ok == True)  # noqa: E712
            .order_by(LoginEvent.at.desc()).first())
    from app.services import mfa
    return {"id": emp.id, "name": emp.name, "email": emp.email, "hr_role": emp.hr_role or "full",
            "hr_role_label": (emp.hr_access_role.name if emp.hr_access_role_id and emp.hr_access_role
                              else HR_ROLE_LABELS.get(emp.hr_role or "full", "Full HR")),
            "group": not rows, "company_ids": ids, "companies": [names[i] for i in ids if i in names],
            "is_active": emp.is_active, "two_step": mfa.is_enabled(db, emp),
            "last_login_at": _iso(last[0]) if last else None, **password_links.status_of(db, emp)}


def _check_companies(db: Session, ids: list[int], group: bool) -> list[int]:
    ids = sorted(set(ids or []))
    if group:
        return []
    if not ids:
        raise HTTPException(422, [{"loc": ["body", "company_ids"], "msg": "Choose at least one company, or Group Admin.",
                                   "type": "value_error"}])
    found = {e.id for e in db.query(LegalEntity).filter(LegalEntity.id.in_(ids), LegalEntity.is_active == True)}  # noqa: E712
    if found != set(ids):
        raise HTTPException(422, [{"loc": ["body", "company_ids"], "msg": "One of these companies is not active.",
                                   "type": "value_error"}])
    return ids


def _set_scope(db: Session, emp: Employee, ids: list[int]) -> None:
    db.query(HRScope).filter(HRScope.employee_id == emp.id).delete()
    for i in ids:
        db.add(HRScope(employee_id=emp.id, entity_id=i, division_id=None))


def _invite_out(out: dict) -> dict:
    """The link is shown to the root only when it could not be emailed ("Copy link")."""
    return {"emailed": out["emailed"], "url": None if out["emailed"] else out["url"],
            "expires_at": out["expires_at"]}


@router.get("/admins")
def root_admins(db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return [_admin_view(db, e) for e in _admin_q(db).order_by(Employee.name).all()]


@router.post("/admins", status_code=201)
def root_add_admin(payload: AdminIn, request: Request, db: Session = Depends(get_db),
                   root: SystemUser = Depends(Root)):
    """An Admin (HR Head) for some companies, or a Group Admin; invited with a set-password link."""
    import secrets
    email = payload.email.lower()
    if db.query(Employee.id).execution_options(skip_scope=True).filter(Employee.email == email).first():
        raise HTTPException(400, "Someone already has this email")
    ids = _check_companies(db, payload.company_ids, payload.group)
    site = None
    if ids:
        site = (db.query(Location).filter(Location.entity_id == ids[0], Location.is_active == True)  # noqa: E712
                .order_by(Location.id).first())
    from app.services import location_service
    tz = (db.get(LegalEntity, ids[0]).timezone if ids else None) or location_service.FALLBACK_TIMEZONE
    joined = payload.join_date or location_service.now_in(tz).date()
    emp = Employee(name=payload.name, email=email, hashed_password=hash_password(secrets.token_urlsafe(32)),
                   join_date=datetime.combine(joined, datetime.min.time()),
                   role="admin", hr_role=payload.hr_role, department="HR",
                   designation="HR Head" if payload.hr_role == "full" else HR_ROLE_LABELS[payload.hr_role],
                   is_active=True, location_id=site.id if site else None, language=payload.language,
                   password_pending_at=datetime.utcnow())
    db.add(emp)
    db.flush()
    _set_scope(db, emp, ids)
    from app.services import department_service
    department_service.assign_by_name(db, emp, "HR", commit=False)
    db.commit()
    db.refresh(emp)
    out = password_links.issue(db, emp, "invite", request=request, by_system=root.id)
    _audit(db, root, "admin_created", {"email": emp.email, "hr_role": emp.hr_role, "companies": ids,
                                      "group": not ids, "emailed": out["emailed"]}, request, "employee", emp.id)
    return {**_admin_view(db, emp), "invite": _invite_out(out)}


@router.put("/admins/{admin_id}")
def root_change_admin(admin_id: int, payload: AdminUpdate, request: Request, db: Session = Depends(get_db),
                      root: SystemUser = Depends(Root)):
    emp = _admin_or_404(db, admin_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        emp.name = data["name"].strip()
    if "hr_role" in data:
        emp.hr_role, emp.hr_access_role_id = data["hr_role"], None     # 28 K: a built-in access replaces a custom role
    if "company_ids" in data or "group" in data:
        current = [r.entity_id for r in db.query(HRScope).filter(HRScope.employee_id == emp.id)]
        group = data.get("group", not current)
        ids = _check_companies(db, data.get("company_ids", current), group)
        if sorted(ids) != sorted(current):              # 56: the same companies again add no HR account
            _set_scope(db, emp, ids)
    db.commit()
    _audit(db, root, "admin_updated", {k: str(v) for k, v in data.items()}, request, "employee", emp.id)
    return _admin_view(db, emp)


class EmailIn(BaseModel):
    email: EmailStr


@router.post("/admins/{admin_id}/email")
def root_change_admin_email(admin_id: int, payload: EmailIn, request: Request, db: Session = Depends(get_db),
                            root: SystemUser = Depends(Root)):
    """Roadmap 22: an Admin's new sign-in email (a mistyped one, or a new company address)."""
    from app.services import account_email
    emp = _admin_or_404(db, admin_id)
    out = account_email.change(db, emp, payload.email, request, by_system=root.id)
    _audit(db, root, "admin_email_changed", {"from": out["previous"], "to": out["email"]}, request, "employee", emp.id)
    return {**_admin_view(db, emp), "invite": out["invite"], "warnings": out["warnings"]}


@router.post("/admins/{admin_id}/resend")
def root_resend_admin(admin_id: int, request: Request, db: Session = Depends(get_db),
                      root: SystemUser = Depends(Root)):
    emp = _admin_or_404(db, admin_id)
    if emp.password_pending_at is None:
        raise HTTPException(409, "This Admin has already set a password. They can use Forgot password.")
    out = password_links.issue(db, emp, "invite", request=request, by_system=root.id)
    _audit(db, root, "admin_invite_resent", {"email": emp.email, "emailed": out["emailed"]}, request,
           "employee", emp.id)
    return {**_admin_view(db, emp), "invite": _invite_out(out)}


@router.post("/admins/{admin_id}/deactivate")
def root_deactivate_admin(admin_id: int, request: Request, db: Session = Depends(get_db),
                          root: SystemUser = Depends(Root)):
    from app.routers.auth import revoke_all_sessions
    emp = _admin_or_404(db, admin_id)
    emp.is_active = False
    revoked = revoke_all_sessions(db, emp.id)
    db.commit()
    _audit(db, root, "admin_deactivated", {"email": emp.email, "sessions_ended": revoked}, request, "employee", emp.id)
    return _admin_view(db, emp)


@router.post("/admins/{admin_id}/reactivate")
def root_reactivate_admin(admin_id: int, request: Request, db: Session = Depends(get_db),
                          root: SystemUser = Depends(Root)):
    emp = _admin_or_404(db, admin_id)
    emp.is_active = True
    db.commit()
    _audit(db, root, "admin_reactivated", {"email": emp.email}, request, "employee", emp.id)
    return _admin_view(db, emp)


@router.post("/admins/{admin_id}/reset-2step")
def root_reset_admin_2step(admin_id: int, request: Request, db: Session = Depends(get_db),
                           root: SystemUser = Depends(Root)):
    """A lost phone: their two-step sign-in is turned off; they set it up again at the next sign-in."""
    from app.services import login_security, mfa
    emp = _admin_or_404(db, admin_id)
    was_on = mfa.is_enabled(db, emp)
    mfa.turn_off(db, emp)
    login_security.unlock(db, emp)
    db.commit()
    _audit(db, root, "admin_2step_reset", {"email": emp.email, "was_on": was_on}, request, "employee", emp.id)
    return _admin_view(db, emp)


# ─────────────────────────────────────────────────────────────── other roots

class RootIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr


def _root_or_404(db: Session, root_id: int) -> SystemUser:
    u = db.get(SystemUser, root_id)
    if u is None:
        raise HTTPException(404, "Not found")
    return u


@router.get("/roots")
def root_roots(db: Session = Depends(get_db), root: SystemUser = Depends(Root)):
    return [_root_view(db, u, root) for u in db.query(SystemUser).order_by(SystemUser.name).all()]


@router.post("/roots", status_code=201)
def root_add_root(payload: RootIn, request: Request, db: Session = Depends(get_db),
                  root: SystemUser = Depends(Root)):
    import secrets
    email = payload.email.lower()
    if db.query(SystemUser.id).filter(SystemUser.email == email).first():
        raise HTTPException(400, "A system root with this email already exists")
    u = SystemUser(name=payload.name.strip(), email=email, hashed_password=hash_password(secrets.token_urlsafe(32)),
                   is_active=True, password_pending_at=datetime.utcnow(), created_by=root.id)
    db.add(u)
    db.commit()
    out = password_links.issue(db, u, "invite", request=request, by_system=root.id)
    _audit(db, root, "system_root_created", {"email": u.email, "emailed": out["emailed"]}, request, "system_user", u.id)
    return {**_root_view(db, u, root), "invite": _invite_out(out)}


@router.post("/roots/{root_id}/resend")
def root_resend_root(root_id: int, request: Request, db: Session = Depends(get_db),
                     root: SystemUser = Depends(Root)):
    u = _root_or_404(db, root_id)
    if u.password_pending_at is None:
        raise HTTPException(409, "This root has already set a password.")
    out = password_links.issue(db, u, "invite", request=request, by_system=root.id)
    _audit(db, root, "system_root_invite_resent", {"email": u.email}, request, "system_user", u.id)
    return {**_root_view(db, u, root), "invite": _invite_out(out)}


@router.post("/roots/{root_id}/deactivate")
def root_deactivate_root(root_id: int, request: Request, db: Session = Depends(get_db),
                         root: SystemUser = Depends(Root)):
    u = _root_or_404(db, root_id)
    others = (db.query(SystemUser.id).filter(SystemUser.id != u.id, SystemUser.is_active == True,  # noqa: E712
                                             SystemUser.password_pending_at.is_(None)).count())
    if others == 0:
        raise HTTPException(409, "This is the last active system root, so it can't be turned off.")
    u.is_active = False
    db.commit()
    _audit(db, root, "system_root_deactivated", {"email": u.email}, request, "system_user", u.id)
    return _root_view(db, u, root)


@router.post("/roots/{root_id}/reactivate")
def root_reactivate_root(root_id: int, request: Request, db: Session = Depends(get_db),
                         root: SystemUser = Depends(Root)):
    u = _root_or_404(db, root_id)
    u.is_active = True
    db.commit()
    _audit(db, root, "system_root_reactivated", {"email": u.email}, request, "system_user", u.id)
    return _root_view(db, u, root)


# ─────────────────────────────────────────────────────────────── audit

@router.get("/audit")
def root_audit(limit: int = 200, db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    """What system roots did (and their sign-ins), newest first."""
    rows = (db.query(AuditLog).filter(AuditLog.system_user_id.isnot(None))
            .order_by(AuditLog.id.desc()).limit(max(1, min(limit, 1000))).all())
    names = {u.id: u.email for u in db.query(SystemUser).all()}
    return [{"id": r.id, "at": _iso(r.timestamp), "action": r.action, "by": names.get(r.system_user_id),
             "status": r.status, "details": r.details or {}, "ip": r.ip_address,
             "resource_type": r.resource_type, "resource_id": r.resource_id} for r in rows]


# ─────────────────────────────────────────────────────────────── the /set-password page (public)

class TokenIn(BaseModel):
    token: str = Field(..., max_length=200)


class SetPasswordIn(TokenIn):
    password: str = Field(..., max_length=200)


@links_router.get("")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def link_view(token: str, request: Request, db: Session = Depends(get_db)):
    """{state: ok / expired / used / invalid, name, login, kind (employee / system)}."""
    return password_links.view(db, token)


@links_router.post("/set")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def link_set(payload: SetPasswordIn, request: Request, db: Session = Depends(get_db)):
    """The new password from a valid link -> {kind, login}: then sign in (the system console for a root)."""
    return password_links.set_password(db, payload.token, payload.password, request)


@links_router.post("/new")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def link_new(payload: TokenIn, request: Request, db: Session = Depends(get_db)):
    """"Send me a new link": always {sent: true}; the new link goes to the account's own email."""
    return password_links.request_new(db, payload.token, request)
