"""
TimeGuard: attendance exceptions to look at before payroll.

Rules first (deterministic, explainable), computed on read from the punches
and day summaries, so they always reflect the data as it is now:

  outside_geofence    a punch recorded flagged (lenient geofence)             high
  impossible_travel   two GPS punches the same day > 1 km apart, faster
                      than 150 km/h                                           high
  off_shift           check-in > 3 h before the shift starts, or check-out
                      > 4 h after it ends                                     medium
  overtime_spike      >= 3 h overtime in a day                                medium
  repeated_lateness   more late days in a calendar month than the company allows
                      (payroll's LATE_ALLOWED_PER_MONTH, 3: so from the 4th)  medium
  missing_checkout    a past day with a check-in and no check-out            medium
  low_face_score      a punch accepted with a face match below 0.55          low
  spoof_suspected     a punch whose face failed the liveness check
                      (a photo or a screen held up to the camera)             high
  device_clock        an offline punch from a phone whose clock was off
                      by more than 5 minutes                                  medium
  other_site          punched at the kiosk of a site that isn't theirs        low
  late_sync           an offline punch that arrived > 12 h after it was taken low

A flagged punch counts under the rule for each of its flag_codes (punches from
before Phase 4 have none and were only ever flagged by the geofence).

Each exception has a stable `key`, so HR's / the manager's verdict
(TimeguardReview: "ok" or "actioned") sticks to it across page loads.

summarise() turns a list into a short digest: by the AI model (the Ollama
server and model chosen on the AI settings window, services/ai_model) when it
answers, otherwise a plain rule-based summary. summarise_stream() is the same
as server-sent events, so the page shows the words as they come.

Why it is built this way (measured on the Ollama server, 11 Nov 2026): a model
swap costs 14-49 s to load, a 2.7k-token prompt ~16 s, and output runs at ~9
tokens/s, while the gateway in front of the server cuts any request off after
~90 s. That gateway (Cloudflare) also holds a streamed answer back until it
is (nearly) complete, so what keeps the summary under 90 s is a short
answer: 3-5 one-line bullets (~20 s at 9 tokens/s), capped at SUMMARY_TOKENS,
from a compact prompt (one line per person and rule, not per exception). The
HRMS still streams to the browser, with keep-alives while the model is silent,
so its own proxies never time out.
"""
import json
import queue
import threading
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, defer

from app.core.config import settings
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.employee import Employee
from app.models.timesheet import TimeguardReview
from app.services import geofence
from app.services.attendance_status import live_flags, steady_policy
from app.services.shift_service import ShiftResolver

TRAVEL_MIN_M = 1000
TRAVEL_MAX_KMH = 150
EARLY_HOURS = 3
LATE_HOURS = 4
OVERTIME_SPIKE_MIN = 180
SUMMARY_TOKENS = 300          # a safety cap: 3-5 one-line bullets are ~150-200 tokens
SUMMARY_GROUPS = 40           # person x rule lines sent to the model
KEEPALIVE_SECONDS = 10        # while the model loads, keep proxies from closing the stream


def lateness_days() -> int:
    """Late days in a month that make "repeated lateness": one more than the
    company allows without a pay cut (LATE_ALLOWED_PER_MONTH)."""
    return max(1, settings.LATE_ALLOWED_PER_MONTH + 1)
LOW_FACE = 0.55
LATE_SYNC_HOURS = 12
FLAG_RULES = {"geofence": "outside_geofence", "liveness": "spoof_suspected",
              "clock": "device_clock", "other_site": "other_site", "induction": "induction_missing",
              "network": "off_network"}

