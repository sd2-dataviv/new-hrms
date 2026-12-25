"""
Roadmap 28 H: contractors and freelancers (pay HR).

  GET/POST /payees            PUT /payees/{id}            POST /payees/from-agency/{agency_id}
  POST /payees/{id}/certificates                DELETE /payees/certificates/{cid}
  GET /payees/tds-rates?tax_year                PUT /payees/tds-rates/{id}
  GET /payees/tds-preview?payee_id&category&amount&bill_date
  GET/POST /payees/bills      PUT /payees/bills/{id}      POST /payees/bills/{id}/approve | cancel
  POST/GET /payees/bills/{id}/file              GET /payees/ledger?tax_year
  POST /payees/tds-certificates/upload?tax_year&quarter   GET /payees/tds-certificates?tax_year&quarter
  POST /payees/tds-certificates/{id}/match      POST /payees/tds-certificates/send
  GET /payees/tds-certificates/{id}/file
The payee (no login, the emailed link): GET /public/payee-certificates/{token}
"""
import math
import os
from datetime import date
from typing import Optional

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_pay_hr
from app.core.rate_limit import limiter
from app.models.dues import TdsCertificate
from app.models.employee import Employee
from app.models.payee import LowerDeductionCertificate, Payee, PayeeBill, TdsRate
from app.services import payee_certificates as certs
from app.services import payee_tds as svc
from app.services import contract_wages
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(prefix="/payees", tags=["Contractors and freelancers"])
public = APIRouter(prefix="/public", tags=["Contractors and freelancers"])
MAX_BILL_FILE = 10 * 1024 * 1024
MAX_UPLOAD = 200 * 1024 * 1024


class PayeeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(None, max_length=120)
    pan: Optional[str] = Field(None, max_length=12)
    payee_type: Optional[str] = None
    category: Optional[str] = None
    email: Optional[str] = Field(None, max_length=120)
    phone: Optional[str] = Field(None, max_length=30)
    gstin: Optional[str] = Field(None, max_length=15)
    bank_name: Optional[str] = Field(None, max_length=100)
    bank_account: Optional[str] = Field(None, max_length=40)
    bank_ifsc: Optional[str] = Field(None, max_length=11)
    entity_id: Optional[int] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = Field(None, max_length=300)


class CertificateIn(BaseModel):
    number: str = Field(max_length=15)
    rate: float
    limit: float
    valid_from: date
    valid_to: date


class RateIn(BaseModel):
    rate: Optional[float] = Field(None, ge=0, le=50)
    single_limit: Optional[float] = Field(None, ge=0)
    yearly_limit: Optional[float] = Field(None, ge=0)
    no_pan_rate: Optional[float] = Field(None, ge=0, le=50)
    note: Optional[str] = Field(None, max_length=200)


class BillIn(BaseModel):
    payee_id: Optional[int] = None
    number: Optional[str] = Field(None, max_length=40)
    bill_date: Optional[date] = None
    category: Optional[str] = None
    amount: Optional[float] = None
    gst: Optional[float] = None
    tds_override: Optional[float] = None
    override_reason: Optional[str] = Field(None, max_length=300)
    entity_id: Optional[int] = None
    department: Optional[str] = Field(None, max_length=100)
    location_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=300)
    check_month: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}$")


class ReasonIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=300)


class MatchIn(BaseModel):
    payee_id: int


class SendIn(BaseModel):
    tax_year: int = Field(ge=2000, le=2100)
    quarter: int = Field(ge=1, le=4)
    ids: Optional[list[int]] = None


def _seen(db: Session, entity_id) -> bool:
    from app.services.org_scope import visible_entity_ids
    ids = visible_entity_ids(db)
    return ids is None or entity_id is None or entity_id in ids


def _payee(db: Session, pid: int) -> Payee:
    p = db.get(Payee, pid)
    if p is None or not _seen(db, p.entity_id):
        raise HTTPException(404, "Payee not found")
    return p


def _bill(db: Session, bid: int) -> PayeeBill:
    b = db.get(PayeeBill, bid)
    if b is None or not _seen(db, b.entity_id):
        raise HTTPException(404, "Bill not found")
    return b


