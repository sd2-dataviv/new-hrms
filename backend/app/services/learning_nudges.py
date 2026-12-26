"""
§75 (§66 phase 9): one reminder engine with HR's rules. Plan: docs/plans/2026-12-25-p9-learning-nudges.md, ADR 0011.

  rules           save_rule / delete_rule / rules_view; rule_for(course): its rule, else the default row, else STANDARD
                  (the old fixed reminders: 3 days before, on the day, overdue every 7 days, app + WhatsApp, the manager
                  with the first overdue reminder)
  steps           before:N on due - N; due; overdue:k on due + 1 + (k - 1) x every; esc:i on due + 1 + after x every
  run             the latest learner step whose day has come goes once (a step counts as sent once any channel went),
                  then each escalation once per assignment; claim (rows "sending", committed) before any send, so the
                  scheduler and Run Now never send a step twice; from the scheduler at the rule's hour in site time
  opt-out         per person and course, only for a non-mandatory course
  opened          the message's link carries a token: POST /learning/nudges/opened
  report          per course and channel: sent, delivered, failed, skipped, opened (where known)
  start_run       Run Now in a background thread, one at a time (a lease), for the asking HR's people
"""
from __future__ import annotations

import logging
import secrets
import threading
from datetime import date, datetime, timedelta

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.learning import OPEN, Course, CourseAssignment
from app.models.learning_nudges import (CHANNELS, ESCALATE_TO, LearningLease, LearningNudge, LearningNudgeRule,
                                        LearningOptout)

log = logging.getLogger(__name__)

STANDARD = {"id": None, "name": "Standard", "before_days": [3], "on_due": True, "overdue_every": 7,
            "overdue_max": None, "channels": ["app", "whatsapp"],
            "escalations": [{"after": 0, "to": "manager", "person_id": None, "channels": ["app"]}],
            "note": None, "send_hour": 9, "is_default": True, "is_active": True, "builtin": True}
STALE = timedelta(hours=1)
RUN_LEASE = 30
ESC_CHANNELS = ("app", "email")
WHAT = {"before": "soon", "due": "today", "overdue": "overdue"}
session_factory = None                      # tests give their own session


def _err(field: str, msg: str) -> AppError:
    return AppError(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}], "invalid")


def _iso(d) -> str | None:
    if d is None:
        return None
    return d.isoformat() + ("Z" if isinstance(d, datetime) and d.tzinfo is None else "")


def _audit(db: Session, action: str, by: int | None, details: dict, request=None, rid=None, kind="learning") -> None:
    from app.services.audit_service import log_action
    log_action(db, action, by, details, request=request, resource_type=kind, resource_id=rid)


# ─────────────────────────────────────────────────────────────── rules

def rule_dict(r: LearningNudgeRule) -> dict:
    return {"id": r.id, "name": r.name, "before_days": list(r.before_days or []), "on_due": bool(r.on_due),
            "overdue_every": int(r.overdue_every or 0), "overdue_max": r.overdue_max,
            "channels": list(r.channels or []), "escalations": list(r.escalations or []), "note": r.note,
            "send_hour": int(r.send_hour if r.send_hour is not None else 9), "is_default": bool(r.is_default),
            "is_active": bool(r.is_active), "builtin": False}


def default_rule(db: Session) -> dict:
    r = (db.query(LearningNudgeRule).filter(LearningNudgeRule.is_default == True,  # noqa: E712
                                            LearningNudgeRule.is_active == True).first())  # noqa: E712
    return rule_dict(r) if r is not None else dict(STANDARD)


def rule_for(db: Session, course: Course, cache: dict | None = None) -> dict:
    cache = cache if cache is not None else {}
    key = course.nudge_rule_id or 0
    if key not in cache:
        r = db.get(LearningNudgeRule, course.nudge_rule_id) if course.nudge_rule_id else None
        cache[key] = rule_dict(r) if r is not None and r.is_active else default_rule(db)
    return cache[key]


def check_rule_id(db: Session, rid) -> int | None:
    """A course's rule: empty = the default rule."""
    if rid in (None, "", 0, "0"):
        return None
    r = db.get(LearningNudgeRule, int(rid))
    if r is None or not r.is_active:
        raise _err("nudge_rule_id", "Pick an active reminder rule, or the default")
    return r.id