RULES = {
    "outside_geofence": ("Punch outside the geofence", "high"),
    "impossible_travel": ("Impossible travel between punches", "high"),
    "off_shift": ("Punch far outside shift hours", "medium"),
    "overtime_spike": ("Overtime spike", "medium"),
    "repeated_lateness": ("Repeated lateness", "medium"),
    "missing_checkout": ("Missing check-out", "medium"),
    "low_face_score": ("Low face match", "low"),
    "spoof_suspected": ("Possible photo or screen (liveness)", "high"),
    "device_clock": ("Phone clock was wrong", "medium"),
    "other_site": ("Punched at another site's kiosk", "low"),
    "late_sync": ("Offline punch sent late", "low"),
    "factory_limit": ("Factories Act hours limit", "high"),
    "unapproved_ot": ("Overtime without approval", "medium"),
    "midday_ban": ("Outdoor work in the midday ban", "high"),
    "camera_down": ("Camera was offline at check-in time", "medium"),
    "induction_missing": ("Worked before the safety induction", "high"),     # Phase 11 D
    "off_network": ("Punched off the office network", "low"),                # 45 C
}
KEY_PREFIX = {"outside_geofence": "geo", "spoof_suspected": "spoof", "device_clock": "clock", "other_site": "site",
              "induction_missing": "ind", "off_network": "net"}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _hm(dt):
    return dt.strftime("%H:%M")


def _exc(rule, key, emp, day, detail):
    title, severity = RULES[rule]
    return {"key": key, "rule": rule, "title": title, "severity": severity,
            "employee_id": emp.id, "employee_name": emp.name, "date": day.isoformat(), "detail": detail}


