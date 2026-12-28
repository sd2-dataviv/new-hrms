"""
Phase 14 A: expenses and travel.

  GET  /expenses/meta                         categories, modes, vehicles, statuses (labels)
  GET  /expenses/policy?entity_id=            HR: a company's policy; PUT to change it
  GET  /expenses/my-policy                    the limits that apply to me

  GET  /expenses/claims?scope=mine|team|all&status=   my claims; my team's; everyone's (HR)
  POST /expenses/claims                       {title, trip_id}: a draft
  GET  /expenses/claims/{id}                  with lines, flags, who decided, what I can do
  PUT  /expenses/claims/{id}                  {title, trip_id} (a draft)
  POST /expenses/claims/{id}/lines            {date, category, description, merchant, amount, currency, rate, km, vehicle}
  PUT/DELETE /expenses/claims/{id}/lines/{line_id}
  POST/DELETE /expenses/claims/{id}/lines/{line_id}/receipt    a photo or PDF (multipart "file")
  GET  /expenses/lines/{line_id}/receipt
  POST /expenses/scan-bill                    34 A: a photo / PDF of a bill (multipart "file", optional "claim_id"):
                                              a new line in that draft (or my latest), read by AI OCR after the commit
  POST /expenses/claims/{id}/submit | reopen | cancel
  POST /expenses/claims/{id}/manager/approve | reject   {note}
  POST /expenses/claims/{id}/hr/approve       {note, lines: [{line_id, approved_amount, note}]}
  POST /expenses/claims/{id}/hr/reject        {note}

  GET  /expenses/travel?scope=&status=        POST /expenses/travel   GET /expenses/travel/{id}
  POST /expenses/travel/{id}/manager/approve | reject     {note}
  POST /expenses/travel/{id}/hr/approve       {note, advance}   /hr/reject {note}
  POST /expenses/travel/{id}/advance-paid     HR / Finance: {amount}
  POST /expenses/travel/{id}/advance-returned HR / Finance: {amount} (cash given back)
  POST /expenses/travel/{id}/recover          HR / Finance: the open balance from the next salary now
  POST /expenses/travel/{id}/cancel

  GET  /expenses/report?start&end&by=category|department|person    HR
"""
from datetime import date
from datetime import date as Day          # a field named "date" would hide the type
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, is_manager_of, require_admin, team_member_ids
from app.models.employee import Employee
from app.models.expense import CATEGORIES, CLAIM_STATUSES, MODES, TRIP_STATUSES, VEHICLES, ExpenseClaim, ExpenseLine, TravelRequest
from app.services import expenses as svc
from app.services.audit_service import log_action
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(prefix="/expenses", tags=["Expenses"])


def _pays_out(request: Request, user: Employee, db: Session) -> None:
    """Money leaves the company: pay HR (17 C) and, for a custom role (28 K), the approve switch."""
    from app.core.dependencies import ensure_hr_area
    from app.core.permissions import custom_role_of, has_switch
    ensure_hr_area(user, "pay", db, request)
    role = custom_role_of(user)
    if role is not None and not has_switch(user, "approve"):
        from app.services.audit_service import AUTHZ_DENIED, log_failure
        log_failure(db, AUTHZ_DENIED, user.id, request=request,
                    details={"reason": "custom_role", "role": role.name, "switch": "approve", "path": request.url.path})
        raise HTTPException(403, f"Your HR role ({role.name}) does not let you approve and pay out")
META = {
    "categories": svc.LABELS,
    "modes": {"air": "Air", "train": "Train", "bus": "Bus", "car": "Car / Taxi", "own_vehicle": "Own Vehicle", "other": "Other"},
    "vehicles": {"car": "Car", "two_wheeler": "Two-Wheeler"},
    "claim_statuses": {"draft": "Draft", "submitted": "With the manager", "pending_hr": "With HR / Finance",
                       "approved": "Approved", "paid": "Paid", "rejected": "Sent back", "cancelled": "Cancelled"},
    "trip_statuses": {"submitted": "With the manager", "pending_hr": "With HR / Finance", "approved": "Approved",
                      "closed": "Closed", "rejected": "Not approved", "cancelled": "Cancelled"},
}