def _given(payload: BaseModel) -> dict:
    return payload.model_dump(exclude_unset=True)


# ─────────────────────────────────────────────────────────────── payees

@router.get("")
def list_payees(active: Optional[bool] = None, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    q = db.query(Payee)
    if active is not None:
        q = q.filter(Payee.is_active == active)
    return [svc.payee_view(p, db, current_user) for p in q.order_by(Payee.name).all() if _seen(db, p.entity_id)]


@router.post("", status_code=201)
def create_payee(payload: PayeeIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    return svc.payee_view(svc.save_payee(db, current_user, _given(payload), None, request), db, current_user)


@router.put("/{pid}")
def update_payee(pid: int, payload: PayeeIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    return svc.payee_view(svc.save_payee(db, current_user, _given(payload), _payee(db, pid), request), db,
                          current_user)


@router.post("/{pid}/reveal")
def reveal_pan(pid: int, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_pay_hr)):
    """§66 phase 6: the payee's full PAN, audited."""
    from app.services import field_security
    p = _payee(db, pid)
    if not p.pan:
        raise HTTPException(404, "No PAN saved")
    return field_security.reveal(db, current_user, None, {"pan": p.pan}, request=request, screen="payee",
                                 resource_type="payee", resource_id=p.id)


@router.post("/from-agency/{agency_id}", status_code=201)
def from_agency(agency_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    from app.models.agency import Agency
    a = db.get(Agency, agency_id)
    if a is None:
        raise HTTPException(404, "Agency not found")
    return svc.payee_view(svc.agency_payee(db, current_user, a), db)


@router.post("/{pid}/certificates", status_code=201)
def add_certificate(pid: int, payload: CertificateIn, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_pay_hr)):
    return svc.add_certificate(db, current_user, _payee(db, pid), payload.model_dump())


@router.delete("/certificates/{cid}")
def delete_certificate(cid: int, request: Request, db: Session = Depends(get_db),
                       current_user: Employee = Depends(require_pay_hr)):
    c = db.get(LowerDeductionCertificate, cid)
    if c is None or c.payee is None or not _seen(db, c.payee.entity_id):
        raise HTTPException(404, "Certificate not found")
    used = any((b.tds_working or {}).get("certificate") == c.number
               for b in db.query(PayeeBill).filter(PayeeBill.payee_id == c.payee_id,
                                                   PayeeBill.status.in_(svc.LIVE)))
    if used:
        raise HTTPException(409, "Bills already used this certificate: it stays (it ends on its date)")
    p = c.payee
    gone = {"payee_id": p.id, "number": c.number, "rate": c.rate, "limit": c.limit}
    db.delete(c)
    db.commit()
    db.refresh(p)
    from app.services.audit_service import log_action
    log_action(db, "payee_certificate_deleted", current_user.id, gone, request=request,
               resource_type="payee", resource_id=p.id)
    return svc.payee_view(p, db)


# ─────────────────────────────────────────────────────────────── rates, preview

@router.get("/tds-rates")
def tds_rates(tax_year: Optional[int] = Query(None, ge=2000, le=2100), db: Session = Depends(get_db),
              current_user: Employee = Depends(require_pay_hr)):
    ty = tax_year or svc.tax_year_of(date.today())
    if not 2000 <= ty <= 2100:
        raise HTTPException(400, "A tax year such as 2026")
    svc.ensure_rates(db, ty)
    rows = db.query(TdsRate).filter(TdsRate.tax_year == ty).order_by(TdsRate.category, TdsRate.payee_type).all()
    return {"tax_year": ty, "rates": [{"id": r.id, "category": r.category, "payee_type": r.payee_type, "rate": r.rate,
                                       "single_limit": r.single_limit, "yearly_limit": r.yearly_limit,
                                       "no_pan_rate": r.no_pan_rate, "section_code": r.section_code, "note": r.note}
                                      for r in rows]}


@router.put("/tds-rates/{rid}")
def update_rate(rid: int, payload: RateIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    r = db.get(TdsRate, rid)
    if r is None:
        raise HTTPException(404, "Rate not found")
    for k, v in _given(payload).items():
        setattr(r, k, v)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "tds_rate_changed", current_user.id, {"rate_id": r.id, **_given(payload)}, request=request,
               resource_type="tax")
    return {"id": r.id, "rate": r.rate, "single_limit": r.single_limit, "yearly_limit": r.yearly_limit,
            "no_pan_rate": r.no_pan_rate, "note": r.note}


@router.get("/tds-preview")
def tds_preview(payee_id: int, amount: float, bill_date: date, category: Optional[str] = None,
                bill_id: Optional[int] = None, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    p = _payee(db, payee_id)
    cat = category or p.category
    if cat not in svc.CATEGORIES or not math.isfinite(amount) or amount <= 0 or amount > 1_000_000_000:
        raise HTTPException(400, "A category and an amount over 0")
    return svc.compute_tds(db, p, cat, round(amount, 2), bill_date, bill_id)


# ─────────────────────────────────────────────────────────────── bills

@router.get("/bills")
def list_bills(status: Optional[str] = None, payee_id: Optional[int] = None, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_pay_hr)):
    q = db.query(PayeeBill)
    if status:
        q = q.filter(PayeeBill.status == status)
    if payee_id:
        q = q.filter(PayeeBill.payee_id == payee_id)
    rows = []
    for b in q.order_by(PayeeBill.bill_date.desc(), PayeeBill.id.desc()).limit(1000).all():
        if not _seen(db, b.entity_id):
            continue
        v = svc.bill_view(b)
        v["can_approve"] = b.status == "draft" and b.created_by != current_user.id
        v["compliance"] = contract_wages.bill_compliance(db, b) if b.status in ("draft", "approved") else None
        rows.append(v)
    return rows


@router.post("/bills", status_code=201)
def create_bill(payload: BillIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    return svc.bill_view(svc.save_bill(db, current_user, _given(payload), None, request))


@router.put("/bills/{bid}")
def update_bill(bid: int, payload: BillIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    return svc.bill_view(svc.save_bill(db, current_user, _given(payload), _bill(db, bid), request))


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    compliance_reason: Optional[str] = Field(None, max_length=300)    # 36 C: the HR Head's reason


@router.post("/bills/{bid}/approve")
def approve_bill(bid: int, request: Request, payload: Optional[ApproveIn] = Body(None), db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    return svc.bill_view(svc.approve(db, current_user, _bill(db, bid), request,
                                     payload.compliance_reason if payload else None))


@router.post("/bills/{bid}/cancel")
def cancel_bill(bid: int, payload: ReasonIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    return svc.bill_view(svc.cancel(db, current_user, _bill(db, bid), payload.reason, request))


@router.post("/bills/{bid}/file")
async def upload_bill_file(bid: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                           current_user: Employee = Depends(require_pay_hr)):
    from app.routers.employees import EMPLOYEE_DOCS_DIR
    b = _bill(db, bid)
    data = await file.read(MAX_BILL_FILE + 1)
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > MAX_BILL_FILE:
        raise HTTPException(413, "The bill's file is larger than 10 MB")
    ext = {b"%PDF": ".pdf", b"\x89PNG": ".png"}.get(data[:4]) or (".jpg" if data[:3] == b"\xff\xd8\xff" else None)
    if ext is None:
        raise HTTPException(400, "A PDF, PNG or JPG of the bill")
    if b.status == "cancelled" or (b.status != "draft" and b.file_path):
        raise HTTPException(409, f"This bill is {b.status}: its file stays as it is")
    d = os.path.join(EMPLOYEE_DOCS_DIR, "_payee_bills")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"bill_{b.id}{ext}")
    from app.services import filestore            # 28 O: encrypted at rest
    old_path = b.file_path
    filestore.write(path, data)
    if old_path and old_path != path and os.path.exists(old_path):
        os.remove(old_path)                                 # a PDF replaced by a photo: no orphan left
    b.file_path, b.file_name = path, os.path.basename(file.filename or f"bill_{b.id}{ext}")[:200]
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "payee_bill_file_saved", current_user.id, {"bill_id": b.id, "file": b.file_name, "size": len(data)},
               request=request, resource_type="payee_bill", resource_id=b.id)
    return svc.bill_view(b)


@router.get("/bills/{bid}/file")
def bill_file(bid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    b = _bill(db, bid)
    if not b.file_path or not os.path.exists(b.file_path):
        raise HTTPException(404, "No file for this bill")
    return filestore.send(b.file_path, filename=b.file_name or os.path.basename(b.file_path))


@router.get("/ledger")
def ledger(tax_year: Optional[int] = Query(None, ge=2000, le=2100), db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    ty = tax_year or svc.tax_year_of(date.today())
    return {"tax_year": ty, "rows": svc.ledger(db, ty)}


# ─────────────────────────────────────────────────────────────── certificates from TRACES

def _payee_cert(db: Session, cid: int) -> TdsCertificate:
    c = db.get(TdsCertificate, cid)
    if c is None or c.quarter is None or not _seen(db, c.entity_id):
        raise HTTPException(404, "Certificate not found")
    return c


@router.post("/tds-certificates/upload", status_code=201)
async def upload_certificates(request: Request, tax_year: int = Query(ge=2000, le=2100), quarter: int = Query(ge=1, le=4), entity_id: Optional[int] = None,
                              file: UploadFile = File(...), db: Session = Depends(get_db),
                              current_user: Employee = Depends(require_pay_hr)):
    data = await file.read(MAX_UPLOAD + 1)
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "The upload is larger than 200 MB: split the zip")
    return certs.upload(db, current_user, tax_year, quarter, file.filename or "", data, entity_id, request)


@router.get("/tds-certificates")
def list_certificates(tax_year: int = Query(ge=2000, le=2100), quarter: int = Query(ge=1, le=4), db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_pay_hr)):
    out = certs.listing(db, tax_year, quarter)
    mine = {c.id for c in db.query(TdsCertificate.id, TdsCertificate.entity_id)
            .filter(TdsCertificate.id.in_([r["id"] for r in out["certificates"]] or [-1])) if _seen(db, c.entity_id)}
    out["certificates"] = [r for r in out["certificates"] if r["id"] in mine]      # 48: this HR's companies only
    return out


@router.post("/tds-certificates/{cid}/match")
def match_certificate(cid: int, payload: MatchIn, request: Request, db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_pay_hr)):
    return certs.match(db, current_user, _payee_cert(db, cid), payload.payee_id, request)


@router.post("/tds-certificates/send")
def send_certificates(payload: SendIn, request: Request, db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_pay_hr)):
    from app.services.password_links import trusted_base
    return certs.send(db, current_user, payload.tax_year, payload.quarter, payload.ids, trusted_base(request), request)


@router.get("/tds-certificates/{cid}/file")
def certificate_file(cid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    c = _payee_cert(db, cid)
    if not os.path.exists(c.file_path):
        raise HTTPException(404, "The file is missing: upload it again")
    return filestore.send(c.file_path, filename=c.file_name, media_type="application/pdf")


PAGE = {"Cache-Control": "no-store, private", "Referrer-Policy": "no-referrer"}


@public.get("/payee-certificates/{token}", response_class=HTMLResponse)
@limiter.limit("30/minute")
def open_certificate(token: str, request: Request, db: Session = Depends(get_db)):
    """48: asks for the PAN first; a copied link alone gives nothing."""
    try:
        certs.open_link(db, token)
    except HTTPException as e:
        return HTMLResponse(certs.page(str(e.detail), form=False), e.status_code, headers=PAGE)
    return HTMLResponse(certs.page(), headers=PAGE)


@public.post("/payee-certificates/{token}")
@limiter.limit("10/minute")
def take_certificate(token: str, request: Request, pan: str = Form("", max_length=20), db: Session = Depends(get_db)):
    try:
        c = certs.take(db, token, pan)
    except HTTPException as e:
        return HTMLResponse(certs.page(str(e.detail), form=e.status_code == 403), e.status_code, headers=PAGE)
    return filestore.send(c.file_path, filename=c.file_name, media_type="application/pdf")