def _ints(v, field: str, lo: int, hi: int, most: int) -> list[int]:
    out = set()
    for x in v or []:
        try:
            n = int(x)
        except (TypeError, ValueError):
            raise _err(field, f"Whole numbers from {lo} to {hi}") from None
        if not lo <= n <= hi:
            raise _err(field, f"Whole numbers from {lo} to {hi}")
        out.add(n)
    if len(out) > most:
        raise _err(field, f"At most {most}")
    return sorted(out, reverse=True)


def _clean_escalations(db: Session, raw) -> list[dict]:
    out = []
    for i, e in enumerate(raw or []):
        if not isinstance(e, dict):
            raise _err(f"escalations.{i}", "An escalation")
        to = e.get("to")
        if to not in ESCALATE_TO:
            raise _err(f"escalations.{i}.to", "The manager, HR or a person")
        try:
            after = int(e.get("after") or 0)
        except (TypeError, ValueError):
            after = -1
        if not 0 <= after <= 20:
            raise _err(f"escalations.{i}.after", "0 to 20 overdue reminders")
        pid = None
        if to == "person":
            pid = int(e.get("person_id") or 0)
            p = db.get(Employee, pid)
            if p is None or not p.is_active:
                raise _err(f"escalations.{i}.person_id", "Pick an active employee")
        chans = [c for c in ESC_CHANNELS if c in (e.get("channels") or [])]
        if not chans:
            raise _err(f"escalations.{i}.channels", "App, e-mail or both")
        out.append({"after": after, "to": to, "person_id": pid, "channels": chans})
    if len(out) > 3:
        raise _err("escalations", "At most 3 escalations")
    return out


def save_rule(db: Session, actor: Employee, r: LearningNudgeRule | None, d: dict, request=None) -> LearningNudgeRule:
    new = r is None
    r = r or LearningNudgeRule(created_by=actor.id)
    cur = rule_dict(r) if not new else dict(STANDARD)
    name = str(d.get("name", r.name or "") or "").strip()
    if not 2 <= len(name) <= 80:
        raise _err("name", "A name of 2 to 80 characters")
    every = d.get("overdue_every", cur["overdue_every"])
    try:
        every = int(every or 0)
    except (TypeError, ValueError):
        every = -1
    if not 0 <= every <= 30:
        raise _err("overdue_every", "0 (none) to 30 days")
    most = d.get("overdue_max", cur["overdue_max"])
    most = int(most) if most not in (None, "", 0, "0") else None
    if most is not None and not 1 <= most <= 20:
        raise _err("overdue_max", "1 to 20, or empty for while overdue")
    chans = [c for c in CHANNELS if c in (d.get("channels", cur["channels"]) or [])]
    if not chans:
        raise _err("channels", "Pick at least one: App, WhatsApp, E-mail")
    hour = d.get("send_hour", cur["send_hour"])
    try:
        hour = int(hour)
    except (TypeError, ValueError):
        hour = -1
    if not 0 <= hour <= 23:
        raise _err("send_hour", "An hour from 0 to 23")
    r.name, r.overdue_every, r.overdue_max, r.channels, r.send_hour = name, every, most, chans, hour
    r.before_days = _ints(d.get("before_days", cur["before_days"]), "before_days", 1, 60, 4)
    r.on_due = bool(d.get("on_due", cur["on_due"]))
    r.escalations = _clean_escalations(db, d.get("escalations", cur["escalations"]))
    r.note = (str(d.get("note", r.note) or "").strip()[:300]) or None
    r.is_active = bool(d.get("is_active", True if r.is_active is None else r.is_active))
    if "is_default" in d:
        r.is_default = bool(d["is_default"]) and r.is_active
    elif r.is_default is None:
        r.is_default = False
    if new:
        db.add(r)
    db.flush()
    if r.is_default:
        db.query(LearningNudgeRule).filter(LearningNudgeRule.id != r.id).update({"is_default": False},
                                                                               synchronize_session=False)
    db.commit()
    _audit(db, "nudge_rule_saved", actor.id, {"name": r.name, "channels": r.channels, "default": r.is_default},
           request=request, rid=r.id, kind="nudge_rule")
    return r


