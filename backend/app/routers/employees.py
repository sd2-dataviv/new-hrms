from typing import Annotated, Optional
import os
import secrets

from pydantic import BaseModel, EmailStr, TypeAdapter
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.services import custom_fields
from app.core.database import get_db
from app.core.fast_json import fast_get
from app.core.dependencies import (ensure_hr_area, ensure_may_manage_hr_access, ensure_self_or_admin, get_current_user,
                                   hr_may, hr_role, require_admin)
from app.core.security import hash_password
from app.models.agency import Agency
from app.models.employee import Employee
from app.models.hr_access_role import HRAccessRole
from app.models.location import Location
from app.routers.auth import revoke_all_sessions
from app.schemas.auth import PasswordResetRequest
from app.schemas.employee import EmployeeCreate, EmployeeResponse, EmployeeUpdate, RoleEnum
from app.services import audit_service, department_service, field_security, org_scope
from app.services import hr_access_roles as hr_roles_svc   # 28 K
from app.services.audit_service import log_action
from app.services import filestore                    # 28 O: files decrypted when sent

EMPLOYEE_DOCS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "employee_documents",
)
os.makedirs(EMPLOYEE_DOCS_DIR, exist_ok=True)

VALID_LABELS = {"id_proof", "resume", "signed_offer", "pan_card", "aadhar_card", "other"}
ALLOWED_MIME  = {"application/pdf", "image/jpeg", "image/png"}
ALLOWED_EXT   = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

router = APIRouter(prefix="/employees", tags=["Employees"])


def _check_location(db: Session, location_id: int | None) -> None:
    """A set location must exist and be active (None = the default location)."""
    if location_id is None:
        return
    loc = db.query(Location).filter(Location.id == location_id).first()
    if not loc or not loc.is_active:
        raise HTTPException(status_code=400, detail="Location not found or inactive")


def _check_pay(db: Session, agency_id: int | None, pay_basis: str, pay_rate: float | None) -> None:
    """A set agency must exist; daily / hourly pay needs a rate."""
    if agency_id is not None:
        agency = db.query(Agency).filter(Agency.id == agency_id).first()
        if not agency or not agency.is_active:
            raise HTTPException(status_code=400, detail="Agency not found or inactive")
    if pay_basis in ("daily", "hourly") and not pay_rate:    # "piece": the piece rates (Shop floor)
        raise HTTPException(status_code=400, detail=f"Set the {pay_basis} rate for {pay_basis} pay")


def _employee_code(db: Session, value: str | None, except_id: int | None = None) -> str | None:
    """Phase 8 A: the factory's employee code, one per employee."""
    if not value:
        return None
    q = db.query(Employee).execution_options(skip_scope=True).filter(Employee.employee_code == value)
    if except_id:
        q = q.filter(Employee.id != except_id)
    other = q.first()
    if other is not None:
        raise HTTPException(status_code=400, detail=f"Employee code {value} already belongs to {other.name}")
    return value


def _device_id(db: Session, value: str | None, except_id: int | None = None) -> str | None:
    """Phase 7 A: the user number on biometric machines, one per employee."""
    value = (value or "").strip() or None
    if value is None:
        return None
    q = db.query(Employee).execution_options(skip_scope=True).filter(Employee.device_user_id == value)
    if except_id:
        q = q.filter(Employee.id != except_id)
    other = q.first()
    if other is not None:
        raise HTTPException(status_code=400, detail=f"Device user ID {value} already belongs to {other.name}")
    return value


def _check_division(db: Session, division_id: int | None, location_id: int | None) -> None:
    """A division must belong to the entity of the person's site."""
    if not division_id:
        return
    from app.models.org import Division
    d = db.get(Division, division_id)
    if d is None or not d.is_active:
        raise HTTPException(status_code=400, detail="Division not found or inactive")
    loc = db.get(Location, location_id) if location_id else None
    ent = org_scope.entity_of_location(db, loc)
    if ent is not None and d.entity_id != ent.id:
        raise HTTPException(status_code=400, detail=f"{d.name} is a division of another entity than this site's")


def check_manager(db: Session, employee_id: int | None, manager_id: int | None) -> None:
    """37 A3: the manager exists and is active, and the line above them never comes back to this person."""
    if not manager_id:
        return
    def bad(msg):
        return HTTPException(422, [{"loc": ["body", "reporting_manager_id"], "type": "value_error", "msg": msg}])
    if manager_id == employee_id:
        raise bad("Someone can't be their own reporting manager")
    q = db.query(Employee).execution_options(skip_scope=True)
    mgr = q.filter(Employee.id == manager_id).first()
    if mgr is None:
        raise bad("Reporting manager not found")
    if not mgr.is_active:
        raise bad(f"{mgr.name} is not active: choose an active manager")
    seen, cur = set(), mgr
    while cur is not None and cur.reporting_manager_id and cur.id not in seen:
        seen.add(cur.id)
        if cur.reporting_manager_id == employee_id:
            raise bad(f"{mgr.name} reports (directly or through others) to this person: that would make a loop")
        cur = q.filter(Employee.id == cur.reporting_manager_id).first()


