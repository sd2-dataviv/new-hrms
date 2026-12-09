"""
Roadmap 26 C: salary TDS certificates (Form 130 from tax year 2026-27; Form 16 before), as TRACES makes them.

Pay HR:
  POST /tax/certificates/upload?tax_year&entity_id     (file: TRACES' zip of PDFs, or one PDF)
  GET  /tax/certificates?tax_year                       matched / unmatched / missing, with our TDS figures
  POST /tax/certificates/{id}/match {employee_id}       POST /tax/certificates/publish {tax_year, ids?}
  POST /tax/certificates/{id}/unpublish {reason}        GET  /tax/certificates/{id}/file
The person (and a leaver, through alumni access):
  GET  /tax/me/certificates                            GET  /tax/me/certificates/{id}/file
"""
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_pay_hr
from app.models.dues import TdsCertificate
from app.models.employee import Employee
from app.services import tds_certificates as svc
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(prefix="/tax", tags=["TDS certificates"])
MAX_UPLOAD = 200 * 1024 * 1024


class MatchIn(BaseModel):
    employee_id: int


class PublishIn(BaseModel):
    tax_year: int = Field(ge=2000, le=2100)
    ids: Optional[list[int]] = None


class ReasonIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=300)


def _cert(db: Session, cid: int) -> TdsCertificate:
    c = db.get(TdsCertificate, cid)
    if c is None or (c.employee_id is not None and c.employee is None):
        raise HTTPException(404, "Certificate not found")
    return c


@router.post("/certificates/upload", status_code=201)
async def upload(request: Request, tax_year: int = Query(ge=2000, le=2100), entity_id: Optional[int] = None, file: UploadFile = File(...),
                 db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    data = await file.read(MAX_UPLOAD + 1)
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "The upload is larger than 200 MB: split the zip")
    return svc.upload(db, current_user, tax_year, file.filename or "", data, entity_id, request)


@router.get("/certificates")
def listing(tax_year: int = Query(ge=2000, le=2100), db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.listing(db, tax_year)


@router.post("/certificates/{cid}/match")
def match(cid: int, payload: MatchIn, request: Request, db: Session = Depends(get_db),
          current_user: Employee = Depends(require_pay_hr)):
    return svc.match(db, current_user, _cert(db, cid), payload.employee_id, request)


@router.post("/certificates/publish")
def publish(payload: PublishIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    return svc.publish(db, current_user, payload.tax_year, payload.ids, request)


@router.post("/certificates/{cid}/unpublish")
def unpublish(cid: int, payload: ReasonIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_pay_hr)):
    return svc.unpublish(db, current_user, _cert(db, cid), payload.reason, request)


@router.get("/certificates/{cid}/file")
def hr_file(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    c = _cert(db, cid)
    return filestore.send(svc.open_file(db, current_user, c, request), media_type="application/pdf", filename=c.file_name)


@router.get("/me/certificates")
def mine(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.mine(db, current_user)


@router.get("/me/certificates/{cid}/file")
def my_file(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    c = db.get(TdsCertificate, cid)
    if c is None:
        raise HTTPException(404, "Certificate not found")
    path = svc.open_file(db, current_user, c, request)
    return filestore.send(path, media_type="application/pdf",
                        filename=f"Form{c.form}_{svc.label(c.tax_year)}.pdf")
