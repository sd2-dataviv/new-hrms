"""§74 (§66 phase 8): workforce reports from the employment history (HR, Reports area; the HR scope applies).

  GET /api/analytics/workforce/movement?from&to&by=department|site|company&entity_id
  GET /api/analytics/workforce/movement/people?...&row&column      the people behind one number
  GET /api/analytics/workforce/headcount?as_of&by&entity_id
  GET /api/analytics/workforce/people?as_of&entity_id
  GET /api/analytics/workforce/trend?from&to&entity_id                §78: opening, joiners, leavers, closing per month
  GET /api/analytics/workforce/movement.xlsx, /people.xlsx, /trend.xlsx   (the download switch for custom roles)
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.core.permissions import ANALYTICS_ORG_READ
from app.models.employee import Employee
from app.services import workforce_reports as svc
from app.services.audit_service import log_action

router = APIRouter(prefix="/analytics/workforce", tags=["Workforce reports"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_hr = require_permission(ANALYTICS_ORG_READ)


def _seen(db: Session, user: Employee, request: Request, report: str, **params) -> None:
    log_action(db, "workforce_report_viewed", user.id,
               {"report": report, **{k: (v.isoformat() if isinstance(v, date) else v) for k, v in params.items()}},
               request=request, resource_type="workforce_report")


@router.get("/movement")
def movement(request: Request, frm: date = Query(..., alias="from"), to: date = Query(...),
             by: str = "department", entity_id: Optional[int] = None, db: Session = Depends(get_db),
             user: Employee = Depends(_hr)):
    out = svc.movement(db, frm, to, by, entity_id)
    _seen(db, user, request, "movement", frm=frm, to=to, by=by, entity_id=entity_id)
    return out


@router.get("/movement/people")
def movement_people(request: Request, row: str = "", column: str = Query(...),
                    frm: date = Query(..., alias="from"), to: date = Query(...), by: str = "department",
                    entity_id: Optional[int] = None, db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    out = svc.movement_people(db, frm, to, by, entity_id, row, column)
    _seen(db, user, request, "movement_people", frm=frm, to=to, by=by, entity_id=entity_id, row=row, column=column)
    return out


@router.get("/headcount")
def headcount(request: Request, as_of: date = Query(...), by: str = "department", entity_id: Optional[int] = None,
              db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    out = svc.headcount(db, as_of, by, entity_id)
    _seen(db, user, request, "headcount", as_of=as_of, by=by, entity_id=entity_id)
    return out


@router.get("/people")
def people(request: Request, as_of: date = Query(...), entity_id: Optional[int] = None,
           db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    out = svc.people(db, as_of, entity_id)
    _seen(db, user, request, "people", as_of=as_of, entity_id=entity_id)
    return out


@router.get("/trend")
def trend(request: Request, frm: date = Query(..., alias="from"), to: date = Query(...),
          entity_id: Optional[int] = None, db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    out = svc.trend(db, frm, to, entity_id)
    _seen(db, user, request, "trend", frm=frm, to=to, entity_id=entity_id)
    return out


@router.get("/trend.xlsx")
def trend_file(request: Request, frm: date = Query(..., alias="from"), to: date = Query(...),
               entity_id: Optional[int] = None, db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    data = svc.trend_book(db, frm, to, entity_id)
    _seen(db, user, request, "trend.xlsx", frm=frm, to=to, entity_id=entity_id)
    return Response(data, media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="headcount-trend-{frm}-{to}.xlsx"'})


@router.get("/movement.xlsx")
def movement_file(request: Request, frm: date = Query(..., alias="from"), to: date = Query(...),
                  by: str = "department", entity_id: Optional[int] = None, db: Session = Depends(get_db),
                  user: Employee = Depends(_hr)):
    data = svc.movement_book(db, frm, to, by, entity_id)
    _seen(db, user, request, "movement.xlsx", frm=frm, to=to, by=by, entity_id=entity_id)
    return Response(data, media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="staff-movement-{frm}-{to}.xlsx"'})


@router.get("/people.xlsx")
def people_file(request: Request, as_of: date = Query(...), entity_id: Optional[int] = None,
                db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    data = svc.people_book(db, as_of, entity_id)
    _seen(db, user, request, "people.xlsx", as_of=as_of, entity_id=entity_id)
    return Response(data, media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="people-on-{as_of}.xlsx"'})
