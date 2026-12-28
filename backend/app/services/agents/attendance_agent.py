"""58 (47 C): the Attendance Agent. Each morning (06:00 site time unless HR changes it) it reads yesterday at each
site with TimeGuard's rules and leaves the day's routine work in the Agent Inbox. The rules decide; people approve.

  missing check-out           Add Check-out: the last camera sighting after check-in, else the shift's end   approve
  overtime of 3 h or more     Ask the Manager to confirm it in Timesheets (overtime is never approved here)   approve
  the month's 4th late day    Send Reminder: in the app, to the person and their manager                     approve
  a correction waiting 2 days Remind the Approver, in the app                                                act
  off-shift or other-site     a note
  the day in short            one item for company-wide HR; the AI writes its words when it answers

Nothing here pays, deducts or messages anyone on WhatsApp. A check-out goes through the correction path
(routers/corrections.apply_approved), audited with the HR who approved it and "via attendance_agent".
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func

from app.services import agent_runtime as rt
from app.services import location_service, timeguard

KEY = "attendance_agent"
LOOK_BACK_DAYS = 3          # yesterday and the two days before: a missed morning is caught the next day
CORRECTION_WAIT_DAYS = 2
SETTLE_HOURS = 2            # a shift that ended less than this ago may still get its check-out
MAX_SHIFT_HOURS = 16        # a longer day is left to HR (corrections.MAX_HOURS)
NOTE_RULES = ("off_shift", "other_site")
ORDER = ("checkout", "overtime", "correction", "lateness", "note")


def _groups(ctx: rt.Context) -> dict:
    """Active staff by their site's timezone (only ctx.zones when the run is for some sites)."""
    from app.models.employee import Employee
    db = ctx.db
    default = location_service.default_location(db)
    out = defaultdict(list)
    for emp in db.query(Employee).execution_options(skip_scope=True).filter(Employee.is_active == True):  # noqa: E712
        tz = location_service.timezone_for(db, emp, default)
        if ctx.zones is None or tz in ctx.zones:
            out[tz].append(emp)
    return out


def _hm(t) -> str:
    return t.strftime("%H:%M")


def _checkout(db, emp_id: int, day: date, shifts, now: datetime):
    """(check-out datetime, where it came from) for a day with a check-in and no check-out, or (None, why not)."""
    from app.models.attendance import AttendanceLog, AttendancePunch
    log = db.query(AttendanceLog).filter(AttendanceLog.employee_id == emp_id, AttendanceLog.date == day).first()
    if log is None or log.login_time is None or log.logout_time is not None:
        return None, None
    policy = shifts.policy(emp_id, day)
    ends = policy.ends_at(day)
    if now < ends + timedelta(hours=SETTLE_HOURS):
        return None, None                                   # a night shift may still be checking out
    seen = (db.query(func.max(AttendancePunch.punched_at))
            .filter(AttendancePunch.log_id == log.id, AttendancePunch.kind == "sighting",
                    AttendancePunch.punched_at > log.login_time).scalar())
    at, why = (seen, f"the last camera sighting at {_hm(seen)}") if seen else \
              (ends, f"the end of the {policy.name} shift ({_hm(ends)})")
    if at <= log.login_time:
        return None, f"{why} is not after the check-in"
    if at - log.login_time > timedelta(hours=MAX_SHIFT_HOURS):
        return None, f"{why} would make a day of more than {MAX_SHIFT_HOURS} h"
    return at, why


