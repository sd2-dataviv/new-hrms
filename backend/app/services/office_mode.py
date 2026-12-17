"""Roadmap 45: settings for office companies (an IT startup as much as a factory).

  pay_mode_of(entity)          "attendance" (default: a day without a punch is absent, no pay)
                               or "fixed" (every working day paid unless unpaid leave / HR marks it)
  go_live_of(entity)           the day the company started using HR Manager (None: not set)
  site_type(loc, entity)       "office" or "factory", for journey template conditions
  for_employee(db, emp)        (pay_mode, go_live) of the person's company, cached per session
  follow_weekend(db, e, old)   a new weekend: the company's shifts still on the old one take it
  no_punch_week(db, today)     Mondays: managers get last week's "No Punch" days of fixed-salary staff

Both settings live in legal_entities.rules ("pay_mode", "go_live"), no column of their own.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

PAY_MODES = ("attendance", "fixed")
RULE_KEYS = ("pay_mode", "go_live", "needs_check_pay")
NEEDS_CHECK_PAY = ("paid", "unpaid")
_PAID_KEY = "office_mode_nc_paid"
_CACHE_KEY = "office_mode_cache"


def pay_mode_of(e) -> str:
    v = ((e.rules or {}).get("pay_mode") if e is not None else None) or "attendance"
    return v if v in PAY_MODES else "attendance"


def site_type(loc, ent) -> str | None:
    """48 B6: an office only with a sign of it (button punch or fixed pay): old factory sites were never marked."""
    if loc is None:
        return None
    office = not loc.is_factory and (loc.punch_method in ("button", "both") or pay_mode_of(ent) == "fixed")
    return "office" if office else "factory"


def go_live_of(e) -> date | None:
    v = (e.rules or {}).get("go_live") if e is not None else None
    if not v:
        return None
    try:
        return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def needs_check_pay_of(e) -> str:
    """47 A: a "Needs Check" day (no punch, camera down) is "paid" (default) or "unpaid" until settled."""
    v = (e.rules or {}).get("needs_check_pay") if e is not None else None
    return v if v in NEEDS_CHECK_PAY else "paid"


def needs_check_paid(db: Session, emp) -> bool:
    from app.services import org_scope
    cache = db.info.setdefault(_PAID_KEY, {})
    loc_id = getattr(emp, "location_id", None)
    if loc_id not in cache:
        cache[loc_id] = needs_check_pay_of(org_scope.entity_of(db, emp)) == "paid"
    return cache[loc_id]


def go_live_iso(e) -> str | None:
    d = go_live_of(e)
    return d.isoformat() if d else None


def settings_in(payload) -> dict:
    """The office settings a create / update payload sends, as rules entries."""
    sent = payload.model_dump(exclude_unset=True)
    out = {}
    if sent.get("pay_mode"):
        out["pay_mode"] = sent["pay_mode"]
    if "go_live" in sent:
        out["go_live"] = sent["go_live"].isoformat() if sent["go_live"] else None
    if sent.get("needs_check_pay"):
        out["needs_check_pay"] = sent["needs_check_pay"]
    return out


def for_employee(db: Session, emp) -> tuple[str, date | None]:
    """(pay_mode, go_live) of the employee's company; one lookup per company per session."""
    from app.services import org_scope
    cache = db.info.setdefault(_CACHE_KEY, {})
    loc_id = getattr(emp, "location_id", None)
    if loc_id in cache:
        return cache[loc_id]
    e = org_scope.entity_of(db, emp)
    cache[loc_id] = (pay_mode_of(e), go_live_of(e))
    return cache[loc_id]


def forget(db: Session) -> None:
    db.info.pop(_CACHE_KEY, None)
    db.info.pop(_PAID_KEY, None)


def follow_weekend(db: Session, e, old: list[int]) -> dict:
    """The company's active shifts whose weekly offs were the old weekend take the new one (the default
    company also moves the company-wide shifts); a shift with offs of its own is kept.
    {"changed": [names], "kept": [names]}."""
    from sqlalchemy import or_
    from app.models.shift import Shift
    new = sorted(e.weekend_days or [])
    q = db.query(Shift).filter(Shift.is_active == True)  # noqa: E712
    q = q.filter(or_(Shift.entity_id == e.id, Shift.entity_id.is_(None))) if e.is_default else q.filter(Shift.entity_id == e.id)
    changed, kept = [], []
    for s in q.order_by(Shift.name).all():
        if sorted(s.weekly_offs or []) == sorted(old):
            s.weekly_offs = list(new)
            changed.append(s.name)
        elif sorted(s.weekly_offs or []) != new:
            kept.append(s.name)
    forget(db)
    return {"changed": changed, "kept": kept}


def no_punch_week(db: Session, today: date) -> dict:
    """45 D, Mondays: each manager (else the HR covering the person) gets last week's "No Punch" days of their
    fixed-salary staff, to mark unpaid where the day was not worked. {"people": n, "told": n}."""
    from datetime import timedelta

    from app.models.employee import Employee
    from app.services import attendance_status, org_scope
    from app.services.notification_service import notify
    start, end = today - timedelta(days=7), today - timedelta(days=1)
    staff = [e for e in db.query(Employee).execution_options(skip_scope=True).filter(Employee.is_active == True)  # noqa: E712
             if for_employee(db, e)[0] == "fixed"]
    if not staff:
        return {"people": 0, "told": 0}
    days = attendance_status.statuses_for_range_many(db, staff, start, end)
    by_boss: dict[int, list[str]] = {}
    people = 0
    for e in staff:
        missed = sorted(d for d, (st, _) in days.get(e.id, {}).items() if st.status == attendance_status.NO_PUNCH)
        if not missed:
            continue
        people += 1
        line = f"{e.name}: {', '.join(f'{d:%a %d %b}' for d in missed)}"
        bosses = [e.reporting_manager_id] if e.reporting_manager_id else org_scope.hr_covering(db, e)
        for b in bosses or []:
            by_boss.setdefault(b, []).append(line)
    for boss, lines in by_boss.items():
        notify(db, boss, title=f"No punch last week: {len(lines)} person(s)",
               message="; ".join(lines[:20]) + (" …" if len(lines) > 20 else "")
                       + ". HR can mark a day not worked as unpaid on Attendance.",
               category="attendance", link="/attendance")
    return {"people": people, "told": len(by_boss)}