def delete_rule(db: Session, actor: Employee, r: LearningNudgeRule, request=None) -> None:
    used = db.query(Course.id).filter(Course.nudge_rule_id == r.id).count()
    if used:
        raise AppError(409, f"{used} course{'s use' if used != 1 else ' uses'} this rule: give them another first",
                       "rule_in_use")
    name = r.name
    db.delete(r)
    db.commit()
    _audit(db, "nudge_rule_deleted", actor.id, {"name": name}, request=request, kind="nudge_rule")


def rules_view(db: Session) -> dict:
    counts = dict(_course_counts(db))
    rows = db.query(LearningNudgeRule).order_by(LearningNudgeRule.is_default.desc(), LearningNudgeRule.name).all()
    default = next((r for r in rows if r.is_default and r.is_active), None)
    pids = {e.get("person_id") for r in rows for e in (r.escalations or []) if e.get("person_id")}
    names = {e.id: e.name for e in db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(pids or {-1}))}

    def view(r):
        d = rule_dict(r)
        d["escalations"] = [{**e, "person_name": names.get(e.get("person_id"))} for e in d["escalations"]]
        return {**d, "courses": counts.get(r.id, 0)}
    return {"rules": [view(r) for r in rows],
            "standard": STANDARD, "default_id": default.id if default else None,
            "default_courses": db.query(Course.id).filter(Course.nudge_rule_id.is_(None)).count()}


def _course_counts(db: Session) -> list[tuple[int, int]]:
    from sqlalchemy import func
    return db.query(Course.nudge_rule_id, func.count(Course.id)).filter(Course.nudge_rule_id.isnot(None)) \
        .group_by(Course.nudge_rule_id).all()


# ─────────────────────────────────────────────────────────────── steps

def current_step(rule: dict, due: date, day: date) -> tuple[date, str, str] | None:
    """(day, step, what) of the latest learner step whose day has come, or None."""
    got = []
    for n in rule["before_days"] or []:
        d = due - timedelta(days=int(n))
        if d <= day:
            got.append((d, f"before:{int(n)}", "soon"))
    if rule["on_due"] and due <= day:
        got.append((due, "due", "today"))
    every = int(rule["overdue_every"] or 0)
    if every and day > due:
        k = (day - due).days - 1
        k = k // every + 1
        if rule["overdue_max"]:
            k = min(k, int(rule["overdue_max"]))
        got.append((due + timedelta(days=1 + (k - 1) * every), f"overdue:{k}", "overdue"))
    return max(got) if got else None


def esc_day(rule: dict, due: date, esc: dict) -> date:
    """After N overdue reminders: one interval after the Nth (N = 0: with the first, the day after the due date)."""
    return due + timedelta(days=1 + int(esc.get("after") or 0) * max(int(rule["overdue_every"] or 0), 1))


# ─────────────────────────────────────────────────────────────── opt-out

def opted_out(db: Session, employee_id: int, course_id: int) -> bool:
    c = db.get(Course, course_id)
    if c is None or c.mandatory:
        return False
    return db.query(LearningOptout.id).filter(LearningOptout.employee_id == employee_id,
                                              LearningOptout.course_id == course_id).first() is not None


def set_reminders(db: Session, user: Employee, course_id: int, on: bool, request=None) -> dict:
    c = db.get(Course, course_id)
    mine = db.query(CourseAssignment.id).filter(CourseAssignment.employee_id == user.id,
                                                CourseAssignment.course_id == course_id).first()
    if c is None or mine is None:
        raise AppError(404, "Course not found", "not_found")
    if not on and c.mandatory:
        raise AppError(409, "This course is mandatory: its reminders can't be turned off", "mandatory_course")
    row = (db.query(LearningOptout).filter(LearningOptout.employee_id == user.id,
                                           LearningOptout.course_id == course_id).first())
    if on and row is not None:
        db.delete(row)
    elif not on and row is None:
        db.add(LearningOptout(employee_id=user.id, course_id=course_id))
    db.commit()
    _audit(db, "course_reminders_on" if on else "course_reminders_off", user.id, {"course_id": course_id},
           request=request, rid=course_id, kind="course")
    return {"course_id": course_id, "reminders_on": on}


