"""
Roadmap 26 B: statutory dues and challans (pay HR).

  GET    /compliance/dues?year&month&kind&status&entity_id      the register (the month is brought up to date)
  POST   /compliance/dues/{id}/challans                        (form: reference | bsr_code + serial, amount,
                                                                paid_on, note, file?)
  DELETE /compliance/dues/challans/{cid}     GET /compliance/dues/challans/{cid}/file
  GET    /compliance/calendar?year&month     GET /compliance/due-soon
  GET    /compliance/dues/settings           PUT /compliance/dues/settings   (late-cost rates; an advisor confirms)
  GET    /compliance/rates-review            POST /compliance/rates-review {note}
  GET    /compliance/cross-checks?fy_start&quarter
  GET    /compliance/tds-return?fy_start&quarter        the quarter by challan and person (Form 138, earlier 24Q)
  GET    /compliance/tds-return.xlsx?fy_start&quarter&note     refused while deducted and deposited differ, unless
                                                               a note says why (decision 3)
  GET    /compliance/pt-summary.xlsx?year&month
  GET    /compliance/cleartax-24q.xlsx?fy_start&quarter&entity_id&note   34 H: the same data for ClearTax TDS
"""
import os
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_pay_hr
from app.models.dues import StatutoryChallan, StatutoryDue
from app.models.employee import Employee
from app.services import excel
from app.services import statutory_dues as svc
from app.services.audit_service import log_action
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(prefix="/compliance", tags=["Statutory dues"])


class RatesIn(BaseModel):
    tds_interest_month: Optional[float] = Field(None, ge=0, le=10)
    tds_234e_day: Optional[float] = Field(None, ge=0, le=10_000)
    pf_interest_year: Optional[float] = Field(None, ge=0, le=100)
    pf_damages_year: Optional[float] = Field(None, ge=0, le=100)
    esi_interest_year: Optional[float] = Field(None, ge=0, le=100)


class ReviewIn(BaseModel):
    note: Optional[str] = Field(None, max_length=300)


def file_kind(data: bytes) -> str | None:
    """PDF, PNG or JPEG by the file's first bytes (not its name)."""
    if data[:4] == b"%PDF":
        return "pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    return None


def _due(db: Session, did: int) -> StatutoryDue:
    d = db.query(StatutoryDue).filter(StatutoryDue.id == did).first()
    if d is None:
        raise HTTPException(404, "Due not found")
    return d


def _quarter(fy_start: int, quarter: int) -> None:
    if not (2000 <= fy_start <= 2100 and 1 <= quarter <= 4):
        raise HTTPException(400, "Give the financial year's first year (e.g. 2026) and a quarter 1-4")


@router.get("/dues")
def dues(year: Optional[int] = None, month: Optional[int] = None, kind: Optional[str] = None,
         status: Optional[str] = None, entity_id: Optional[int] = None, db: Session = Depends(get_db),
         _: Employee = Depends(require_pay_hr)):
    if month is not None and not 1 <= month <= 12:
        raise HTTPException(400, "A month 1-12")
    return svc.register(db, year, month, kind, status, entity_id)