def _audit_value(v):
    v = getattr(v, "value", v)
    return v.isoformat() if hasattr(v, "isoformat") else v


def record_version(view: dict) -> str:
    """Phase 10 A: a short keyed hash of what the employee record looks like now (an ETag).
    Keyed (HMAC with a key from SECRET_KEY): a plain hash would let someone who can't see the pay
    guess the salary by trying values until the hash matches."""
    import hashlib
    import hmac
    import json

    from app.core.config import settings
    clean = {k: v for k, v in view.items()
             if k not in ("version", "masked_fields", "email_verified_at", "phone_verified_at", "warnings")}
    key = hashlib.sha256(b"record-version:" + settings.SECRET_KEY.encode()).digest()
    return hmac.new(key, json.dumps(clean, sort_keys=True, default=str).encode(), hashlib.sha256).hexdigest()[:16]


def with_entity(db: Session, employees, viewer: Employee | None = None):
    """Fill in each employee's entity and currency (through their site) for the response.
    Phase 17 C: with a viewer, the sensitive fields they may not see are masked (field_security)."""
    from app.models.org import LegalEntity
    ents = {e.id: e for e in db.query(LegalEntity).execution_options(skip_scope=True)}
    loc_ent = dict(db.query(Location.id, Location.entity_id).execution_options(skip_scope=True))
    default_loc = db.query(Location.id).execution_options(skip_scope=True).filter(
        Location.is_default == True).scalar()  # noqa: E712
    dflt = org_scope.default_entity(db)
    one = not isinstance(employees, list)
    open_all = viewer is not None and field_security.sees_all(viewer)   # load test 34 L: no per-row checks
    out = []
    for e in ([employees] if one else employees):
        ent = ents.get(loc_ent.get(e.location_id or default_loc)) or dflt
        view = EmployeeResponse.model_validate(e).model_dump()
        view.update(entity_id=ent.id if ent else None, currency=ent.currency if ent else "INR")
        view["hr_role"] = hr_role(e)                 # Phase 17 C: null for non-HR
        if view["hr_role"] == "custom":              # 28 K
            view["hr_role"] = f"custom:{e.hr_access_role_id}"
        view["hr_role_label"] = hr_roles_svc.label_of(e)
        view["version"] = record_version(view)       # Phase 10 A: sent back as If-Match on an edit
        if open_all:
            view["masked_fields"] = []
        elif viewer is not None:                     # Phase 17 C: after the version (the same for every viewer)
            hidden = field_security.hidden_fields(db, viewer, e.id, view.keys() & field_security.SENSITIVE)
            view = field_security.apply(db, viewer, e.id, view)
            view["masked_fields"] = hidden
        out.append(view)
    return out[0] if one else out


def _norm_hr_role(v) -> str | None:
    v = getattr(v, "value", v)
    return None if v in (None, "", "full") else v


def _current_hr_role(e: Employee) -> str | None:
    """The stored HR access as an hr_role value (28 K: "custom:<id>")."""
    if e.hr_access_role_id:
        return f"custom:{e.hr_access_role_id}"
    return _norm_hr_role(e.hr_role)


def _access_label(db: Session, v: str | None) -> str:
    if v and v.startswith("custom:"):
        r = db.get(HRAccessRole, int(v.split(":", 1)[1]))
        return f"custom:{r.name if r else v}"
    return v or "full"


def _hr_access_rules(db: Session, user: Employee, employee: Employee, update_data: dict) -> tuple | None:
    """Phase 17 C, on an HR edit: only full HR changes someone's HR access (never their own), and a
    sub-role without pay access can't change pay. Returns (old, new) when the HR access changes."""
    change = None
    # Stage 3: making someone HR, taking HR away, or changing another HR account's sign-in email or
    # active flag is full Group HR's call (else an assistant could make, or take over, a full HR account)
    role_after = getattr(update_data.get("role"), "value", update_data.get("role")) or employee.role
    if employee.id != user.id and (
            (role_after == "admin") != (employee.role == "admin")
            or (employee.role == "admin" and (
                ("email" in update_data and (update_data["email"] or "").lower() != (employee.email or "").lower())
                or ("is_active" in update_data and update_data["is_active"] is not None
                    and bool(update_data["is_active"]) != bool(employee.is_active))))):
        ensure_may_manage_hr_access(user, db, reason="hr_account_change")
    if update_data.get("reporting_manager_id") and update_data["reporting_manager_id"] != employee.reporting_manager_id:
        check_manager(db, employee.id, update_data["reporting_manager_id"])
    if "hr_role" in update_data:
        new, old = _norm_hr_role(update_data["hr_role"]), _current_hr_role(employee)
        if new == old:
            update_data.pop("hr_role")
        else:
            if employee.id == user.id:
                raise HTTPException(status_code=400, detail="You cannot change your own HR access")
            ensure_hr_area(user, "hr_roles", db)
            role_after = getattr(update_data.get("role"), "value", update_data.get("role")) or employee.role
            if new is not None and role_after != "admin":
                raise HTTPException(422, [{"loc": ["body", "hr_role"], "type": "value_error",
                                           "msg": "HR access is only for HR users (role HR Head)"}])
            if new is not None and new.startswith("custom:"):      # 28 K: a custom role
                rid = int(new.split(":", 1)[1])
                if db.get(HRAccessRole, rid) is None:
                    raise HTTPException(422, [{"loc": ["body", "hr_role"], "type": "value_error",
                                               "msg": "That HR role no longer exists"}])
                update_data["hr_role"], update_data["hr_access_role_id"] = "custom", rid
            else:
                update_data["hr_role"], update_data["hr_access_role_id"] = new, None
            change = (_access_label(db, old), _access_label(db, new))
    # Stage 3: how someone is paid (basis, agency) is pay too, like the salary and the rate
    for k in ("pay_basis", "agency_id"):
        if k in update_data and update_data[k] != getattr(employee, k) and not hr_may(user, "pay"):
            ensure_hr_area(user, "pay", db)
    for k in ("monthly_salary", "pay_rate"):
        if k in update_data and not field_security.can_see(db, user, k, employee.id):
            same = (update_data[k] or 0) == (getattr(employee, k) or 0)
            if field_security.is_masked(update_data[k]) or same:
                update_data.pop(k)
            else:
                ensure_hr_area(user, "pay", db)
    return change