def _candidates(ctx: rt.Context, tz: str, emps: list) -> tuple[list[dict], dict]:
    from app.models.attendance import AttendanceLog
    from app.models.timesheet import AttendanceCorrection
    from app.services.shift_service import ShiftResolver
    db = ctx.db
    now = location_service.now_in(tz)
    day = now.date() - timedelta(days=1)
    first = day - timedelta(days=LOOK_BACK_DAYS - 1)
    ids = [e.id for e in emps]
    names = {e.id: e.name for e in emps}
    shifts = ShiftResolver(db)
    found = timeguard.find_exceptions(db, ids, first.replace(day=1), day, now.date(), "open", shifts)
    out = []
    for e in found:
        when = date.fromisoformat(e["date"])
        if not first <= when <= day:
            continue
        name, emp_id, label = e["employee_name"], e["employee_id"], f"{when:%a %d %b}"
        base = {"employee_id": emp_id, "day": when, "key": e["key"]}
        if e["rule"] == "missing_checkout":
            at, why = _checkout(db, emp_id, when, shifts, now)
            if at is not None:
                out.append({**base, "kind": "checkout", "action": "add_checkout",
                            "params": {"logout_time": _hm(at), "why": why},
                            "title": f"{name}, {label}: add check-out {_hm(at)}",
                            "detail": f"{e['detail']}. Suggested check-out: {_hm(at)}, from {why}. Approving sets it "
                                      "through a correction (audited); they see it in the app.",
                            "evidence": [{"label": "Check-out from", "value": why}]})
            elif why:
                out.append({**base, "kind": "note", "title": f"{name}, {label}: no check-out",
                            "detail": f"{e['detail']}; {why}. Set the times in Timesheets."})
        elif e["rule"] == "overtime_spike":
            out.append({**base, "kind": "overtime", "action": "ask_manager", "params": {"minutes": e.get("minutes")},
                        "title": f"{name}, {label}: {e['detail']}",
                        "detail": "Asks their manager, in the app, to confirm it in Timesheets → Exceptions. "
                                  "Overtime is never approved or paid from here."})
        elif e["rule"] == "repeated_lateness":
            days = [date.fromisoformat(d) for d in e.get("days", [])]
            month = f"{when:%B}"
            text = (f"You came in late on {len(days)} days in {month}: " + ", ".join(f"{d:%d %b}" for d in days)
                    + ". Please be on time; talk to your manager or HR if something makes it hard.")
            out.append({**base, "kind": "lateness", "action": "send_late_reminder", "params": {"text": text},
                        "title": f"{name}: late {len(days)} days in {month}",
                        "detail": f"Reminder to send in the app (their manager gets a copy): \"{text}\"",
                        "evidence": [{"label": "Rule", "value": e["detail"]}]})
        elif e["rule"] in NOTE_RULES:
            out.append({**base, "kind": "note", "title": f"{name}, {label}: {e['title'].lower()}",
                        "detail": f"{e['detail']}. Nothing to do unless it looks wrong."})
    cutoff = datetime.utcnow() - timedelta(days=CORRECTION_WAIT_DAYS)
    for c in (db.query(AttendanceCorrection).filter(AttendanceCorrection.status == "pending",
                                                    AttendanceCorrection.employee_id.in_(ids or [-1]),
                                                    AttendanceCorrection.created_at <= cutoff)):
        waited = (datetime.utcnow() - c.created_at).days
        out.append({"employee_id": c.employee_id, "day": c.date, "key": f"corr:{c.id}", "kind": "correction",
                    "action": "remind_approver", "params": {"correction_id": c.id},
                    "title": f"{names.get(c.employee_id, 'Someone')}'s correction for {c.date:%d %b} waits {waited} days",
                    "detail": "Reminds the person who decides it (their manager, else HR), in the app."})
    present = (db.query(func.count(AttendanceLog.id))
               .filter(AttendanceLog.date == day, AttendanceLog.employee_id.in_(ids or [-1]),
                       AttendanceLog.login_time.isnot(None)).scalar())
    return out, {"day": day, "present": present, "staff": len(ids),
                 "exceptions": [e for e in found if e["date"] == day.isoformat()]}