def decorate_page(db: Session, user: Employee, page: dict) -> dict:
    """My Learning's rows: whether reminders are on, the outside LMS's name and link."""
    from app.services import lms
    rows = page["due"] + page["done"]
    ids = {r["course_id"] for r in rows}
    off = {cid for (cid,) in db.query(LearningOptout.course_id).filter(LearningOptout.employee_id == user.id,
                                                                       LearningOptout.course_id.in_(ids or [-1]))}
    links = lms.links_for(db, ids)
    for r in rows:
        r["reminders_on"] = r.get("mandatory", True) or r["course_id"] not in off
        r["lms"] = links.get(r["course_id"])
    return page


# ─────────────────────────────────────────────────────────────── the engine

def _site_tz(db: Session, e: Employee, cache: dict) -> str:
    from app.services import location_service
    if "default" not in cache:
        d = location_service.default_location(db)
        cache["default"] = (d.timezone if d is not None and d.timezone else None) or location_service.FALLBACK_TIMEZONE
    loc = e.location if e.location_id else None
    return (loc.timezone if loc is not None and loc.timezone else None) or cache["default"]


def _expire_stale(db: Session, now: datetime) -> None:
    n = (db.query(LearningNudge).filter(LearningNudge.status == "sending", LearningNudge.claimed_at < now - STALE)
         .update({"status": "failed", "reason": "Stopped before sending"}, synchronize_session=False))
    if n:
        db.commit()


def _claim(db: Session, a: CourseAssignment, step: str, rule: dict, wants: list[tuple[int, str]],
           learner: bool) -> list[LearningNudge] | None:
    """The step's rows as "sending", committed before anything is sent; another run holding it: None."""
    now = datetime.utcnow()
    rows = [LearningNudge(assignment_id=a.id, employee_id=a.employee_id, course_id=a.course_id, rule_id=rule["id"],
                          step=step, recipient_id=rid, channel=ch, status="sending", claimed_at=now,
                          token=secrets.token_urlsafe(16) if learner else None) for rid, ch in wants]
    db.add_all(rows)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    return rows


def link_for(a: CourseAssignment, lang: str, token: str | None) -> str:
    """The full address of the course for an e-mail or WhatsApp (the app's words when there is no public address)."""
    from app.services import learning
    out = learning._link(a, lang)
    return f"{out}?n={token}" if token and out.startswith("http") else out


def _send_learner(db: Session, row: LearningNudge, a: CourseAssignment, e: Employee, rule: dict, what: str,
                  email_on: bool, test: bool) -> None:
    from app.services import learning, messaging
    from app.services.notification_service import notify
    lang, title, body, day = learning.message_parts(db, a, what)
    head = learning._msg(lang, what, title=title)[:200]
    note = f"\n{rule['note']}" if rule.get("note") else ""
    if row.channel == "app":
        n = notify(db, e.id, title=head, message=body + note, category="task", link=f"/learning/{a.id}?n={row.token}",
                   commit=False, event="training_due")
        if n is None:
            row.status, row.reason = "failed", "The notification was not saved"
        else:
            db.flush()
            row.notification_id, row.status = n.id, "sent"
    elif row.channel == "whatsapp":
        why = messaging.why_not(db, e, "training_due")
        got = None if why else messaging.notify_employee(db, e, "training_due", course=title, date=day,
                                                          link=link_for(a, lang, row.token))
        if got is None:
            row.status, row.reason = "skipped", why or "Not sent"
        else:
            row.message_log_id, row.status, row.reason = got.id, _log_state(got.status), got.error
    else:
        if not e.has_email or not e.email:
            row.status, row.reason = "skipped", "No e-mail address"
        elif not (test or email_on):
            row.status, row.reason = "skipped", "E-mail is not set up"
        else:
            text = f"{head}\n\n{body}{note}\n\n{link_for(a, lang, row.token)}"
            got = messaging.notify_email(db, e.email, "training_due", head, text, lang=lang, employee_id=e.id)
            row.message_log_id, row.status, row.reason = got.id, _log_state(got.status), got.error
    row.sent_at = datetime.utcnow()
    db.commit()