_EMPLOYEE_LIST = TypeAdapter(list[EmployeeResponse])


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _search(query, q: str | None, *cols):
    """Name / code / email / department containing `q` (any case)."""
    q = (q or "").strip()
    if not q:
        return query
    pat = _like(q.lower())
    from sqlalchemy import func, or_
    return query.filter(or_(*[func.lower(c).like(pat, escape="\\") for c in cols]))


def at_site(query, db: Session, location_id: int | None):
    """People of one site (no site set = the default site)."""
    if not location_id:
        return query
    loc = db.get(Location, location_id)
    if loc is not None and loc.is_default:
        return query.filter((Employee.location_id == location_id) | (Employee.location_id.is_(None)))
    return query.filter(Employee.location_id == location_id)


@router.get("", response_model=list[EmployeeResponse])
def list_employees(
    include_inactive: bool = False,
    page: Annotated[Optional[int], Query(ge=1, le=100_000, description="34 S: with a page, {items, total, ...}")] = None,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
    q: Annotated[Optional[str], Query(max_length=100)] = None,
    department_id: Optional[int] = None,
    location_id: Optional[int] = None,
    status_filter: Annotated[Optional[str], Query(alias="status", pattern="^(active|inactive|all)$")] = None,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_admin),
):
    # Active employees only by default, so the list matches the analytics
    # headcount (Department Distribution chart). Pass ?include_inactive=true to
    # also list deactivated employees (e.g. to reactivate one).
    query = db.query(Employee)
    if page is None:
        if not include_inactive:
            query = query.filter(Employee.is_active == True)  # noqa: E712
        # load test 34 L: rendered once by pydantic (FastAPI's response_model path checked 5,000 rows twice)
        return Response(_EMPLOYEE_LIST.dump_json(_EMPLOYEE_LIST.validate_python(with_entity(db, query.all(), current_user))),
                        media_type="application/json")
    from sqlalchemy import func
    from fastapi.responses import JSONResponse
    st = status_filter or ("all" if include_inactive else "active")
    if st != "all":
        query = query.filter(Employee.is_active == (st == "active"))
    if department_id:
        query = query.filter(Employee.department_id == department_id)
    query = at_site(query, db, location_id)
    query = _search(query, q, Employee.name, Employee.email, Employee.employee_code, Employee.department)
    total = query.count()
    rows = query.order_by(Employee.name, Employee.id).offset((page - 1) * size).limit(size).all()
    roles = dict(db.query(Employee.role, func.count(Employee.id))
                 .filter(Employee.is_active == True).group_by(Employee.role).all())  # noqa: E712
    items = _EMPLOYEE_LIST.dump_python(_EMPLOYEE_LIST.validate_python(with_entity(db, rows, current_user)), mode="json")
    return JSONResponse({"items": items, "total": total, "page": page, "size": size, "role_counts": roles})


def _pick_view(db: Session, viewer: Employee, rows, with_phone: bool) -> list[dict]:
    from app.models.org import LegalEntity
    ents = {e.id: e.currency for e in db.query(LegalEntity).execution_options(skip_scope=True)}
    ents[None] = None
    loc_ent = dict(db.query(Location.id, Location.entity_id).execution_options(skip_scope=True))
    default_loc = db.query(Location.id).execution_options(skip_scope=True).filter(
        Location.is_default == True).scalar()  # noqa: E712
    dflt = org_scope.default_entity(db)
    out = []
    for e in rows:
        ent_id = loc_ent.get(e.location_id or default_loc) or (dflt.id if dflt else None)
        v = {"id": e.id, "name": e.name, "employee_code": e.employee_code, "department": e.department,
             "designation": e.designation, "role": e.role, "is_active": bool(e.is_active), "email": e.email,
             "location_id": e.location_id, "entity_id": ent_id, "currency": ents.get(ent_id) or "INR",
             "join_date": e.join_date.date().isoformat() if e.join_date else None}
        if with_phone:
            v["phone"] = e.phone if field_security.can_see(db, viewer, "phone", e.id) \
                else field_security.mask("phone", e.phone)
        out.append(v)
    return out


