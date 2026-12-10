"""
Roadmap 33: the factory gate.

  gate pass      the employee asks (app / WhatsApp) -> the manager approves (or HR when there is none) -> the guard
                 taps Out and In. Personal time counts against the monthly short-leave hours (leave_policy.short_used);
                 past them the pass is flagged for HR, never cut from pay here. Not back by the shift's end: "not_back"
                 and the manager is told.
  visitors       the guard registers them -> the host allows / says not now (or, told on the phone, the guard
                 notes it) -> in (safety shown, badge) -> out. A host can invite someone: a 6-digit code for the gate.
                 Personal details are blanked after VISITOR_KEEP_DAYS.
  material       returnable / non-returnable goods: the requester's manager (or HR) approves -> out -> items back.
                 Returnables late: the requester and the approver are told once.
Who keeps the gate: HR (every site in their scope) and employees with gate_location_id (their site).
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import secrets
import uuid
from datetime import date, datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.gate import (GATE_KINDS, MATERIAL_KINDS, GatePass, MaterialItem, MaterialPass, Visitor)
from app.models.location import Location
from app.services import location_service
from app.services.notification_service import notify

FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "gate")
VISITOR_KEEP_DAYS = 90
MAX_PASS_HOURS = 8
ID_KINDS = ("aadhaar", "driving_licence", "passport", "emirates_id", "iqama", "company_id", "other")
UNITS = ("nos", "kg", "m", "litre", "box", "set")
ACTIVE = ("pending", "approved", "out")
PHONE_CHARS = re.compile(r"\+?[\d\s-]+")
MAX_BACK_DAYS = 366
MAX_INVITES_A_DAY = 30


def _err(field: str, msg: str, code: int = 422) -> HTTPException:
    return HTTPException(code, [{"loc": ["body", field], "msg": msg, "type": "value_error"}] if code == 422 else msg)


def _now() -> datetime:
    return datetime.utcnow()


def _clean(v, n: int) -> str | None:
    v = " ".join(str(v or "").split())[:n]
    return v or None


def _no_tags(d: dict, fields) -> None:
    """42: text shown on the gate desk, badges and messages has no < or >."""
    for f in fields:
        v = str(d.get(f) or "")
        if "<" in v or ">" in v:
            raise _err(f, "Can't contain < or >")


# ─────────────────────────────────────────────── sites and people

def site_of(db: Session, emp: Employee) -> Location | None:
    return location_service.location_for(db, emp)


def _tz(loc: Location | None) -> str:
    return loc.timezone if loc is not None and loc.timezone else "Asia/Kolkata"


def local_now(loc: Location | None) -> datetime:
    return location_service.now_in(_tz(loc)).replace(tzinfo=None)


def _utc(loc: Location | None, local: datetime) -> datetime:
    from zoneinfo import ZoneInfo
    return local.replace(tzinfo=ZoneInfo(_tz(loc))).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def _local(loc: Location | None, utc: datetime | None) -> str | None:
    if utc is None:
        return None
    return location_service.local_time(utc, _tz(loc)).strftime("%H:%M")


def is_hr(user: Employee) -> bool:
    return user.role == "admin"


def desk_site_ids(db: Session, user: Employee) -> list[int]:
    """The sites this person keeps the gate at (HR: every site they see)."""
    if is_hr(user):
        return [i for (i,) in db.query(Location.id).filter(Location.is_active == True)]  # noqa: E712
    return [user.gate_location_id] if user.gate_location_id else []


def _desk(db: Session, user: Employee, location_id: int | None) -> None:
    if location_id not in desk_site_ids(db, user):
        raise HTTPException(403, "You don't keep the gate at this site")


def _approver_of(db: Session, emp: Employee) -> Employee | None:
    m = db.get(Employee, emp.reporting_manager_id) if emp.reporting_manager_id else None
    return m if m is not None and m.is_active else None


def may_approve(db: Session, user: Employee, emp: Employee) -> bool:
    if user.id == emp.id:
        return False
    if is_hr(user):
        return True
    return emp.reporting_manager_id == user.id


def _hr_ids(db: Session, location_id: int | None = None) -> list[int]:
    """HR to tell: those whose entity scope covers the site (Group HR always), at most 20."""
    from app.services import org_scope
    out = []
    for e in (db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
              .order_by(Employee.id).limit(100)):
        scope = org_scope.compute(db, e)
        if scope is None or location_id is None or location_id in scope.location_ids:
            out.append(e.id)
    return out[:20]


def _tell(db: Session, ids, title: str, message: str, link: str, by: int | None = None, event: str | None = None,
          params: dict | None = None) -> None:
    for i in {i for i in ids if i}:
        notify(db, i, title, message, category="gate", link=link, created_by=by, commit=False, event=event,
               params=params)


# ─────────────────────────────────────────────── gate passes

def planned_minutes(p: GatePass) -> int:
    a = datetime.combine(p.day, p.out_time)
    b = datetime.combine(p.day, p.back_time)
    if b <= a:
        b += timedelta(days=1)
    return int((b - a).total_seconds() // 60)


def used_minutes(p: GatePass) -> int:
    return p.minutes if p.minutes is not None else planned_minutes(p)


def _lapsed(p: GatePass, today: date | None = None) -> bool:
    """Asked for or approved, never used, and its day is over."""
    return p.status in ("pending", "approved") and p.day < (today or local_now(p.location).date())


def personal_hours(db: Session, employee_id: int, year: int, month: int, exclude_id: int | None = None) -> float:
    """Personal gate-pass hours in that month (asked for, or as spent): they share the short-leave allowance."""
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    q = db.query(GatePass).filter(GatePass.employee_id == employee_id, GatePass.kind == "personal",
                                  GatePass.status.in_(("pending", "approved", "out", "back", "not_back")),
                                  GatePass.day >= first, GatePass.day < nxt)
    if exclude_id:
        q = q.filter(GatePass.id != exclude_id)
    return round(sum(used_minutes(p) for p in q if not _lapsed(p)) / 60, 2)


def _over(db: Session, p: GatePass) -> bool:
    if p.kind != "personal":
        return False
    from app.core.config import settings
    from app.services.leave_policy import short_used
    used = short_used(db, p.employee_id, p.day.year, p.day.month)          # leave + every personal pass
    return used > float(settings.SHORT_LEAVE_HOURS_PER_MONTH) + 1e-9


def _parse_time(v, field: str) -> time:
    if isinstance(v, time):
        return v.replace(second=0, microsecond=0)
    try:
        h, m = str(v).strip().replace(".", ":").split(":")[:2]
        return time(int(h), int(m))
    except (ValueError, TypeError):
        raise _err(field, "A time like 14:30") from None


def _shift_of(r, employee_id: int, day: date, out_t: time):
    """The shift a pass going out then falls in: (its day, its policy). After midnight inside last night's
    night shift, that night's."""
    prev = day - timedelta(days=1)
    pp = r.policy(employee_id, prev)
    out_at = datetime.combine(day, out_t)
    if pp.shift_id is not None and pp.is_night and datetime.combine(prev, pp.start) <= out_at < pp.ends_at(prev):
        return prev, pp
    return day, r.policy(employee_id, day)