def _log_state(status: str) -> str:
    return "test" if status == "test" else "failed" if status == "failed" else "sent"


def _waiting(a: CourseAssignment, c: Course, lms_ids: set) -> bool:
    from app.services import learning
    if a.status == "failed" and learning.attempts_left(c, a) == 0:
        return True                                  # waiting for a manager / HR to allow another go
    return learning.hr_marks(c) and learning._all_seen(c, a) and c.id not in lms_ids   # waiting for HR's mark


def run(db: Session, today: date | None = None, people: list[int] | None = None, gate: bool | None = None) -> dict:
    """Send what is due. today: that day for everyone, at once; None: each person's site date, from the rule's hour
    (gate=False: at once). people: only these employees (Run Now by a scoped HR)."""
    from app.services import central_settings, location_service, lms, messaging
    gate = today is None if gate is None else gate
    now = location_service.utc_now()
    out = {"reminders": 0, "escalations": 0, "skipped": 0, "failed": 0}
    _expire_stale(db, datetime.utcnow())
    horizon = (today or date.today()) + timedelta(days=62)
    q = (db.query(CourseAssignment).options(joinedload(CourseAssignment.course), joinedload(CourseAssignment.employee))
         .join(Employee, Employee.id == CourseAssignment.employee_id)
         .filter(CourseAssignment.status.in_(OPEN), CourseAssignment.due_on.isnot(None),
                 CourseAssignment.due_on <= horizon, Employee.is_active == True))  # noqa: E712
    if people is not None:
        q = q.filter(CourseAssignment.employee_id.in_(list(people) or [-1]))
    rows = q.all()
    if not rows:
        return out
    ids = [a.id for a in rows]
    sent, esc_sent = set(), set()                    # learner steps per person; escalations per assignment
    for aid, step, rid in (db.query(LearningNudge.assignment_id, LearningNudge.step, LearningNudge.recipient_id)
                           .filter(LearningNudge.assignment_id.in_(ids))):
        if step.startswith("esc:"):
            esc_sent.add((aid, step))
        else:
            sent.add((aid, step, rid))
    off = set(db.query(LearningOptout.employee_id, LearningOptout.course_id)
              .filter(LearningOptout.employee_id.in_({a.employee_id for a in rows})).all())
    lms_ids = lms.mapped_course_ids(db)
    test = messaging.settings_of(db)["provider"] == "test"
    email_on = central_settings.email_ready(db)
    rules, tz, batch = {}, {}, {}
    for a in rows:
        c, e = a.course, a.employee
        if c is None or e is None or _waiting(a, c, lms_ids):
            continue
        if not c.mandatory and (e.id, c.id) in off:
            continue
        rule = rule_for(db, c, rules)
        if gate:
            local = location_service.local_time(now, _site_tz(db, e, tz))
            if local.hour < rule["send_hour"]:
                continue
            day = local.date()
        else:
            day = today or date.today()
        st = current_step(rule, a.due_on, day)
        created = a.created_at.date() if a.created_at else day
        if st is not None and st[0] >= created and (a.id, st[1], e.id) not in sent:
            claimed = _claim(db, a, st[1], rule, [(e.id, ch) for ch in rule["channels"]], learner=True)
            if claimed:
                for row in claimed:
                    _send_learner(db, row, a, e, rule, st[2], email_on, test)
                if all(r.status == "skipped" for r in claimed) and "app" not in rule["channels"]:
                    more = _claim(db, a, st[1], rule, [(e.id, "app")], learner=True)
                    for row in more or []:
                        _send_learner(db, row, a, e, rule, st[2], email_on, test)
                        row.reason = "Other channels could not reach the person"
                        db.commit()
                        claimed.append(row)
                out["reminders"] += int(any(r.status in ("sent", "test") for r in claimed))
                out["skipped"] += sum(1 for r in claimed if r.status == "skipped")
                out["failed"] += sum(1 for r in claimed if r.status == "failed")
        for i, esc in enumerate(rule["escalations"]):
            step = f"esc:{i}"
            if esc_day(rule, a.due_on, esc) > day or (a.id, step) in esc_sent:
                continue
            who = _recipients(db, esc, e)
            if not who:
                continue
            claimed = _claim(db, a, step, rule, [(rid, ch) for rid in who for ch in esc["channels"]], learner=False)
            esc_sent.add((a.id, step))
            for row in claimed or []:
                batch.setdefault((row.recipient_id, row.channel, esc["to"]), []).append((row, a))
    out["escalations"] = _send_escalations(db, batch, email_on, test)
    return out