@fast_get(router, "/pick")
def pick_employees(
    q: Annotated[Optional[str], Query(max_length=100)] = None,
    ids: Annotated[Optional[str], Query(max_length=2000, description="comma-separated ids (a chosen value)")] = None,
    include_inactive: bool = False,
    roles: Annotated[Optional[str], Query(max_length=60, description="e.g. admin,manager")] = None,
    with_phone: bool = False,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    everyone: Annotated[bool, Query(alias="all", description="HR: everyone in scope, light, by name")] = False,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """34 S: a light list for dropdowns (search as you type). HR: everyone in their scope;
    a manager: their direct reports (as /team/members); anyone else: refused."""
    from app.core.permissions import TEAM_READ, has_permission
    if current_user.role != "admin" and not has_permission(current_user.role, TEAM_READ):
        raise HTTPException(status_code=403, detail="Admin access required")
    # plain rows, not ORM objects: the light list of everyone is thousands of them
    query = db.query(Employee.id, Employee.name, Employee.employee_code, Employee.department, Employee.designation,
                     Employee.role, Employee.is_active, Employee.email, Employee.location_id, Employee.phone,
                     Employee.join_date)
    if current_user.role != "admin":
        query = query.filter(Employee.reporting_manager_id == current_user.id)
    if ids is not None:
        wanted = [int(x) for x in ids.split(",") if x.strip().isdigit()][:200]
        return _pick_view(db, current_user, query.filter(Employee.id.in_(wanted or [-1])).all(), with_phone)
    if not include_inactive:
        query = query.filter(Employee.is_active == True)  # noqa: E712
    if roles:
        query = query.filter(Employee.role.in_([r.strip() for r in roles.split(",") if r.strip()]))
    if with_phone:
        query = query.filter(Employee.phone.isnot(None), Employee.phone != "")
    if everyone:
        if current_user.role != "admin":
            raise HTTPException(status_code=403, detail="Admin access required")
        return _pick_view(db, current_user, query.order_by(Employee.name, Employee.id).all(), with_phone)
    if (q or "").strip():
        query = _search(query, q, Employee.name, Employee.employee_code, Employee.email, Employee.department)
        query = query.order_by(Employee.name, Employee.id)
    else:
        # nothing typed: a small company sees everyone, a big one the first 200 by name
        query = query.order_by(Employee.name, Employee.id)
        limit = max(limit, 200)
    return _pick_view(db, current_user, query.limit(limit).all(), with_phone)


def _new_language(db: Session, location_id) -> str | None:
    from app.services import company_profile
    loc = db.get(Location, location_id) if location_id else None
    return company_profile.language_for_new(org_scope.entity_of_location(db, loc) or org_scope.default_entity(db))


@router.post("", response_model=EmployeeResponse, status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: EmployeeCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_admin),
):
    if db.query(Employee).execution_options(skip_scope=True).filter(Employee.email == payload.email.lower()).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    if not payload.invite and not payload.password:              # roadmap 20: a password, or the email link
        raise HTTPException(422, [{"loc": ["body", "password"], "type": "value_error",
                                   "msg": "Give a password, or choose to email a link to set the password"}])
    if (payload.monthly_salary or payload.pay_rate) and not hr_may(current_user, "pay"):
        ensure_hr_area(current_user, "pay", db, request)     # Phase 17 C: an HR assistant adds people without pay
    if payload.role.value == "admin":                       # Stage 3: a new HR account is full Group HR's call
        ensure_may_manage_hr_access(current_user, db, request, reason="hr_account_create")

    check_manager(db, None, payload.reporting_manager_id)
    location_id = payload.location_id or None
    if location_id is None:                      # an HR Head of some companies: their first site
        site = org_scope.first_site_id(db)
        if site in (-1, -2):
            msg = org_scope.NO_SITE if site == -1 else org_scope.CHOOSE_SITE
            raise HTTPException(422, [{"loc": ["body", "location_id"], "msg": msg, "type": "value_error"}])
        location_id = site
    _check_location(db, location_id)
    _check_pay(db, payload.agency_id, payload.pay_basis, payload.pay_rate)
    _check_division(db, payload.division_id, location_id)

    employee = Employee(
        name=payload.name,
        email=payload.email.lower(),
        hashed_password=hash_password(payload.password if not payload.invite else secrets.token_urlsafe(32)),
        password_pending_at=datetime.utcnow() if payload.invite else None,
        designation=payload.designation,
        monthly_salary=payload.monthly_salary,
        role=payload.role.value,
        phone=payload.phone or None,
        employment_type=payload.employment_type.value,
        reporting_manager_id=payload.reporting_manager_id or None,
        location_id=location_id,
        agency_id=payload.agency_id or None,
        pay_basis=payload.pay_basis,
        pay_rate=payload.pay_rate,
        division_id=payload.division_id or None,
        skill_grade=payload.skill_grade,
        nationality=(payload.nationality or "").upper() or None,
        outdoor=payload.outdoor,
        ramadan_hours=payload.ramadan_hours,
        device_user_id=_device_id(db, payload.device_user_id),
        multi_site=payload.multi_site,
        line_id=getattr(payload, "line_id", None) or None,
        employee_code=_employee_code(db, payload.employee_code),
        custom=custom_fields.clean(db, payload.custom, {}, creating=True) or None,   # Phase 10 B
        language=_new_language(db, location_id),                                     # 53: the setup's choice
        **({"join_date": datetime.combine(payload.join_date, datetime.min.time())} if payload.join_date else {}),
    )
    db.add(employee)
    db.flush()
    _assign_department(db, employee, payload.department)
    db.commit()
    db.refresh(employee)
    from app.services import payroll_checks, probation
    probation.start_for_new_hire(db, employee)                  # 39 BUG-19: like a hire from Hiring
    if payroll_checks.open_for(db, employee, "add", [current_user.id], audit_by=current_user.id, request=request):
        db.commit()                                              # Phase 5: pay waits for Payroll's check
    log_action(db, "employee_created", current_user.id,
               {"email": employee.email, "role": employee.role, "department": employee.department},
               request=request, resource_type="employee", resource_id=employee.id)
    from app.services import webhooks
    webhooks.emit(db, "employee.created", webhooks.employee_data(employee))   # Phase 8 B
    view = with_entity(db, employee, current_user)
    view["warnings"] = _email_warnings(db, employee.email)     # roadmap 18 C: told, not blocked
    if payload.invite:                                         # roadmap 20: the "set your password" email
        from app.services import password_links
        out = password_links.issue(db, employee, "invite", request=request, by_employee=current_user.id)
        view["invite"] = {"emailed": out["emailed"], "url": None if out["emailed"] else out["url"],
                          "expires_at": out["expires_at"]}
    return view