def _fits_the_day(db: Session, emp: Employee, loc: Location | None, day: date, out_t: time, mins: int) -> None:
    """42: a working day for them (no weekly off, holiday or full-day leave), inside their shift."""
    from app.services import attendance_status, leave_clash
    from app.services.shift_service import ShiftResolver
    out_at = datetime.combine(day, out_t)
    back_at = out_at + timedelta(minutes=mins)
    sday, p = _shift_of(ShiftResolver(db), emp.id, day, out_t)
    when = f"{sday:%a %d %b}" if sday == day else f"The night of {sday:%a %d %b}"
    if p.is_off(sday):
        raise _err("day", f"{when} is your weekly off: no gate pass needed")
    if attendance_status.is_holiday(db, sday, loc.id if loc else None):
        raise _err("day", f"{when} is a holiday: no gate pass needed")
    off = leave_clash.full_day_leave(db, emp.id, sday)
    if off is not None:
        raise _err("day", f"You have {leave_clash.leave_text(off)} on {sday:%d %b}: no gate pass needed")
    if p.shift_id is None:                                # no shift set up: no hours to check
        return
    start, end = datetime.combine(sday, p.start), p.ends_at(sday)
    if out_at < start or back_at > end:
        raise _err("out_time" if not start <= out_at < end else "back_time",
                   f"Inside your shift hours ({p.start:%H:%M}–{p.end:%H:%M})")


def request_pass(db: Session, emp: Employee, d: dict, source: str = "app") -> GatePass:
    kind = d.get("kind")
    if kind not in GATE_KINDS:
        raise _err("kind", "Choose personal, official or medical")
    loc = site_of(db, emp)
    today = local_now(loc).date()
    try:
        day = d.get("day") if isinstance(d.get("day"), date) else date.fromisoformat(str(d.get("day") or today))
    except ValueError:
        raise _err("day", "A date, YYYY-MM-DD") from None
    if day < today or day > today + timedelta(days=30):
        raise _err("day", "Today or a day in the next 30 days")
    from app.services.discipline import refuse_if_suspended   # 43 B
    refuse_if_suspended(db, emp, day)
    out_t, back_t = _parse_time(d.get("out_time"), "out_time"), _parse_time(d.get("back_time"), "back_time")
    _no_tags(d, ("reason",))
    p = GatePass(employee_id=emp.id, location_id=loc.id if loc else None, day=day, kind=kind,
                 reason=_clean(d.get("reason"), 300), out_time=out_t, back_time=back_t, status="pending",
                 source=source[:10])
    mins = planned_minutes(p)
    if mins < 10 or mins > MAX_PASS_HOURS * 60:
        raise _err("back_time", f"Between 10 minutes and {MAX_PASS_HOURS} hours out")
    if day == today and datetime.combine(day, back_t) <= local_now(loc) and back_t > out_t:
        raise _err("back_time", "That time has passed")
    _fits_the_day(db, emp, loc, day, out_t, mins)
    if db.query(GatePass.id).filter(GatePass.employee_id == emp.id, GatePass.day == day,
                                    GatePass.status.in_(ACTIVE)).first():
        raise _err("day", "You already have a gate pass for that day. Cancel it first.")
    db.add(p)
    db.flush()
    p.over_allowance = _over(db, p)
    boss = _approver_of(db, emp)
    who = [boss.id] if boss else _hr_ids(db, p.location_id)
    _tell(db, who, f"Gate pass: {emp.name}",
          f"{kind.capitalize()}, {day:%d %b} {out_t:%H:%M}–{back_t:%H:%M}"
          + (f" · {p.reason}" if p.reason else "") + (" · past the short-leave hours" if p.over_allowance else ""),
          "/gate?tab=approve", by=emp.id)
    db.commit()
    return p


def _employee_event(db: Session, p: GatePass, event: str) -> None:
    from app.services import messaging
    emp = db.get(Employee, p.employee_id)
    times = f"{p.day:%d %b} {p.out_time:%H:%M}–{p.back_time:%H:%M}"
    approved = event == "gate_pass_approved"
    notify(db, p.employee_id, "Gate pass approved" if approved else "Gate pass not approved",
           f"Your gate pass for {times} " + ("is approved. Show it at the gate." if approved else "was not approved.")
           + (f" — {p.note}" if p.note else ""), category="gate", link="/gate", commit=False, event=event,
           params={"times": times, **({"note": p.note} if p.note else {})})
    messaging.notify_employee(db, emp, event, times=times)