def _recipients(db: Session, esc: dict, e: Employee) -> list[int]:
    from app.services import org_scope
    if esc["to"] == "manager":
        m = db.get(Employee, e.reporting_manager_id) if e.reporting_manager_id else None
        return [m.id] if m is not None and m.is_active and m.id != e.id else []
    if esc["to"] == "person":
        p = db.get(Employee, esc.get("person_id") or 0)
        return [p.id] if p is not None and p.is_active and p.id != e.id else []
    return org_scope.hr_covering(db, e, "learning")


def _esc_text(items: list[tuple[LearningNudge, CourseAssignment]]) -> tuple[str, str]:
    from app.services import learning
    people = {a.employee_id for _, a in items}
    first = items[0][1].employee
    title = (f"Training overdue: {first.name}" if len(people) == 1 else f"Training overdue: {len(people)} people")[:200]
    lines = []
    for _, a in items[:15]:
        code = f" ({a.employee.employee_code})" if a.employee.employee_code else ""
        lines.append(f"{a.employee.name}{code}: {a.course.title}, due {learning._day(a.due_on)}")
    if len(items) > 15:
        lines.append(f"…and {len(items) - 15} more.")
    return title, "\n".join(lines)


def _send_escalations(db: Session, batch: dict, email_on: bool, test: bool) -> int:
    """One message per recipient and channel for everyone due in this run."""
    from app.core.config import settings
    from app.services import messaging
    from app.services.notification_service import notify
    sent = 0
    for (rid, channel, to), items in batch.items():
        who = db.get(Employee, rid)
        title, text = _esc_text(items)
        hr = to == "hr" or (to == "person" and who is not None and who.role == "admin")
        path = "/learning/admin?tab=people" if hr else "/learning?tab=team"
        status, reason, n_id, log_id = "sent", None, None, None
        if channel == "app":
            n = notify(db, rid, title=title, message=text, category="task", link=path, commit=False)
            if n is None:
                status, reason = "failed", "The notification was not saved"
            else:
                db.flush()
                n_id = n.id
        elif who is None or not who.has_email or not who.email:
            status, reason = "skipped", "No e-mail address"
        elif not (test or email_on):
            status, reason = "skipped", "E-mail is not set up"
        else:
            base = (getattr(settings, "PUBLIC_APP_URL", "") or "").rstrip("/")
            got = messaging.notify_email(db, who.email, "training_escalation", title,
                                         text + (f"\n\n{base}{path}" if base else ""), employee_id=rid)
            log_id, status, reason = got.id, _log_state(got.status), got.error
        for row, _ in items:
            row.status, row.reason, row.notification_id, row.message_log_id = status, reason, n_id, log_id
            row.sent_at = datetime.utcnow()
        db.commit()
        sent += int(status in ("sent", "test"))
    return sent


# ─────────────────────────────────────────────────────────────── opened

def mark_opened(db: Session, user: Employee, token: str) -> dict:
    row = (db.query(LearningNudge).filter(LearningNudge.token == (token or "")[:32]).first()) if token else None
    if row is None or row.recipient_id != user.id:
        raise AppError(404, "Not found", "not_found")
    if row.opened_at is None:
        row.opened_at = datetime.utcnow()
        db.commit()
    return {"opened": True, "assignment_id": row.assignment_id}


# ─────────────────────────────────────────────────────────────── the delivery report

def _final(row: LearningNudge, msg) -> str:
    """sent / delivered / read / failed / skipped / test / sending, from the row and its message log."""
    if row.status in ("failed", "skipped", "sending", "legacy"):
        return row.status
    if msg is not None:
        if msg.status == "failed":
            return "failed"
        if msg.status in ("delivered", "read"):
            return msg.status
        if msg.status == "test":
            return "test"
    return row.status


