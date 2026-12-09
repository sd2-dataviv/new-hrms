"""
Phase 8 B: the read-only API for the client's ERP, with an API key (header X-API-Key).
Keys are made on Integrations → API keys; each has scopes.

  GET /v1/employees                       scope employees
  GET /v1/attendance?from&to              scope attendance (at most 62 days)
  GET /v1/payroll?year&month              scope payroll (final payroll only)
  GET /v1/leaves?from&to                  scope leaves

Every list: ?limit (1-500, default 100) & offset; answers {items, total, limit, offset}.

Phase 8 D, writes (each audited as the key, at most API_KEY_RATE_PER_MIN calls a minute a key):
  PUT  /v1/employees/{code}      scope employees_write: create or update by employee code, with the
                                 bulk-import rules; never pay, pay basis, agency or role. A new
                                 person's temporary password goes on a login sheet HR downloads
                                 (Bulk import → Recent imports), never back to the caller.
  POST /v1/punches               scope punches_write: a punch from another system (turnstile, access
                                 control, another camera vendor); client_uuid makes a resend harmless
  POST /v1/leaves                scope leaves_write: a leave request, pending: approved in the HRMS
No other route accepts an API key.
"""
import hmac
import threading
import time as _time
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.langs import Lang
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.integrations import ApiKey
from app.models.leave import LeaveRequest
from app.models.payroll import PayrollRecord
from app.routers.integrations import hash_key

router = APIRouter(prefix="/v1", tags=["ERP API (API key)"])
RATE_PER_MIN = 120
_calls: dict[int, deque] = defaultdict(deque)
_calls_lock = threading.Lock()


def _rate(key_id: int) -> None:
    """At most RATE_PER_MIN calls a minute for one key (this server)."""
    from app.core.config import settings
    limit = int(getattr(settings, "API_KEY_RATE_PER_MIN", RATE_PER_MIN) or RATE_PER_MIN)
    now = _time.monotonic()
    with _calls_lock:
        q = _calls[key_id]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, f"More than {limit} calls a minute with this key: slow down",
                                headers={"Retry-After": str(int(60 - (now - q[0])) + 1)})
        q.append(now)


def api_key(scope: str):
    def dep(x_api_key: Optional[str] = Header(None, alias="X-API-Key"), db: Session = Depends(get_db)) -> ApiKey:
        bad = HTTPException(401, "A valid X-API-Key header is required", headers={"WWW-Authenticate": "ApiKey"})
        if not x_api_key or x_api_key.count("_") < 2:
            raise bad
        prefix = "_".join(x_api_key.split("_")[:2])
        k = db.query(ApiKey).filter(ApiKey.prefix == prefix).first()
        if k is None or not hmac.compare_digest(k.key_hash, hash_key(x_api_key)):
            raise bad
        if k.revoked_at is not None:
            raise HTTPException(401, "This API key was revoked")
        if scope not in (k.scopes or []):
            raise HTTPException(403, f"This API key has no '{scope}' scope")
        _rate(k.id)
        now = datetime.utcnow()
        if k.last_used_at is None or now - k.last_used_at > timedelta(minutes=1):
            k.last_used_at = now
            db.commit()
        return k
    return dep


def _page(q, limit: int, offset: int, view):
    total = q.count()
    return {"items": [view(x) for x in q.limit(limit).offset(offset).all()], "total": total, "limit": limit,
            "offset": offset}


Limit = Query(100, ge=1, le=500)
Offset = Query(0, ge=0)


def _range(start: date, end: date) -> None:
    if end < start or (end - start).days > 62:
        raise HTTPException(400, "Give from and to, at most 62 days apart")


@router.get("/employees")
def employees(include_inactive: bool = False, limit: int = Limit, offset: int = Offset,
              db: Session = Depends(get_db), _: ApiKey = Depends(api_key("employees"))):
    q = db.query(Employee).order_by(Employee.id)
    if not include_inactive:
        q = q.filter(Employee.is_active == True)  # noqa: E712
    return _page(q, limit, offset, lambda e: {
        "id": e.id, "employee_code": e.employee_code, "name": e.name, "email": e.email if e.has_email else None,
        "phone": e.phone, "role": e.role, "department": e.department, "designation": e.designation,
        "location_id": e.location_id, "division_id": e.division_id, "line_id": e.line_id,
        "employment_type": e.employment_type, "pay_basis": e.pay_basis, "nationality": e.nationality,
        "reporting_manager_id": e.reporting_manager_id, "device_user_id": e.device_user_id,
        "join_date": e.join_date.date().isoformat() if e.join_date else None, "is_active": e.is_active,
        "custom": e.custom or {}})


