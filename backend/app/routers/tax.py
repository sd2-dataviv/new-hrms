"""
Phase 14 E: India income tax declarations.

The person (India only):
  GET  /tax/me?fy=                      my declaration, the dates, limits, and the year under both regimes
  PUT  /tax/me?fy=                      {regime, items{...}, senior_self, senior_parents, rent{...}, prev_employer{...}}
  POST /tax/me/submit?fy=
  POST /tax/me/proofs?fy=               multipart: item, amount, file
  DELETE /tax/me/proofs/{id}            a proof HR has not checked yet
  GET  /tax/me/statement.pdf?fy=        my yearly tax statement
HR:
  GET  /tax/declarations?fy=            everyone's: regime, declared, accepted, proofs waiting
  GET  /tax/declarations/{id}           one, with its computation
  POST /tax/declarations/{id}/unlock    let them change the regime once after the lock date
  POST /tax/proofs/{id}/review          {status: accepted|rejected, accepted_amount, note}
  GET  /tax/proofs/{id}/file            (also the person's own)
  GET/PUT /tax/settings                 {lock, proof_start, proof_end} as MM-DD
  GET  /tax/rules?fy=                   slabs (new / old) and limits; PUT to change (an advisor confirms)
  GET  /tax/statement/{employee_id}.pdf?fy=
  GET  /tax/24q.csv?fy=&quarter=        salary TDS of the quarter from finalised payslips
  GET  /tax/cleartax-form16.xlsx?fy=&entity_id=   34 H: Form 16 Part B data for ClearTax TDS
"""
import csv
import io
import math
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import ensure_hr_area, get_current_user, require_pay_hr
from app.models.employee import Employee
from app.models.tax import TaxDeclaration, TaxProof
from app.services import excel, income_tax
from app.services import tax_declarations as svc
from app.services.audit_service import log_action
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(prefix="/tax", tags=["Income tax"])


class DeclarationIn(BaseModel):
    regime: Optional[Literal["new", "old"]] = None
    items: Optional[dict] = None
    senior_self: Optional[bool] = None
    senior_parents: Optional[bool] = None
    rent: Optional[dict] = None
    prev_employer: Optional[dict] = None


class ReviewIn(BaseModel):
    status: Literal["accepted", "rejected"]
    accepted_amount: Optional[float] = None
    note: Optional[str] = Field(None, max_length=300)


class SettingsIn(BaseModel):
    lock: Optional[str] = None
    proof_start: Optional[str] = None
    proof_end: Optional[str] = None


class RulesIn(BaseModel):
    new: Optional[dict] = None
    old: Optional[dict] = None
    limits: Optional[dict] = None


def _fy(db: Session, user: Employee, fy: Optional[str]) -> str:
    if fy:
        svc._start(fy)
        return fy
    t = svc.today_for(db, user)
    return income_tax.fy_of(t.year, t.month)


def _india(db: Session, user: Employee) -> None:
    if not svc.applies(db, user):
        raise HTTPException(409, "Income tax declarations are for India only")


@router.get("/me")
def my_declaration(fy: Optional[str] = None, db: Session = Depends(get_db),
                   current_user: Employee = Depends(get_current_user)):
    fy = _fy(db, current_user, fy)
    if not svc.applies(db, current_user):
        return {"fy": fy, "applies": False}
    return svc.declaration_view(db, current_user, fy, svc.get(db, current_user, fy))