class EmailChangeIn(BaseModel):
    email: EmailStr


@router.post("/{employee_id}/email")
def change_email(employee_id: int, payload: EmailChangeIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    """Roadmap 22: a new sign-in email (sessions end, the old address is told, a waiting invitation
    goes to the new one, the old email stays a face alias for the cameras)."""
    from app.services import account_email
    employee = db.query(Employee).filter(Employee.id == employee_id).first()     # HR scope applies
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    if employee.id == current_user.id:
        raise HTTPException(403, "Another HR person changes your own email")
    if employee.role == "admin":
        ensure_may_manage_hr_access(current_user, db, request, reason="hr_email_change")
    out = account_email.change(db, employee, payload.email, request, by_employee=current_user.id)
    log_action(db, "employee_email_changed", current_user.id, {"from": out["previous"], "to": out["email"],
                                                              "sessions_ended": out["sessions_ended"]},
               request=request, resource_type="employee", resource_id=employee.id)
    return out


@router.post("/{employee_id}/invite")
def resend_invite(employee_id: int, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_admin)):
    """Roadmap 20: a new "set your password" link for someone who hasn't set one yet (the old link ends)."""
    from app.services import password_links
    employee = db.query(Employee).filter(Employee.id == employee_id).first()     # HR scope applies
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    if employee.password_pending_at is None:
        raise HTTPException(409, "This person has already set a password. They can use Forgot password.")
    if employee.role == "admin" and employee.id != current_user.id:
        ensure_may_manage_hr_access(current_user, db, request, reason="hr_invite_resend")
    out = password_links.issue(db, employee, "invite", request=request, by_employee=current_user.id)
    log_action(db, "employee_invite_resent", current_user.id, {"email": employee.email, "emailed": out["emailed"]},
               request=request, resource_type="employee", resource_id=employee.id)
    return {"emailed": out["emailed"], "url": None if out["emailed"] else out["url"], "expires_at": out["expires_at"]}


def _email_warnings(db: Session, email: str | None) -> list[str] | None:
    """Roadmap 18 C: an email outside the allowed company domains is saved (HR decides), with a warning:
    the person can't sign in with it (their employee code still works)."""
    from app.models.employee import NO_EMAIL_DOMAIN
    from app.services import login_security
    domains = login_security.allowed_domains(db)
    if not email or not domains or login_security.email_allowed(db, email, domains) \
            or login_security.domain_of(email) == NO_EMAIL_DOMAIN:
        return None
    return [f"{email} is not on the company email domains ({', '.join(domains)}). This person can't sign in "
            "with it; they can sign in with their employee code, or give them a company email."]


