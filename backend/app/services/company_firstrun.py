"""§53 S3: the HR first-run checklist of a company, built from its setup (company_profile) and its data.

  view(db, e)              {company, items, done, total, hidden}; items only where they apply to the setup
  mark(db, e, key, done)   HR ticks an item by hand (or un-ticks it)
  hide(db, e, hidden)      the Dashboard card on/off for the company

Kept in legal_entities.rules["first_run"] = {"marked": [...], "hidden": bool}.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.department import Department
from app.models.device import Camera
from app.models.employee import Employee
from app.models.holiday import Holiday
from app.models.location import Location
from app.models.salary import SalaryStructure
from app.models.shift import Shift
from app.services import company_kind, org_scope

# key: (title, text, path, manual)
ITEMS = {
    "sites": ("Sites and Punch Area", "Each site's address and the area where people may punch.",
              "/attendance?open=locations", False),
    "departments": ("Departments", "The teams people belong to.", "/organisation?tab=departments", False),
    "holidays": ("Holidays", "This year's holidays, so they are not counted as absent days.",
                 "/attendance?open=holidays", False),
    "leave_types": ("Leave Types", "Check the leave types and their yearly days, then mark this done.",
                    "/leaves?tab=types", True),
    "shifts": ("Shifts", "Working times and weekly offs for each shift.", "/shifts", False),
    "managers": ("Reporting Managers", "Who approves each person's leave and requests.", "/employees", False),
    "people": ("Add Your People", "Add employees one by one or import them from a spreadsheet.", "/employees/import", False),
    "salary": ("Salary Structures", "The pay parts (basic, allowances) used to work out salaries.",
               "/salary-structures", False),
    "statutory": ("Registration Numbers", "The company's PF, ESI, PT or WPS numbers for the monthly files.",
                  "/organisation?tab=entities", False),
    "cameras": ("Cameras", "The CCTV cameras that mark attendance.", "/devices", False),
}


def _state(e) -> dict:
    fr = (e.rules or {}).get("first_run") if e is not None else None
    return fr if isinstance(fr, dict) else {}


def _applies(e) -> list[str]:
    off = set(company_kind.off_of(e)) if e is not None else set()
    prof = (e.rules or {}).get("profile") if e is not None else None
    prof = prof if isinstance(prof, dict) else {}
    keys = ["sites", "departments", "holidays", "leave_types"]
    if "shifts" not in off and prof.get("shifts") != "none":
        keys.append("shifts")
    if prof.get("approvals") != "none":
        keys.append("managers")
    keys.append("people")
    if "payroll" not in off and prof.get("pay") != "none":
        keys += ["salary", "statutory"]
    if "cameras" not in off:
        keys.append("cameras")
    return keys


def sites_of(db: Session, e) -> list[Location]:
    """The company's active sites (an install of one company: also the sites with no company)."""
    mine = Location.entity_id == (e.id if e is not None else None)
    if e is None or getattr(e, "is_default", False):
        mine = or_(mine, Location.entity_id.is_(None))
    return db.query(Location).execution_options(skip_scope=True).filter(mine, Location.is_active == True).all()  # noqa: E712


def people_of(db: Session, e, sites: list[Location] | None = None):
    """A query of the company's active people; staff with no site count for the default site's company."""
    ids = [s.id for s in (sites if sites is not None else sites_of(db, e))] or [-1]
    theirs = Employee.location_id.in_(ids)
    if e is not None:
        theirs = or_(theirs, org_scope._in_entities(db, {e.id})[0])
    return db.query(Employee).execution_options(skip_scope=True).filter(Employee.is_active == True, theirs)  # noqa: E712


def _counts(db: Session, e) -> dict:
    """How much of each item exists for the company (its own sites, or every site for an install of one)."""
    eid = e.id if e is not None else None
    sites = sites_of(db, e)
    ids = [s.id for s in sites] or [-1]
    people = people_of(db, e, sites)
    year = date.today().year
    own = or_(Shift.entity_id == eid, Shift.entity_id.is_(None))
    pay = or_(SalaryStructure.entity_id == eid, SalaryStructure.entity_id.is_(None))
    reg = (e.registration or {}) if e is not None else {}
    return {
        "sites": sum(1 for s in sites if s.latitude is not None),
        "departments": db.query(Department).filter(Department.is_active == True).count(),          # noqa: E712
        "holidays": db.query(Holiday).filter(Holiday.date >= date(year, 1, 1), Holiday.date <= date(year, 12, 31),
                                             or_(Holiday.location_id.is_(None), Holiday.location_id.in_(ids))).count(),
        "leave_types": 0,
        "shifts": db.query(Shift).filter(own, Shift.is_active == True).count(),                    # noqa: E712
        "managers": people.filter(Employee.reporting_manager_id.isnot(None)).count(),
        "people": people.filter(Employee.role != "admin").count(),
        "salary": db.query(SalaryStructure).filter(pay, SalaryStructure.is_active == True).count(),  # noqa: E712
        "statutory": sum(1 for v in (reg.values() if isinstance(reg, dict) else []) if str(v or "").strip()),
        "cameras": db.query(Camera).filter(Camera.is_active == True,                               # noqa: E712
                                           or_(Camera.location_id.is_(None), Camera.location_id.in_(ids))).count(),
    }


def view(db: Session, e) -> dict:
    st = _state(e)
    marked = set(st.get("marked") or [])
    counts = _counts(db, e)
    items = []
    for key in _applies(e):
        title, text, path, manual = ITEMS[key]
        auto = not manual and counts[key] > 0
        items.append({"key": key, "title": title, "text": text, "path": path, "manual": manual,
                      "count": counts[key], "marked": key in marked, "done": auto or key in marked})
    prof = (e.rules or {}).get("profile") if e is not None else None
    return {"company": {"id": e.id if e is not None else None, "name": e.name if e is not None else "",
                        "preset": prof.get("preset") if isinstance(prof, dict) else None},
            "items": items, "done": sum(1 for i in items if i["done"]), "total": len(items),
            "hidden": bool(st.get("hidden"))}


def _save(e, st: dict) -> None:
    rules = dict(e.rules or {})
    rules["first_run"] = st
    e.rules = rules


def mark(db: Session, e, key: str, done: bool) -> dict:
    if key not in ITEMS:
        raise KeyError(key)
    st = dict(_state(e))
    marked = [k for k in (st.get("marked") or []) if k in ITEMS and k != key]
    st["marked"] = marked + ([key] if done else [])
    _save(e, st)
    return view(db, e)


def hide(db: Session, e, hidden: bool) -> dict:
    st = dict(_state(e))
    st["hidden"] = bool(hidden)
    _save(e, st)
    return view(db, e)
