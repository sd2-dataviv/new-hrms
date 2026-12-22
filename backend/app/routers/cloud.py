"""34 D: cloud mode. The control plane's signed calls, the plan for the menu, and the Billing page.

  POST /api/cloud/plan        signed: the plan (limits, modules, billing state); null = standalone
  GET  /api/cloud/usage       signed: active employees, the plan, the database version
  POST /api/cloud/bootstrap   signed: the client's company and first Admin, made by the system root
  GET  /api/plan              signed in: what the menu hides ({"cloud": false, "company_off"} when standalone)
  GET  /api/billing           Admin: plan, usage and invoices from the control plane
  POST /api/billing/upgrade   Admin: a plan change (a payment link, or an invoice for bank transfer)
"""
from __future__ import annotations

import json
import time
from typing import Literal, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field, ValidationError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.employee import Employee
from app.services import cloud_plan

router = APIRouter(tags=["Cloud plan"])

CP_TIMEOUT = 15


async def signed(request: Request) -> bytes:
    body = await request.body()
    cloud_plan.verify(settings.CLOUD_SECRET, request.headers.get("x-hrms-cloud-time"),
                      request.headers.get("x-hrms-cloud-sig"), request.method, request.url.path, body)
    return body


def _json(body: bytes) -> dict:
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        raise HTTPException(422, "The body is not JSON")
    if not isinstance(data, dict):
        raise HTTPException(422, "The body must be an object")
    return data


def _usage(db: Session) -> dict:
    from sqlalchemy import text
    try:
        version = db.execute(text("select version_num from alembic_version")).scalar()
    except Exception:  # noqa: BLE001  (a unit-test database has no alembic table)
        db.rollback()
        version = None
    p = cloud_plan.plan(db)
    return {"employees": cloud_plan.active_count(db), "max_employees": (p or {}).get("max_employees"),
            "plan": (p or {}).get("plan"), "state": (p or {}).get("state"), "db_version": version}


@router.post("/cloud/plan")
def cloud_set_plan(body: bytes = Depends(signed), db: Session = Depends(get_db)):
    data = _json(body)
    value = cloud_plan.set_plan(db, data.get("plan"))
    return {"plan": value, "usage": _usage(db)}


@router.get("/cloud/usage")
def cloud_usage(_: bytes = Depends(signed), db: Session = Depends(get_db)):
    return _usage(db)


class BootstrapIn(BaseModel):
    company: str = Field(..., min_length=2, max_length=120)
    country: str = Field(..., min_length=2, max_length=2)
    admin_name: str = Field(..., min_length=2, max_length=120)
    admin_email: EmailStr
    language: Literal["en", "hi", "ar"] = "en"


@router.post("/cloud/bootstrap")
def cloud_bootstrap(request: Request, body: bytes = Depends(signed), db: Session = Depends(get_db)):
    """The client's company (the default entity, renamed) and its first Group Admin, created by this stack's
    system root (roadmap 20) with a "set your password" link. Again with the same email: a new link."""
    from app.models.location import Location
    from app.models.org import COUNTRIES, LegalEntity
    from app.models.system_user import SystemUser
    from app.routers import system
    from app.services import password_links
    try:
        payload = BootstrapIn(**_json(body))
    except ValidationError as err:
        raise HTTPException(422, err.errors(include_url=False, include_context=False, include_input=False))
    country = payload.country.upper()
    if country not in COUNTRIES:
        raise HTTPException(422, f"country must be one of {', '.join(COUNTRIES)}")
    root = db.query(SystemUser).filter(SystemUser.is_active == True).order_by(SystemUser.id).first()  # noqa: E712
    if root is None:
        raise HTTPException(409, "This stack has no system root: set SYSTEM_ROOT_EMAIL and restart")
    email = payload.admin_email.lower()
    existing = (db.query(Employee).execution_options(skip_scope=True)
                .filter(Employee.email == email, Employee.role == "admin").first())
    if existing is not None:
        if existing.password_pending_at is None:
            return {"admin_id": existing.id, "created": False, "invite": None, "note": "The Admin has set a password"}
        out = password_links.issue(db, existing, "invite", request=request, by_system=root.id)
        return {"admin_id": existing.id, "created": False, "invite": system._invite_out(out)}
    pack = COUNTRIES[country]
    ent = db.query(LegalEntity).filter(LegalEntity.is_default == True).first()  # noqa: E712
    if ent is not None and not db.query(Employee.id).execution_options(skip_scope=True).first():
        ent.name, ent.legal_name, ent.country = payload.company.strip(), payload.company.strip(), country
        ent.currency, ent.timezone, ent.weekend_days, ent.payroll_pack = (
            pack["currency"], pack["timezone"], pack["weekend"], pack["pack"])
        for loc in db.query(Location).filter(Location.is_default == True):  # noqa: E712
            loc.timezone, loc.entity_id = pack["timezone"], ent.id
        db.commit()
    admin = system.AdminIn(name=payload.admin_name, email=email, hr_role="full", group=True,
                           language=payload.language)
    out = system.root_add_admin(admin, request, db, root)
    return {"admin_id": out["id"], "created": True, "invite": out["invite"], "company": payload.company.strip()}