def _summary(ctx: rt.Context, tz: str, many: bool, new: list[dict], info: dict, left: int) -> None:
    day, n = info["day"], Counter(c["kind"] for c in new)
    waits = sum(1 for c in new if c.get("action") and min(ctx.level, ACTIONS[c["action"]].max_level) == 1)
    words = timeguard.summarise(ctx.db, info["exceptions"], day, day)
    where = f" ({tz})" if many else ""
    ctx.suggest(key=f"day:{tz}:{day}", day=day, title=f"{day:%a %d %b}{where}: {info['present']} of {info['staff']} present",
                detail=words["summary"],
                evidence=[{"label": "Check-outs to add", "value": str(n["checkout"])},
                          {"label": "Overtime to confirm", "value": str(n["overtime"])},
                          {"label": "Late reminders", "value": str(n["lateness"])},
                          {"label": "Corrections waiting", "value": str(n["correction"])},
                          {"label": "Notes", "value": str(n["note"])},
                          {"label": "Waiting for you", "value": str(waits)},
                          *([{"label": "Left for the next run", "value": str(left)}] if left else []),
                          {"label": "Written by", "value": "AI (the rules chose the items)" if words["ai"] else "Rules"}])


def run(ctx: rt.Context) -> None:
    from app.models.agent import AgentItem
    groups = sorted(_groups(ctx).items())
    days = []
    for n, (tz, emps) in enumerate(groups):
        cands, info = _candidates(ctx, tz, emps)
        keys = [c["key"] for c in cands]
        seen = {k for (k,) in ctx.db.query(AgentItem.dedupe_key).filter(AgentItem.agent == KEY,
                                                                          AgentItem.dedupe_key.in_(keys or ["-"]))}
        new = sorted((c for c in cands if c["key"] not in seen), key=lambda c: ORDER.index(c["kind"]))
        room = max(0, rt.MAX_ITEMS - ctx.made - (len(groups) - n))   # a place kept for each day in short
        for c in new[:room]:
            ctx.suggest(employee_id=c["employee_id"], day=c["day"], key=c["key"], title=c["title"],
                        detail=c.get("detail"), evidence=c.get("evidence"), action=c.get("action"),
                        params=c.get("params"))
        if info["staff"]:                                        # made last, so the Inbox shows it first
            _summary(ctx, tz, len(groups) > 1, new, info, max(0, len(new) - room))
        days.append(info["day"])
    ctx.summary = f"{ctx.made} item(s); checked " + (", ".join(sorted({f"{d:%d %b}" for d in days})) or "no site")


# ─────────────────────────────────────────────────────────────────────────── actions (after HR's Approve)

def _person(db, item):
    from app.models.employee import Employee
    emp = db.get(Employee, item.employee_id) if item.employee_id else None
    if emp is None:
        raise rt.ActionSkipped("The person is no longer here: no change made")
    return emp


def _manager(db, emp):
    from app.models.employee import Employee
    if not emp.reporting_manager_id:
        return None
    return db.query(Employee).filter(Employee.id == emp.reporting_manager_id, Employee.is_active == True).first()  # noqa: E712


def add_checkout(db, item, actor) -> str:
    from app.models.attendance import AttendanceLog
    from app.models.timesheet import AttendanceCorrection
    from app.routers import corrections
    from app.services import timesheet_service
    from app.services.day_edit import current_times
    emp, day, at = _person(db, item), item.day, (item.params or {}).get("logout_time")
    log = db.query(AttendanceLog).filter(AttendanceLog.employee_id == emp.id, AttendanceLog.date == day).first()
    if log is None or log.login_time is None:
        raise rt.ActionSkipped("The day has no check-in any more: no change made")
    if log.logout_time is not None:
        raise rt.ActionSkipped(f"Already has a check-out ({_hm(log.logout_time)}): no change made")
    if db.query(AttendanceCorrection.id).filter(AttendanceCorrection.employee_id == emp.id, AttendanceCorrection.date == day,
                                                AttendanceCorrection.status == "pending").first():
        raise rt.ActionSkipped("They asked for a correction of this day: decide that one in Timesheets")
    timesheet_service.ensure_can_decide(actor, emp.id, db, "attendance")
    was = current_times(db, emp.id, day)
    hm = lambda v: datetime.strptime(v, "%H:%M").time() if v else None  # noqa: E731
    c = AttendanceCorrection(employee_id=emp.id, date=day, original=was, status="pending",
                             reason=f"Attendance Agent: no check-out; {(item.params or {}).get('why') or 'suggested'}",
                             login_time=hm(was.get("login_time")), lunch_time=hm(was.get("lunch_time")), logout_time=hm(at))
    db.add(c)
    db.flush()
    corrections.apply_approved(db, c, actor, "Approved from the Agent Inbox", via=KEY, whatsapp=False)
    return f"{emp.name}, {day:%d %b}: check-out set to {at}"


