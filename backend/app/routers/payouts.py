"""
Roadmap 26 A: payment batches, bank file layouts, the company's paying account and RazorpayX (pay HR), and
RazorpayX's webhook (public; its signature is the check).

  GET  /payouts/batches?status=           POST /payouts/batches {source, year, month, entity_id, location_id,
                                                                  offcycle_id, released_from, released_to, mode, note}
  GET  /payouts/batches/{id}              POST /payouts/batches/{id}/send-code | approve {code, method} | cancel
  GET  /payouts/batches/{id}/file         POST /payouts/batches/{id}/sent | paid {failed: [{line_id, reason}]}
  POST /payouts/lines/{id}/retry | paid-outside {note} | cancel
  GET  /payouts/layouts                   POST /payouts/layouts, PUT /payouts/layouts/{id}
  GET  /payouts/accounts?entity_id=       PUT /payouts/accounts {entity_id, ...}, POST /payouts/accounts/test
  POST /payouts/accounts/reveal?entity_id= the account numbers in full (masked elsewhere), audited (§66 phase 6)
  GET  /payouts/reconciliation?year&month&entity_id
  POST /payouts/razorpayx/webhook         (RazorpayX; X-Razorpay-Signature)
Phase 7: PUT /payouts/batches/{id} {pay_date, note} (a draft, by who prepared it); the file's SHA-256 in
X-File-SHA256; POST /payouts/batches/{id}/response (the bank's response file) | rejected {reason};
GET /payouts/batches/{id}/responses.
§78 B, the bank statements of the paying account:
  GET  /payouts/statements?entity_id=     POST /payouts/statements (multipart: file, entity_id)
  GET  /payouts/statements/{id}           GET /payouts/statements/entries?entity_id&statement_id&state&direction&q
  GET  /payouts/statements/entries/{id}/candidates?q=
  POST /payouts/statements/entries/{id}/match {line_id | batch_id, note} | unmatch {note} | ignore {note} | return {note}
  POST /payouts/statements/rematch {entity_id}     GET / PUT /payouts/statements/columns {entity_id, columns}
"""
from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi import Form, Query                                       # §78 B
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_pay_hr
from app.core.params import Month, Year
from app.models.employee import Employee
from app.models.payout import BankFileLayout, PayoutBatch, PayoutLine
from app.services import bank_files, payouts as svc

router = APIRouter(prefix="/payouts", tags=["Paying salaries"])
MAX_RESPONSE = 2 * 1024 * 1024


class BatchIn(BaseModel):
    source: str = Field(..., max_length=10)
    year: Optional[int] = None
    month: Optional[int] = None
    entity_id: Optional[int] = None
    location_id: Optional[int] = None
    offcycle_id: Optional[int] = None
    released_from: Optional[date] = None
    released_to: Optional[date] = None
    bill_ids: Optional[list[int]] = None                    # 28 H: source "bills"
    advance_ids: Optional[list[int]] = None                 # 28 I: source "advances"
    claim_ids: Optional[list[int]] = None                   # 28 N: source "claims"
    trips: bool = True                                      # 28 N: travel advances too
    mode: str = Field("file", max_length=10)
    note: Optional[str] = Field(None, max_length=300)
    pay_date: Optional[date] = None                         # Phase 7: the file's value date


class BatchEdit(BaseModel):
    pay_date: Optional[date] = None
    note: Optional[str] = Field(None, max_length=300)


class RejectIn(BaseModel):
    reason: str = Field(..., max_length=300)


class ApproveIn(BaseModel):
    code: Optional[str] = Field(None, max_length=20)
    method: Optional[str] = Field(None, max_length=5)


class PaidIn(BaseModel):
    failed: list[dict[str, Any]] = []


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=300)


class AccountIn(BaseModel):
    entity_id: Optional[int] = None
    account_number: Optional[str] = Field(None, max_length=40)
    ifsc: Optional[str] = Field(None, max_length=11)
    bank_name: Optional[str] = Field(None, max_length=100)
    layout_id: Optional[int] = None
    provider: Optional[str] = Field(None, max_length=12)
    rzp_mode: Optional[str] = Field(None, max_length=5)
    rzp_key_id: Optional[str] = Field(None, max_length=60)
    rzp_key_secret: Optional[str] = Field(None, max_length=200)
    rzp_webhook_secret: Optional[str] = Field(None, max_length=200)
    rzp_account_number: Optional[str] = Field(None, max_length=40)
    per_person_limit: Optional[float] = None
    per_batch_limit: Optional[float] = None
    verify_accounts: Optional[bool] = None