@router.get("/attendance")
def attendance(start: date = Query(..., alias="from"), end: date = Query(..., alias="to"), limit: int = Limit,
               offset: int = Offset, db: Session = Depends(get_db), _: ApiKey = Depends(api_key("attendance"))):
    _range(start, end)
    q = (db.query(AttendanceLog).filter(AttendanceLog.date >= start, AttendanceLog.date <= end)
         .order_by(AttendanceLog.date, AttendanceLog.employee_id))
    codes = dict(db.query(Employee.id, Employee.employee_code))
    return _page(q, limit, offset, lambda l: {
        "employee_id": l.employee_id, "employee_code": codes.get(l.employee_id), "date": l.date.isoformat(),
        "check_in": l.login_time.isoformat() if l.login_time else None,
        "check_out": l.logout_time.isoformat() if l.logout_time else None,
        "worked_minutes": l.worked_minutes, "overtime_minutes": l.overtime_minutes or 0, "late": bool(l.is_late),
        "half_day": bool(l.is_half_day), "weekend": bool(l.is_weekend), "holiday": bool(l.is_holiday)})


@router.get("/payroll")
def payroll(year: int = Query(..., ge=2000, le=2100), month: int = Query(..., ge=1, le=12), limit: int = Limit,
            offset: int = Offset, db: Session = Depends(get_db), _: ApiKey = Depends(api_key("payroll"))):
    q = (db.query(PayrollRecord).filter(PayrollRecord.year == year, PayrollRecord.month == month,
                                        PayrollRecord.status == "final").order_by(PayrollRecord.employee_id))
    codes = dict(db.query(Employee.id, Employee.employee_code))
    fields = ("currency", "paid_days", "days_in_month", "basic_salary", "hra", "allowances_total", "overtime_pay",
              "overtime_hours", "bonus", "production_pay", "reimbursement", "gross_salary", "employee_pf", "employer_pf", "esi", "tds",
              "professional_tax", "lwf_employee", "lwf_employer", "social_employee", "social_employer",
              "loan_recovery", "deductions", "net_salary")
    return _page(q, limit, offset, lambda r: {
        "employee_id": r.employee_id, "employee_code": codes.get(r.employee_id), "year": r.year, "month": r.month,
        **{f: getattr(r, f) for f in fields}, "deduction_items": r.deduction_items or [],
        "allowance_items": r.allowance_items or [],
        "finalised_at": r.finalized_at.isoformat() if r.finalized_at else None})


@router.get("/leaves")
def leaves(start: date = Query(..., alias="from"), end: date = Query(..., alias="to"), status: Optional[str] = None,
           limit: int = Limit, offset: int = Offset, db: Session = Depends(get_db),
           _: ApiKey = Depends(api_key("leaves"))):
    _range(start, end)
    q = db.query(LeaveRequest).filter(LeaveRequest.start_date <= end, LeaveRequest.end_date >= start)
    if status:
        q = q.filter(LeaveRequest.status == status)
    codes = dict(db.query(Employee.id, Employee.employee_code))
    return _page(q.order_by(LeaveRequest.start_date, LeaveRequest.id), limit, offset, lambda r: {
        "id": r.id, "employee_id": r.employee_id, "employee_code": codes.get(r.employee_id),
        "leave_type": r.leave_type, "start_date": r.start_date.isoformat(), "end_date": r.end_date.isoformat(),
        "days": r.days_requested, "half_day": r.half_day, "unpaid": bool(r.is_lop), "status": r.status})


# ─────────────────────────────────────────────────────────────── Phase 8 D: writes

def _audit(db: Session, action: str, key: ApiKey, details: dict, request: Request, rid=None, rtype="employee"):
    from app.services.audit_service import log_action
    log_action(db, action, None, {**details, "api_key": f"{key.name} ({key.prefix})"}, request=request,
               resource_type=rtype, resource_id=rid)