def find_exceptions(db: Session, employee_ids: list[int] | None, start: date, end: date, today: date,
                    status: str = "open", shifts: ShiftResolver | None = None) -> list[dict]:
    """Exceptions for `employee_ids` (None = everyone) on start..end.
    status: "open" = not yet reviewed, "all" = with their reviews."""
    q = (db.query(AttendanceLog).options(defer(AttendanceLog.apps_used))
         .filter(AttendanceLog.date >= start, AttendanceLog.date <= end))
    if employee_ids is not None:
        q = q.filter(AttendanceLog.employee_id.in_(employee_ids or [-1]))
    logs = q.order_by(AttendanceLog.employee_id, AttendanceLog.date).all()
    if not logs:
        return []
    emp_ids = sorted({l.employee_id for l in logs})
    employees = {e.id: e for e in db.query(Employee).filter(Employee.id.in_(emp_ids)).all()}
    punches = defaultdict(list)
    # The punches of exactly those logs: joined on the same filters (not an IN list of every log id),
    # and only the ones a rule below can use (flagged, offline, a face match, GPS, a break). An ordinary
    # camera sighting or in/out punch raises nothing, and loading every one of them (hundreds of thousands
    # for a month of a big site) was most of the time.
    pq = (db.query(AttendancePunch).join(AttendanceLog, AttendanceLog.id == AttendancePunch.log_id)
          .filter(AttendanceLog.date >= start, AttendanceLog.date <= end)
          .filter(or_(AttendancePunch.flagged == True, AttendancePunch.offline == True,  # noqa: E712
                      AttendancePunch.face_score < LOW_FACE,
                      and_(AttendancePunch.lat.isnot(None), AttendancePunch.lng.isnot(None)),
                      AttendancePunch.kind.in_(("break_start", "break_end")))))
    if employee_ids is not None:
        pq = pq.filter(AttendanceLog.employee_id.in_(employee_ids or [-1]))
    for p in pq.order_by(AttendancePunch.punched_at, AttendancePunch.id):
        punches[p.log_id].append(p)
    shifts = (shifts or ShiftResolver(db)).prefetch(emp_ids)

    out = []
    late_days = defaultdict(list)          # (emp, year, month) -> [days]
    # Phase 6 B: factory entities' daily limits and overtime approved before it was worked
    from app.services import india_compliance, org_scope
    factory_rules, approved, ban_rules = {}, {}, {}
    from app.services import gulf_payroll
    factory_ids = []
    # 34 S: the entity, its rules and whether it is a factory depend only on the person's site: once per site
    site: dict = {}
    for emp_id in emp_ids:
        emp = employees.get(emp_id)
        if emp is None:
            continue
        if emp.location_id not in site:
            ent = org_scope.entity_of(db, emp)
            site[emp.location_id] = (ent, india_compliance.rules_of(ent), gulf_payroll.is_gulf(ent),
                                     india_compliance.factory_for(db, emp, ent))
        ent, r, gulf, factory = site[emp.location_id]
        if emp.outdoor and gulf and r.get("midday_ban_mode", "off") != "off":
            ban_rules[emp_id] = r
        if factory:
            factory_rules[emp_id] = r
            if r.get("ot_requires_approval"):
                factory_ids.append(emp_id)
    if factory_ids:                     # one query for everyone, not one a person
        approved = india_compliance.approved_ot_hours_many(db, factory_ids, start, end)
    steady: dict = {}                     # 34 S: the shift once per person when it doesn't change by day
    for log in logs:
        emp = employees.get(log.employee_id)
        if emp is None:
            continue
        day = log.date
        if emp.id not in steady:
            steady[emp.id] = steady_policy(shifts, emp.id, start)
        policy = steady[emp.id] or shifts.policy(emp.id, day)
        day_punches = punches.get(log.id, [])

        for p in day_punches:
            what = f"{_hm(p.punched_at)} {p.kind.replace('_', ' ')}"
            if p.flagged:
                codes = p.flag_codes.split(",") if p.flag_codes else ["geofence"]
                for code in codes:
                    rule = FLAG_RULES.get(code)
                    if rule:
                        out.append(_exc(rule, f"{KEY_PREFIX[rule]}:{p.id}", emp, day,
                                        f"{what}: {p.flag_reason or 'outside the site'}"))
            if p.offline and p.captured_at is not None and p.created_at is not None:
                taken = p.captured_at.replace(tzinfo=None) if p.captured_at.tzinfo is None                     else p.captured_at.astimezone(timezone.utc).replace(tzinfo=None)
                hours = (p.created_at - taken).total_seconds() / 3600
                if hours > LATE_SYNC_HOURS:
                    out.append(_exc("late_sync", f"sync:{p.id}", emp, day,
                                    f"{what} taken offline, sent {hours:.0f} h later"))
            if p.face_score is not None and p.face_score < LOW_FACE:
                out.append(_exc("low_face_score", f"face:{p.id}", emp, day,
                                f"{_hm(p.punched_at)} {p.kind.replace('_', ' ')} accepted with a face match of {p.face_score:.2f}"))

        gps = [p for p in day_punches if p.lat is not None and p.lng is not None]
        for a, b in zip(gps, gps[1:]):
            metres = geofence.haversine_m(a.lat, a.lng, b.lat, b.lng)
            seconds = max(60.0, (b.punched_at - a.punched_at).total_seconds())
            kmh = metres / 1000 / (seconds / 3600)
            if metres > TRAVEL_MIN_M and kmh > TRAVEL_MAX_KMH:
                out.append(_exc("impossible_travel", f"travel:{b.id}", emp, day,
                                f"{geofence.fmt_distance(metres)} between {_hm(a.punched_at)} and {_hm(b.punched_at)} "
                                f"(about {kmh:.0f} km/h)"))

        start_at = policy.at(day, policy.start)
        if log.login_time and log.login_time < start_at - timedelta(hours=EARLY_HOURS):
            out.append(_exc("off_shift", f"early:{log.id}", emp, day,
                            f"Checked in at {_hm(log.login_time)}; the {policy.name} shift starts at {_hm(start_at)}"))
        ends = policy.ends_at(day)
        if log.logout_time and log.logout_time > ends + timedelta(hours=LATE_HOURS):
            out.append(_exc("off_shift", f"lateout:{log.id}", emp, day,
                            f"Checked out at {_hm(log.logout_time)}; the {policy.name} shift ends at {_hm(ends)}"))

        is_late, _, overtime = live_flags(log, policy) if log.login_time else (False, False, 0)
        if overtime >= OVERTIME_SPIKE_MIN:
            out.append({**_exc("overtime_spike", f"ot:{log.id}", emp, day,
                                f"{overtime // 60} h {overtime % 60:02d} m overtime"), "minutes": overtime})
        rules = factory_rules.get(emp.id)
        if rules is not None:
            for b in india_compliance.day_breaches(log, rules):
                out.append(_exc("factory_limit", f"factory:{b['rule']}:{log.id}", emp, day, b["text"].capitalize()))
            if emp.id in approved and overtime > 0:
                extra = overtime - int(round(approved[emp.id].get(day, 0.0) * 60))
                if extra > 0:
                    out.append(_exc("unapproved_ot", f"unapproved_ot:{log.id}", emp, day,
                                    f"{extra // 60} h {extra % 60:02d} m overtime not approved before; not paid"))
        if emp.id in ban_rules and log.login_time:
            w = gulf_payroll.ban_window(ban_rules[emp.id], day)
            if w is not None:
                ws, we = w
                out_at = log.logout_time or (log.login_time if day < today else None)
                worked_through = log.login_time < we and (out_at is None or out_at > ws)
                breaks = [p for p in day_punches if p.kind in ("break_start", "break_end")]
                covered = any(a.kind == "break_start" and b.kind == "break_end" and a.punched_at <= ws
                              and b.punched_at >= we for a, b in zip(breaks, breaks[1:]))
                if worked_through and not covered:
                    out.append(_exc("midday_ban", f"ban:{log.id}", emp, day,
                                    f"Outdoor worker on duty {ws:%H:%M}–{we:%H:%M} (midday ban), "
                                    f"checked in {_hm(log.login_time)}"))
        if is_late:
            late_days[(emp.id, day.year, day.month)].append(day)
        if log.login_time and not log.logout_time and day < today:
            out.append(_exc("missing_checkout", f"noout:{log.id}", emp, day,
                            f"Checked in at {_hm(log.login_time)} and never checked out"))

    for (emp_id, y, m), days in late_days.items():
        if len(days) >= lateness_days():
            out.append({**_exc("repeated_lateness", f"lateness:{emp_id}:{y}-{m:02d}", employees[emp_id], max(days),
                                f"Late on {len(days)} days in {date(y, m, 1):%B %Y} "
                                f"({settings.LATE_ALLOWED_PER_MONTH} allowed): "
                                + ", ".join(f"{d:%d %b}" for d in sorted(days))),
                        "days": [d.isoformat() for d in sorted(days)]})

    out.extend(camera_down_exceptions(db, employee_ids, start, end, {l.employee_id: l for l in logs}, logs))

    reviews = {r.key: r for r in db.query(TimeguardReview)
               .filter(TimeguardReview.key.in_([e["key"] for e in out])).all()} if out else {}
    for e in out:
        r = reviews.get(e["key"])
        e["review"] = ({"status": r.status, "note": r.note, "by": r.reviewer.name if r.reviewer else None,
                        "at": r.reviewed_at.isoformat()} if r else None)
    if status == "open":
        out = [e for e in out if e["review"] is None]
    out.sort(key=lambda e: (SEVERITY_ORDER[e["severity"]], e["date"], e["employee_name"] or ""), reverse=False)
    return out