class LayoutIn(BaseModel):
    name: Optional[str] = Field(None, max_length=80)
    columns: Optional[list[dict[str, Any]]] = None
    separator: Optional[str] = Field(None, max_length=5)
    header_row: Optional[bool] = None
    total_row: Optional[bool] = None
    date_format: Optional[str] = Field(None, max_length=20)
    file_type: Optional[str] = Field(None, max_length=5)
    codes: Optional[dict[str, Any]] = None
    note: Optional[str] = Field(None, max_length=300)
    is_active: Optional[bool] = None
    response: Optional[dict[str, Any]] = None               # Phase 7: the bank's response file columns


def _batch(db: Session, bid: int) -> PayoutBatch:
    b = db.get(PayoutBatch, bid)
    if b is None:
        raise HTTPException(404, "Payment batch not found")
    return b


def _line(db: Session, lid: int) -> PayoutLine:
    ln = db.get(PayoutLine, lid)
    if ln is None:
        raise HTTPException(404, "Payment line not found")
    return ln


@router.get("/batches")
def batches(status: Optional[str] = None, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.listing(db, status)


@router.post("/batches", status_code=201)
def prepare(payload: BatchIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    from app.services import org_scope
    data = payload.model_dump()
    if org_scope.current(db) is not None and data.get("source") != "offcycle":
        data["entity_id"] = org_scope.ensure_entity(db, data.get("entity_id"))
    b = svc.prepare(db, current_user, data, request)
    return svc.batch_view(db, b, current_user)


@router.get("/batches/{bid}")
def one(bid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.batch_view(db, _batch(db, bid), current_user)


@router.put("/batches/{bid}")
def edit(bid: int, payload: BatchEdit, request: Request, db: Session = Depends(get_db),
         current_user: Employee = Depends(require_pay_hr)):
    b = svc.update_batch(db, current_user, _batch(db, bid), payload.model_dump(exclude_unset=True), request)
    return svc.batch_view(db, b, current_user)


@router.post("/batches/{bid}/send-code")
def send_code(bid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    _batch(db, bid)
    return svc.send_code(db, current_user, request)


@router.post("/batches/{bid}/approve")
def approve(bid: int, payload: ApproveIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    b = svc.approve(db, current_user, _batch(db, bid), payload.code, payload.method, request)
    return svc.batch_view(db, b, current_user)


@router.post("/batches/{bid}/cancel")
def cancel(bid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.batch_view(db, svc.cancel(db, current_user, _batch(db, bid), request), current_user)


@router.get("/batches/{bid}/file")
def file(bid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    data, name, sha = svc.bank_file(db, current_user, _batch(db, bid), request)
    media = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if name.endswith(".xlsx")
             else "text/csv" if name.endswith(".csv") else "text/plain")
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                     "X-File-SHA256": sha})


@router.post("/batches/{bid}/response")
async def response(bid: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_pay_hr)):
    data = await file.read(MAX_RESPONSE + 1)
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > MAX_RESPONSE:
        raise HTTPException(413, "The file is larger than 2 MB")
    b = _batch(db, bid)
    r = svc.upload_response(db, current_user, b, file.filename or "", data, request)
    return {"response": svc.response_view(db, r), "batch": svc.batch_view(db, b, current_user)}


@router.get("/batches/{bid}/responses")
def responses(bid: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return [svc.response_view(db, r) for r in _batch(db, bid).responses]


@router.post("/batches/{bid}/rejected")
def rejected(bid: int, payload: RejectIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_pay_hr)):
    return svc.batch_view(db, svc.reject(db, current_user, _batch(db, bid), payload.reason, request), current_user)


@router.post("/batches/{bid}/sent")
def sent(bid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.batch_view(db, svc.mark_sent(db, current_user, _batch(db, bid), request), current_user)


@router.post("/batches/{bid}/paid")
def paid(bid: int, payload: PaidIn, request: Request, db: Session = Depends(get_db),
         current_user: Employee = Depends(require_pay_hr)):
    return svc.batch_view(db, svc.mark_paid(db, current_user, _batch(db, bid), payload.failed, request), current_user)


@router.post("/lines/{lid}/retry")
def retry(lid: int, request: Request, payload: Optional[ApproveIn] = None, db: Session = Depends(get_db),
          current_user: Employee = Depends(require_pay_hr)):
    p = payload or ApproveIn()
    return svc.batch_view(db, svc.retry_line(db, current_user, _line(db, lid), p.code, p.method, request), current_user)


@router.post("/lines/{lid}/paid-outside")
def paid_outside(lid: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    return svc.batch_view(db, svc.write_off(db, current_user, _line(db, lid), payload.note, request), current_user)


@router.post("/lines/{lid}/cancel")
def cancel_line(lid: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    return svc.batch_view(db, svc.cancel_line(db, current_user, _line(db, lid), request), current_user)


@router.get("/layouts")
def layouts(db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return {"layouts": bank_files.layouts(db), "fields": bank_files.FIELDS}


@router.post("/layouts", status_code=201)
def new_layout(payload: LayoutIn, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    clean = bank_files.clean_layout(payload.model_dump())
    layout = BankFileLayout(**clean, is_active=True, response=bank_files.clean_response(payload.response))
    db.add(layout)
    db.commit()
    return bank_files.layout_view(layout)


@router.put("/layouts/{lid}")
def edit_layout(lid: int, payload: LayoutIn, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    layout = db.get(BankFileLayout, lid)
    if layout is None:
        raise HTTPException(404, "Layout not found")
    data = payload.model_dump(exclude_unset=True)
    if set(data) - {"is_active", "response"}:
        if layout.preset:
            raise HTTPException(409, "A preset can't be changed: copy it (New layout) and change the copy")
        for k, v in bank_files.clean_layout({**bank_files.layout_view(layout), **data}).items():
            setattr(layout, k, v)
    if "is_active" in data:
        layout.is_active = bool(data["is_active"])
    if "response" in data:                                   # a preset's response columns are the client's bank's
        layout.response = bank_files.clean_response(data["response"])
    db.commit()
    return bank_files.layout_view(layout)


@router.get("/accounts")
def account(entity_id: Optional[int] = None, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    from app.services import field_security
    a = svc.account_for(db, entity_id)
    ent = svc._company(db, entity_id)
    return {**svc.account_view(a, entity_id, ent.currency if ent is not None else None),
            "can_reveal": bool(a and (a.account_number or a.rzp_account_number)
                               and field_security.may_reveal(db, current_user, "bank_account"))}


@router.post("/accounts/reveal")
def reveal_account(request: Request, entity_id: Optional[int] = None, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_pay_hr)):
    """§66 phase 6: the company's account numbers in full, audited."""
    from app.services import field_security
    a = svc.account_for(db, entity_id)
    values = {k: getattr(a, k) for k in ("account_number", "rzp_account_number") if a is not None and getattr(a, k)}
    if not values:
        raise HTTPException(404, "No account number saved")
    if not field_security.may_reveal(db, current_user, "bank_account"):
        values = {"bank_account": None}                   # refused and audited below
    return field_security.reveal(db, current_user, None, values, request=request, screen="company_bank_account",
                                 resource_type="company", resource_id=a.entity_id)


@router.put("/accounts")
def save_account(payload: AccountIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    data = payload.model_dump(exclude_unset=True)
    return svc.save_account(db, current_user, data.pop("entity_id", None), data, request)


@router.post("/accounts/test")
def test_account(payload: NoteIn | None = None, entity_id: Optional[int] = None, db: Session = Depends(get_db),
                 _: Employee = Depends(require_pay_hr)):
    return svc.test_connection(db, entity_id)


@router.get("/reconciliation")
def reconciliation(year: Year, month: Month, entity_id: Optional[int] = None, db: Session = Depends(get_db),
                   _: Employee = Depends(require_pay_hr)):
    return svc.reconciliation(db, year, month, entity_id)


# ─────────────────────────────────────────────────────────────── §78 B: bank statements

class EntryMatchIn(BaseModel):
    line_id: Optional[int] = None
    batch_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=300)


class ColumnsIn(BaseModel):
    entity_id: Optional[int] = None
    columns: dict[str, Optional[str]] = Field(default_factory=dict, max_length=12)


class CompanyIn(BaseModel):
    entity_id: Optional[int] = None


def _company_of(db: Session, entity_id: Optional[int]) -> Optional[int]:
    from app.services import org_scope
    return org_scope.ensure_entity(db, entity_id)


def _entry(db: Session, eid: int):
    from app.services import bank_statements
    return bank_statements.entry_for(db, eid)


@router.get("/statements")
def statements(entity_id: Optional[int] = None, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    from app.services import bank_statements
    return bank_statements.listing(db, _company_of(db, entity_id))


@router.post("/statements", status_code=201)
async def upload_statement(request: Request, file: UploadFile = File(...), entity_id: Optional[int] = Form(None),
                           db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    from app.services import bank_statements
    data = await file.read(bank_statements.MAX_FILE + 1)
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > bank_statements.MAX_FILE:
        raise HTTPException(413, "The file is larger than 10 MB")
    s, counts = bank_statements.upload(db, current_user, _company_of(db, entity_id), file.filename or "", data, request)
    return {"statement": bank_statements.statement_view(db, s), "counts": counts}


@router.get("/statements/entries")
def statement_entries(entity_id: Optional[int] = None, statement_id: Optional[int] = None,
                      state: Optional[str] = Query(None, max_length=10), direction: Optional[str] = Query(None, max_length=6),
                      q: Optional[str] = Query(None, max_length=60), db: Session = Depends(get_db),
                      _: Employee = Depends(require_pay_hr)):
    from app.services import bank_statements
    return bank_statements.entries(db, None if statement_id else _company_of(db, entity_id), statement_id, state,
                                   direction, q)


@router.get("/statements/columns")
def statement_columns(entity_id: Optional[int] = None, db: Session = Depends(get_db),
                      _: Employee = Depends(require_pay_hr)):
    from app.services import bank_statement_parsers, bank_statements
    ent_id, _ent = bank_statements.company(db, _company_of(db, entity_id))
    return {"entity_id": ent_id, "columns": bank_statements.columns_of(db, ent_id),
            "fields": list(bank_statement_parsers.FIELDS)}


@router.put("/statements/columns")
def save_statement_columns(payload: ColumnsIn, request: Request, db: Session = Depends(get_db),
                           current_user: Employee = Depends(require_pay_hr)):
    from app.services import bank_statements
    return bank_statements.save_columns(db, current_user, _company_of(db, payload.entity_id), payload.columns, request)


@router.post("/statements/rematch")
def rematch_statements(payload: CompanyIn, request: Request, db: Session = Depends(get_db),
                       current_user: Employee = Depends(require_pay_hr)):
    from app.services import bank_statements
    return bank_statements.rematch(db, current_user, _company_of(db, payload.entity_id), request)


@router.get("/statements/{sid}")
def statement(sid: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    from app.services import bank_statements
    return bank_statements.statement_view(db, bank_statements.statement_for(db, sid))


@router.get("/statements/entries/{eid}/candidates")
def entry_candidates(eid: int, q: Optional[str] = Query(None, max_length=60), db: Session = Depends(get_db),
                     _: Employee = Depends(require_pay_hr)):
    from app.services import bank_statements
    return bank_statements.candidates(db, _entry(db, eid), q)


@router.post("/statements/entries/{eid}/match")
def match_entry(eid: int, payload: EntryMatchIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    from app.services import bank_statements
    e = bank_statements.match(db, current_user, _entry(db, eid), payload.line_id, payload.batch_id, payload.note,
                              request)
    return bank_statements.entry_views(db, [e])[0]


@router.post("/statements/entries/{eid}/unmatch")
def unmatch_entry(eid: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_pay_hr)):
    from app.services import bank_statements
    e = bank_statements.unmatch(db, current_user, _entry(db, eid), payload.note, request)
    return bank_statements.entry_views(db, [e])[0]


@router.post("/statements/entries/{eid}/ignore")
def ignore_entry(eid: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    from app.services import bank_statements
    e = bank_statements.ignore(db, current_user, _entry(db, eid), payload.note, request)
    return bank_statements.entry_views(db, [e])[0]


@router.post("/statements/entries/{eid}/return")
def confirm_return(eid: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_pay_hr)):
    from app.services import bank_statements
    e = bank_statements.confirm_return(db, current_user, _entry(db, eid), payload.note, request)
    return bank_statements.entry_views(db, [e])[0]


@router.post("/razorpayx/webhook")
async def razorpayx_webhook(request: Request, db: Session = Depends(get_db)):
    raw = await request.body()
    return svc.webhook(db, raw, request.headers.get("X-Razorpay-Signature"))