def _rows(db: Session, start: date, end: date, course_id: int | None = None, channel: str | None = None,
          kind: str | None = None):
    from app.models.messaging import MessageLog
    q = db.query(LearningNudge).filter(LearningNudge.status != "legacy",
                                       LearningNudge.claimed_at >= datetime.combine(start, datetime.min.time()),
                                       LearningNudge.claimed_at < datetime.combine(end + timedelta(days=1),
                                                                                   datetime.min.time()))
    if course_id:
        q = q.filter(LearningNudge.course_id == course_id)
    if channel:
        q = q.filter(LearningNudge.channel == channel)
    if kind == "escalation":
        q = q.filter(LearningNudge.step.like("esc:%"))
    elif kind == "reminder":
        q = q.filter(~LearningNudge.step.like("esc:%"))
    rows = q.order_by(LearningNudge.id.desc()).limit(50000).all()
    ids = {r.message_log_id for r in rows if r.message_log_id}
    logs = {m.id: m for m in db.query(MessageLog).execution_options(skip_scope=True)
            .filter(MessageLog.id.in_(ids or [-1]))}
    return rows, logs


def report(db: Session, start: date, end: date, course_id: int | None = None, channel: str | None = None) -> dict:
    from app.services import messaging
    rows, logs = _rows(db, start, end, course_id, channel)
    titles = {c.id: c.title for c in db.query(Course)}
    by: dict = {}
    for r in rows:
        kind = "escalation" if r.step.startswith("esc:") else "reminder"
        n = by.setdefault((r.course_id, r.channel, kind), {"sent": 0, "delivered": 0, "failed": 0, "skipped": 0,
                                                           "opened": 0, "read": 0, "_seen": set()})
        if kind == "escalation":
            key = ("n", r.notification_id) if r.notification_id else ("m", r.message_log_id) if r.message_log_id \
                else ("r", r.id)
            if key in n["_seen"]:
                continue
            n["_seen"].add(key)
        st = _final(r, logs.get(r.message_log_id))
        if st == "skipped":
            n["skipped"] += 1
            continue
        n["sent"] += 1
        n["failed"] += int(st == "failed")
        n["delivered"] += int((r.channel == "app" and st == "sent") or st in ("delivered", "read"))
        n["read"] += int(st == "read")
        n["opened"] += int(r.opened_at is not None)
    out = []
    for (cid, ch, kind), n in sorted(by.items(), key=lambda kv: (titles.get(kv[0][0], ""), kv[0][2], kv[0][1])):
        n.pop("_seen")
        out.append({"course_id": cid, "course": titles.get(cid, "?"), "channel": ch, "kind": kind, **n,
                    "delivered": None if ch == "email" else n["delivered"],
                    "read": n["read"] if ch == "whatsapp" else None})
    total = {k: sum(x[k] or 0 for x in out) for k in ("sent", "failed", "skipped", "opened")}
    return {"from": start.isoformat(), "to": end.isoformat(), "rows": out, "total": total,
            "test_mode": messaging.settings_of(db)["provider"] == "test"}


def report_people(db: Session, start: date, end: date, course_id: int | None = None, channel: str | None = None,
                  status: str | None = None, kind: str | None = None, limit: int = 500) -> list[dict]:
    rows, logs = _rows(db, start, end, course_id, channel, kind)
    names = {}
    need = {r.employee_id for r in rows} | {r.recipient_id for r in rows}
    for e in db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(need or [-1])):
        names[e.id] = (e.name, e.employee_code)
    titles = {c.id: c.title for c in db.query(Course)}
    out = []
    for r in rows:
        msg = logs.get(r.message_log_id)
        st = _final(r, msg)
        if status == "opened" and r.opened_at is None:
            continue
        if status and status != "opened" and st != status and not (status == "delivered" and st == "read"):
            continue
        out.append({"id": r.id, "employee_id": r.employee_id, "name": names.get(r.employee_id, ("?", None))[0],
                    "employee_code": names.get(r.employee_id, ("?", None))[1], "course_id": r.course_id,
                    "course": titles.get(r.course_id, "?"), "step": r.step, "channel": r.channel,
                    "recipient": names.get(r.recipient_id, ("?", None))[0] if r.recipient_id != r.employee_id else None,
                    "status": st, "reason": r.reason or (msg.error if msg is not None else None),
                    "sent_at": _iso(r.sent_at), "opened_at": _iso(r.opened_at)})
        if len(out) >= limit:
            break
    return out


