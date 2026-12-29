"""
Company holiday calendar.

  GET    /holidays?year=YYYY   holidays in a year (any signed-in user)
  POST   /holidays             add one (HR Head)
  POST   /holidays/copy        copy a year's holidays to another year, same day and month (HR Head)
  POST   /holidays/load-country  a year's public holidays of the site's country (Jamaica, §79) (HR Head)
  DELETE /holidays/{id}        remove one (HR Head); waiting leave over it is counted again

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


# 42: days that fall on the same date every year (a name with this word, on this day and month)
SAME_DATE = (("republic day", 1, 26), ("independence day", 8, 15), ("gandhi jayanti", 10, 2), ("christmas", 12, 25),
             ("new year's day", 1, 1), ("new year day", 1, 1), ("may day", 5, 1), ("labour day", 5, 1),
             ("maharashtra day", 5, 1), ("gujarat day", 5, 1), ("kannada rajyotsava", 11, 1), ("kerala piravi", 11, 1),
             ("telangana formation", 6, 2), ("ambedkar jayanti", 4, 14), ("shivaji maharaj jayanti", 2, 19),
             ("national day", 12, 2), ("national day holiday", 12, 3), ("eid al etihad", 12, 2),
             ("commemoration day", 12, 1), ("commemoration day", 11, 30))


def _same_every_year(h: Holiday, earlier: list[Holiday]) -> bool:
    """A known same-date day, or the same name at the same site on the same day and month in an earlier year."""
    name = (h.name or "").lower()
    if any(k in name and (h.date.month, h.date.day) == (m, d) for k, m, d in SAME_DATE):
        return True
    past = [o for o in earlier if (o.name or "").lower() == name and o.location_id == h.location_id]
    return bool(past) and all((o.date.month, o.date.day) == (h.date.month, h.date.day) for o in past)


class CopyIn(BaseModel):
    from_year: int = Field(ge=2000, le=2100)
    to_year: int = Field(ge=2000, le=2100)
    location_id: int | None = None   # None = every holiday HR may change


class LoadCountryIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    location_id: int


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
    from app.services import leave_recount
    leave = leave_recount.recount(db, h.date, h.date, h.location_id, current_user.id)
    return {**_serialise(h), "leave": leave}


@router.post("/copy", status_code=status.HTTP_201_CREATED)
def copy_year(payload: CopyIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_admin)):
    """42: same-date holidays are copied; festivals whose date moves come back in `to_set` for HR to date."""
    if payload.from_year == payload.to_year:
        raise HTTPException(422, [{"loc": ["body", "to_year"], "type": "value_error", "msg": "Choose another year"}])
    scope = org_scope.current(db)
    q = db.query(Holiday).filter(Holiday.date >= date(payload.from_year, 1, 1),
                                 Holiday.date <= date(payload.from_year, 12, 31))
    if payload.location_id is not None:
        q = q.filter(Holiday.location_id == payload.location_id)
    have = db.query(Holiday).filter(Holiday.date >= date(payload.to_year, 1, 1),
                                    Holiday.date <= date(payload.to_year, 12, 31)).all()
    earlier = db.query(Holiday).filter(Holiday.date < date(payload.from_year, 1, 1)).all()
    made, skipped, to_set = [], [], []
    for h in q.order_by(Holiday.date).all():
        if scope is not None and (h.location_id is None or h.location_id not in scope.location_ids):
            continue
        if not _same_every_year(h, earlier):
            if not any((o.name or "").lower() == (h.name or "").lower() and o.location_id == h.location_id
                       for o in have):                       # dated already for that year
                to_set.append({"name": h.name, "location_id": h.location_id,
                               "location": h.location.name if h.location else None, "last_date": h.date.isoformat()})
            continue
        try:
            day = h.date.replace(year=payload.to_year)
        except ValueError:                                   # 29 Feb
            skipped.append({"name": h.name, "date": h.date.isoformat(), "why": "No 29 Feb that year"})
            continue
        if any(o.date == day and (o.location_id is None or h.location_id is None or o.location_id == h.location_id)
               for o in have + made):
            skipped.append({"name": h.name, "date": day.isoformat(), "why": "Already a holiday"})
            continue
        n = Holiday(date=day, name=h.name, location_id=h.location_id)
        db.add(n)
        made.append(n)
    if not made and not skipped and not to_set:
        raise HTTPException(404, f"No holidays in {payload.from_year} to copy")
    db.commit()
    log_action(db, "holidays_copied", current_user.id,
               {"from_year": payload.from_year, "to_year": payload.to_year, "location_id": payload.location_id,
                "copied": len(made), "skipped": len(skipped), "to_set": len(to_set)},
               request=request, resource_type="holiday", resource_id=None)
    from app.services import leave_recount
    leave = leave_recount.recount(db, date(payload.to_year, 1, 1), date(payload.to_year, 12, 31),
                                  payload.location_id, current_user.id) if made else None
    return {"copied": len(made), "skipped": skipped, "to_set": to_set, "leave": leave}


@router.post("/load-country", status_code=status.HTTP_201_CREATED)
def load_country(payload: LoadCountryIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    """§79: the site's country's public holidays for a year, once (a day that is already a holiday is skipped)."""
    from app.services import india_compliance, jamaica_payroll
    loc = db.query(Location).filter(Location.id == payload.location_id).first()
    if not loc or not loc.is_active:
        raise HTTPException(status_code=400, detail="Location not found or inactive")
    ent = org_scope.entity_of_location(db, loc)
    if not jamaica_payroll.is_jamaica(ent):
        raise HTTPException(409, "Public holidays can be loaded for a Jamaican company's sites only")
    _ensure_may_change(db, loc.id)
    rules = india_compliance.rules_of(ent)
    have = db.query(Holiday).filter(Holiday.date >= date(payload.year, 1, 1), Holiday.date <= date(payload.year, 12, 31),
                                    or_(Holiday.location_id.is_(None), Holiday.location_id == loc.id)).all()
    taken = {h.date for h in have}
    made, skipped = [], []
    for day, name in jamaica_payroll.holidays(payload.year, bool(rules.get("holiday_sunday_to_monday", True))):
        if day in taken:
            skipped.append({"date": day.isoformat(), "name": name})
            continue
        try:
            _ensure_month_open(db, day, loc)
        except HTTPException:
            skipped.append({"date": day.isoformat(), "name": name, "why": "Month signed off"})
            continue
        h = Holiday(date=day, name=name, location_id=loc.id)
        db.add(h)
        made.append(h)
    db.commit()
    log_action(db, "holidays_loaded", current_user.id,
               {"year": payload.year, "location_id": loc.id, "country": ent.country, "added": len(made),
                "skipped": len(skipped)}, request=request, resource_type="holiday", resource_id=None)
    from app.services import leave_recount
    leave = leave_recount.recount(db, date(payload.year, 1, 1), date(payload.year, 12, 31), loc.id,
                                  current_user.id) if made else None
    return {"added": len(made), "skipped": len(skipped),
            "holidays": [{"date": h.date.isoformat(), "name": h.name} for h in sorted(made, key=lambda x: x.date)],
            "skipped_days": skipped, "leave": leave}


@router.delete("/{holiday_id}")
def delete_holiday(holiday_id: int, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    h = db.query(Holiday).filter(Holiday.id == holiday_id).first()
    if not h:
        raise HTTPException(status_code=404, detail="Holiday not found")
    _ensure_may_change(db, h.location_id)
    _ensure_month_open(db, h.date, h.location)
    details = {"date": h.date.isoformat(), "name": h.name, "location_id": h.location_id}
    day, site = h.date, h.location_id
    db.delete(h)
    db.commit()
    from app.services import leave_recount
    details["leave"] = leave_recount.recount(db, day, day, site, current_user.id)     # the day counts again
    log_action(db, "holiday_deleted", current_user.id, details,
               request=request, resource_type="holiday", resource_id=holiday_id)
    return {"leave": details["leave"]}