def decide_pass(db: Session, user: Employee, p: GatePass, approve: bool, note: str | None = None) -> GatePass:
    emp = db.get(Employee, p.employee_id)
    if emp is None or not may_approve(db, user, emp):
        raise HTTPException(403, "Only their manager or HR can decide this gate pass")
    if p.status != "pending":
        raise HTTPException(409, f"This gate pass is already {p.status.replace('_', ' ')}")
    if approve and _lapsed(p):
        raise HTTPException(409, f"This gate pass was for {p.day:%d %b}: that day is over")
    p.status = "approved" if approve else "rejected"
    p.approver_id, p.decided_at, p.note = user.id, _now(), _clean(note, 300)
    db.flush()
    _employee_event(db, p, "gate_pass_approved" if approve else "gate_pass_rejected")
    db.commit()
    return p


def cancel_pass(db: Session, emp: Employee, p: GatePass) -> GatePass:
    if p.employee_id != emp.id and not is_hr(emp):
        raise HTTPException(403, "Not your gate pass")
    if p.status not in ("pending", "approved"):
        raise HTTPException(409, "Only a gate pass not yet used can be cancelled")
    p.status = "cancelled"
    db.commit()
    return p


def mark_out(db: Session, guard: Employee, p: GatePass) -> GatePass:
    _desk(db, guard, p.location_id)
    loc = db.get(Location, p.location_id) if p.location_id else None
    if p.status != "approved":
        raise HTTPException(409, "Only an approved gate pass can go out" if p.status == "pending"
                            else f"This gate pass is {p.status.replace('_', ' ')}")
    if p.day != local_now(loc).date():
        raise HTTPException(409, f"This gate pass is for {p.day:%d %b}, not today")
    p.status, p.out_at, p.out_by = "out", _now(), guard.id
    db.commit()
    return p