def export(db: Session, start: date, end: date, course_id: int | None = None, channel: str | None = None) -> bytes:
    from app.services.excel import Book
    r = report(db, start, end, course_id, channel)
    book = Book()
    book.sheet("Reminders", ["Course", "Kind", "Channel", "Sent", "Delivered", "Failed", "Skipped", "Opened", "Read"],
               [[x["course"], x["kind"].title(), x["channel"], x["sent"],
                 "not known" if x["delivered"] is None else x["delivered"], x["failed"], x["skipped"], x["opened"],
                 "" if x["read"] is None else x["read"]] for x in r["rows"]],
               note=f"Reminders {r['from']} to {r['to']}" + (" (messaging in test mode)" if r["test_mode"] else ""))
    book.sheet("Messages", ["Employee", "Code", "Course", "Step", "Channel", "To", "Status", "Reason", "Sent",
                            "Opened"],
               [[x["name"], x["employee_code"] or "", x["course"], x["step"], x["channel"], x["recipient"] or "",
                 x["status"], x["reason"] or "", (x["sent_at"] or "")[:16], (x["opened_at"] or "")[:16]]
                for x in report_people(db, start, end, course_id, channel, limit=20000)])
    return book.bytes()


# ─────────────────────────────────────────────────────────────── leases and Run Now

def take_lease(db: Session, name: str, minutes: int, holder: str, state: dict | None = None) -> bool:
    """One run at a time across processes (an update that only one caller wins)."""
    now = datetime.utcnow()
    if db.get(LearningLease, name) is None:
        db.add(LearningLease(name=name, state={}))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    vals = {"holder": holder, "lease_until": now + timedelta(minutes=minutes)}
    if state is not None:
        vals["state"] = state
    n = (db.query(LearningLease).filter(LearningLease.name == name,
                                        or_(LearningLease.lease_until.is_(None), LearningLease.lease_until < now))
         .update(vals, synchronize_session=False))
    db.commit()
    return n == 1


def end_lease(db: Session, name: str, state: dict) -> None:
    row = db.get(LearningLease, name)
    if row is not None:
        row.holder, row.lease_until, row.state = None, None, state
        db.commit()


def lease_state(db: Session, name: str) -> dict:
    row = db.get(LearningLease, name)
    if row is None:
        return {"running": False}
    running = bool(row.lease_until and row.lease_until > datetime.utcnow())
    return {**(row.state or {}), "running": running}


def _session():
    if session_factory is not None:
        return session_factory()
    from app.core.database import SessionLocal
    return SessionLocal()


def spawn(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True, name=f"learning-{fn.__name__}").start()


def start_run(db: Session, user: Employee, people: list[int] | None, request=None) -> dict:
    started = {"running": True, "started_at": _iso(datetime.utcnow()), "by": user.name}
    if not take_lease(db, "nudges_run", RUN_LEASE, f"hr:{user.id}", started):
        raise AppError(409, "Reminders are being sent now: wait for that run to end", "run_in_progress")
    _audit(db, "nudges_run_now", user.id, {"people": "all" if people is None else len(people)}, request=request)
    spawn(_run_now, people, user.name, started["started_at"])
    return lease_state(db, "nudges_run")


def _run_now(people: list[int] | None, by: str, started: str) -> None:
    db = _session()
    try:
        out = run(db, None, people=people, gate=False)
        end_lease(db, "nudges_run", {"started_at": started, "finished_at": _iso(datetime.utcnow()), "by": by,
                                     "counts": out})
    except Exception as err:  # noqa: BLE001  (the page shows that the run stopped)
        log.exception("learning nudges: Run Now failed")
        db.rollback()
        end_lease(db, "nudges_run", {"started_at": started, "finished_at": _iso(datetime.utcnow()), "by": by,
                                     "error": f"The run stopped: {type(err).__name__}"})
    finally:
        db.close()
