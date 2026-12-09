"""
Company holiday calendar.

  GET    /holidays?year=YYYY   holidays in a year (any signed-in user)
  POST   /holidays             add one (HR Head)
  DELETE /holidays/{id}        remove one (HR Head)

A holiday applies to one office (location_id) or to every office (null).
Attendance status reads this table on every view, so adding or removing a
holiday changes that day's status for everyone it covers immediately.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.employee import Employee
from app.models.holiday import Holiday
from app.models.location import Location
from app.models.timesheet import TimesheetSignoff
from app.schemas.employee import check_person_name
from app.services import org_scope, timesheet_service
from app.services.audit_service import log_action

router = APIRouter(prefix="/holidays", tags=["Holidays"])


class HolidayIn(BaseModel):
    date: date
    name: str = Field(min_length=1, max_length=100)
    location_id: int | None = None   # None = all offices

    @field_validator("date")
    @classmethod
    def _bounds(cls, v):
        if not (timesheet_service.MIN_DAY <= v <= timesheet_service.MAX_DAY):
            raise ValueError(timesheet_service.DAY_RANGE_TEXT)
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return check_person_name(v)


def _ensure_may_change(db: Session, location_id: int | None) -> None:
    """All-offices holidays are Group HR's; a scoped HR Head changes their own sites' only."""
    scope = org_scope.current(db)
    if scope is None:
        return
    if location_id is None:
        raise HTTPException(403, "Only Group HR can change an all-offices holiday")
    if location_id not in scope.location_ids:
        raise HTTPException(403, "That site is outside the ones you manage")


def _ensure_month_open(db: Session, day: date, loc: Location | None) -> None:
    """A holiday re-judges its day, so a signed-off month is left alone."""
    q = (db.query(TimesheetSignoff.id).join(Employee, Employee.id == TimesheetSignoff.employee_id)
         .filter(TimesheetSignoff.year == day.year, TimesheetSignoff.month == day.month))
    if loc is not None:
        here = Employee.location_id == loc.id
        q = q.filter(or_(here, Employee.location_id.is_(None)) if loc.is_default else here)
    if q.first() is not None:
        raise HTTPException(409, f"{day:%B %Y} is signed off. Reopen it on Timesheets before changing its holidays.")


def _serialise(h: Holiday) -> dict:
    return {
        "id": h.id,
        "date": h.date.isoformat(),
        "name": h.name,
        "location_id": h.location_id,
        "location": h.location.name if h.location else None,   # None = all offices
    }


@router.get("")
def list_holidays(
    year: int = Query(..., ge=2000, le=2100),
    db: Session = Depends(get_db),
    _: Employee = Depends(get_current_user),
):
    rows = (
        db.query(Holiday)
        .options(joinedload(Holiday.location))
        .filter(Holiday.date >= date(year, 1, 1), Holiday.date <= date(year, 12, 31))
        .order_by(Holiday.date)
        .all()
    )
    return [_serialise(h) for h in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_holiday(payload: HolidayIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    loc = None
    if payload.location_id is not None:
        loc = db.query(Location).filter(Location.id == payload.location_id).first()
        if not loc or not loc.is_active:
            raise HTTPException(status_code=400, detail="Location not found or inactive")
    _ensure_may_change(db, payload.location_id)
    # an all-offices row covers every site, so it clashes with any row that day (and the other way round)
    clash = db.query(Holiday).filter(Holiday.date == payload.date)
    if payload.location_id is not None:
        clash = clash.filter(or_(Holiday.location_id.is_(None), Holiday.location_id == payload.location_id))
    clash = clash.first()
    if clash:
        where = clash.location.name if clash.location else "all offices"
        raise HTTPException(422, [{"loc": ["body", "date"], "type": "value_error",
                                   "msg": f"{payload.date:%d %b %Y} is already a holiday ({clash.name}, {where})"}])
    _ensure_month_open(db, payload.date, loc)

    h = Holiday(date=payload.date, name=payload.name, location_id=payload.location_id)
    db.add(h)
    db.commit()
    db.refresh(h)
    log_action(db, "holiday_created", current_user.id,
               {"date": h.date.isoformat(), "name": h.name, "location_id": h.location_id},
               request=request, resource_type="holiday", resource_id=h.id)
    return _serialise(h)


@router.delete("/{holiday_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_holiday(holiday_id: int, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    h = db.query(Holiday).filter(Holiday.id == holiday_id).first()
    if not h:
        raise HTTPException(status_code=404, detail="Holiday not found")
    _ensure_may_change(db, h.location_id)
    _ensure_month_open(db, h.date, h.location)
    details = {"date": h.date.isoformat(), "name": h.name, "location_id": h.location_id}
    db.delete(h)
    db.commit()
    log_action(db, "holiday_deleted", current_user.id, details,
               request=request, resource_type="holiday", resource_id=holiday_id)