@router.get("/plan")
def my_plan(db: Session = Depends(get_db), me: Employee = Depends(get_current_user)):
    from app.services import company_kind, company_limits
    company_off = company_kind.off_for(db, me)            # 50 E: the companies' own, apart from the plan's
    own = {"company_off": company_off, **_languages(db, me)}
    near = company_limits.warnings(db, me)                # 56 C2: HR's banner, at 90 % or more
    if near:
        own["company_limits"] = near
    p = cloud_plan.plan(db)
    if not p:
        return {"cloud": False, **own}
    return {"cloud": True, "plan": p.get("plan"), "label": p.get("label"), "state": p.get("state"),
            "notice": p.get("notice"), "max_employees": p.get("max_employees"),
            "modules_off": cloud_plan.modules_off(p), "trial_ends": p.get("trial_ends"), **own}


def _languages(db: Session, me: Employee) -> dict:
    """53: the languages the person's company offers ({} = all). HR sees every language."""
    if me.role == "admin":
        return {}
    from app.services import company_profile, org_scope
    langs = company_profile.languages_of(org_scope.entity_of(db, me) or org_scope.default_entity(db))
    return {"languages": langs} if langs else {}


# ─────────────────────────────────────────────────────────────── the Billing page (via the control plane)

def _cp(method: str, path: str, payload: dict | None = None) -> dict:
    base = (settings.CONTROL_PLANE_URL or "").strip().rstrip("/")
    if not (base and settings.CLOUD_SECRET and settings.CLOUD_CLIENT):
        raise HTTPException(404, "Billing is for cloud accounts only")
    body = json.dumps(payload).encode() if payload is not None else b""
    ts = str(int(time.time()))
    head = {"X-HRMS-Cloud-Time": ts, "X-HRMS-Cloud-Client": settings.CLOUD_CLIENT,
            "X-HRMS-Cloud-Sig": cloud_plan.sign(settings.CLOUD_SECRET, ts, method, path, body),
            "Content-Type": "application/json"}
    try:
        r = httpx.request(method, base + path, content=body or None, headers=head, timeout=CP_TIMEOUT)
    except httpx.HTTPError:
        raise HTTPException(502, "The billing service can't be reached right now. Please try again later.")
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = None
        raise HTTPException(502 if r.status_code >= 500 else r.status_code,
                            detail if isinstance(detail, str) else "The billing service refused the request.")
    return r.json()


@router.get("/billing")
def billing(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    out = _cp("GET", f"/api/client/{settings.CLOUD_CLIENT}/billing")
    out["usage"] = {**(out.get("usage") or {}), "employees": cloud_plan.active_count(db)}
    return out


class UpgradeIn(BaseModel):
    plan: str = Field(..., min_length=2, max_length=40)
    period: Literal["monthly", "yearly"] = "monthly"
    note: Optional[str] = Field(None, max_length=200)


@router.post("/billing/upgrade")
def billing_upgrade(payload: UpgradeIn, me: Employee = Depends(require_admin)):
    return _cp("POST", f"/api/client/{settings.CLOUD_CLIENT}/upgrade",
               {**payload.model_dump(), "by": me.email})