class ClaimIn(BaseModel):
    title: str = Field(..., max_length=150)
    trip_id: Optional[int] = None


class ClaimEdit(BaseModel):
    title: Optional[str] = Field(None, max_length=150)
    trip_id: Optional[int] = None


class LineIn(BaseModel):
    date: Optional[Day] = None
    category: Optional[Literal[CATEGORIES]] = None
    description: Optional[str] = Field(None, max_length=300)
    merchant: Optional[str] = Field(None, max_length=120)
    amount: Optional[float] = None
    currency: Optional[str] = Field(None, max_length=3)
    rate: Optional[float] = None
    km: Optional[float] = None
    vehicle: Optional[Literal[VEHICLES]] = None
    days: Optional[int] = Field(None, ge=1, le=60)


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


class SubmitIn(BaseModel):
    pay_now: Optional[bool] = None                       # 28 N: the person asks to be paid at once


class PayNowIn(BaseModel):
    pay_now: bool


class LineCut(BaseModel):
    line_id: int
    approved_amount: Optional[float] = None
    note: Optional[str] = Field(None, max_length=300)


class HrApproveIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)
    lines: list[LineCut] = []
    pay_now: Optional[bool] = None                       # 28 N: None = the company's setting


class TripIn(BaseModel):
    from_place: str = Field(..., max_length=120)
    to_place: str = Field(..., max_length=120)
    start_date: date
    end_date: date
    purpose: str = Field(..., max_length=500)
    mode: Literal[MODES] = "train"
    estimated_cost: float = Field(0, ge=0)
    advance_amount: float = Field(0, ge=0)


class TripApproveIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)
    advance: Optional[float] = Field(None, ge=0)


class AmountIn(BaseModel):
    amount: float = Field(..., gt=0)


class OverrideIn(BaseModel):
    match: str = Field(..., max_length=20)
    value: str = Field("", max_length=200)
    category: str = Field(..., max_length=40)
    limit_per_day: Optional[float] = None
    limit_per_claim: Optional[float] = None


class PolicyIn(BaseModel):
    categories: dict = {}
    receipt_above: Optional[float] = None
    max_age_days: Optional[int] = None
    age_mode: Optional[Literal["warn", "block"]] = None
    receipt_mode: Optional[Literal["warn", "block"]] = None
    flag_weekends: Optional[bool] = None
    km_rates: Optional[dict] = None
    overrides: Optional[list[OverrideIn]] = Field(None, max_length=200)
    pay_now_default: Optional[bool] = None               # 28 N: approved claims paid at once


# ─────────────────────────────────────────────────────────────── who sees what

def _can_see(db: Session, user: Employee, emp_id: int) -> bool:
    return user.id == emp_id or user.role == "admin" or is_manager_of(user, emp_id, db)


def _claim(db: Session, user: Employee, claim_id: int) -> ExpenseClaim:
    from app.services import approval_routes                 # §78 A: a routed claim's approvers open it too
    c = db.get(ExpenseClaim, claim_id)
    if c is None or not (_can_see(db, user, c.employee_id) or approval_routes.sees(db, "expense", c.id, user)):
        raise HTTPException(404, "Claim not found")
    return c


def _own(user: Employee, c: ExpenseClaim) -> None:
    if c.employee_id != user.id:
        raise HTTPException(403, "Only the person who claimed it can change it")


def _trip(db: Session, user: Employee, trip_id: int) -> TravelRequest:
    t = db.get(TravelRequest, trip_id)
    if t is None or not _can_see(db, user, t.employee_id):
        raise HTTPException(404, "Trip not found")
    return t