@router.get("/{employee_id}", response_model=EmployeeResponse)
def get_employee(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    if current_user.role != "admin" and current_user.id != employee_id:
        raise HTTPException(status_code=403, detail="Access denied")
    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    return with_entity(db, employee, current_user)


def _assign_department(db: Session, employee: Employee, name: str | None) -> None:
    try:
        department_service.assign_by_name(db, employee, name, commit=False, create=False)
    except department_service.UnknownDepartment as e:
        raise HTTPException(422, [{"loc": ["body", "department"], "type": "value_error", "msg": str(e)}])


@router.put("/{employee_id}", response_model=EmployeeResponse)
def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
    if_match: Optional[str] = Header(None, alias="If-Match"),
    request: Request = None,
):
    if current_user.role != "admin" and current_user.id != employee_id:
        raise HTTPException(status_code=403, detail="Access denied")

    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    # Phase 10 A: an edit made on an old copy is refused instead of silently overwriting someone else's
    # (37 A5: the version may also come in the body)
    sent_version = if_match if isinstance(if_match, str) and if_match else (payload.version or None)
    if sent_version and sent_version.strip('W/"') != with_entity(db, employee)["version"]:
        from app.core.errors import AppError
        raise AppError(412, f"{employee.name} was changed by someone else after you opened them. "
                            "Reload to see the latest details, then make your change again.", code="edit_conflict")

    was_active = employee.is_active
    email_before = (employee.email or "").lower()
    update_data = payload.model_dump(exclude_unset=True)
    update_data.pop("version", None)
    new_email = update_data.pop("email", None)
    if new_email is not None and new_email.strip().lower() != email_before:      # 37 B3: not dropped in silence
        raise HTTPException(422, [{"loc": ["body", "email"], "type": "value_error",
                                   "msg": "Change the sign-in email with Change email (it ends sessions and tells "
                                          "the old address)"}])
    empty = [k for k in ("name", "role", "employment_type", "is_active", "profile_complete")
             if k in update_data and update_data[k] is None]
    if empty:                                               # a required value sent as null: a field error, not a 500
        raise HTTPException(422, [{"loc": ["body", k], "type": "value_error", "msg": "Can't be empty"} for k in empty])
    old_values = {k: _audit_value(getattr(employee, k, None)) for k in update_data}
    # Self-service edits are limited to personal details. Everything that
    # places a person in the organisation — role, pay, status, department,
    # reporting line — is HR's call: an employee re-pointing their own
    # reporting_manager_id could otherwise leave their manager's oversight.
    if current_user.role != "admin":
        own = ("name", "phone", "language", "whatsapp_opt_in", "custom")
        # stage 7: a change to an HR field is refused, not dropped in silence (unchanged values pass)
        hr_fields = ("monthly_salary", "pay_rate", "pay_basis", "role", "is_active", "reporting_manager_id",
                     "designation", "location_id", "division_id", "agency_id", "email")
        hr_only = sorted(k for k in hr_fields if k in update_data
                         and update_data[k] not in (None, "") and update_data[k] != getattr(employee, k, None))
        if hr_only:
            raise HTTPException(403, f"HR changes {', '.join(hr_only)}: ask HR")
        update_data = {k: v for k, v in update_data.items() if k in own}
        # Phase 14 F: a new name or phone goes to HR first (My profile → Ask to change)
        for k in ("name", "phone"):
            if k in update_data and (update_data[k] or None) != (getattr(employee, k) or None):
                raise HTTPException(422, [{"loc": ["body", k], "type": "value_error",
                                           "msg": f"HR approves a new {k}: use My profile → Ask to change"}])
            update_data.pop(k, None)
    elif employee.id == current_user.id:
        # An HR Head demoting or deactivating themselves could lock the
        # organisation out of administration entirely.
        if update_data.get("role") not in (None, "admin", RoleEnum.admin):
            raise HTTPException(status_code=400, detail="You cannot change your own role")
        if update_data.get("is_active") is False:
            raise HTTPException(status_code=400, detail="You cannot deactivate your own account")
    # Roadmap 21: someone who left through an exit comes back only by Rehire (a new joining day, the
    # old last working day cleared), never by switching them active again
    if update_data.get("is_active") is True and not was_active:
        from app.services import exits as exits_svc
        if exits_svc.needs_rehire(employee):
            raise HTTPException(409, f"{employee.name} left through an exit: use Rehire to bring them back.")
    if update_data.get("is_active") is False and was_active:
        n = (db.query(Employee).execution_options(skip_scope=True)
             .filter(Employee.reporting_manager_id == employee.id, Employee.is_active == True).count())  # noqa: E712
        if n:                                               # their reports would point at an inactive manager
            raise HTTPException(409, f"Move their {n} report{'s' if n != 1 else ''} to another manager first, "
                                     "then deactivate them.")
    hr_role_change = None
    if current_user.role == "admin":
        hr_role_change = _hr_access_rules(db, current_user, employee, update_data)
    # Phase 15 D: HR's edits of the job fields are kept in the job history (kind "edit")
    from app.services import job_changes
    job_before = job_changes.snapshot(employee) if current_user.role == "admin" else None

    if "department" in update_data:
        _assign_department(db, employee, update_data.pop("department"))
    if "location_id" in update_data:
        _check_location(db, update_data["location_id"])
    if "division_id" in update_data or "location_id" in update_data:
        _check_division(db, update_data.get("division_id", employee.division_id),
                        update_data.get("location_id", employee.location_id))
    if {"agency_id", "pay_basis", "pay_rate"} & update_data.keys():
        if update_data.get("pay_basis", "") is None:
            update_data.pop("pay_basis")
        _check_pay(db, update_data.get("agency_id", employee.agency_id),
                   update_data.get("pay_basis", employee.pay_basis),
                   update_data.get("pay_rate", employee.pay_rate))

    if update_data.get("join_date") is not None:
        update_data["join_date"] = datetime.combine(update_data["join_date"], datetime.min.time())
    elif "join_date" in update_data:
        update_data.pop("join_date")
    if "device_user_id" in update_data:
        update_data["device_user_id"] = _device_id(db, update_data["device_user_id"], employee.id)
    if "employee_code" in update_data:
        update_data["employee_code"] = _employee_code(db, update_data["employee_code"], employee.id)
    if "custom" in update_data:                              # Phase 10 B: checked against the definitions
        update_data["custom"] = custom_fields.clean(db, update_data["custom"] or {}, employee.custom or {},
                                                    self_service=current_user.role != "admin") or None
    if update_data.get("whatsapp_opt_in") is not None:      # Phase 7 B: when they said yes
        if update_data["whatsapp_opt_in"] and not employee.whatsapp_opt_in:
            employee.whatsapp_opt_in_at = datetime.utcnow()
    for flag in ("outdoor", "ramadan_hours", "multi_site", "whatsapp_opt_in"):
        if flag in update_data and update_data[flag] is None:
            update_data.pop(flag)
    for field, value in update_data.items():
        if field == "role" and value is not None:
            value = value.value if hasattr(value, "value") else value
        if field == "employment_type" and value is not None:
            value = value.value if hasattr(value, "value") else value
        setattr(employee, field, value)

    # Auto-set profile_complete when all key fields are filled
    _REQUIRED_PROFILE_FIELDS = ("name", "email", "department", "designation", "phone", "employment_type")
    if all(getattr(employee, f) for f in _REQUIRED_PROFILE_FIELDS):
        employee.profile_complete = True
    if job_before is not None:
        job_changes.record_edit(db, employee, job_before, current_user.id)
    if employee.role != "admin" and (employee.hr_role or employee.hr_access_role_id):   # 17 C / 28 K: HR users only
        employee.hr_role, employee.hr_access_role_id = None, None
    closed = []
    if was_active and not employee.is_active:               # QA3: nothing of theirs waits past their last day
        from app.services import exits as exits_svc
        last = employee.last_working_day or exits_svc.today_for(db, employee)
        closed = exits_svc.close_open_requests(db, employee, last, current_user.id, "Cancelled: they were deactivated")

    db.commit()
    db.refresh(employee)
    if hr_role_change:
        log_action(db, "hr_role_changed", current_user.id, {"from": hr_role_change[0], "to": hr_role_change[1]},
                   resource_type="employee", resource_id=employee.id)
    changes = {k: {"from": old_values.get(k), "to": _audit_value(getattr(employee, k, None))}
               for k in old_values if k not in ("hr_role", "hr_access_role_id")
               and old_values.get(k) != _audit_value(getattr(employee, k, None))}
    if changes:                                             # 37 A4: who changed what, from and to
        log_action(db, "employee_updated", current_user.id, {"name": employee.name, "changes": changes},
                   request=request, resource_type="employee", resource_id=employee.id)
    if was_active and not employee.is_active:
        log_action(db, "employee_deactivated", current_user.id,
                   {"name": employee.name, "leave_cancelled": [lr.id for lr in closed]},
                   request=request, resource_type="employee", resource_id=employee.id)
    if update_data:                                         # Phase 8 D: to the client's webhooks
        from app.services import webhooks
        if was_active and not employee.is_active:
            webhooks.emit(db, "employee.deactivated", webhooks.employee_data(employee))
        else:
            webhooks.emit(db, "employee.updated", {**webhooks.employee_data(employee), "fields": sorted(update_data)})
    view = with_entity(db, employee, current_user)
    if (employee.email or "").lower() != email_before:
        view["warnings"] = _email_warnings(db, employee.email)    # roadmap 18 C
    return view


