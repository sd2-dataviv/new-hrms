"""
Roadmap 28 P, part 2: calendar feeds (ICS) that Google Calendar, Outlook and Apple Calendar subscribe to.

  kinds:  mine      my leave, my site's holidays, the days my shift changes, my 1:1s, interviews I am on
          team      my direct reports' leave (managers)
          holidays  my site's holidays
  make(db, emp, kind)      a new secret link (the old one stops working); the token is shown once
  ics(db, token)           the feed: from 30 days back to a year ahead

A feed has no pay or personal details: leave is "On leave" (with "half day"), never its type or reason.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.calendar_feed import CalendarFeed
from app.models.employee import Employee

KINDS = {"mine": "My calendar (leave, holidays, shift changes, 1:1s, interviews)", "team": "My team's leave",
         "holidays": "Holidays"}
BACK, AHEAD = 30, 365


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def make(db: Session, emp: Employee, kind: str) -> str:
    if kind not in KINDS:
        raise HTTPException(422, [{"loc": ["body", "kind"], "msg": ", ".join(KINDS), "type": "value_error"}])
    if kind == "team" and not db.query(Employee.id).filter(Employee.reporting_manager_id == emp.id,
                                                           Employee.is_active == True).first():   # noqa: E712
        raise HTTPException(409, "You have no team members")
    for old in db.query(CalendarFeed).filter(CalendarFeed.employee_id == emp.id, CalendarFeed.kind == kind,
                                             CalendarFeed.revoked_at.is_(None)):
        old.revoked_at = datetime.utcnow()                    # a new link stops the old one
    token = secrets.token_urlsafe(24)
    db.add(CalendarFeed(employee_id=emp.id, kind=kind, token_sha256=_sha(token)))
    db.commit()
    return token


def revoke(db: Session, emp: Employee, kind: str) -> int:
    n = 0
    for f in db.query(CalendarFeed).filter(CalendarFeed.employee_id == emp.id, CalendarFeed.kind == kind,
                                           CalendarFeed.revoked_at.is_(None)):
        f.revoked_at = datetime.utcnow()
        n += 1
    db.commit()
    return n


def mine(db: Session, emp: Employee) -> list[dict]:
    rows = (db.query(CalendarFeed).filter(CalendarFeed.employee_id == emp.id, CalendarFeed.revoked_at.is_(None))
            .all())
    have = {f.kind: f for f in rows}
    team = db.query(Employee.id).filter(Employee.reporting_manager_id == emp.id, Employee.is_active == True).first()  # noqa: E712
    return [{"kind": k, "label": v, "active": k in have,
             "created_at": have[k].created_at.isoformat() if k in have else None,
             "last_used_at": have[k].last_used_at.isoformat() if k in have and have[k].last_used_at else None,
             "available": k != "team" or bool(team)} for k, v in KINDS.items()]


# ─────────────────────────────────────────────────────────────── the feed

def _esc(text: str) -> str:
    return (str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "")
            .replace("\n", "\\n"))


def _fold(line: str) -> str:
    """RFC 5545: lines of at most 75 octets, continued with a space."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    out, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += b
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def _event(uid: str, summary: str, start, end, stamp: datetime, all_day: bool = True,
           description: str | None = None) -> list[str]:
    lines = ["BEGIN:VEVENT", f"UID:{uid}@hrms", f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}"]
    if all_day:
        lines += [f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{end:%Y%m%d}"]
    else:
        lines += [f"DTSTART:{start:%Y%m%dT%H%M%S}", f"DTEND:{end:%Y%m%dT%H%M%S}"]
    lines += [f"SUMMARY:{_esc(summary)}", "TRANSP:TRANSPARENT" if all_day else "TRANSP:OPAQUE"]
    if description:
        lines.append(f"DESCRIPTION:{_esc(description)}")
    return lines + ["END:VEVENT"]


def _holidays(db: Session, emp: Employee, first: date, last: date, stamp: datetime) -> list[list[str]]:
    from app.models.holiday import Holiday
    from app.services import location_service
    loc = location_service.location_for(db, emp)
    out = []
    for h in db.query(Holiday).filter(Holiday.date >= first, Holiday.date <= last).order_by(Holiday.date):
        if h.location_id is None or (loc is not None and h.location_id == loc.id):
            out.append(_event(f"holiday-{h.id}", f"Holiday: {h.name}", h.date, h.date + timedelta(days=1), stamp))
    return out


def _leave(db: Session, people: list[Employee], first: date, last: date, stamp: datetime, team: bool) -> list[list[str]]:
    from app.models.leave import LeaveRequest
    names = {p.id: p.name for p in people}
    out = []
    for lr in (db.query(LeaveRequest).filter(LeaveRequest.employee_id.in_(list(names) or [-1]),
                                             LeaveRequest.status == "approved", LeaveRequest.end_date >= first,
                                             LeaveRequest.start_date <= last).order_by(LeaveRequest.start_date)):
        what = "On leave" + (" (half day)" if lr.half_day else "")
        out.append(_event(f"leave-{lr.id}", f"{names[lr.employee_id]}: {what}" if team else what, lr.start_date,
                          lr.end_date + timedelta(days=1), stamp))
    return out


def _shifts(db: Session, emp: Employee, first: date, last: date, stamp: datetime) -> list[list[str]]:
    from app.models.shift import ShiftAssignment
    out = []
    for a in (db.query(ShiftAssignment).filter(ShiftAssignment.employee_id == emp.id, ShiftAssignment.start_date >= first,
                                               ShiftAssignment.start_date <= last).order_by(ShiftAssignment.start_date)):
        s = a.shift
        if s is None:
            continue
        out.append(_event(f"shift-{a.id}", f"Shift from today: {s.name} ({s.start_time:%H:%M}-{s.end_time:%H:%M})",
                          a.start_date, a.start_date + timedelta(days=1), stamp))
    return out


def _one_on_ones(db: Session, emp: Employee, first: date, last: date, stamp: datetime) -> list[list[str]]:
    from app.models.okr import OneOnOne
    out = []
    for m in (db.query(OneOnOne).filter((OneOnOne.manager_id == emp.id) | (OneOnOne.report_id == emp.id),
                                        OneOnOne.status == "scheduled",
                                        OneOnOne.scheduled_at >= datetime.combine(first, datetime.min.time()),
                                        OneOnOne.scheduled_at <= datetime.combine(last, datetime.max.time()))):
        other = m.report if m.manager_id == emp.id else m.manager
        out.append(_event(f"1on1-{m.id}", f"1:1 with {other.name if other else 'your manager'}", m.scheduled_at,
                          m.scheduled_at + timedelta(minutes=m.duration_minutes or 30), stamp, all_day=False))
    return out


def _hearings(db: Session, emp: Employee, first: date, last: date, stamp: datetime) -> list[list[str]]:
    """43 B: inquiry hearings I attend; only the case number."""
    from app.services import discipline
    return [_event(f"hearing-{h['id']}", f"Hearing, case {h['case']}", h["at"], h["at"] + timedelta(hours=1), stamp,
                   all_day=False, description=h["where"] or None) for h in discipline.hearings_for(db, emp, first, last)]


def _interviews(db: Session, emp: Employee, first: date, last: date, stamp: datetime) -> list[list[str]]:
    """29 E: interviews I am on, in my site's time; no candidate details."""
    from app.models.recruit import Interview
    from app.services import location_service, recruit_interviews
    tz = location_service.timezone_for(db, emp)
    out = []
    for i in (db.query(Interview).filter(Interview.status == "scheduled",
                                         Interview.starts_at >= datetime.combine(first, datetime.min.time()),
                                         Interview.starts_at <= datetime.combine(last, datetime.max.time()))
              .execution_options(skip_scope=True)):
        if emp.id in [int(x) for x in i.interviewer_ids or []]:
            start = recruit_interviews.to_local(i.starts_at, tz)
            out.append(_event(f"interview-{i.id}", f"Interview: {i.round_name} ({i.application.vacancy.title})", start,
                              start + timedelta(minutes=i.minutes or 30), stamp, all_day=False))
    return out


def _meeting(uid: str, summary: str, at: datetime, minutes: int, place: str | None, stamp: datetime) -> list[str]:
    """A timed meeting with its place (69's exit meeting, Phase 5's orientation meetings)."""
    ev = _event(uid, summary, at, at + timedelta(minutes=minutes), stamp, all_day=False)
    if place:
        ev.insert(-1, f"LOCATION:{_esc(place)}")
    return ev


def _exit_meetings(db: Session, emp: Employee, first: date, last: date, stamp: datetime) -> list[list[str]]:
    """69: my exit meeting, once HR has set it."""
    from app.services import exit_playbooks
    return [_meeting(f"exit-meeting-{cid}", "Exit meeting", at, minutes, place, stamp)
            for cid, at, minutes, place in exit_playbooks.meetings_for(db, emp, first, last)]


def _redundancy_meetings(db: Session, emp: Employee, first: date, last: date, stamp: datetime) -> list[list[str]]:
    """§81: a redundancy's meetings: mine once sent, and the ones I hold."""
    from app.services import exit_playbooks
    return [_meeting(uid, title, at, minutes, place, stamp)
            for uid, title, at, minutes, place in exit_playbooks.redundancy_meetings_for(db, emp, first, last)]


def _orientation(db: Session, emp: Employee, first: date, last: date, stamp: datetime) -> list[list[str]]:
    """Phase 5: the orientation meetings I host, and my own as a new joiner."""
    from datetime import time

    from sqlalchemy import or_

    from app.models.journey import Journey, JourneyTask
    out = []
    for t in (db.query(JourneyTask).join(Journey)
              .filter(JourneyTask.type == "meeting", JourneyTask.status.in_(("open", "done")),
                      JourneyTask.due_date >= first, JourneyTask.due_date <= last,
                      Journey.status.in_(("active", "completed")),
                      or_(JourneyTask.assignee_id == emp.id, Journey.employee_id == emp.id))):
        c = t.config or {}
        hh, mm = (int(x) for x in str(c.get("time") or "10:00").split(":"))
        mine = t.journey.employee_id == emp.id
        out.append(_meeting(f"orientation-{t.id}", t.title if mine else f"{t.title}: {t.journey.subject_name}",
                            datetime.combine(t.due_date, time(hh, mm)), int(c.get("minutes") or 30), c.get("place"),
                            stamp))
    return out


def ics(db: Session, token: str) -> str:
    f = db.query(CalendarFeed).filter(CalendarFeed.token_sha256 == _sha(token or ""),
                                      CalendarFeed.revoked_at.is_(None)).first() if token else None
    emp = db.get(Employee, f.employee_id) if f is not None else None
    if f is None or emp is None or not emp.is_active:
        raise HTTPException(404, "This calendar link is not valid any more: make a new one in the app")
    today = date.today()
    first, last = today - timedelta(days=BACK), today + timedelta(days=AHEAD)
    stamp = datetime.utcnow().replace(microsecond=0)
    events: list[list[str]] = []
    if f.kind == "holidays":
        events = _holidays(db, emp, first, last, stamp)
        name = "Holidays"
    elif f.kind == "team":
        team = db.query(Employee).filter(Employee.reporting_manager_id == emp.id, Employee.is_active == True).all()  # noqa: E712
        events = _leave(db, team, first, last, stamp, team=True)
        name = "My team's leave"
    else:
        events = (_leave(db, [emp], first, last, stamp, team=False) + _holidays(db, emp, first, last, stamp)
                  + _shifts(db, emp, first, last, stamp) + _one_on_ones(db, emp, first, last, stamp)
                  + _interviews(db, emp, first, last, stamp) + _hearings(db, emp, first, last, stamp)
                  + _exit_meetings(db, emp, first, last, stamp) + _orientation(db, emp, first, last, stamp)
                  + _redundancy_meetings(db, emp, first, last, stamp))
        name = "My work calendar"
    f.last_used_at = datetime.utcnow()
    db.commit()
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//HRMS//Calendar feed//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{_esc(name)}", "X-PUBLISHED-TTL:PT6H",
             "REFRESH-INTERVAL;VALUE=DURATION:PT6H"]
    for e in events:
        lines += e
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"
