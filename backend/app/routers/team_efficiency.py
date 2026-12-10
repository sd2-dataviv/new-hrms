"""Roadmap 43 D: team efficiency (HR: every team; a manager: their team and the teams under them).

  GET  /team-efficiency?kind=&period=&ref=          every team's measures, the period before, the company average
  GET  /team-efficiency.xlsx                         the same as Excel
  GET  /team-efficiency/people?kind=&key=&period=    one team's people
  GET  /team-efficiency/trend?kind=&key=             6 months of each measure
  GET  /team-efficiency/settings | PUT (HR)          targets per measure, desktop activity on or off
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import custom_role_guard, get_current_user
from app.models.employee import Employee
from app.services import team_efficiency as svc
from app.services.audit_service import log_action
from app.services.excel import XLSX

router = APIRouter(tags=["Team efficiency"])
KIND = Query("department", pattern="^(department|site|line|manager)$")
PERIOD = Query("month", pattern="^(week|month|quarter)$")


def _viewer(request: Request, db: Session, user: Employee) -> None:
    if user.role == "admin":
        if user.hr_access_role_id:
            custom_role_guard(request, user, db)
        return
    if user.role != "manager":
        raise HTTPException(403, "Team efficiency is for HR and managers")


@router.get("/team-efficiency")
def overview(request: Request, kind: str = KIND, period: str = PERIOD, ref: str | None = Query(None, max_length=10),
             db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    _viewer(request, db, user)
    return svc.overview(db, user, kind if user.role == "admin" else "manager", period, ref)


@router.get("/team-efficiency.xlsx")
def download(request: Request, kind: str = KIND, period: str = PERIOD, ref: str | None = Query(None, max_length=10),
             db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    _viewer(request, db, user)
    data = svc.overview(db, user, kind if user.role == "admin" else "manager", period, ref)
    log_action(db, "team_efficiency_exported", user.id, {"kind": data["kind"], "period": data["label"]}, request=request,
               resource_type="report")
    return Response(svc.workbook(data), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="team_efficiency_{data["kind"]}_{data["start"]}.xlsx"'})


@router.get("/team-efficiency/people")
def people(request: Request, key: str = Query(..., max_length=100), kind: str = KIND, period: str = PERIOD,
           ref: str | None = Query(None, max_length=10), db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    _viewer(request, db, user)
    return svc.people(db, user, kind, key, period, ref)


@router.get("/team-efficiency/trend")
def trend(request: Request, key: str = Query(..., max_length=100), kind: str = KIND, db: Session = Depends(get_db),
          user: Employee = Depends(get_current_user)):
    _viewer(request, db, user)
    return svc.trend(db, user, kind, key)


@router.get("/team-efficiency/settings")
def get_settings(request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    _viewer(request, db, user)
    return {**svc.settings(db), "measures": [{"key": k, "label": m[0], "unit": m[1], "group": m[2], "better": m[3]}
                                             for k, m in svc.MEASURES.items()]}


@router.put("/team-efficiency/settings")
def put_settings(body: dict, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    if user.role != "admin":
        raise HTTPException(403, "HR sets the targets")
    _viewer(request, db, user)
    return svc.save_settings(db, user, body, request)