@router.post("/dues/{did}/challans", status_code=201)
async def add_challan(did: int, request: Request, amount: Optional[float] = Form(None),
                      paid_on: Optional[date] = Form(None), reference: Optional[str] = Form(None),
                      bsr_code: Optional[str] = Form(None), serial: Optional[str] = Form(None),
                      note: Optional[str] = Form(None), file: Optional[UploadFile] = File(None),
                      db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    d = _due(db, did)
    data = {"amount": amount, "paid_on": paid_on, "reference": reference, "bsr_code": bsr_code, "serial": serial,
            "note": note}
    svc.clean_challan(d, data)                                # field errors before the file is stored
    name = path = None
    if file is not None and file.filename:
        from app.routers.compliance import _challan_dir
        from app.routers.employees import ALLOWED_EXT, MAX_SIZE_BYTES
        ext = os.path.splitext(file.filename)[1].lower()
        if ext not in ALLOWED_EXT:
            raise HTTPException(400, "Upload the challan as PDF, JPG or PNG")
        raw = await file.read(MAX_SIZE_BYTES + 1)              # never more than the cap in memory
        if len(raw) > MAX_SIZE_BYTES:
            raise HTTPException(400, "File size must be under 5 MB")
        if file_kind(raw) is None:
            raise HTTPException(400, "Upload the challan as PDF, JPG or PNG")
        path = os.path.join(_challan_dir(), f"due{d.id}_{d.kind}_{datetime.utcnow():%Y%m%d%H%M%S}{ext}")
        from app.services import filestore            # 28 O: encrypted at rest
        filestore.write(path, raw)
        name = file.filename[:200]
    return svc.add_challan(db, current_user, d, data, name, path, request)


def _challan(db: Session, cid: int) -> StatutoryChallan:
    """A challan of a due this HR sees (dues are scoped by company)."""
    c = db.get(StatutoryChallan, cid)
    if c is None or db.query(StatutoryDue.id).filter(StatutoryDue.id == c.due_id).first() is None:
        raise HTTPException(404, "Challan not found")
    return c


@router.delete("/dues/challans/{cid}")
def delete_challan(cid: int, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_pay_hr)):
    return svc.delete_challan(db, current_user, _challan(db, cid), request)