@router.put("/me")
def save_my_declaration(payload: DeclarationIn, request: Request, fy: Optional[str] = None,
                        db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    fy = _fy(db, current_user, fy)
    before = svc.get(db, current_user, fy)
    old_regime = before.regime if before else None
    d = svc.save(db, current_user, fy, payload.model_dump(exclude_unset=True))
    if old_regime and old_regime != d.regime:
        log_action(db, "tax_regime_changed", current_user.id, {"fy": fy, "from": old_regime, "to": d.regime},
                   request=request, resource_type="tax_declaration", resource_id=d.id)
    return svc.declaration_view(db, current_user, fy, d)


@router.post("/me/submit")
def submit_mine(request: Request, fy: Optional[str] = None, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    _india(db, current_user)
    fy = _fy(db, current_user, fy)
    d = svc.get(db, current_user, fy, create=True)
    svc.submit(db, d)
    log_action(db, "tax_declaration_submitted", current_user.id, {"fy": fy, "regime": d.regime},
               request=request, resource_type="tax_declaration", resource_id=d.id)
    return svc.declaration_view(db, current_user, fy, d)


@router.post("/me/proofs", status_code=201)
async def add_proof(item: str = Form(...), amount: str = Form(...), file: UploadFile = File(...),
                    fy: Optional[str] = None, db: Session = Depends(get_db),
                    current_user: Employee = Depends(get_current_user)):
    fy = _fy(db, current_user, fy)
    data = await file.read(svc.MAX_FILE + 1)
    p = svc.add_proof(db, current_user, fy, item, amount, file.filename or "proof", data)
    return {"proof": svc.proof_view(p), "declaration": svc.declaration_view(db, current_user, fy, p.declaration)}


def _proof(db: Session, user: Employee, proof_id: int) -> TaxProof:
    p = db.get(TaxProof, proof_id)
    if p is None or p.declaration is None or (user.role != "admin" and p.declaration.employee_id != user.id):
        raise HTTPException(404, "Proof not found")
    ensure_hr_area(user, "pay", subject_id=p.declaration.employee_id)    # Phase 17 C: tax is pay
    return p


@router.delete("/me/proofs/{proof_id}")
def remove_proof(proof_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    p = _proof(db, current_user, proof_id)
    if p.declaration.employee_id != current_user.id:
        raise HTTPException(404, "Proof not found")
    d, fy = p.declaration, p.declaration.fy
    svc.remove_proof(db, p)
    db.refresh(d)
    return svc.declaration_view(db, current_user, fy, d)


@router.get("/proofs/{proof_id}/file")
def proof_file(proof_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    p = _proof(db, current_user, proof_id)
    return filestore.send(svc.proof_path(p), media_type=p.content_type or "application/octet-stream", filename=p.name or "proof")


def _pdf(db: Session, emp: Employee, fy: str) -> Response:
    from app.services import org_scope, tax_statement_pdf
    ent = org_scope.entity_of(db, emp)
    head = org_scope.letterhead(ent)                      # the legal name and address, not the short name
    data = tax_statement_pdf.build(svc.statement(db, emp, fy), head["name"] or "Company", head["address"])
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="tax-statement-{fy}-{emp.employee_code or emp.id}.pdf"'})


@router.get("/me/statement.pdf")
def my_statement(fy: Optional[str] = None, db: Session = Depends(get_db),
                 current_user: Employee = Depends(get_current_user)):
    _india(db, current_user)
    return _pdf(db, current_user, _fy(db, current_user, fy))


# ─────────────────────────────────────────────────────────────── HR

@router.get("/declarations")
def declarations(fy: Optional[str] = None, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    fy = _fy(db, current_user, fy)
    return {"fy": fy, "dates": {k: v.isoformat() for k, v in svc.dates(db, fy).items()}, "rows": svc.hr_list(db, fy)}


def _decl(db: Session, decl_id: int) -> TaxDeclaration:
    d = db.get(TaxDeclaration, decl_id)
    if d is None or d.employee is None:
        raise HTTPException(404, "Declaration not found")
    return d


@router.get("/declarations/{decl_id}")
def declaration(decl_id: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    d = _decl(db, decl_id)
    return svc.declaration_view(db, d.employee, d.fy, d)


@router.post("/declarations/{decl_id}/unlock")
def unlock(decl_id: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    d = _decl(db, decl_id)
    if d.employee_id == current_user.id:
        raise HTTPException(403, "Your own declaration: another pay HR person unlocks it")
    svc.unlock(db, d)
    log_action(db, "tax_regime_unlocked", current_user.id, {"employee_id": d.employee_id, "fy": d.fy},
               request=request, resource_type="tax_declaration", resource_id=d.id)
    return svc.declaration_view(db, d.employee, d.fy, d)


@router.post("/proofs/{proof_id}/review")
def review(proof_id: int, payload: ReviewIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    p = _proof(db, current_user, proof_id)
    svc.review_proof(db, p, current_user, payload.status, payload.accepted_amount, payload.note)
    log_action(db, "tax_proof_reviewed", current_user.id,
               {"employee_id": p.declaration.employee_id, "item": p.item, "status": p.status, "accepted": p.accepted_amount},
               request=request, resource_type="tax_proof", resource_id=p.id)
    d = p.declaration
    return svc.declaration_view(db, d.employee, d.fy, d)


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.settings(db)


@router.put("/settings")
def put_settings(payload: SettingsIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    cur = svc.save_settings(db, payload.model_dump(exclude_none=True))
    log_action(db, "tax_settings_changed", current_user.id, cur, request=request)
    return cur


@router.get("/rules")
def get_rules(fy: Optional[str] = None, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    fy = _fy(db, current_user, fy)
    ys = income_tax.years(db)
    return {"fy": fy, "years": sorted(ys), "new": income_tax.rules_for(db, fy, "new"),
            "old": income_tax.rules_for(db, fy, "old"), "limits": income_tax.limits_for(db, fy),
            "to_confirm": bool(income_tax.rules_for(db, fy).get("to_confirm")), "version": income_tax.rules_version(db)}


def _check_regime(r: dict, field: str) -> dict:
    try:
        slabs = [[float(a), float(b)] for a, b in r["slabs"]]
        out = {"slabs": slabs, "standard_deduction": float(r["standard_deduction"]), "rebate_limit": float(r["rebate_limit"]),
               "rebate_max": float(r["rebate_max"]), "marginal_relief": bool(r.get("marginal_relief")),
               "surcharge": [[float(a), float(b)] for a, b in (r.get("surcharge") or [])], "cess": float(r["cess"])}
    except (KeyError, TypeError, ValueError):
        raise HTTPException(422, [{"loc": ["body", field], "msg": "Slabs, standard deduction, rebate and cess", "type": "value_error"}]) from None
    if not slabs or any(not math.isfinite(a) or not math.isfinite(b) or b < 0 or b > 1 for a, b in slabs) or [a for a, _ in slabs] != sorted(a for a, _ in slabs):
        raise HTTPException(422, [{"loc": ["body", f"{field}.slabs"], "msg": "Rising limits, rates between 0 and 1",
                                   "type": "value_error"}])
    if not 0 <= out["cess"] <= 0.2:
        raise HTTPException(422, [{"loc": ["body", f"{field}.cess"], "msg": "A rate like 0.04", "type": "value_error"}])
    if slabs[-1][0] < income_tax.INF:                    # the top slab taxes all income above
        raise HTTPException(422, [{"loc": ["body", f"{field}.slabs"], "type": "value_error",
                                   "msg": "The last slab is for all income above: leave its limit empty"}])
    for k in ("standard_deduction", "rebate_limit", "rebate_max"):
        if not math.isfinite(out[k]) or not 0 <= out[k] <= 100_000_000:
            raise HTTPException(422, [{"loc": ["body", f"{field}.{k}"], "msg": "From 0 to 10,00,00,000", "type": "value_error"}])
    sur = out["surcharge"]
    if any(not math.isfinite(a) or a <= 0 or not 0 <= b <= 1 for a, b in sur) or [a for a, _ in sur] != sorted(a for a, _ in sur):
        raise HTTPException(422, [{"loc": ["body", f"{field}.surcharge"], "type": "value_error",
                                   "msg": "Rising income limits, rates between 0 and 1"}])
    return out


@router.put("/rules")
def put_rules(payload: RulesIn, request: Request, fy: Optional[str] = None, db: Session = Depends(get_db),
              if_match: Optional[str] = Header(None, alias="If-Match"), current_user: Employee = Depends(require_pay_hr)):
    fy = _fy(db, current_user, fy)
    if isinstance(if_match, str) and if_match.strip('"') != income_tax.rules_version(db):
        from app.core.errors import AppError
        raise AppError(412, "The tax rules were changed by someone else after you opened them. Reload and try again.",
                       code="edit_conflict")
    values = {}
    for k in ("new", "old"):
        v = getattr(payload, k)
        if v is not None:
            values[k] = _check_regime(v, k)
    if payload.limits is not None:
        lim = {}
        for k, v in payload.limits.items():
            if k not in income_tax.LIMITS:
                raise HTTPException(422, [{"loc": ["body", f"limits.{k}"], "msg": "Unknown limit", "type": "value_error"}])
            try:
                lim[k] = float(v)
            except (TypeError, ValueError):
                raise HTTPException(422, [{"loc": ["body", f"limits.{k}"], "msg": "A number", "type": "value_error"}]) from None
            if not math.isfinite(lim[k]) or lim[k] < 0 or lim[k] > 100_000_000:
                raise HTTPException(422, [{"loc": ["body", f"limits.{k}"], "msg": "From 0 to 10,00,00,000", "type": "value_error"}])
        values["limits"] = {**income_tax.limits_for(db, fy), **lim}
    income_tax.save_year(db, fy, values)
    log_action(db, "tax_rules_confirmed", current_user.id, {"fy": fy, "parts": list(values)}, request=request)
    return get_rules(fy, db, current_user)


@router.get("/statement/{employee_id}.pdf")
def statement_pdf(employee_id: int, fy: Optional[str] = None, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_pay_hr)):
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(404, "Employee not found")
    if not svc.applies(db, emp):
        raise HTTPException(409, "Income tax statements are for India only")
    return _pdf(db, emp, _fy(db, current_user, fy))


@router.get("/24q.csv")
def tds_24q(quarter: int, fy: Optional[str] = None, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    fy = _fy(db, current_user, fy)
    rows = svc.quarter_rows(db, fy, quarter)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Employee code", "Name", "PAN", "Month", "Amount paid", "TDS", "Finalised on"])
    for r in rows:
        w.writerow([excel.csv_safe(r["employee_code"]), excel.csv_safe(r["name"]), excel.csv_safe(r["pan"]),   # no formulas
                    r["month"], f"{r['amount_paid']:.2f}", f"{r['tds']:.2f}", r["finalised_on"]])
    w.writerow(["", "TOTAL", "", "", f"{sum(r['amount_paid'] for r in rows):.2f}", f"{sum(r['tds'] for r in rows):.2f}", ""])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="salary-tds-{fy}-Q{quarter}.csv"'})


@router.get("/cleartax-form16.xlsx")
def cleartax_form16(request: Request, fy: Optional[str] = None, entity_id: Optional[int] = None,
                    db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    from app.services import cleartax
    fy = _fy(db, current_user, fy)
    data, info = cleartax.form16_b(db, fy, entity_id)
    if not info["people"]:
        raise HTTPException(409, f"No finalised payslips in {fy} for India")
    log_action(db, "cleartax_form16_downloaded", current_user.id, {"fy": fy, "people": info["people"]},
               request=request, resource_type="compliance")
    return Response(data, media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="ClearTax_Form16_PartB_{fy}.xlsx"'})