class EmployeeIn(BaseModel):
    """What the ERP may set. Not pay, pay basis, agency or role: those stay HR's."""
    name: Optional[str] = Field(None, max_length=100)
    email: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    designation: Optional[str] = Field(None, max_length=100)
    department: Optional[str] = Field(None, max_length=100)
    site: Optional[str] = Field(None, max_length=100)
    division: Optional[str] = Field(None, max_length=100)
    manager_code: Optional[str] = Field(None, max_length=30)
    shift: Optional[str] = Field(None, max_length=100)
    line: Optional[str] = Field(None, max_length=100)
    employment_type: Optional[Literal["full_time", "part_time", "contract", "intern"]] = None
    join_date: Optional[date] = None
    nationality: Optional[str] = Field(None, max_length=2)
    skill_grade: Optional[Literal["unskilled", "semi_skilled", "skilled", "highly_skilled"]] = None
    device_user_id: Optional[str] = Field(None, max_length=20)
    outdoor: Optional[bool] = None
    ramadan_hours: Optional[bool] = None
    multi_site: Optional[bool] = None
    language: Optional[Lang] = None
    uan: Optional[str] = None
    pf_number: Optional[str] = None
    esic_ip: Optional[str] = None
    pan: Optional[str] = None
    bank_name: Optional[str] = None
    bank_account: Optional[str] = None
    bank_ifsc: Optional[str] = None
    payment_mode: Optional[Literal["bank", "cash"]] = None
    wps_person_id: Optional[str] = None
    iban: Optional[str] = None
    bank_routing_code: Optional[str] = None
    is_active: Optional[bool] = None                     # false: they left
    custom: Optional[dict] = None                        # Phase 10 B: custom field values

    model_config = {"extra": "forbid"}                  # e.g. monthly_salary or role: refused, not ignored


SENSITIVE_WRITE = frozenset({"email", "bank_name", "bank_account", "bank_ifsc", "iban", "bank_routing_code",
                             "payment_mode", "wps_person_id", "pan", "uan", "pf_number", "esic_ip"})


@router.put("/employees/{code}")
def upsert_employee(code: str, payload: EmployeeIn, request: Request, db: Session = Depends(get_db),
                    key: ApiKey = Depends(api_key("employees_write"))):
    import json

    from app.models.imports import ImportBatch
    from app.services import bulk_import, secretbox, webhooks
    data = payload.model_dump(exclude_unset=True)
    # 2026-12-08 sweep: bank, tax ids and the sign-in email only while the key's maker still has pay access
    touched = sorted(k for k in data if k in SENSITIVE_WRITE and data[k] is not None)
    if touched:
        from app.routers.integrations import scope_refusal
        maker = db.get(Employee, key.created_by) if key.created_by else None
        lacks = scope_refusal(maker, "employees_write")
        if lacks:
            raise HTTPException(403, f"This key can't change {', '.join(touched)}: the HR person who made it "
                                     f"has no access to {lacks} now. Ask HR to make a new key, or change them in the HRMS.")
    # Stage 3: an ERP key never changes an HR account (its sign-in email, name, bank details, or turning it off)
    from sqlalchemy import func, or_
    keys = [func.upper(Employee.employee_code) == code.strip().upper()]
    if data.get("email"):
        keys.append(func.lower(Employee.email) == str(data["email"]).strip().lower())
    target = db.query(Employee).filter(or_(*keys), Employee.role == "admin").first()
    if target is not None:
        raise HTTPException(403, "This is an HR account: change it in the HRMS, not through the API")
    active = data.pop("is_active", None)
    custom = data.pop("custom", None)
    row = {"employee_code": code, **{k: (v.isoformat() if isinstance(v, date) else
                                          ("yes" if v is True else "no" if v is False else v))
                                      for k, v in data.items() if v is not None}}
    plan = bulk_import.check(db, "employees", [(1, row)])
    if plan.errors:
        label = {c["key"]: c["label"] for c in bulk_import.KINDS["employees"]["columns"]}
        raise HTTPException(422, [{"field": next((k for k, l in label.items() if l == e["column"]), e["column"]),
                                   "message": e["message"]} for e in plan.view()["errors"]])
    action = plan.items[0][1]
    if action == "create" and active is False:
        raise HTTPException(422, "A new employee can't be created inactive")
    result = bulk_import.apply(db, plan, None)
    emp = db.query(Employee).filter(Employee.employee_code == plan.items[0][2]["code"]).one()
    was_active = emp.is_active
    if active is not None:
        emp.is_active = active
    if custom is not None:                                # Phase 10 B
        from app.services import custom_fields
        emp.custom = custom_fields.clean(db, custom, emp.custom or {}, creating=action == "create") or None
    batch_id = None
    if result["credentials"]:
        b = ImportBatch(kind="employees", file_name=f"API: {key.name}", status="done", mode="api",
                        created_count=1, finished_at=datetime.utcnow(),
                        credentials=secretbox.seal(json.dumps(result["credentials"])))
        db.add(b)
        db.flush()
        batch_id = b.id
    db.commit()
    _audit(db, "employee_created" if action == "create" else "employee_updated", key,
           {"employee_code": emp.employee_code, "fields": sorted(data) + (["is_active"] if active is not None else [])},
           request, emp.id)
    if action == "create":
        webhooks.emit(db, "employee.created", webhooks.employee_data(emp))
    elif was_active and active is False:
        webhooks.emit(db, "employee.deactivated", webhooks.employee_data(emp))
    else:
        webhooks.emit(db, "employee.updated", {**webhooks.employee_data(emp), "fields": sorted(data)})
    return {"employee_id": emp.id, "employee_code": emp.employee_code, "created": action == "create",
            "is_active": emp.is_active, "login_sheet_batch_id": batch_id,
            "note": "The temporary password is on a login sheet for HR (Bulk import → Recent imports)."
                    if batch_id else None}