def ask_manager(db, item, actor) -> str:
    from app.services.notification_service import notify
    emp = _person(db, item)
    mgr = _manager(db, emp)
    if mgr is None:
        raise rt.ActionSkipped(f"{emp.name} has no manager: check it yourself in Timesheets → Exceptions")
    mins = (item.params or {}).get("minutes") or 0
    notify(db, mgr.id, title="Please Confirm Overtime",
           message=f"{emp.name} worked {mins // 60} h {mins % 60:02d} m overtime on {item.day:%d %b}. "
                   "Mark it OK or Actioned in Timesheets → Exceptions.",
           category="attendance", link="/timesheets", created_by=getattr(actor, "id", None), commit=False)
    return f"Asked {mgr.name} to confirm the overtime"


def send_late_reminder(db, item, actor) -> str:
    from app.services.notification_service import notify
    emp = _person(db, item)
    text = (item.params or {}).get("text") or "Please be on time."
    by = getattr(actor, "id", None)
    notify(db, emp.id, title="Late Arrivals This Month", message=text, category="attendance", link="/attendance",
           created_by=by, commit=False)
    mgr = _manager(db, emp)
    if mgr is not None:
        notify(db, mgr.id, title=f"{emp.name}: Late Arrivals", message=f"Sent to {emp.name}: {text}",
               category="attendance", link="/timesheets", created_by=by, commit=False)
    return f"Reminder sent in the app to {emp.name}" + (f" and {mgr.name}" if mgr else "")


def remind_approver(db, item, actor) -> str:
    from app.models.timesheet import AttendanceCorrection
    from app.routers import corrections
    from app.services.notification_service import notify
    c = db.get(AttendanceCorrection, (item.params or {}).get("correction_id"))
    if c is None or c.status != "pending":
        raise rt.ActionSkipped("Already decided: no reminder sent")
    from app.services import approval_routes                 # §78 A: a routed request's current step
    who = (approval_routes.approvers_of(db, approval_routes.open_flow(db, "correction", c.id))
           or corrections._approvers(db, c.employee))
    if not who:
        raise rt.ActionSkipped("Nobody to remind: no manager or HR Head for them")
    for a in who:
        notify(db, a.id, title="Correction Request Waiting",
               message=f"{c.employee.name} asked on {c.created_at:%d %b} to change {c.date:%d %b}; it still waits for you.",
               category="attendance", link="/timesheets", created_by=getattr(actor, "id", None), commit=False)
    return "Reminded " + ", ".join(a.name for a in who)


ACTIONS = {
    "add_checkout": rt.ActionSpec(add_checkout, "Add Check-out", max_level=1),
    "ask_manager": rt.ActionSpec(ask_manager, "Ask the Manager", max_level=1),
    "send_late_reminder": rt.ActionSpec(send_late_reminder, "Send Reminder", max_level=1),
    "remind_approver": rt.ActionSpec(remind_approver, "Remind the Approver", max_level=2),
}

rt.register(rt.AgentSpec(
    key=KEY, name="Attendance Agent",
    description="Each morning reads yesterday at every site: suggests missing check-outs, asks managers to confirm big "
                "overtime, drafts late reminders, chases corrections waiting 2 days. Never touches pay.",
    run=run, actions=ACTIONS, schedule="Daily, each site's own time", default_level=1, site_hour=6))