def mark_in(db: Session, guard: Employee, p: GatePass) -> GatePass:
    _desk(db, guard, p.location_id)
    if p.status not in ("out", "not_back"):
        raise HTTPException(409, "This person is not out on this pass")
    p.status, p.in_at, p.in_by = "back", _now(), guard.id
    p.minutes = max(1, int((p.in_at - p.out_at).total_seconds() // 60)) if p.out_at else planned_minutes(p)
    db.flush()
    was = p.over_allowance
    p.over_allowance = _over(db, p)
    if p.over_allowance and not was:
        emp = db.get(Employee, p.employee_id)
        _tell(db, _hr_ids(db, p.location_id), f"Gate pass past the short-leave hours: {emp.name if emp else ''}",
              f"{p.day:%d %b}: {p.minutes} min out (personal).", "/gate?tab=records&over=1", by=guard.id)
    db.commit()
    return p


def check_not_back(db: Session, now: datetime | None = None) -> int:
    """Out on a pass and the shift has ended: "not back", the manager (or HR) told. Run every 15 minutes."""
    from app.services.shift_service import ShiftResolver
    now = now or _now()
    rows = db.query(GatePass).filter(GatePass.status == "out").all()
    if not rows:
        return 0
    sr = ShiftResolver(db).prefetch([p.employee_id for p in rows])
    n = 0
    for p in rows:
        loc = db.get(Location, p.location_id) if p.location_id else None
        sday, pol = _shift_of(sr, p.employee_id, p.day, p.out_time)     # after midnight: last night's shift
        end_utc = _utc(loc, pol.ends_at(sday))
        planned_back = _utc(loc, datetime.combine(p.day, p.back_time)
                            + (timedelta(days=1) if p.back_time <= p.out_time else timedelta()))
        if now < max(end_utc, planned_back):
            continue
        p.status = "not_back"
        p.minutes = max(1, int((max(end_utc, planned_back) - p.out_at).total_seconds() // 60)) if p.out_at else None
        p.warned_at = now
        emp = db.get(Employee, p.employee_id)
        boss = _approver_of(db, emp) if emp else None
        _tell(db, [boss.id] if boss else _hr_ids(db, p.location_id), f"Not back: {emp.name if emp else ''}",
              f"Went out at {_local(loc, p.out_at)} on a {p.kind} gate pass ({p.day:%d %b}) and did not come back "
              "before the shift ended.", "/gate?tab=records")
        n += 1
    db.commit()
    return n


def pass_view(db: Session, p: GatePass, loc: Location | None = None) -> dict:
    loc = loc or (p.location if p.location_id else None)
    emp = p.employee
    today = local_now(loc).date()
    shown = "unused" if _lapsed(p, today) else p.status
    return {"id": p.id, "employee": {"id": emp.id, "name": emp.name, "code": emp.employee_code,
                                     "designation": emp.designation} if emp else None,
            "site": loc.name if loc else None, "location_id": p.location_id, "day": p.day.isoformat(),
            "kind": p.kind, "reason": p.reason, "out_time": p.out_time.strftime("%H:%M"),
            "back_time": p.back_time.strftime("%H:%M"), "status": shown, "source": p.source,
            "approver": p.approver.name if p.approver else None, "note": p.note,
            "out_at": _local(loc, p.out_at), "in_at": _local(loc, p.in_at), "minutes": p.minutes,
            "planned_minutes": planned_minutes(p), "over_allowance": p.over_allowance,
            "created_at": p.created_at.isoformat() + "Z" if p.created_at else None}


# ─────────────────────────────────────────────── visitors

def _code_hash(location_id: int, code: str) -> str:
    return hashlib.sha256(f"gate:{location_id}:{code.strip()}".encode()).hexdigest()


def _host(db: Session, host_id) -> Employee:
    h = db.get(Employee, int(host_id)) if str(host_id or "").isdecimal() else None
    if h is None or not h.is_active:
        raise _err("host_id", "Choose who they are meeting")
    return h


def _visitor_fields(d: dict, invite: bool = False) -> dict:
    name = _clean(d.get("name"), 100)
    if not name or len(name) < 2:
        raise _err("name", "The visitor's name")
    _no_tags(d, ("name", "company", "purpose", "vehicle"))
    if invite and len(_clean(d.get("purpose"), 200) or "") < 3:
        raise _err("purpose", "What is the visit for?")
    phone = _clean(d.get("phone"), 20)
    if phone and (not PHONE_CHARS.fullmatch(phone) or not 7 <= sum(ch.isdigit() for ch in phone) <= 15):
        raise _err("phone", "A phone number (7 to 15 digits), or leave it empty")
    id_kind = d.get("id_kind") or None
    if id_kind and id_kind not in ID_KINDS:
        raise _err("id_kind", "Choose the ID")
    alnum = "".join(ch for ch in str(d.get("id_last4") or "") if ch.isalnum())
    if alnum and len(alnum) < 4:
        raise _err("id_last4", "The last 4 letters or digits of the ID, or leave it empty")
    last4 = alnum[-4:] or None
    raw = d.get("people")
    try:
        people = 1 if raw in (None, "") else int(raw)
        if isinstance(raw, float) and not raw.is_integer():
            raise ValueError
    except (TypeError, ValueError):
        raise _err("people", "A whole number, 1 to 50") from None
    if not 1 <= people <= 50:
        raise _err("people", "1 to 50")
    return {"name": name, "phone": phone, "company": _clean(d.get("company"), 120),
            "purpose": _clean(d.get("purpose"), 200), "id_kind": id_kind, "id_last4": last4,
            "vehicle": _clean(d.get("vehicle"), 20), "people": people}


def register_visitor(db: Session, guard: Employee, location_id: int, d: dict,
                     photo: tuple[str, bytes] | None = None) -> Visitor:
    _desk(db, guard, location_id)
    host = _host(db, d.get("host_id"))
    v = Visitor(location_id=location_id, host_id=host.id, status="waiting", created_by=guard.id, **_visitor_fields(d))
    db.add(v)
    db.flush()
    if photo:
        _save_photo(v, *photo)
    _tell_host(db, v, host)
    db.commit()
    return v


def _tell_host(db: Session, v: Visitor, host: Employee) -> None:
    from app.services import messaging
    who = v.name + (f" ({v.company})" if v.company else "")
    loc = db.get(Location, v.location_id)
    _tell(db, [host.id], f"Visitor at the gate: {who}",
          f"{v.purpose or 'To meet you'} · {loc.name if loc else ''}. Allow or say not now.",
          "/gate?tab=visitors", event="visitor_at_gate", params={"visitor": who})
    messaging.notify_employee(db, host, "visitor_at_gate", visitor=who)


def _save_photo(v: Visitor, filename: str, data: bytes) -> None:
    from app.services import filestore, wa_media
    if len(data) > 5 * 1024 * 1024:
        raise _err("photo", "The photo is over 5 MB")
    ext = wa_media.sniff(data)
    if ext not in ("jpg", "png", "webp"):
        raise _err("photo", "A JPG, PNG or WebP photo")
    os.makedirs(FILES_DIR, exist_ok=True)
    name = f"v{v.id}-{uuid.uuid4().hex[:12]}.{ext}"
    filestore.write(os.path.join(FILES_DIR, name), data)
    v.photo_stored = name


def photo_path(v: Visitor) -> str | None:
    return os.path.join(FILES_DIR, os.path.basename(v.photo_stored)) if v.photo_stored else None


def invite_site_ids(db: Session, host: Employee) -> list[int]:
    """Where a host may invite someone: their own site and the gates they keep (HR: their sites)."""
    own = site_of(db, host)
    return sorted({*desk_site_ids(db, host), *([own.id] if own is not None else [])})


def invite_visitor(db: Session, host: Employee, d: dict) -> tuple[Visitor, str]:
    """The host invites someone: a 6-digit code for the gate (sent to their phone too)."""
    from app.core.langs import LANGS
    from app.services import messaging, org_scope
    loc_id = d.get("location_id")
    if loc_id not in (None, "") and not str(loc_id).isdecimal():
        raise _err("location_id", "Choose the site")
    loc = db.get(Location, int(loc_id)) if loc_id not in (None, "") else site_of(db, host)
    if loc is None or not loc.is_active:
        raise _err("location_id", "Choose the site")
    if loc.id not in invite_site_ids(db, host):
        raise _err("location_id", "Choose your own site")
    today = local_now(loc).date()
    try:
        on = date.fromisoformat(str(d.get("expected_on") or today))
    except ValueError:
        raise _err("expected_on", "A date, YYYY-MM-DD") from None
    if on < today or on > today + timedelta(days=60):
        raise _err("expected_on", "Today or a day in the next 60 days")
    sent = (db.query(func.count(Visitor.id)).filter(Visitor.created_by == host.id, Visitor.expected_on.isnot(None),
                                                    Visitor.created_at >= _now() - timedelta(days=1)).scalar() or 0)
    if sent >= MAX_INVITES_A_DAY:
        raise HTTPException(429, f"You have sent {MAX_INVITES_A_DAY} invitations in the last day: try again tomorrow")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    v = Visitor(location_id=loc.id, host_id=host.id, status="expected", expected_on=on, created_by=host.id,
                code_hash=_code_hash(loc.id, code), decided_at=_now(), decided_by=host.id, **_visitor_fields(d, invite=True))
    db.add(v)
    db.commit()
    if v.phone:
        ent = org_scope.entity_of_location(db, loc)
        messaging.notify_phone(db, v.phone, ent.country if ent else None, "visitor_invite",
                               lang=d.get("language") if d.get("language") in LANGS else (host.language or "en"),
                               name=v.name.split(" ")[0],
                               company=ent.name if ent else loc.name, date=f"{on:%d %b %Y}", code=code)
    return v, code


def find_by_code(db: Session, guard: Employee, location_id: int, code: str) -> Visitor:
    _desk(db, guard, location_id)
    loc = db.get(Location, location_id)
    v = (db.query(Visitor).filter(Visitor.location_id == location_id, Visitor.status == "expected",
                                  Visitor.code_hash == _code_hash(location_id, str(code or "")),
                                  Visitor.expected_on == local_now(loc).date()).first())
    if v is None:
        raise HTTPException(404, "No visitor expected today with this code")
    return v


def host_decide(db: Session, user: Employee, v: Visitor, allow: bool, note: str | None = None) -> Visitor:
    if user.id != v.host_id and not is_hr(user):
        raise HTTPException(403, "Only the person they are meeting (or HR) can answer")
    if v.status != "waiting":
        raise HTTPException(409, f"This visitor is already {v.status}")
    v.status = "allowed" if allow else "declined"
    v.decided_at, v.decided_by, v.host_note = _now(), user.id, _clean(note, 200)
    db.commit()
    return v


def let_in(db: Session, guard: Employee, v: Visitor, badge: str | None, safety_ok: bool, phone_ok: bool = False,
           code: str | None = None) -> Visitor:
    _desk(db, guard, v.location_id)
    if not safety_ok:
        raise _err("safety_ok", "Show the safety rules first and tick the box")
    if v.status == "expected":
        loc = db.get(Location, v.location_id)
        if not code or v.code_hash != _code_hash(v.location_id, code) or v.expected_on != local_now(loc).date():
            raise HTTPException(409, "Check the visitor's code first")
    elif v.status == "waiting":
        if not phone_ok:
            raise HTTPException(409, "The host has not allowed this visitor yet")
        v.decided_at, v.decided_by, v.host_note = _now(), guard.id, "Allowed on the phone (noted by the gate)"
    elif v.status != "allowed":
        raise HTTPException(409, f"This visitor is {v.status}")
    v.status, v.in_at, v.in_by, v.safety_ok, v.badge = "in", _now(), guard.id, True, _clean(badge, 20)
    v.code_hash = None
    db.commit()
    return v


def let_out(db: Session, guard: Employee, v: Visitor) -> Visitor:
    _desk(db, guard, v.location_id)
    if v.status != "in":
        raise HTTPException(409, "This visitor is not inside")
    v.status, v.out_at, v.out_by = "out", _now(), guard.id
    db.commit()
    return v


def cancel_visitor(db: Session, user: Employee, v: Visitor) -> Visitor:
    if user.id not in (v.host_id, v.created_by) and not is_hr(user) and v.location_id not in desk_site_ids(db, user):
        raise HTTPException(403, "Not your visitor")
    if v.status not in ("expected", "waiting", "allowed"):
        raise HTTPException(409, "Only a visitor not yet inside can be cancelled")
    v.status, v.code_hash = "cancelled", None
    db.commit()
    return v


def blank_old_visitors(db: Session, days: int = VISITOR_KEEP_DAYS) -> int:
    cut = _now() - timedelta(days=days)
    n = 0
    for v in db.query(Visitor).execution_options(skip_scope=True).filter(
            Visitor.created_at < cut, Visitor.blanked_at.is_(None)).limit(5000):
        path = photo_path(v)
        if path:
            try:
                os.remove(path)
            except OSError:
                pass
        v.name, v.phone, v.id_kind, v.id_last4, v.vehicle, v.photo_stored, v.code_hash = \
            "(removed)", None, None, None, None, None, None
        v.blanked_at = _now()
        n += 1
    db.commit()
    return n


def visitor_view(db: Session, v: Visitor, full: bool = True) -> dict:
    loc = v.location
    return {"id": v.id, "name": v.name, "company": v.company, "purpose": v.purpose, "people": v.people,
            "phone": v.phone if full else None, "id_kind": v.id_kind if full else None,
            "id_last4": v.id_last4 if full else None, "vehicle": v.vehicle,
            "host": {"id": v.host.id, "name": v.host.name} if v.host else None, "site": loc.name if loc else None,
            "location_id": v.location_id, "status": v.status, "badge": v.badge, "safety_ok": v.safety_ok,
            "expected_on": v.expected_on.isoformat() if v.expected_on else None, "host_note": v.host_note,
            "in_at": _local(loc, v.in_at), "out_at": _local(loc, v.out_at),
            "day": location_service.local_time(v.created_at, _tz(loc)).date().isoformat() if v.created_at else None,
            "photo": f"/api/gate/visitors/{v.id}/photo" if v.photo_stored and full else None,
            "blanked": bool(v.blanked_at)}


# ─────────────────────────────────────────────── material passes

def create_material(db: Session, user: Employee, d: dict) -> MaterialPass:
    from app.services import recruit_core as rc
    kind = d.get("kind")
    if kind not in MATERIAL_KINDS:
        raise _err("kind", "Returnable or non-returnable")
    loc_id = d.get("location_id")
    loc = db.get(Location, int(loc_id)) if str(loc_id or "").isdecimal() else site_of(db, user)
    if loc is None or not loc.is_active:
        raise _err("location_id", "Choose the site")
    purpose = _clean(d.get("purpose"), 300)
    if not purpose or len(purpose) < 3:
        raise _err("purpose", "Why the goods go out")
    _no_tags(d, ("purpose", "party", "carrier", "vehicle"))
    back = None
    if kind == "returnable":
        try:
            back = date.fromisoformat(str(d.get("expected_back") or ""))
        except ValueError:
            raise _err("expected_back", "When it comes back (a date)") from None
        if back < local_now(loc).date():
            raise _err("expected_back", "Not in the past")
        if back > local_now(loc).date() + timedelta(days=MAX_BACK_DAYS):
            raise _err("expected_back", "Within a year from today")
    items = d.get("items") or []
    if not items or len(items) > 50:
        raise _err("items", "Add 1 to 50 items")
    rows = []
    for i, it in enumerate(items):
        desc = _clean(it.get("description"), 200)
        if not desc:
            raise _err(f"items.{i}.description", "What it is")
        if "<" in desc or ">" in desc:
            raise _err(f"items.{i}.description", "Can't contain < or >")
        try:
            qty = float(it.get("qty") if it.get("qty") not in (None, "") else 1)
        except (TypeError, ValueError):
            raise _err(f"items.{i}.qty", "A number") from None
        if not math.isfinite(qty) or qty <= 0 or qty > 1_000_000:
            raise _err(f"items.{i}.qty", "More than 0, up to 1,000,000")
        unit = it.get("unit") or "nos"
        if unit not in UNITS:
            raise _err(f"items.{i}.unit", "Choose the unit")
        asset_id = _asset_id(db, it.get("asset_id"), f"items.{i}.asset_id", {r.asset_id for r in rows})
        rows.append(MaterialItem(description=desc, qty=qty, unit=unit, asset_id=asset_id))
    mp = MaterialPass(number=rc.next_number(db, MaterialPass, "MP"), location_id=loc.id, kind=kind, purpose=purpose,
                      party=_clean(d.get("party"), 150), carrier=_clean(d.get("carrier"), 100),
                      vehicle=_clean(d.get("vehicle"), 20), expected_back=back, requested_by=user.id, items=rows)
    if is_hr(user):                                   # HR's own pass needs nobody else
        mp.status, mp.approver_id, mp.decided_at = "approved", user.id, _now()
    db.add(mp)
    db.flush()
    if mp.status == "pending":
        boss = _approver_of(db, user)
        _tell(db, [boss.id] if boss else _hr_ids(db, mp.location_id), f"Material gate pass {mp.number}: {user.name}",
              f"{kind.replace('_', '-')}: {purpose}", "/gate?tab=approve", by=user.id)
    db.commit()
    return mp


def _asset_id(db: Session, raw, field: str, taken: set) -> int | None:
    """An asset on the pass: real, once per pass, and not already out on another open pass."""
    from app.models.asset import Asset
    if raw in (None, "", 0):
        return None
    if isinstance(raw, bool) or not str(raw).isdecimal():
        raise _err(field, "No such asset")
    aid = int(raw)
    if db.get(Asset, aid) is None:
        raise _err(field, "No such asset")
    if aid in taken:
        raise _err(field, "This asset is on the pass twice")
    other = (db.query(MaterialPass.number).join(MaterialItem, MaterialItem.pass_id == MaterialPass.id)
             .filter(MaterialItem.asset_id == aid, MaterialItem.back_qty < MaterialItem.qty,
                     MaterialPass.status.in_(("pending", "approved", "out", "part_back")),
                     or_(MaterialPass.kind == "returnable", MaterialPass.status != "out")).first())
    if other is not None:
        raise HTTPException(409, f"This asset is already on material pass {other[0]}")
    return aid


def may_approve_material(db: Session, user: Employee, mp: MaterialPass) -> bool:
    req = db.get(Employee, mp.requested_by) if mp.requested_by else None
    if is_hr(user):
        return True
    return req is not None and req.id != user.id and req.reporting_manager_id == user.id


def decide_material(db: Session, user: Employee, mp: MaterialPass, approve: bool, note: str | None = None) -> MaterialPass:
    if not may_approve_material(db, user, mp):
        raise HTTPException(403, "Only the requester's manager or HR can decide this")
    if mp.status != "pending":
        raise HTTPException(409, f"This material pass is already {mp.status.replace('_', ' ')}")
    mp.status = "approved" if approve else "rejected"
    mp.approver_id, mp.decided_at, mp.note = user.id, _now(), _clean(note, 300)
    _tell(db, [mp.requested_by], f"Material gate pass {mp.number} " + ("approved" if approve else "not approved"),
          mp.purpose + (f" — {mp.note}" if mp.note else ""), "/gate?tab=material", by=user.id)
    db.commit()
    return mp


def _asset_moves(db: Session, mp: MaterialPass, user: Employee, what: str, items) -> None:
    from app.models.asset import AssetMovement
    for it in items:
        if it.asset_id:
            db.add(AssetMovement(asset_id=it.asset_id, kind="moved", by_id=user.id, location_id=mp.location_id,
                                 note=f"Gate pass {mp.number}: {what}"[:300]))


def material_out(db: Session, guard: Employee, mp: MaterialPass) -> MaterialPass:
    _desk(db, guard, mp.location_id)
    if mp.status != "approved":
        raise HTTPException(409, "Only an approved material pass can go out")
    mp.status, mp.out_at, mp.out_by = "out", _now(), guard.id
    if mp.kind == "non_returnable":
        mp.closed_at = mp.out_at
    _asset_moves(db, mp, guard, "out" + (f" to {mp.party}" if mp.party else ""), mp.items)
    db.commit()
    return mp


def material_back(db: Session, guard: Employee, mp: MaterialPass, back: dict) -> MaterialPass:
    """back: {item_id: quantity that came back now}."""
    _desk(db, guard, mp.location_id)
    if mp.kind != "returnable" or mp.status not in ("out", "part_back"):
        raise HTTPException(409, "Nothing is due back on this pass")
    by_id = {it.id: it for it in mp.items}
    moved = []
    for k, q in (back or {}).items():
        it = by_id.get(int(k)) if str(k).strip().isdecimal() else None
        if it is None:
            raise _err("items", "An item that isn't on this pass")
        try:
            q = float(q or 0)
        except (TypeError, ValueError):
            raise _err("items", "A number") from None
        if not math.isfinite(q):
            raise _err("items", "A number")
        if q < 0 or it.back_qty + q > it.qty + 1e-9:
            raise _err("items", f"{it.description}: at most {it.qty - it.back_qty:g} more can come back")
        if q > 0:
            it.back_qty, it.back_at = it.back_qty + q, _now()
            moved.append(it)
    if not moved:
        raise _err("items", "Enter what came back")
    done = all(it.back_qty >= it.qty - 1e-9 for it in mp.items)
    mp.status = "back" if done else "part_back"
    mp.closed_at = _now() if done else None
    _asset_moves(db, mp, guard, "back", [it for it in moved if it.back_qty >= it.qty - 1e-9])
    db.commit()
    return mp


def cancel_material(db: Session, user: Employee, mp: MaterialPass) -> MaterialPass:
    if user.id != mp.requested_by and not is_hr(user):
        raise HTTPException(403, "Not your material pass")
    if mp.status not in ("pending", "approved"):
        raise HTTPException(409, "Only a pass not yet used can be cancelled")
    mp.status = "cancelled"
    db.commit()
    return mp


def check_overdue(db: Session, today: date | None = None) -> int:
    """Returnables past their date: the requester and the approver told once. Daily."""
    n = 0
    for mp in db.query(MaterialPass).filter(MaterialPass.kind == "returnable",
                                            MaterialPass.status.in_(("out", "part_back")),
                                            MaterialPass.warned_at.is_(None)):
        day = today or local_now(mp.location).date()
        if mp.expected_back and mp.expected_back < day:
            left = ", ".join(f"{it.description} {it.qty - it.back_qty:g} {it.unit}" for it in mp.items
                             if it.back_qty < it.qty)
            _tell(db, [mp.requested_by, mp.approver_id], f"Not back yet: material gate pass {mp.number}",
                  f"Due {mp.expected_back:%d %b} from {mp.party or 'outside'}: {left}"[:500], "/gate?tab=material")
            mp.warned_at = _now()
            n += 1
    db.commit()
    return n


def is_overdue(mp: MaterialPass, today: date | None = None) -> bool:
    today = today or local_now(mp.location).date()
    return bool(mp.kind == "returnable" and mp.status in ("out", "part_back") and mp.expected_back
                and mp.expected_back < today)


def material_view(db: Session, mp: MaterialPass) -> dict:
    loc = mp.location
    today = local_now(loc).date()
    approver = db.get(Employee, mp.approver_id) if mp.approver_id else None
    return {"id": mp.id, "number": mp.number, "kind": mp.kind, "purpose": mp.purpose, "party": mp.party,
            "carrier": mp.carrier, "vehicle": mp.vehicle, "site": loc.name if loc else None,
            "location_id": mp.location_id, "status": mp.status,
            "expected_back": mp.expected_back.isoformat() if mp.expected_back else None,
            "overdue": is_overdue(mp, today),
            "requested_by": {"id": mp.requester.id, "name": mp.requester.name} if mp.requester else None,
            "approver": approver.name if approver else None,
            "note": mp.note, "out_at": mp.out_at.isoformat() + "Z" if mp.out_at else None,
            "created_at": mp.created_at.isoformat() + "Z" if mp.created_at else None,
            "items": [{"id": it.id, "description": it.description, "qty": it.qty, "unit": it.unit,
                       "asset_id": it.asset_id, "back_qty": it.back_qty} for it in mp.items]}


# ─────────────────────────────────────────────── the desk, records, inbox

def desk(db: Session, guard: Employee, location_id: int) -> dict:
    """What the guard needs today at one site."""
    _desk(db, guard, location_id)
    loc = db.get(Location, location_id)
    today = local_now(loc).date()
    passes = (db.query(GatePass).filter(GatePass.location_id == location_id, or_(
        (GatePass.day == today) & GatePass.status.in_(("approved", "out", "back", "not_back")),
        GatePass.status.in_(("out", "not_back")) & (GatePass.day >= today - timedelta(days=1))))
        .order_by(GatePass.out_time).all())
    visitors = (db.query(Visitor).filter(Visitor.location_id == location_id, or_(
        Visitor.status.in_(("waiting", "allowed", "in")),
        (Visitor.status == "expected") & (Visitor.expected_on == today),
        (Visitor.status == "out") & (Visitor.out_at >= _utc(loc, datetime.combine(today, time(0)))),
        (Visitor.status == "declined") & (Visitor.decided_at >= _utc(loc, datetime.combine(today, time(0))))))
        .order_by(Visitor.created_at.desc()).limit(300).all())
    material = (db.query(MaterialPass).filter(MaterialPass.location_id == location_id,
                                              MaterialPass.status.in_(("approved", "out", "part_back")))
                .order_by(MaterialPass.id.desc()).limit(200).all())
    material = [m for m in material if m.status == "approved" or m.kind == "returnable"]
    return {"site": {"id": loc.id, "name": loc.name}, "today": today.isoformat(), "now": local_now(loc).strftime("%H:%M"),
            "passes": [pass_view(db, p, loc) for p in passes],
            "visitors": [visitor_view(db, v) for v in visitors],
            "material": [material_view(db, m) for m in material],
            "inside": inside(db, [location_id])}


def inside(db: Session, site_ids: list[int]) -> dict:
    """For an emergency: visitors inside and employees out on a pass."""
    vs = db.query(Visitor).filter(Visitor.location_id.in_(site_ids or [-1]), Visitor.status == "in").all()
    out = db.query(GatePass).filter(GatePass.location_id.in_(site_ids or [-1]),
                                    GatePass.status.in_(("out", "not_back"))).all()
    return {"visitors": [{"id": v.id, "name": v.name, "company": v.company, "people": v.people, "badge": v.badge,
                          "host": v.host.name if v.host else None, "site": v.location.name if v.location else None,
                          "in_at": _local(v.location, v.in_at)} for v in vs],
            "visitor_people": sum(v.people for v in vs),
            "employees_out": [{"id": p.id, "name": p.employee.name if p.employee else None, "kind": p.kind,
                               "out_at": _local(p.location, p.out_at), "back_time": p.back_time.strftime("%H:%M"),
                               "status": p.status} for p in out]}


def month_report(db: Session, year: int, month: int, site_id: int | None = None) -> list[dict]:
    """Passes per person in a month: count and minutes by kind."""
    if not 2000 <= year <= 2100 or not 1 <= month <= 12:
        raise _err("year", "A month between 2000 and 2100")
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    q = db.query(GatePass).filter(GatePass.day >= first, GatePass.day < nxt,
                                  GatePass.status.in_(("back", "not_back", "out")))
    if site_id:
        q = q.filter(GatePass.location_id == site_id)
    rows: dict[int, dict] = {}
    for p in q:
        r = rows.setdefault(p.employee_id, {"employee": {"id": p.employee_id, "name": p.employee.name if p.employee else None,
                                                         "code": p.employee.employee_code if p.employee else None},
                                            "passes": 0, "personal_minutes": 0, "official_minutes": 0,
                                            "medical_minutes": 0, "not_back": 0, "over_allowance": False})
        r["passes"] += 1
        r[f"{p.kind}_minutes"] += used_minutes(p)
        r["not_back"] += p.status == "not_back"
        r["over_allowance"] = r["over_allowance"] or p.over_allowance
    return sorted(rows.values(), key=lambda r: -(r["personal_minutes"] + r["official_minutes"] + r["medical_minutes"]))


def approvals_for(db: Session, user: Employee) -> dict:
    """What waits for this person: their reports' gate passes (HR: those with no manager), material passes,
    visitors at the gate for them."""
    q = db.query(GatePass).join(Employee, Employee.id == GatePass.employee_id).filter(
        GatePass.status == "pending", GatePass.employee_id != user.id)
    q = q.filter(or_(Employee.reporting_manager_id == user.id, Employee.reporting_manager_id.is_(None))) \
        if is_hr(user) else q.filter(Employee.reporting_manager_id == user.id)
    passes = [p for p in q.filter(GatePass.day >= local_now(None).date() - timedelta(days=1))
              .order_by(GatePass.day, GatePass.out_time).limit(200) if not _lapsed(p)]
    mq = db.query(MaterialPass).join(Employee, Employee.id == MaterialPass.requested_by).filter(
        MaterialPass.status == "pending", MaterialPass.requested_by != user.id)
    mq = mq.filter(or_(Employee.reporting_manager_id == user.id, Employee.reporting_manager_id.is_(None))) \
        if is_hr(user) else mq.filter(Employee.reporting_manager_id == user.id)
    material = mq.order_by(MaterialPass.id).limit(200).all()
    visitors = db.query(Visitor).filter(Visitor.host_id == user.id, Visitor.status == "waiting").all()
    return {"passes": passes, "material": material, "visitors": visitors}


def inbox_items(db: Session, user: Employee) -> list[dict]:
    from app.services.inbox import _emp, _iso, _overdue
    a = approvals_for(db, user)
    out = []
    for p in a["passes"]:
        out.append({"kind": "gate_pass", "id": p.id, "title": f"Gate pass: {p.employee.name if p.employee else ''}",
                    "subtitle": f"{p.kind} · {p.day:%d %b} {p.out_time:%H:%M}–{p.back_time:%H:%M}"
                                + (f" · {p.reason}" if p.reason else "")
                                + (" · past the short-leave hours" if p.over_allowance else ""),
                    "employee": _emp(p.employee), "created_at": _iso(p.created_at), "overdue": _overdue(p.created_at),
                    "link": "/gate?tab=approve",
                    "actions": [{"action": "approve", "method": "POST", "path": f"/api/gate/passes/{p.id}/approve",
                                 "needs_note": False},
                                {"action": "reject", "method": "POST", "path": f"/api/gate/passes/{p.id}/reject",
                                 "needs_note": True}]})
    for m in a["material"]:
        out.append({"kind": "material_pass", "id": m.id, "title": f"Material gate pass {m.number}",
                    "subtitle": f"{m.kind.replace('_', '-')} · {m.purpose}"[:200], "employee": _emp(m.requester),
                    "created_at": _iso(m.created_at), "overdue": _overdue(m.created_at), "link": "/gate?tab=approve",
                    "actions": [{"action": "approve", "method": "POST", "path": f"/api/gate/material/{m.id}/approve",
                                 "needs_note": False},
                                {"action": "reject", "method": "POST", "path": f"/api/gate/material/{m.id}/reject",
                                 "needs_note": True}]})
    for v in a["visitors"]:
        out.append({"kind": "visitor", "id": v.id, "title": f"Visitor at the gate: {v.name}",
                    "subtitle": " · ".join(x for x in (v.company, v.purpose) if x) or "To meet you",
                    "employee": None, "created_at": _iso(v.created_at), "overdue": False, "link": "/gate?tab=visitors",
                    "actions": [{"action": "approve", "method": "POST", "path": f"/api/gate/visitors/{v.id}/allow",
                                 "needs_note": False},
                                {"action": "reject", "method": "POST", "path": f"/api/gate/visitors/{v.id}/decline",
                                 "needs_note": True}]})
    return out


def staff(db: Session) -> list[dict]:
    rows = db.query(Employee).filter(Employee.gate_location_id.isnot(None), Employee.is_active == True)  # noqa: E712
    return [{"id": e.id, "name": e.name, "code": e.employee_code, "location_id": e.gate_location_id,
             "site": db.get(Location, e.gate_location_id).name if db.get(Location, e.gate_location_id) else None}
            for e in rows.order_by(Employee.name)]


def set_staff(db: Session, emp: Employee, location_id: int | None) -> Employee:
    if location_id is not None and db.get(Location, location_id) is None:
        raise _err("location_id", "No such site")
    emp.gate_location_id = location_id
    db.commit()
    return emp


def counts(db: Session, user: Employee) -> dict:
    a = approvals_for(db, user)
    return {"to_approve": len(a["passes"]) + len(a["material"]), "visitors_waiting": len(a["visitors"])}