def camera_down_exceptions(db: Session, employee_ids, start: date, end: date, _by_emp, logs) -> list[dict]:
    """Phase 7 A: an entry (or both-way) camera / machine was offline when someone's
    shift started, and they have no check-in, or a late one: probably the camera,
    not the person. HR checks it before marking them absent or late."""
    from zoneinfo import ZoneInfo

    from app.models.device import Camera, DeviceOutage
    from app.models.location import Location
    q = (db.query(DeviceOutage).join(Camera, Camera.id == DeviceOutage.camera_id)
         .filter(Camera.direction.in_(("entry", "both")),
                 DeviceOutage.started_at <= datetime.combine(end, time.max) + timedelta(hours=14),
                 (DeviceOutage.ended_at.is_(None))
                 | (DeviceOutage.ended_at >= datetime.combine(start, time.min) - timedelta(hours=14))))
    outages = q.all()
    if not outages:
        return []
    have = {(l.employee_id, l.date): l for l in logs}
    shifts = ShiftResolver(db)
    out = []
    default_loc = db.query(Location.id).filter(Location.is_default == True).scalar()  # noqa: E712
    for o in outages:
        loc = db.get(Location, o.location_id) if o.location_id else None
        if loc is None:
            continue
        tz = ZoneInfo(loc.timezone)
        utc = ZoneInfo("UTC")
        s_local = o.started_at.replace(tzinfo=utc).astimezone(tz).replace(tzinfo=None)
        e_local = (o.ended_at.replace(tzinfo=utc).astimezone(tz).replace(tzinfo=None) if o.ended_at
                   else datetime.now(tz).replace(tzinfo=None))
        q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
        q = q.filter((Employee.location_id == loc.id) | (Employee.location_id.is_(None)) if loc.id == default_loc
                     else Employee.location_id == loc.id)
        if employee_ids is not None:
            q = q.filter(Employee.id.in_(employee_ids or [-1]))
        people = q.all()
        day = max(start, s_local.date())
        while day <= min(end, e_local.date()):
            for emp in people:
                p = shifts.policy(emp.id, day)
                if p.is_off(day):
                    continue
                begins = p.at(day, p.start)
                if not (s_local - timedelta(minutes=60) <= begins <= e_local + timedelta(minutes=60)):
                    continue
                log = have.get((emp.id, day))
                if log is not None and log.login_time is not None and log.login_time <= p.late_after(day):
                    continue
                what = ("no check-in" if log is None or log.login_time is None
                        else f"checked in late at {_hm(log.login_time)}")
                cam = o.camera.name if o.camera else "a camera"
                until = f"{e_local:%H:%M}" if o.ended_at else "now"
                out.append(_exc("camera_down", f"camdown:{o.id}:{emp.id}:{day}", emp, day,
                                f"{what.capitalize()}; {cam} was offline {s_local:%H:%M}–{until} "
                                f"around the {_hm(begins)} start"))
            day += timedelta(days=1)
    return out