@router.put("/{employee_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def reset_employee_password(
    employee_id: int,
    payload: PasswordResetRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_admin),
):
    """HR Head sets a new password for someone, e.g. an employee who only ever
    had a random one (face-enrolled or SSO-created) or who forgot theirs.
    Every session that person has is signed out."""
    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    if employee.role == "admin" and employee.id != current_user.id:   # Stage 3: no taking over an HR account
        ensure_may_manage_hr_access(current_user, db, request, reason="hr_password_reset")

    employee.hashed_password = hash_password(payload.new_password)
    employee.password_pending_at = None                # roadmap 20: an invited person now has a password
    revoked = revoke_all_sessions(db, employee.id)
    db.commit()

    audit_service.log_action(
        db,
        audit_service.PASSWORD_RESET,
        performed_by=current_user.id,
        details={"email": employee.email, "sessions_revoked": revoked},
        request=request,
        resource_type="employee",
        resource_id=employee.id,
    )


@router.delete("/{employee_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_employee(
    employee_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_admin),
):
    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    if employee.id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    if employee.role == "admin":                            # deleting an HR account is full Group HR's call
        ensure_may_manage_hr_access(current_user, db, request, reason="hr_account_delete")

    # Detach subordinates so their reporting_manager_id doesn't dangle at a
    # deleted row (the edit form and org chart read this).
    db.query(Employee).filter(Employee.reporting_manager_id == employee_id).update(
        {Employee.reporting_manager_id: None}, synchronize_session=False
    )

    snapshot = {"name": employee.name, "email": employee.email, "role": employee.role}
    db.delete(employee)
    try:
        db.commit()
    except IntegrityError:
        # Audit rows, sessions, payroll etc. still point at this person; that
        # history must stay, so they can only be deactivated, not deleted.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{snapshot['name']} has history (audit log, sessions, payroll, ...) and can't be deleted. "
                   "Deactivate the account instead.",
        )

    audit_service.log_action(
        db,
        audit_service.EMPLOYEE_DELETED,
        performed_by=current_user.id,
        details=snapshot,
        request=request,
        resource_type="employee",
        resource_id=employee_id,
    )


