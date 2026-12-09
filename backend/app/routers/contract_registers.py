"""Roadmap 36 D: contract labour registers and returns, for HR (the compliance area).

  GET  /contract-labour/registers?location_id&year&month&agency_id      the site's pack, wage sources and workers
  PUT  /contract-labour/registers/sites/{id}  {pack}  (If-Match)          HR's pack for the site (null = the default)
  GET  /contract-labour/registers/slips.pdf?location_id&year&month&agency_id&employee_id&lang    wage slips
  GET  /contract-labour/registers/{register}.xlsx|.pdf?location_id&year&month&agency_id         one register
  GET  /contract-labour/registers/returns/half-yearly.xlsx|.pdf?location_id&agency_id&year&half  the contractor's
  GET  /contract-labour/registers/returns/annual.xlsx|.pdf?location_id&year                      the principal employer's
"""
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.models.employee import Employee
from app.services import contract_registers as svc
from app.services.audit_service import log_action

router = APIRouter(prefix="/contract-labour/registers", tags=["Contract labour"])

MAX_ID = 2_147_483_647
Register = Literal["contractors", "workers", "muster", "wages", "deductions", "fines", "advances", "overtime"]
Fmt = Literal["xlsx", "pdf"]


def _file(data: bytes, name: str, fmt: str) -> Response:
    kind = svc.XLSX if fmt == "xlsx" else "application/pdf"
    return Response(content=data, media_type=kind,
                    headers={"Content-Disposition": f'attachment; filename="{name}.{fmt}"', "Cache-Control": "no-store"})


def _log(db, user, request, what: str, fmt: str, **ids):
    log_action(db, "contract_register_downloaded", user.id, {"register": what, "format": fmt, **ids}, request=request,
               resource_type="location", resource_id=ids.get("location_id"))


@router.get("")
def preview(location_id: int = Query(..., ge=1, le=MAX_ID), year: int = Query(..., ge=2020, le=2100),
            month: int = Query(..., ge=1, le=12), agency_id: Optional[int] = Query(None, ge=1, le=MAX_ID),
            db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    y, m = svc.period(year, month)
    loc = svc.site(db, location_id)
    return svc.preview(db, loc, y, m, svc.agency(db, agency_id))


@router.put("/sites/{site_id}")
def set_pack(body: dict[str, Any], request: Request, site_id: int = Path(..., ge=1, le=MAX_ID),
             if_match: Optional[str] = Header(None, alias="If-Match"), db: Session = Depends(get_db),
             user: Employee = Depends(require_admin)):
    loc = svc.site(db, site_id)
    before = loc.register_pack
    svc.set_pack(db, loc, body.get("pack"), if_match)
    log_action(db, "contract_register_pack_changed", user.id, {"id": loc.id, "from": before, "to": loc.register_pack},
               request=request, resource_type="location", resource_id=loc.id)
    return svc.site_pack(loc)


@router.get("/slips.pdf")
def slips(request: Request, location_id: int = Query(..., ge=1, le=MAX_ID), year: int = Query(..., ge=2020, le=2100),
          month: int = Query(..., ge=1, le=12), agency_id: Optional[int] = Query(None, ge=1, le=MAX_ID),
          employee_id: Optional[int] = Query(None, ge=1, le=MAX_ID), lang: Literal["en", "hi"] = "en",
          db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    y, m = svc.period(year, month)
    loc = svc.site(db, location_id)
    data, n = svc.slips_pdf(db, loc, y, m, svc.agency(db, agency_id), employee_id, lang)
    _log(db, user, request, "slips", "pdf", location_id=loc.id, year=y, month=m, agency_id=agency_id,
         employee_id=employee_id, slips=n)
    who = f"_{employee_id}" if employee_id else ""
    return _file(data, f"wage_slips_{svc._slug(loc.name)}_{y}-{m:02d}{who}", "pdf")


@router.get("/returns/half-yearly.{fmt}")
def half_yearly(request: Request, fmt: Fmt, location_id: int = Query(..., ge=1, le=MAX_ID),
                agency_id: int = Query(..., ge=1, le=MAX_ID), year: int = Query(..., ge=2020, le=2100),
                half: int = Query(..., ge=1, le=2), db: Session = Depends(get_db),
                user: Employee = Depends(require_admin)):
    loc = svc.site(db, location_id)
    doc = svc.half_yearly(db, loc, svc.agency(db, agency_id), year, half)
    _log(db, user, request, "half_yearly", fmt, location_id=loc.id, agency_id=agency_id, year=year, half=half)
    return _file(svc.return_xlsx(doc) if fmt == "xlsx" else svc.return_pdf(doc), doc["name"], fmt)


@router.get("/returns/annual.{fmt}")
def annual(request: Request, fmt: Fmt, location_id: int = Query(..., ge=1, le=MAX_ID),
           year: int = Query(..., ge=2020, le=2100), db: Session = Depends(get_db),
           user: Employee = Depends(require_admin)):
    loc = svc.site(db, location_id)
    doc = svc.annual(db, loc, year)
    _log(db, user, request, "annual", fmt, location_id=loc.id, year=year)
    return _file(svc.return_xlsx(doc) if fmt == "xlsx" else svc.return_pdf(doc), doc["name"], fmt)


@router.get("/{register}.{fmt}")
def download(request: Request, register: Register, fmt: Fmt, location_id: int = Query(..., ge=1, le=MAX_ID),
             year: int = Query(..., ge=2020, le=2100), month: int = Query(..., ge=1, le=12),
             agency_id: Optional[int] = Query(None, ge=1, le=MAX_ID), db: Session = Depends(get_db),
             user: Employee = Depends(require_admin)):
    y, m = svc.period(year, month)
    loc = svc.site(db, location_id)
    doc = svc.register(db, loc, register, y, m, svc.agency(db, agency_id))
    _log(db, user, request, register, fmt, location_id=loc.id, year=y, month=m, agency_id=agency_id)
    return _file(svc.to_xlsx(doc) if fmt == "xlsx" else svc.to_pdf(doc), doc["name"], fmt)