# ─────────────────────────────────────────────────────────────── summary

SUMMARY_TIMEOUT = 25        # seconds: the non-streaming summary (the streaming one shows progress)


def rule_summary(exceptions: list[dict], start: date, end: date) -> str:
    if not exceptions:
        return f"No open attendance exceptions between {start:%d %b} and {end:%d %b}."
    sev = Counter(e["severity"] for e in exceptions)
    by_rule = Counter(e["title"] for e in exceptions)
    people = Counter(e["employee_name"] for e in exceptions)
    lines = [f"{len(exceptions)} open exceptions between {start:%d %b} and {end:%d %b}: "
             f"{sev.get('high', 0)} high, {sev.get('medium', 0)} medium, {sev.get('low', 0)} low."]
    lines += [f"- {title}: {n}" for title, n in by_rule.most_common()]
    top = ", ".join(f"{name} ({n})" for name, n in people.most_common(5))
    lines.append(f"Most exceptions: {top}.")
    if sev.get("high"):
        lines.append("Review the high-severity items (outside the geofence, impossible travel) before running payroll.")
    return "\n".join(lines)


SYSTEM_PROMPT = ("You are an HR attendance auditor. Summarise attendance exceptions for an HR manager "
                 "before payroll in 3-5 bullet points, one line each (at most 25 words), most serious first: "
                 "name the people and patterns that need action and what to check. No preamble, no "
                 "closing remarks. Plain text.")


def summary_prompt(exceptions: list[dict], start: date, end: date) -> list[dict]:
    """The model's input: one line per person and rule (how many, which days,
    one example), most serious first, instead of one line per exception."""
    groups: dict[tuple, dict] = {}
    for e in exceptions:                      # find_exceptions sorts by severity
        g = groups.setdefault((e["employee_name"], e["title"]),
                              {"severity": e["severity"], "dates": [], "example": e["detail"]})
        g["dates"].append(e["date"])
    lines = []
    for (name, title), g in list(groups.items())[:SUMMARY_GROUPS]:
        days = sorted(set(g["dates"]))
        when = ", ".join(f"{date.fromisoformat(d):%d %b}" for d in days[:4])
        if len(days) > 4:
            when += f" +{len(days) - 4} more days"
        lines.append(f"- [{g['severity']}] {name}: {title} x{len(g['dates'])} ({when}). E.g. {g['example'][:120]}")
    more = f"; the {SUMMARY_GROUPS} most serious of {len(groups)} shown" if len(groups) > SUMMARY_GROUPS else ""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"{len(exceptions)} open exceptions from {start} to {end}, "
                                    f"grouped by person and rule{more}:\n" + "\n".join(lines)},
    ]


