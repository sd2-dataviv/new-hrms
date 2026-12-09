"""
38 C: who may take a leave type, checked when a request is made.

  gender        a warning when the profile says another gender: the request goes to HR, who approve it with a
                reason (logged), or HR files it with one
  service       days with the company on the first day of leave
  times         requests of the type since joining (Hajj: once); one event split into parts counts once
  worked days   days with a check-in in the 12 months before the event (or the start)
  event         the request names the day (delivery, birth, adoption, death, marriage) within a window of the start

A refusal stops the request; HR filing for someone can go past it with a reason (logged), except a missing
event date or a shorter entitlement the type doesn't have.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.leave import LeaveRequest

# the leave's first day against the event: (from, to) days after it
EVENT_WINDOWS = {"delivery": (-56, 90), "birth": (-7, 180), "adoption": (-7, 90), "death": (0, 30),
                 "marriage": (-15, 30)}
EVENT_LABELS = {"delivery": "delivery date", "birth": "birth date", "adoption": "adoption date",
                "death": "date of death", "marriage": "marriage date"}
REDUCED_LABELS = {"third_child": "Third child or later", "adoption": "Adoption",
                  "commissioning": "Commissioning mother"}
MIN_REASON = 5


@dataclass
class Finding:
    check: str
    field: str
    msg: str
    overridable: bool = True
    need: object = None                  # the rule and what the person has (screens word them)
    have: object = None

    def view(self) -> dict:
        return {"check": self.check, "field": self.field, "msg": self.msg,
                **({"need": self.need, "have": self.have} if self.need is not None else {})}


def _span(n: int) -> str:
    return f"{n // 365} year{'s' if n // 365 != 1 else ''}" if n >= 365 and n % 365 == 0 else f"{n} day{'s' if n != 1 else ''}"


def _times(n: int) -> str:
    return "once" if n == 1 else "twice" if n == 2 else f"{n} times"


def worked_days(db: Session, employee_id: int, before: date) -> int:
    from app.models.attendance import AttendanceLog
    return (db.query(AttendanceLog.id).filter(AttendanceLog.employee_id == employee_id,
                                              AttendanceLog.date >= before - timedelta(days=365),
                                              AttendanceLog.date < before, AttendanceLog.login_time.isnot(None))
            .count())


def _taken(db: Session, emp, lt, skip_ids) -> list[LeaveRequest]:
    from app.services import india_compliance
    q = db.query(LeaveRequest).filter(LeaveRequest.employee_id == emp.id, LeaveRequest.leave_type == lt.code,
                                      LeaveRequest.status.in_(("pending", "pending_hr", "approved")))
    joined = india_compliance.to_date(emp.join_date)
    if joined is not None:
        q = q.filter(LeaveRequest.start_date >= joined)
    return [r for r in q.order_by(LeaveRequest.start_date) if r.id not in skip_ids]


def check(db: Session, emp, lt, start: date, end: date, event_date: date | None = None,
          reduced_reason: str | None = None, same_event_ids=()) -> tuple[list[Finding], list[Finding]]:
    """(warnings, refusals) for this person asking for this type on these dates."""
    from app.services import india_compliance
    warnings: list[Finding] = []
    refusals: list[Finding] = []
    name = lt.name()
    if reduced_reason and not lt.reduced_days:
        refusals.append(Finding("reduced", "reduced_reason", f"{name} has no shorter entitlement", False))
    if lt.event:
        label = EVENT_LABELS.get(lt.event, "date")
        if event_date is None:
            refusals.append(Finding("event", "event_date", f"Give the {label}", False))
        else:
            lo, hi = EVENT_WINDOWS.get(lt.event, (-366, 366))
            if not lo <= (start - event_date).days <= hi:
                a, b = event_date + timedelta(days=lo), event_date + timedelta(days=hi)
                refusals.append(Finding("event", "start_date", f"For a {label} of {event_date:%d %b %Y} the leave "
                                                               f"starts from {a:%d %b %Y} to {b:%d %b %Y}"))
    gender = (getattr(emp, "gender", None) or "").strip().lower()
    if lt.gender and gender in ("female", "male", "other") and gender != lt.gender:
        warnings.append(Finding("gender", "leave_type", f"{name} is for {'women' if lt.gender == 'female' else 'men'}; "
                                                        f"{emp.name}'s profile says {gender}", need=lt.gender,
                                have=gender))
    joined = india_compliance.to_date(emp.join_date)
    if lt.min_service_days and joined is not None:
        served = (start - joined).days
        if served < lt.min_service_days:
            refusals.append(Finding("service", "start_date",
                                    f"{name} needs {_span(lt.min_service_days)} with the company; {emp.name} will "
                                    f"have {_span(max(0, served))} on {start:%d %b %Y}", need=lt.min_service_days,
                                    have=max(0, served)))
    if lt.times_per_service:
        before = _taken(db, emp, lt, set(same_event_ids))
        if len(before) >= lt.times_per_service:
            refusals.append(Finding("times", "leave_type",
                                    f"{name} is {_times(lt.times_per_service)} in service: taken from "
                                    f"{before[0].start_date:%d %b %Y}", need=lt.times_per_service, have=len(before)))
    if lt.worked_days_12m:
        ref = event_date or start
        n = worked_days(db, emp.id, ref)
        if n < lt.worked_days_12m:
            refusals.append(Finding("worked_days", "leave_type",
                                    f"{name} needs {lt.worked_days_12m} days worked in the 12 months before "
                                    f"{ref:%d %b %Y}; {emp.name} has {n}", need=lt.worked_days_12m, have=n))
    return warnings, refusals


def _errors(items: list[tuple[str, str]]) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", f], "msg": m, "type": "value_error"} for f, m in items])


def is_hr_filer(db: Session, user, emp) -> bool:
    from app.core.permissions import LEAVE_APPROVE, permissions_for_user
    return user.role == "admin" and user.id != emp.id and LEAVE_APPROVE in permissions_for_user(user)


def decide(db: Session, user, emp, warnings: list[Finding], refusals: list[Finding],
           override_reason: str | None) -> dict | None:
    """What the request keeps ({"warnings"} or {"override"}), or 422. HR filing for someone goes past the
    warnings and the refusals that allow it with a reason; anyone else's warning goes to HR."""
    reason = (override_reason or "").strip()
    hr = is_hr_filer(db, user, emp)
    if reason and not hr:
        raise _errors([("override_reason", "Only HR filing leave for someone can go past a rule")])
    hard = [r for r in refusals if not r.overridable]
    if hard or (refusals and not (hr and len(reason) >= MIN_REASON)):
        items = [(r.field, r.msg) for r in refusals]
        if hr and not hard:
            items.append(("override_reason", "To file it anyway, give the reason (at least 5 characters)"))
        raise _errors(items)
    if hr and warnings and len(reason) < MIN_REASON:
        raise _errors([("override_reason", f"{w.msg}: give the reason to file it anyway") for w in warnings])
    passed = warnings + refusals
    if hr and passed:
        return {"warnings": [w.view() for w in warnings], "refusals": [r.view() for r in refusals],
                "override": {"by": user.id, "by_name": user.name, "at": datetime.utcnow().isoformat(timespec="seconds"),
                             "reason": reason[:300], "checks": [f.check for f in passed]}}
    if warnings:
        return {"warnings": [w.view() for w in warnings]}
    return None


def open_warnings(req: LeaveRequest) -> list[dict]:
    """Warnings HR hasn't approved past yet."""
    e = req.eligibility or {}
    return [] if e.get("override") else list(e.get("warnings") or [])


def approve_past(req: LeaveRequest, user, note: str | None) -> dict | None:
    """HR approving a request with warnings: the reason, or 422. Returns the override it records."""
    warns = open_warnings(req)
    if not warns:
        return None
    reason = (note or "").strip()
    if len(reason) < MIN_REASON:
        raise _errors([("note", f"{'; '.join(w['msg'] for w in warns)}: give the reason to approve it anyway")])
    over = {"by": user.id, "by_name": user.name, "at": datetime.utcnow().isoformat(timespec="seconds"),
            "reason": reason[:300], "checks": [w["check"] for w in warns]}
    req.eligibility = {**(req.eligibility or {}), "override": over}
    return over