_MAGIC = {".pdf": b"%PDF", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".png": b"\x89PNG\r\n\x1a\n"}


def _looks_like(ext: str, contents: bytes) -> bool:
    """The first bytes match the extension (a renamed .exe is refused)."""
    return bool(_MAGIC.get(ext)) and contents.startswith(_MAGIC[ext])


def _free_name(folder: str, label: str, ext: str) -> str:
    """label_YYYYMMDD_HHMMSSffffff.ext, never one that exists (two uploads in a second both kept)."""
    now = datetime.utcnow()
    while True:
        name = f"{label}_{now:%Y%m%d}_{now:%H%M%S%f}{ext}"
        if not os.path.exists(os.path.join(folder, name)):
            return name
        now += timedelta(microseconds=1)


@router.post("/{employee_id}/upload-document")
async def upload_employee_document(
    employee_id: int,
    file: UploadFile = File(...),
    document_label: str = Form(...),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
    request: Request = None,
):
    # Stage 3: self or HR, and an HR Head limited to some entities only for their people (these are files
    # on disk, so the query-level HR scope never applied)
    ensure_self_or_admin(employee_id, current_user, db, resource_type="employee_document")

    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    if document_label not in VALID_LABELS:
        raise HTTPException(status_code=400, detail=f"Invalid label. Choose from: {sorted(VALID_LABELS)}")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(status_code=400, detail="Only PDF, JPG, PNG files allowed")

    contents = await file.read()
    if len(contents) > MAX_SIZE_BYTES:
        raise HTTPException(status_code=400, detail="File size must be under 5 MB")
    if not _looks_like(ext, contents):
        raise HTTPException(status_code=400, detail="The file is not a real PDF, JPG or PNG")

    emp_dir = os.path.join(EMPLOYEE_DOCS_DIR, str(employee_id))
    os.makedirs(emp_dir, exist_ok=True)

    safe_name = _free_name(emp_dir, document_label, ext)
    file_path = os.path.join(emp_dir, safe_name)

    from app.services import filestore            # 28 O: encrypted at rest
    filestore.write(file_path, contents)
    audit_service.log_action(db, "employee_document_uploaded", current_user.id,
                             {"employee_id": employee_id, "label": document_label, "file": safe_name},
                             request=request, resource_type="employee", resource_id=employee_id)

    return {
        "filename":       safe_name,
        "document_label": document_label,
        "size_bytes":     len(contents),
        "employee_id":    employee_id,
    }


@router.get("/{employee_id}/documents")
def list_employee_documents(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    # Stage 3: self or HR, and an HR Head limited to some entities only for their people (these are files
    # on disk, so the query-level HR scope never applied)
    ensure_self_or_admin(employee_id, current_user, db, resource_type="employee_document")

    emp_dir = os.path.join(EMPLOYEE_DOCS_DIR, str(employee_id))
    if not os.path.exists(emp_dir):
        return []

    docs = []
    for fname in sorted(os.listdir(emp_dir)):
        fpath = os.path.join(emp_dir, fname)
        if not os.path.isfile(fpath):
            continue
        parts = fname.rsplit("_", 2)
        label = parts[0] if parts else "other"
        stat  = os.stat(fpath)
        docs.append({
            "filename":       fname,
            "document_label": label,
            "size_bytes":     stat.st_size,
            "uploaded_at":    datetime.utcfromtimestamp(stat.st_mtime).isoformat(),
        })
    return docs


@router.get("/{employee_id}/documents/download/{filename}")
def download_employee_document(
    employee_id: int,
    filename: str,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    # Stage 3: self or HR, and an HR Head limited to some entities only for their people (these are files
    # on disk, so the query-level HR scope never applied)
    ensure_self_or_admin(employee_id, current_user, db, resource_type="employee_document")

    safe_name = os.path.basename(filename)
    file_path = os.path.join(EMPLOYEE_DOCS_DIR, str(employee_id), safe_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found")

    return filestore.send(
        file_path,
        filename=safe_name,
        media_type="application/octet-stream",
    )