def _ai_text(db: Session, exceptions: list[dict], start: date, end: date, timeout: float | None = None):
    """The model's answer as it streams: a generator of text pieces. Raises
    (when iterated) if the AI isn't set up or fails. `timeout` caps a call that blocks the caller."""
    from app.services import ai_model
    choice = ai_model.choose(db)
    client = ai_model.client_for(choice)
    if timeout and hasattr(client, "with_options"):   # one try within the cap (the client normally retries once)
        client = client.with_options(timeout=timeout, max_retries=0)
    stream = client.chat.completions.create(
        **ai_model.model_kwargs(choice), max_tokens=SUMMARY_TOKENS, temperature=0.2, stream=True,
        messages=summary_prompt(exceptions, start, end))
    for chunk in stream:
        delta = chunk.choices[0].delta if chunk.choices else None
        if delta is not None and delta.content:
            yield delta.content


def summarise(db: Session, exceptions: list[dict], start: date, end: date) -> dict:
    """{"summary", "ai"}: the AI model's digest when it answers, else the
    rule-based one (no server set, server down, nothing to summarise)."""
    fallback = {"summary": rule_summary(exceptions, start, end), "ai": False}
    if not exceptions:
        return fallback
    try:
        # Go-live Stage 1: a slow or unreachable AI server must not keep the caller waiting; the rules answer.
        # The cap is on the whole answer (a model that keeps streaming slowly would pass a per-read timeout).
        import time
        deadline, parts = time.monotonic() + SUMMARY_TIMEOUT, []
        for piece in _ai_text(db, exceptions, start, end, timeout=SUMMARY_TIMEOUT):
            parts.append(piece)
            if time.monotonic() > deadline:
                return fallback
        text = "".join(parts).strip()
        return {"summary": text, "ai": True} if text else fallback
    except Exception:  # LLM down, rate limited, bad key: the rules still answer
        return fallback


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"


def summarise_stream(db: Session, exceptions: list[dict], start: date, end: date):
    """summarise() as server-sent events, for the Exceptions tab:
        {"type": "text", "text": ...}         a piece of the AI's answer
        {"type": "fallback", "summary": ...}  the rule-based summary (the AI is off or failed)
        {"type": "done", "ai": bool}
    plus ": keep-alive" comments every KEEPALIVE_SECONDS while the model is
    silent (loading). The model is read in a thread so those can go out."""
    if not exceptions:
        yield _sse({"type": "fallback", "summary": rule_summary(exceptions, start, end)})
        yield _sse({"type": "done", "ai": False})
        return
    pieces = _ai_text(db, exceptions, start, end)
    q: queue.Queue = queue.Queue()

    def pump():
        try:
            for piece in pieces:
                q.put(("text", piece))
            q.put(("end", None))
        except Exception as err:      # noqa: BLE001  (reported as the fallback below)
            q.put(("error", err))

    threading.Thread(target=pump, daemon=True).start()
    sent = False
    while True:
        try:
            kind, value = q.get(timeout=KEEPALIVE_SECONDS)
        except queue.Empty:
            yield ": keep-alive\n\n"
            continue
        if kind == "text":
            sent = True
            yield _sse({"type": "text", "text": value})
            continue
        if kind == "error" and sent:
            yield _sse({"type": "text", "text": "\n(The AI stopped before finishing.)"})
        break
    if not sent:
        yield _sse({"type": "fallback", "summary": rule_summary(exceptions, start, end)})
    yield _sse({"type": "done", "ai": sent})