def _scoped(db: Session, user: Employee, model, scope: str):
    q = db.query(model)
    if scope == "mine":
        return q.filter(model.employee_id == user.id)
    if scope == "team":
        if user.role not in ("manager", "admin"):
            raise HTTPException(403, "Managers and HR only")
        return q.filter(model.employee_id.in_(team_member_ids(user, db) or [-1]))
    if user.role != "admin":
        raise HTTPException(403, "HR only")
    return q


# ─────────────────────────────────────────────────────────────── meta and policy

@router.get("/meta")
def meta(current_user: Employee = Depends(get_current_user)):
    return META


@router.get("/my-policy")
def my_policy(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc._policy_brief(svc.policy_for(db, current_user))


def _entity(db: Session, entity_id: Optional[int]):
    from app.models.org import LegalEntity
    from app.services import org_scope
    entity_id = org_scope.ensure_entity(db, entity_id)       # scoped HR: their company only
    e = db.get(LegalEntity, entity_id) if entity_id else org_scope.default_entity(db)
    ids = org_scope.visible_entity_ids(db)
    if e is None or (ids is not None and e.id not in ids):
        raise HTTPException(404, "Company not found")
    return e


@router.get("/policy")
def get_policy(entity_id: Optional[int] = None, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    e = _entity(db, entity_id)
    return {"entity": {"id": e.id, "name": e.name, "currency": e.currency}, **svc.policy(db, e)}


@router.put("/policy")
def put_policy(payload: PolicyIn, request: Request, entity_id: Optional[int] = None, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_admin)):
    e = _entity(db, entity_id)
    values = {k: v for k, v in payload.model_dump().items() if v is not None}
    p = svc.save_policy(db, e, values)
    log_action(db, "expense_policy_changed", current_user.id, resource_type="legal_entity", resource_id=e.id,
               details={k: v for k, v in values.items() if k != "categories"} | {"categories": list(values.get("categories") or {})},
               request=request)
    return {"entity": {"id": e.id, "name": e.name, "currency": e.currency}, **p}


# ─────────────────────────────────────────────────────────────── claims

@router.get("/claims")
def list_claims(response: Response, scope: Literal["mine", "team", "all"] = "mine", status: Optional[str] = None,
                employee_id: Optional[int] = None, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    q = _scoped(db, current_user, ExpenseClaim, scope)
    if status:
        wanted = [s for s in status.split(",") if s in CLAIM_STATUSES]
        q = q.filter(ExpenseClaim.status.in_(wanted or ["-"]))
    if employee_id:
        q = q.filter(ExpenseClaim.employee_id == employee_id)
    if scope != "mine":
        q = q.filter(ExpenseClaim.status != "draft")             # a draft is the person's own until sent
    response.headers["X-Total-Count"] = str(q.order_by(None).count())     # the screen says "showing 500 of N"
    rows = q.order_by(ExpenseClaim.updated_at.desc(), ExpenseClaim.id.desc()).limit(500).all()
    return [svc.claim_view(db, c, current_user, full=False) for c in rows]


@router.post("/claims", status_code=201)
def create_claim(payload: ClaimIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    c = svc.create_claim(db, current_user, payload.title, payload.trip_id)
    return svc.claim_view(db, c, current_user)


@router.get("/claims/{claim_id}")
def get_claim(claim_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    c = _claim(db, current_user, claim_id)
    if c.status == "draft" and c.employee_id != current_user.id:
        raise HTTPException(404, "Claim not found")
    return svc.claim_view(db, c, current_user)


@router.put("/claims/{claim_id}")
def edit_claim(claim_id: int, payload: ClaimEdit, db: Session = Depends(get_db),
               current_user: Employee = Depends(get_current_user)):
    c = _claim(db, current_user, claim_id)
    _own(current_user, c)
    svc.update_claim(db, c, payload.title, payload.trip_id, "trip_id" in payload.model_fields_set)
    return svc.claim_view(db, c, current_user)


@router.post("/claims/{claim_id}/lines", status_code=201)
def add_line(claim_id: int, payload: LineIn, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    c = _claim(db, current_user, claim_id)
    _own(current_user, c)
    ln = svc.add_line(db, c, payload.model_dump(exclude_unset=True))
    return {"line": svc.line_view(ln), "claim": svc.claim_view(db, c, current_user)}


@router.put("/claims/{claim_id}/lines/{line_id}")
def edit_line(claim_id: int, line_id: int, payload: LineIn, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    c = _claim(db, current_user, claim_id)
    _own(current_user, c)
    ln = svc.update_line(db, c, line_id, payload.model_dump(exclude_unset=True))
    return {"line": svc.line_view(ln), "claim": svc.claim_view(db, c, current_user)}


@router.delete("/claims/{claim_id}/lines/{line_id}")
def delete_line(claim_id: int, line_id: int, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    c = _claim(db, current_user, claim_id)
    _own(current_user, c)
    svc.delete_line(db, c, line_id)
    return svc.claim_view(db, c, current_user)


@router.post("/claims/{claim_id}/lines/{line_id}/receipt")
async def add_receipt(claim_id: int, line_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                      current_user: Employee = Depends(get_current_user)):
    c = _claim(db, current_user, claim_id)
    _own(current_user, c)
    data = await file.read(svc.MAX_FILE + 1)
    ln = svc.add_receipt(db, c, line_id, file.filename or "receipt", data)
    return {"line": svc.line_view(ln), "claim": svc.claim_view(db, c, current_user)}


@router.post("/scan-bill", status_code=201)
async def scan_bill(file: UploadFile = File(...), claim_id: Optional[int] = Form(None), db: Session = Depends(get_db),
                    current_user: Employee = Depends(get_current_user)):
    from app.services import bill_ocr
    c = None
    if claim_id:
        c = _claim(db, current_user, claim_id)
        _own(current_user, c)
    data = await file.read(svc.MAX_FILE + 1)
    c, ln = bill_ocr.scan(db, current_user, file.filename or "bill", data, c)
    return {"claim_id": c.id, "line": svc.line_view(ln), "claim": svc.claim_view(db, c, current_user)}


@router.delete("/claims/{claim_id}/lines/{line_id}/receipt")
def remove_receipt(claim_id: int, line_id: int, db: Session = Depends(get_db),
                   current_user: Employee = Depends(get_current_user)):
    c = _claim(db, current_user, claim_id)
    _own(current_user, c)
    ln = svc.remove_receipt(db, c, line_id)
    return {"line": svc.line_view(ln), "claim": svc.claim_view(db, c, current_user)}


@router.get("/lines/{line_id}/receipt")
def get_receipt(line_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    ln = db.get(ExpenseLine, line_id)
    if ln is None or ln.claim is None:
        raise HTTPException(404, "Receipt not found")
    c = _claim(db, current_user, ln.claim_id)
    if (c.status == "draft" and c.employee_id != current_user.id) or not ln.receipt_stored:
        raise HTTPException(404, "Receipt not found")
    return filestore.send(svc.receipt_path(ln), media_type=ln.receipt_type or "application/octet-stream",
                        filename=ln.receipt_name or "receipt")


@router.post("/claims/{claim_id}/submit")
def submit(claim_id: int, request: Request, payload: Optional[SubmitIn] = None, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    c = _claim(db, current_user, claim_id)
    _own(current_user, c)
    svc.submit(db, c, current_user, payload.pay_now if payload else None)
    log_action(db, "expense_submitted", current_user.id, resource_type="expense_claim", resource_id=c.id,
               details={"total": c.total, "currency": c.currency, "flags": len(c.flags or [])},
               request=request)
    return svc.claim_view(db, c, current_user)


@router.post("/claims/{claim_id}/reopen")
def reopen(claim_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    c = _claim(db, current_user, claim_id)
    svc.reopen(db, c, current_user)
    return svc.claim_view(db, c, current_user)


@router.post("/claims/{claim_id}/cancel")
def cancel(claim_id: int, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    c = _claim(db, current_user, claim_id)
    svc.cancel(db, c, current_user)
    log_action(db, "expense_cancelled", current_user.id, resource_type="expense_claim", resource_id=c.id,
               request=request)
    return svc.claim_view(db, c, current_user)


@router.post("/claims/{claim_id}/manager/{decision}")
def manager_decide(claim_id: int, decision: Literal["approve", "reject"], payload: NoteIn, request: Request,
                   db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    c = _claim(db, current_user, claim_id)
    svc.manager_decide(db, c, current_user, decision == "approve", payload.note)
    log_action(db, f"expense_manager_{decision}d" if decision == "approve" else "expense_manager_rejected",
               current_user.id, resource_type="expense_claim", resource_id=c.id, details={"note": payload.note},
               request=request)
    return svc.claim_view(db, c, current_user)


@router.post("/claims/{claim_id}/hr/approve")
def hr_approve(claim_id: int, payload: HrApproveIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_admin)):
    c = _claim(db, current_user, claim_id)
    at_once = payload.pay_now if payload.pay_now is not None else bool(svc.policy_for(db, c.employee).get("pay_now_default"))
    from app.services import approval_routes
    flow = approval_routes.open_flow(db, "expense", c.id)
    if at_once and (flow is None or flow.step >= len(flow.steps)):          # §78 A: only the last step pays
        _pays_out(request, current_user, db)
    svc.hr_decide(db, c, current_user, True, payload.note, [x.model_dump() for x in payload.lines], payload.pay_now)
    log_action(db, "expense_approved" if c.status in ("approved", "paid") else "expense_step_approved",   # §78 A
               current_user.id, resource_type="expense_claim", resource_id=c.id,
               details={"total": c.total, "approved_total": c.approved_total, "advance_offset": c.advance_offset,
                        "payable": c.payable}, request=request)
    return svc.claim_view(db, c, current_user)


@router.post("/claims/{claim_id}/pay-now")
def pay_now(claim_id: int, payload: PayNowIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_admin)):
    """28 N: pay an approved claim at once (the next "Expense claims" payment batch), or with the salary."""
    c = _claim(db, current_user, claim_id)
    _pays_out(request, current_user, db)
    svc.set_pay_now(db, c, current_user, payload.pay_now)
    log_action(db, "expense_pay_now", current_user.id, resource_type="expense_claim", resource_id=c.id,
               details={"pay_now": payload.pay_now}, request=request)
    return svc.claim_view(db, c, current_user)


@router.post("/claims/{claim_id}/hr/reject")
def hr_reject(claim_id: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_admin)):
    c = _claim(db, current_user, claim_id)
    svc.hr_decide(db, c, current_user, False, payload.note)
    log_action(db, "expense_rejected", current_user.id, resource_type="expense_claim", resource_id=c.id,
               details={"note": payload.note}, request=request)
    return svc.claim_view(db, c, current_user)


# ─────────────────────────────────────────────────────────────── travel

@router.get("/travel")
def list_trips(response: Response, scope: Literal["mine", "team", "all"] = "mine", status: Optional[str] = None,
               db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    q = _scoped(db, current_user, TravelRequest, scope)
    if status:
        wanted = [s for s in status.split(",") if s in TRIP_STATUSES]
        q = q.filter(TravelRequest.status.in_(wanted or ["-"]))
    response.headers["X-Total-Count"] = str(q.order_by(None).count())
    rows = q.order_by(TravelRequest.start_date.desc(), TravelRequest.id.desc()).limit(500).all()
    return [svc.trip_view(db, t, current_user, full=False) for t in rows]


@router.post("/travel", status_code=201)
def create_trip(payload: TripIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    t = svc.create_trip(db, current_user, payload.model_dump())
    log_action(db, "travel_requested", current_user.id, resource_type="travel_request", resource_id=t.id,
               details={"to": t.to_place, "advance": t.advance_amount},
               request=request)
    return svc.trip_view(db, t, current_user)


@router.get("/travel/{trip_id}")
def get_trip(trip_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.trip_view(db, _trip(db, current_user, trip_id), current_user)


@router.post("/travel/{trip_id}/manager/{decision}")
def trip_manager(trip_id: int, decision: Literal["approve", "reject"], payload: NoteIn, request: Request,
                 db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    t = _trip(db, current_user, trip_id)
    svc.trip_manager_decide(db, t, current_user, decision == "approve", payload.note)
    log_action(db, f"travel_manager_{'approved' if decision == 'approve' else 'rejected'}", current_user.id,
               resource_type="travel_request", resource_id=t.id, request=request)
    return svc.trip_view(db, t, current_user)


@router.post("/travel/{trip_id}/hr/approve")
def trip_hr_approve(trip_id: int, payload: TripApproveIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    t = _trip(db, current_user, trip_id)
    svc.trip_hr_decide(db, t, current_user, True, payload.note, payload.advance)
    log_action(db, "travel_approved", current_user.id, resource_type="travel_request", resource_id=t.id,
               details={"advance": t.advance_amount}, request=request)
    return svc.trip_view(db, t, current_user)


@router.post("/travel/{trip_id}/hr/reject")
def trip_hr_reject(trip_id: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    t = _trip(db, current_user, trip_id)
    svc.trip_hr_decide(db, t, current_user, False, payload.note)
    log_action(db, "travel_rejected", current_user.id, resource_type="travel_request", resource_id=t.id,
               request=request)
    return svc.trip_view(db, t, current_user)


@router.post("/travel/{trip_id}/advance-paid")
def advance_paid(trip_id: int, payload: AmountIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    t = _trip(db, current_user, trip_id)
    _pays_out(request, current_user, db)
    svc.pay_advance(db, t, current_user, payload.amount)
    log_action(db, "travel_advance_paid", current_user.id, resource_type="travel_request", resource_id=t.id,
               details={"amount": t.advance_paid}, request=request)
    return svc.trip_view(db, t, current_user)


@router.post("/travel/{trip_id}/advance-returned")
def advance_returned(trip_id: int, payload: AmountIn, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_admin)):
    t = _trip(db, current_user, trip_id)
    svc.advance_returned(db, t, current_user, payload.amount)
    log_action(db, "travel_advance_returned", current_user.id, resource_type="travel_request", resource_id=t.id,
               details={"amount": payload.amount}, request=request)
    return svc.trip_view(db, t, current_user)


@router.post("/travel/{trip_id}/recover")
def recover(trip_id: int, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_admin)):
    t = _trip(db, current_user, trip_id)
    _pays_out(request, current_user, db)
    svc.recover_advance(db, t, current_user)
    log_action(db, "travel_advance_recovered", current_user.id, resource_type="travel_request", resource_id=t.id,
               details={"loan_id": t.recovery_loan_id}, request=request)
    return svc.trip_view(db, t, current_user)


@router.post("/travel/{trip_id}/cancel")
def cancel_trip(trip_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    t = _trip(db, current_user, trip_id)
    svc.cancel_trip(db, t, current_user)
    return svc.trip_view(db, t, current_user)


# ─────────────────────────────────────────────────────────────── reports

@router.get("/report")
def report(start: date, end: date, by: Literal["category", "department", "person"] = "category",
           db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    if end < start:
        raise HTTPException(422, [{"loc": ["query", "end"], "msg": "The end can't be before the start", "type": "value_error"}])
    if (end - start).days > 400:
        raise HTTPException(422, [{"loc": ["query", "end"], "msg": "At most about a year at a time", "type": "value_error"}])
    return svc.report(db, start, end, by)
