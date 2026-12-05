"""Roadmap 28 Q: salary benchmarking (pay HR, who can see pay)."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_pay_hr
from app.models.benchmark import MarketMap, MarketRate, MarketSource, RegionMap
from app.models.employee import Employee
from app.services import benchmarks as svc
from app.services import field_security
from app.services.audit_service import log_action

router = APIRouter(prefix="/benchmarks", tags=["benchmarks"])
MAX_FILE = 5 * 1024 * 1024


def pay_viewer(current_user: Employee = Depends(require_pay_hr)) -> Employee:
    if not field_security.can_see(None, current_user, "monthly_salary"):
        raise HTTPException(403, "Your HR role can't see pay")
    return current_user


class SettingsIn(BaseModel):
    ageing_pct: Optional[float] = None
    min_group: Optional[int] = None
    revision_market_guideline: Optional[bool] = None


class MapItem(BaseModel):
    job_key: str
    designation: Optional[str] = None
    designations: Optional[list[str]] = Field(None, max_length=30)    # one survey job, several of ours
    grade_id: Optional[int] = None


class RegionItem(BaseModel):
    region: str
    location_ids: list[int]


class SourceIn(BaseModel):
    is_active: Optional[bool] = None
    ageing_pct: Optional[float] = None


class OfferIn(BaseModel):
    designation: Optional[str] = None
    location_id: Optional[int] = None
    grade_id: Optional[int] = None
    monthly: Optional[float] = None
    ctc_year: Optional[float] = None


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    return svc.settings_of(db)


@router.put("/settings")
def put_settings(body: SettingsIn, db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    return svc.save_settings(db, body.model_dump())


@router.get("/sources")
def sources(db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    out = []
    for s in db.query(MarketSource).order_by(MarketSource.as_of.desc(), MarketSource.id.desc()):
        out.append({"id": s.id, "name": s.name, "as_of": s.as_of.isoformat(), "currency": s.currency,
                    "basis": s.basis, "ageing_pct": s.ageing_pct, "file_name": s.file_name, "is_active": s.is_active,
                    "uploaded_at": s.uploaded_at.isoformat() if s.uploaded_at else None,
                    "rows": db.query(MarketRate).filter(MarketRate.source_id == s.id).count()})
    return out


@router.post("/sources")
async def upload(request: Request, file: UploadFile = File(...), name: str = Form(...), as_of: date = Form(...),
                 currency: str = Form("INR"), basis: str = Form("monthly"), ageing_pct: Optional[float] = Form(None),
                 db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    data = await file.read()
    if len(data) > MAX_FILE:
        raise HTTPException(413, "The file is over 5 MB")
    out = svc.upload(db, user, file.filename or "", data, name, as_of, currency, basis, ageing_pct)
    log_action(db, "market_source_uploaded", user.id, {"source_id": out["source_id"], "rows": out["rows"]},
               request=request, resource_type="market_source", resource_id=out["source_id"])
    return out


@router.patch("/sources/{sid}")
def update_source(sid: int, body: SourceIn, db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    s = db.get(MarketSource, sid)
    if s is None:
        raise HTTPException(404, "No such source")
    if body.is_active is not None:
        s.is_active = body.is_active
    if body.ageing_pct is not None:
        if not 0 <= body.ageing_pct <= 50:
            raise HTTPException(422, "0 to 50 % a year")
        s.ageing_pct = body.ageing_pct
    db.commit()
    return {"ok": True}


@router.delete("/sources/{sid}")
def delete_source(sid: int, request: Request, db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    s = db.get(MarketSource, sid)
    if s is None:
        raise HTTPException(404, "No such source")
    db.query(MarketRate).filter(MarketRate.source_id == sid).delete()
    db.delete(s)
    db.commit()
    log_action(db, "market_source_deleted", user.id, {"source_id": sid}, request=request,
               resource_type="market_source", resource_id=sid)
    return {"ok": True}


@router.get("/sources/{sid}/rates")
def rates(sid: int, db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    return [{"job_key": r.job_key, "job_code": r.job_code, "job_title": r.job_title, "level": r.level,
             "region": r.region, "p10": r.p10, "p25": r.p25, "p50": r.p50, "p75": r.p75, "p90": r.p90}
            for r in db.query(MarketRate).filter(MarketRate.source_id == sid).order_by(MarketRate.job_title)]


@router.get("/maps")
def maps(db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    """Every survey job (all sources) with its map, if any; our designations to pick from."""
    mapped: dict[str, list] = {}
    for m in db.query(MarketMap).order_by(MarketMap.id):
        mapped.setdefault(m.job_key, []).append(m)
    jobs, seen = [], set()
    for r in db.query(MarketRate).order_by(MarketRate.job_title):
        if r.job_key in seen:
            continue
        seen.add(r.job_key)
        ms = mapped.get(r.job_key) or []
        jobs.append({"job_key": r.job_key, "job_title": r.job_title, "job_code": r.job_code,
                     "designation": ms[0].designation if ms else None, "designations": [m.designation for m in ms],
                     "grade_id": ms[0].grade_id if ms else None})
    ours = sorted({d for (d,) in db.query(Employee.designation).filter(Employee.designation.isnot(None)).distinct()})
    regions = sorted({r.region for r in db.query(MarketRate.region).filter(MarketRate.region.isnot(None)).distinct()})
    region_maps = [{"region": r.region, "location_ids": r.location_ids or []} for r in db.query(RegionMap)]
    return {"jobs": jobs, "designations": ours, "regions": regions, "region_maps": region_maps}


@router.put("/maps")
def put_maps(items: list[MapItem], db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    return {"saved": svc.save_maps(db, user, [i.model_dump() for i in items])}


@router.put("/regions")
def put_regions(items: list[RegionItem], db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    return {"saved": svc.save_regions(db, [i.model_dump() for i in items])}


@router.get("/roles")
def roles(by: str = "site", entity_id: Optional[int] = None, db: Session = Depends(get_db),
          user: Employee = Depends(pay_viewer)):
    if by not in ("site", "grade"):
        raise HTTPException(422, "by: site or grade")
    return svc.roles(db, entity_id, by)


@router.get("/people")
def people(designation: str, location_id: Optional[int] = None, grade_id: Optional[int] = None,
           db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    return svc.people(db, designation, location_id, grade_id)


@router.get("/sites")
def sites(designation: str, db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    return svc.sites(db, designation)


@router.get("/attrition")
def attrition(months: int = 12, db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    return svc.attrition(db, max(1, min(months, 36)))


@router.get("/equity")
def equity(by: str = "role", db: Session = Depends(get_db), user: Employee = Depends(pay_viewer)):
    if by not in ("role", "site", "employment_type"):
        raise HTTPException(422, "by: role, site or employment_type")
    return svc.equity(db, by)


@router.post("/offer-check")
def offer_check(body: OfferIn, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    """For offers and the CTC calculator; anyone who can see pay (pay HR, payroll)."""
    if not field_security.can_see(db, user, "monthly_salary"):
        raise HTTPException(403, "Your role can't see pay")
    return svc.offer_check(db, body.designation, body.location_id, body.monthly, body.ctc_year, body.grade_id)


@router.get("/export")
def export(request: Request, by: str = "site", entity_id: Optional[int] = None, db: Session = Depends(get_db),
           user: Employee = Depends(pay_viewer)):
    from app.services import excel
    data = svc.roles_xlsx(db, entity_id, by if by in ("site", "grade") else "site")
    log_action(db, "benchmarks_exported", user.id, {"by": by, "entity_id": entity_id}, request=request,
               resource_type="benchmarks")
    return Response(data, media_type=excel.XLSX,
                    headers={"Content-Disposition": 'attachment; filename="salary_benchmarks.xlsx"'})