@router.get("/dues/challans/{cid}/file")
def challan_file(cid: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    c = _challan(db, cid)
    if not c.file_path or not os.path.exists(c.file_path):
        raise HTTPException(404, "No file for this challan")
    return filestore.send(c.file_path, filename=c.file_name or os.path.basename(c.file_path))


@router.get("/calendar")
def calendar(year: int = Query(..., ge=2000, le=2100), month: int = Query(..., ge=1, le=12), db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    if not 1 <= month <= 12:
        raise HTTPException(400, "A month 1-12")
    return svc.calendar_month(db, year, month)


@router.get("/due-soon")
def due_soon(days: int = 7, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.due_soon(db, max(1, min(60, days)))


@router.get("/dues/settings")
def get_settings(db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    s = svc.settings_of(db)
    return {k: s[k] for k in ("tds_interest_month", "tds_234e_day", "pf_interest_year", "pf_damages_year",
                              "esi_interest_year")}


@router.put("/dues/settings")
def put_settings(payload: RatesIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    changes = {k: v for k, v in payload.model_dump().items() if v is not None}
    svc.save_settings(db, changes)
    log_action(db, "statutory_late_rates_saved", current_user.id, changes, request=request, resource_type="compliance")
    return get_settings(db, current_user)


@router.get("/rates-review")
def rates_review(db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.review_due(db)


@router.post("/rates-review")
def confirm_review(payload: ReviewIn, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.confirm_review(db, current_user, payload.note)


@router.get("/cross-checks")
def cross_checks(fy_start: int, quarter: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    _quarter(fy_start, quarter)
    return svc.cross_checks(db, fy_start, quarter)


@router.get("/tds-return")
def tds_return(fy_start: int, quarter: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    _quarter(fy_start, quarter)
    from app.services.field_security import mask                # §66 phase 6: the file keeps them in full
    data = svc.return_rows(db, fy_start, quarter)
    data["people"] = [{**r, "pan": mask("pan", r.get("pan")) or ""} for r in data.get("people", [])]
    return {**data, "checks": svc.cross_checks(db, fy_start, quarter)}


@router.get("/tds-return.xlsx")
def tds_return_xlsx(fy_start: int, quarter: int, request: Request, note: Optional[str] = None,
                    db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    _quarter(fy_start, quarter)
    checks = svc.cross_checks(db, fy_start, quarter)
    note = (note or "").strip()
    if abs(checks["difference"]) > 0.5 and len(note) < 5:
        raise HTTPException(409, f"TDS deducted ({checks['tds_deducted']:,.2f}) and deposited "
                                 f"({checks['tds_deposited']:,.2f}) differ: enter the missing challans, or say why "
                                 "(note) to make the file anyway")
    data = svc.return_rows(db, fy_start, quarter)
    book = excel.Book()
    book.sheet("Challans", ["Month", "CIN", "BSR code", "Date paid", "Challan serial", "Amount"],
               [[c["month"], c["cin"], c["bsr_code"] or "", c["paid_on"], c["serial"] or "", c["amount"]]
                for c in data["challans"]])
    book.sheet("Deductees", ["Month", "Code", "Name", "PAN", "Amount paid", "TDS", "Date paid", "Payslip"],
               [[p["month"], p["code"] or "", p["name"], p["pan"], p["paid"], p["tds"], p["paid_on"], p["kind"]]
                for p in data["people"]])
    log_action(db, "tds_return_data_downloaded", current_user.id,
               {"fy": data["fy"], "quarter": quarter, "difference": checks["difference"], "note": note or None},
               request=request, resource_type="compliance")
    return Response(book.bytes(), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="Salary_TDS_{data["fy"]}_Q{quarter}.xlsx"'})


@router.get("/cleartax-24q.xlsx")
def cleartax_24q(fy_start: int, quarter: int, request: Request, entity_id: Optional[int] = None,
                 note: Optional[str] = None, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    from app.services import cleartax
    _quarter(fy_start, quarter)
    try:
        ent = _entity(db, entity_id)
    except HTTPException:
        if entity_id:
            raise
        ent = None                                                  # the deductor sheet stays blank
    checks = svc.cross_checks(db, fy_start, quarter)
    note = (note or "").strip()
    if abs(checks["difference"]) > 0.5 and len(note) < 5:
        raise HTTPException(409, f"TDS deducted ({checks['tds_deducted']:,.2f}) and deposited "
                                 f"({checks['tds_deposited']:,.2f}) differ: enter the missing challans, or say why "
                                 "(note) to make the file anyway")
    data, info = cleartax.tds_24q(db, ent, fy_start, quarter)
    log_action(db, "cleartax_24q_downloaded", current_user.id,
               {"fy": info["fy"], "quarter": quarter, "deductees": info["deductees"], "note": note or None},
               request=request, resource_type="compliance")
    return Response(data, media_type=excel.XLSX, headers={
        "Content-Disposition": f'attachment; filename="ClearTax_24Q_{info["fy"]}_Q{quarter}.xlsx"'})


class DeductorIn(BaseModel):
    entity_id: Optional[int] = None
    address1: Optional[str] = Field(None, max_length=25)
    address2: Optional[str] = Field(None, max_length=25)
    address3: Optional[str] = Field(None, max_length=25)
    address4: Optional[str] = Field(None, max_length=25)
    address5: Optional[str] = Field(None, max_length=25)
    state: Optional[str] = Field(None, max_length=60)
    pin: Optional[str] = Field(None, max_length=6)
    email: Optional[str] = Field(None, max_length=75)
    phone: Optional[str] = Field(None, max_length=15)
    deductor_type: Optional[str] = Field(None, max_length=1)
    person_name: Optional[str] = Field(None, max_length=75)
    person_designation: Optional[str] = Field(None, max_length=20)
    person_pan: Optional[str] = Field(None, max_length=10)
    person_address1: Optional[str] = Field(None, max_length=25)
    person_state: Optional[str] = Field(None, max_length=60)
    person_pin: Optional[str] = Field(None, max_length=6)
    person_email: Optional[str] = Field(None, max_length=75)
    person_phone: Optional[str] = Field(None, max_length=15)
    gstin: Optional[str] = Field(None, max_length=15)


def _entity(db: Session, entity_id: Optional[int]):
    from app.models.org import LegalEntity
    from app.services import org_scope
    ent = db.get(LegalEntity, entity_id) if entity_id else org_scope.default_entity(db)
    if ent is None:
        raise HTTPException(409, "Add the company first (Organisation → companies)")
    if ent.payroll_pack != "india":
        raise HTTPException(409, "Form 138 is for Indian companies")
    return ent


@router.get("/tds-deductor")
def tds_deductor(entity_id: Optional[int] = None, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    from app.services import form138
    ent = _entity(db, entity_id)
    d = form138.deductor_of(ent)
    return {"entity_id": ent.id, **{k: d.get(k) for k in ("tan", "pan", "name", *form138.DEDUCTOR_FIELDS)},
            "missing": form138.missing(d), "states": sorted(form138.STATE_CODES), "types": form138.DEDUCTOR_TYPES,
            "labels": form138.DEDUCTOR_FIELDS}


@router.put("/tds-deductor")
def save_tds_deductor(payload: DeductorIn, request: Request, db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_pay_hr)):
    from sqlalchemy.orm.attributes import flag_modified
    from app.services import form138
    data = payload.model_dump()
    ent = _entity(db, data.pop("entity_id"))
    clean = form138.clean_deductor(data)
    ent.registration = {**(ent.registration or {}), "tds_deductor": clean}
    flag_modified(ent, "registration")
    db.commit()
    log_action(db, "tds_deductor_saved", current_user.id, {"entity_id": ent.id}, request=request,
               resource_type="company", resource_id=ent.id)
    return tds_deductor(ent.id, db, current_user)


@router.get("/form138.txt")
def form138_file(fy_start: int, quarter: int, request: Request, entity_id: Optional[int] = None,
                 note: Optional[str] = None, previous_token: Optional[str] = None, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    """The salary TDS statement (Form 138, earlier 24Q) as the text file Protean's FVU validates (Q1-Q3)."""
    from app.services import form138
    _quarter(fy_start, quarter)
    ent = _entity(db, entity_id)
    checks = svc.cross_checks(db, fy_start, quarter)
    note = (note or "").strip()
    if abs(checks["difference"]) > 0.5 and len(note) < 5:
        raise HTTPException(409, f"TDS deducted ({checks['tds_deducted']:,.2f}) and deposited "
                                 f"({checks['tds_deposited']:,.2f}) differ: enter the missing challans, or say why "
                                 "(note) to make the file anyway")
    seq = int(svc.settings_of(db).get("form138_seq") or 0) + 1
    body, summary = form138.build(db, ent, fy_start, quarter, seq, previous_token)
    svc.save_settings(db, {"form138_seq": seq})
    log_action(db, "form138_file_made", current_user.id, {**summary, "seq": seq, "note": note or None},
               request=request, resource_type="compliance")
    name = f"{(form138.deductor_of(ent)['tan'] or 'TAN')}_Form138_{summary['tax_year']}_Q{quarter}.txt"
    return Response(body.encode("ascii", "ignore"), media_type="text/plain",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/form140.txt")
def form140_file(fy_start: int, quarter: int, request: Request, entity_id: Optional[int] = None,
                 note: Optional[str] = None, previous_token: Optional[str] = None, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    """28 H: the non-salary TDS statement (Form 140, earlier 26Q) for contractors and fees, for Protean's FVU."""
    from app.services import form138, form140, payee_tds
    _quarter(fy_start, quarter)
    ent = _entity(db, entity_id)
    checks = payee_tds.cross_checks(db, fy_start, quarter)
    note = (note or "").strip()
    if abs(checks["difference"]) > 0.5 and len(note) < 5:
        raise HTTPException(409, f"TDS deducted ({checks['tds_deducted']:,.2f}) and deposited "
                                 f"({checks['tds_deposited']:,.2f}) differ: enter the missing challans, or say why "
                                 "(note) to make the file anyway")
    seq = int(svc.settings_of(db).get("form140_seq") or 0) + 1
    body, summary = form140.build(db, ent, fy_start, quarter, seq, previous_token)
    svc.save_settings(db, {"form140_seq": seq})
    log_action(db, "form140_file_made", current_user.id, {**summary, "seq": seq, "note": note or None},
               request=request, resource_type="compliance")
    name = f"{(form138.deductor_of(ent)['tan'] or 'TAN')}_Form140_{summary['tax_year']}_Q{quarter}.txt"
    return Response(body.encode("ascii", "ignore"), media_type="text/plain",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/cross-checks-ns")
def cross_checks_ns(fy_start: int, quarter: int, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_pay_hr)):
    from app.services import payee_tds
    _quarter(fy_start, quarter)
    return payee_tds.cross_checks(db, fy_start, quarter)


@router.get("/pt-summary.xlsx")
def pt_summary(year: int = Query(..., ge=2000, le=2100), month: int = Query(..., ge=1, le=12), db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    if not 1 <= month <= 12:
        raise HTTPException(400, "A month 1-12")
    return Response(svc.pt_summary(db, year, month), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="PT_summary_{year}_{month:02d}.xlsx"'})