class PunchIn(BaseModel):
    employee_code: str = Field(..., max_length=30)
    time: datetime                                       # with a zone, or the site's local time
    direction: Optional[Literal["in", "out"]] = None     # none: by the time of day (the shift)
    device: Optional[str] = Field(None, max_length=60)   # e.g. "Gate 2 turnstile"
    client_uuid: Optional[str] = Field(None, min_length=8, max_length=64)


@router.post("/punches", status_code=201)
def add_punch(payload: PunchIn, request: Request, db: Session = Depends(get_db),
              key: ApiKey = Depends(api_key("punches_write"))):
    from app.models.attendance import AttendancePunch
    from app.services import attendance_punch, location_service
    emp = db.query(Employee).filter(Employee.employee_code == payload.employee_code.strip().upper()).first()
    if emp is None or not emp.is_active:
        raise HTTPException(404, f"No active employee with code {payload.employee_code}")
    if payload.client_uuid:
        old = db.query(AttendancePunch).filter(AttendancePunch.client_uuid == payload.client_uuid).first()
        if old is not None:
            if old.employee_id != emp.id:
                raise HTTPException(409, "That client_uuid was used for someone else")
            return {**attendance_punch.replay(db, emp, old), "duplicate": True}
    loc = location_service.location_for(db, emp)
    tz = loc.timezone if loc else location_service.FALLBACK_TIMEZONE
    seen = payload.time if payload.time.tzinfo else payload.time.replace(tzinfo=ZoneInfo(tz))
    now = location_service.utc_now()
    if seen > now + timedelta(minutes=5):
        raise HTTPException(422, "time is in the future")
    if seen < now - timedelta(hours=48):
        raise HTTPException(422, "time is more than 48 hours ago: ask HR to correct the day instead")
    try:
        out = attendance_punch.record_sighting(db, emp, seen.astimezone(timezone.utc), source="api",
                                               device_id=(payload.device or key.name)[:60],
                                               client_uuid=payload.client_uuid, direction=payload.direction)
    except ValueError as e:
        raise HTTPException(409, str(e))
    _audit(db, "api_punch", key, {"employee_code": emp.employee_code, "time": seen.isoformat(),
                                  "direction": payload.direction, "device": payload.device}, request, emp.id,
           rtype="attendance")
    return out


class LeaveIn(BaseModel):
    employee_code: str = Field(..., max_length=30)
    leave_type: str
    start_date: date
    end_date: date
    reason: Optional[str] = Field(None, max_length=500)
    half_day: Optional[Literal["first", "second"]] = None


@router.post("/leaves", status_code=201)
def add_leave(payload: LeaveIn, request: Request, db: Session = Depends(get_db),
              key: ApiKey = Depends(api_key("leaves_write"))):
    """A leave request, pending: the manager / HR approves it in the HRMS as usual."""
    from pydantic import ValidationError

    from app.routers.leaves import request_leave
    from app.schemas.leave import LeaveRequestCreate
    emp = db.query(Employee).filter(Employee.employee_code == payload.employee_code.strip().upper()).first()
    if emp is None or not emp.is_active:
        raise HTTPException(404, f"No active employee with code {payload.employee_code}")
    if payload.leave_type == "short":
        raise HTTPException(422, "Short (hours) leave is asked for in the HRMS")
    try:
        body = LeaveRequestCreate(leave_type=payload.leave_type, start_date=payload.start_date,
                                  end_date=payload.end_date, half_day=payload.half_day,
                                  reason=(payload.reason or f"From {key.name}"))
    except ValidationError as e:
        raise HTTPException(422, [x["msg"].replace("Value error, ", "") for x in e.errors()])
    req = request_leave(body, request, db, emp)
    _audit(db, "api_leave_requested", key, {"employee_code": emp.employee_code, "leave_id": req.id}, request,
           req.id, rtype="leave_request")
    return {"id": req.id, "employee_id": emp.id, "employee_code": emp.employee_code, "leave_type": req.leave_type,
            "start_date": req.start_date.isoformat(), "end_date": req.end_date.isoformat(),
            "days": req.days_requested, "unpaid": bool(req.is_lop), "status": req.status}
