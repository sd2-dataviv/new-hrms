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
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.employee import Employee
from app.models.holiday import Holiday
from app.models.location import Location
from app.services.audit_service import log_action

router = APIRouter(prefix="/holidays", tags=["Holidays"])


class HolidayIn(BaseModel):
    date: date
    name: str = Field(min_length=1, max_length=100)
    location_id: int | None = None   # None = all offices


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
    if payload.location_id is not None:
        loc = db.query(Location).filter(Location.id == payload.location_id).first()
        if not loc or not loc.is_active:
            raise HTTPException(status_code=400, detail="Location not found or inactive")
    clash = db.query(Holiday).filter(Holiday.date == payload.date)
    clash = clash.filter(Holiday.location_id.is_(None) if payload.location_id is None
                         else Holiday.location_id == payload.location_id).first()
    if clash:
        raise HTTPException(status_code=400, detail=f"{payload.date} is already a holiday ({clash.name})")

    h = Holiday(date=payload.date, name=payload.name.strip(), location_id=payload.location_id)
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
    details = {"date": h.date.isoformat(), "name": h.name, "location_id": h.location_id}
    db.delete(h)
    db.commit()
    log_action(db, "holiday_deleted", current_user.id, details,
               request=request, resource_type="holiday", resource_id=holiday_id)
