"""Roadmap 36 C: the principal employer's monthly wage check of each contractor, for HR (the compliance area).

  GET  /contract-labour/wages?year&month                     contractors x sites that month: check, challans, ECR, ESI
  GET  /contract-labour/wages/check?agency_id&location_id&year&month   one check: findings, ECR / ESI match, proof
  POST /contract-labour/wages/run                            the wage sheet from our attendance (If-Match to re-run)
  GET  /contract-labour/wages/template.xlsx;  POST /contract-labour/wages/upload   the contractor's sheet (Excel)
  POST /contract-labour/wages/statutory                      the month's ECR (text) or ESI list (Excel)
  PUT  /contract-labour/wages/{id}                           the day wages were paid (If-Match)
  POST /contract-labour/wages/{id}/proof;  GET .../proof     the bank file or signed wage register
  POST /contract-labour/wages/{id}/certify                   HR's representative certifies "wages paid" (signed)
"""
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Path, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.core.params import Month, Year
from app.models.employee import Employee
from app.services import contract_wages as svc
from app.services.audit_service import log_action

router = APIRouter(prefix="/contract-labour/wages", tags=["Contract labour"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_ID = 2_147_483_647
IdPath = Annotated[int, Path(ge=1, le=MAX_ID)]
IdQuery = Annotated[int, Query(ge=1, le=MAX_ID)]


async def _read(file: UploadFile, limit: int, what: str) -> bytes:
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(400, f"The {what} must be under {limit // (1024 * 1024)} MB")
    return data


def _audit(db, user, action, c, request, **extra):
    log_action(db, action, user.id, {"agency_id": c.agency_id, "location_id": getattr(c, "location_id", None),
                                     "year": c.year, "month": c.month, **extra},
               request=request, resource_type="contract_wage_check", resource_id=c.id)


@router.get("")
def overview(year: Year, month: Month, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.month_overview(db, year, month)


@router.get("/check")
def one(agency_id: IdQuery, location_id: IdQuery, year: Year, month: Month, db: Session = Depends(get_db),
        _: Employee = Depends(require_admin)):
    y, m = svc.month_of(year, month)
    return svc.detail(db, svc.agency_of(db, agency_id), svc.site_of(db, location_id), y, m)


@router.post("/run")
def run(body: dict[str, Any], request: Request, if_match: Optional[str] = Header(None, alias="If-Match"),
        db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    a, loc = svc.agency_of(db, body.get("agency_id")), svc.site_of(db, body.get("location_id"))
    y, m = svc.month_of(body.get("year"), body.get("month"))
    c = svc.run_from_attendance(db, user, a, loc, y, m, if_match)
    _audit(db, user, "contract_wages_run", c, request, workers=len(c.rows or []),
           with_findings=(c.summary or {}).get("with_findings"))
    return svc.detail(db, a, loc, y, m)


@router.get("/template.xlsx")
def template(_: Employee = Depends(require_admin)):
    return Response(svc.template(), media_type=XLSX,
                    headers={"Content-Disposition": 'attachment; filename="contractor_wage_sheet.xlsx"'})


@router.post("/upload")
async def upload(request: Request, agency_id: str = Form(...), location_id: str = Form(...), year: str = Form(...),
                 month: str = Form(...), file: UploadFile = File(...),
                 if_match: Optional[str] = Header(None, alias="If-Match"), db: Session = Depends(get_db),
                 user: Employee = Depends(require_admin)):
    a, loc = svc.agency_of(db, agency_id), svc.site_of(db, location_id)
    y, m = svc.month_of(year, month)
    data = await _read(file, svc.SHEET_MAX, "sheet")
    out = svc.upload_sheet(db, user, a, loc, y, m, file.filename or "", data, if_match)
    if out["check"] is not None:
        _audit(db, user, "contract_wages_uploaded", out["check"], request, saved=out["saved"], errors=len(out["errors"]))
    return {"saved": out["saved"], "errors": out["errors"],
            "detail": svc.detail(db, a, loc, y, m) if out["check"] is not None else None}


@router.post("/statutory", status_code=201)
async def statutory(request: Request, agency_id: str = Form(...), year: str = Form(...), month: str = Form(...),
                    kind: str = Form(...), file: UploadFile = File(...), db: Session = Depends(get_db),
                    user: Employee = Depends(require_admin)):
    a = svc.agency_of(db, agency_id)
    y, m = svc.month_of(year, month)
    data = await _read(file, svc.SHEET_MAX, "file")
    f = svc.upload_statutory(db, user, a, y, m, kind, file.filename or "", data)
    log_action(db, "contract_statutory_uploaded", user.id, {"agency_id": a.id, "year": y, "month": m, "kind": f.kind,
                                                            "rows": len(f.rows or []), "errors": len(f.errors or [])},
               request=request, resource_type="contract_statutory_file", resource_id=f.id)
    return svc.statutory_view(f)


@router.put("/{check_id}")
def save(body: dict[str, Any], request: Request, check_id: IdPath, if_match: Optional[str] = Header(None, alias="If-Match"),
         db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    c = svc.check_or_404(db, check_id)
    if "paid_on" not in body:
        raise HTTPException(422, [{"loc": ["body", "paid_on"], "type": "value_error", "msg": "The day wages were paid"}])
    svc.set_paid_on(db, c, body.get("paid_on"), if_match)
    _audit(db, user, "contract_wages_paid_on", c, request, paid_on=c.paid_on.isoformat() if c.paid_on else None)
    return svc.check_view(db, c)


@router.post("/{check_id}/proof")
async def proof(request: Request, check_id: IdPath, kind: str = Form(...), file: UploadFile = File(...),
                if_match: Optional[str] = Header(None, alias="If-Match"), db: Session = Depends(get_db),
                user: Employee = Depends(require_admin)):
    c = svc.check_or_404(db, check_id)
    data = await _read(file, svc.PROOF_MAX, "file")
    svc.upload_proof(db, user, c, kind, file.filename or "", data, if_match)
    _audit(db, user, "contract_wages_proof", c, request, kind=c.proof_kind, file=c.proof_name)
    return svc.check_view(db, c)


@router.get("/{check_id}/proof")
def proof_file(check_id: IdPath, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    import os

    from app.services import filestore
    c = svc.check_or_404(db, check_id)
    if not c.proof_path or not os.path.exists(c.proof_path):
        raise HTTPException(404, "No proof uploaded")
    return filestore.send(c.proof_path, filename=c.proof_name or os.path.basename(c.proof_path))


@router.post("/{check_id}/certify")
def certify(body: dict[str, Any], request: Request, check_id: IdPath,
            if_match: Optional[str] = Header(None, alias="If-Match"), db: Session = Depends(get_db),
            user: Employee = Depends(require_admin)):
    c = svc.check_or_404(db, check_id)
    svc.certify(db, user, c, body, if_match)
    _audit(db, user, "contract_wages_certified", c, request, name=c.certified_name, designation=c.certified_role,
           paid_on=c.paid_on.isoformat() if c.paid_on else None)
    return svc.check_view(db, c)
