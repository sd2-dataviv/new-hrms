"""
§66 phase 3 (roadmap 69): what each kind of exit needs beyond the common flow in exits.py.

  run_alerts(db)                       hourly: absent more than N working days with no leave (abandonment), and
                                       90 days before the retirement age: an alert for HR (one open per kind)
  alerts / close_alert / start_from_alert
  death_notice(db, case, hr)           a hidden all-staff announcement for HR to finish and publish
  acknowledgement_letter / final_letter  published to the person's documents
  save_kin / save_posted / save_meeting  next of kin; documents posted (absconding); the exit meeting (.ics)
  cover_end(db, emp, last_day)         health cover after the last day for some kinds (benefits)
  save_confirmation                    §80: an absence confirmed by the manager and the next of kin before the exit
  notice_shown / show_death_notice     §80: a death's notice shown is e-mailed to all staff
  save_redundancy_meeting              §80: the manager's meeting, then HR's
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.exit import OPEN, ExitAlert, ExitCase
from app.services import exits

log = logging.getLogger(__name__)
RETIREMENT_LEAD = 90                 # days before the retirement day HR is asked to start the case
SKIP = ("weekend", "holiday", "not_checked_in", "upcoming")      # neither absent nor present


def _err(field: str, msg: str):
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _audit(db: Session, action: str, by: int | None, details: dict, rid: int | None, request=None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, by, details, request=request, resource_type="exit", resource_id=rid)


# ─────────────────────────────────────────────────────────────── alerts

def _people(db: Session) -> list[Employee]:
    busy = {i for (i,) in db.query(ExitCase.employee_id).filter(ExitCase.status.in_(OPEN))}
    rows = (db.query(Employee).execution_options(skip_scope=True)
            .filter(Employee.is_active == True, Employee.role != "admin").all())  # noqa: E712
    return [e for e in rows if e.id not in busy]


def absent_run(days: dict) -> tuple[int, date | None]:
    """Working days absent in a row up to the last day given, and the first of them: weekly offs and holidays
    are skipped, anything else (a punch, leave) ends the run."""
    n, first = 0, None
    for day in sorted(days, reverse=True):
        st = days[day][0].status
        if st in SKIP:
            continue
        if st != "absent":
            break
        n, first = n + 1, day
    return n, first


def _today(db: Session, emp: Employee) -> date:
    return exits.today_for(db, emp)


def _born(emp: Employee) -> date | None:
    v = emp.date_of_birth
    return v.date() if isinstance(v, datetime) else v


def retirement_day(born: date, age: int) -> date:
    try:
        return born.replace(year=born.year + age)
    except ValueError:                                 # 29 February
        return born.replace(year=born.year + age, day=28)


def _open_alert(db: Session, emp_id: int, kind: str) -> ExitAlert | None:
    return db.query(ExitAlert).filter(ExitAlert.employee_id == emp_id, ExitAlert.kind == kind,
                                      ExitAlert.status == "open").first()


def _tell_alert(db: Session, emp: Employee, title: str, message: str, manager: bool) -> None:
    ids = [h.id for h in exits._hr(db, emp)] + ([emp.reporting_manager_id] if manager else [])
    exits._tell(db, ids, title, message, "/exits?tab=alerts")


ALERTS_DAY = "exit_alerts_day"


def run_daily(db: Session) -> dict:
    """From the hourly job: the alerts once a day."""
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, ALERTS_DAY)
    today = date.today().isoformat()
    if row is not None and row.value == today:
        return {}
    out = run_alerts(db)
    row = db.get(AppSetting, ALERTS_DAY)
    if row is None:
        db.add(AppSetting(key=ALERTS_DAY, value=today))
    else:
        row.value = today
    db.commit()
    return out


def run_alerts(db: Session, today: date | None = None) -> dict:
    """Abandonment and retirement alerts; an absence alert closes itself when the person is present again."""
    from app.services import attendance_status
    s = exits.settings_of(db)
    n_days = s["abandon_days"]
    people = _people(db)
    opened = closed = retire = 0
    if n_days > 0 and people:
        end = (today or date.today()) - timedelta(days=1)
        start = end - timedelta(days=n_days * 2 + 14)
        grid = attendance_status.statuses_for_range_many(db, people, start, end)
        for emp in people:
            run, first = absent_run(grid.get(emp.id, {}))
            alert = _open_alert(db, emp.id, "abandonment")
            if alert is not None and run == 0:
                alert.status, alert.close_reason, alert.closed_at = "closed", "Present again", datetime.utcnow()
                closed += 1
            elif alert is not None:
                alert.days = run
            elif run > n_days:
                db.add(ExitAlert(employee_id=emp.id, kind="abandonment", on_date=first, days=run))
                db.commit()
                kin = exits.kin(emp.emergency_contact) or {}
                contact = f" Emergency contact: {kin.get('name', '')} {kin.get('phone', '')}".rstrip() if kin else ""
                _tell_alert(db, emp, "Absent with no word", f"{emp.name} has been absent {run} working days in a row "
                            f"with no leave (since {first:%d %b %Y}). Check on them.{contact}", manager=True)
                _audit(db, "exit_alert_opened", None, {"employee_id": emp.id, "kind": "abandonment", "days": run}, None)
                opened += 1
    for emp in people:
        born, age = _born(emp), exits.retirement_age_for(db, emp)
        if not born or not age:
            continue
        day = retirement_day(born, age)
        now = today or _today(db, emp)
        if not now <= day <= now + timedelta(days=RETIREMENT_LEAD):
            continue
        if db.query(ExitAlert.id).filter(ExitAlert.employee_id == emp.id, ExitAlert.kind == "retirement",
                                         ExitAlert.on_date == day).first():
            continue
        db.add(ExitAlert(employee_id=emp.id, kind="retirement", on_date=day))
        db.commit()
        _tell_alert(db, emp, "Retirement due", f"{emp.name} reaches the retirement age ({age}) on {day:%d %b %Y}. "
                    "Start their retirement exit.", manager=False)
        retire += 1
    db.commit()
    return {"absent_opened": opened, "absent_closed": closed, "retirement": retire}


def alert_view(a: ExitAlert) -> dict:
    e = a.employee
    boss = e.reporting_manager if getattr(e, "reporting_manager_id", None) else None
    return {"id": a.id, "kind": a.kind, "on_date": a.on_date.isoformat(), "days": a.days, "status": a.status,
            "close_reason": a.close_reason, "exit_id": a.exit_id,
            "employee": {"id": e.id, "name": e.name, "employee_code": e.employee_code, "department": e.department,
                         "emergency_contact": exits.kin(e.emergency_contact),
                         "manager": {"id": boss.id, "name": boss.name} if boss is not None else None},
            "confirmations": a.confirmations or {},                                             # §80
            "created_at": a.created_at.isoformat() if a.created_at else None}


def alerts(db: Session, status: str = "open") -> list[dict]:
    q = db.query(ExitAlert).join(Employee, Employee.id == ExitAlert.employee_id)      # HR scope applies
    if status != "all":
        q = q.filter(ExitAlert.status == status)
    return [alert_view(a) for a in q.order_by(ExitAlert.created_at.desc()).limit(300)]


def _alert(db: Session, aid: int) -> ExitAlert:
    a = db.query(ExitAlert).join(Employee, Employee.id == ExitAlert.employee_id).filter(ExitAlert.id == aid).first()
    if a is None:
        raise HTTPException(404, "Alert not found")
    if a.status != "open":
        raise HTTPException(409, f"This alert is {a.status}")
    return a


def close_alert(db: Session, aid: int, hr: Employee, reason: str, request=None) -> dict:
    a = _alert(db, aid)
    why = " ".join((reason or "").split())
    if len(why) < 3:
        raise _err("reason", "Say why it is closed")
    a.status, a.close_reason, a.closed_at, a.closed_by = "closed", why[:300], datetime.utcnow(), hr.id
    db.commit()
    _audit(db, "exit_alert_closed", hr.id, {"alert_id": a.id, "kind": a.kind, "reason": a.close_reason}, None, request)
    return alert_view(a)


def start_from_alert(db: Session, aid: int, hr: Employee, last_day: date | None, request=None) -> dict:
    """Absent with no word: an absconding exit from the first absent day; retirement: from the retirement day.
    §80: an absence needs the manager's and the next of kin's confirmation first."""
    a = _alert(db, aid)
    if a.kind == "abandonment" and any(w not in (a.confirmations or {}) for w in CONFIRMERS):
        from app.core.errors import AppError
        raise AppError(409, "Record the manager's and the next of kin's confirmation first (who, when and how)",
                       code="confirmations_needed")
    kind = "absconding" if a.kind == "abandonment" else "retirement"
    day = last_day or (a.on_date - timedelta(days=1) if kind == "absconding" else a.on_date)
    why = "Absent with no word" if kind == "absconding" else "Retirement age"
    case = exits.start_by_hr(db, hr, a.employee, kind, why, day)
    a.status, a.exit_id, a.closed_at, a.closed_by = "started", case.id, datetime.utcnow(), hr.id
    a.close_reason = f"{kind.title()} exit started"
    db.commit()
    _audit(db, "exit_alert_closed", hr.id, {"alert_id": a.id, "kind": a.kind, "exit_id": case.id}, case.id, request)
    return {"alert": alert_view(a), "exit_id": case.id}


CONFIRMERS = ("manager", "kin")                      # §80: who confirms an absence before the exit starts
CONFIRM_HOW = ("phone", "email", "in_person", "message", "letter", "other")


def save_confirmation(db: Session, aid: int, hr: Employee, who: str, data: dict, request=None) -> dict:
    """§80: the manager or the next of kin confirmed they have not come or called: who, when and how."""
    from app.core.errors import AppError
    a = _alert(db, aid)
    if a.kind != "abandonment":
        raise AppError(409, "Only an absence alert needs these confirmations", code="not_abandonment")
    if who not in CONFIRMERS:
        raise HTTPException(404, "Unknown confirmation")
    errs = []
    name = " ".join(str(data.get("name") or "").split())
    relation = " ".join(str(data.get("relation") or "").split())
    if not 2 <= len(name) <= 120:
        errs.append({"loc": ["body", "name"], "msg": "Who confirmed it (2 to 120 characters)", "type": "value_error"})
    if len(relation) > 60:
        errs.append({"loc": ["body", "relation"], "msg": "At most 60 characters", "type": "value_error"})
    at = data.get("at")
    today = _today(db, a.employee)
    if not isinstance(at, datetime) or at.date() > today or at.date() < a.on_date - timedelta(days=1):
        errs.append({"loc": ["body", "at"], "msg": f"From {a.on_date:%d %b %Y} to today", "type": "value_error"})
    if data.get("how") not in CONFIRM_HOW:
        errs.append({"loc": ["body", "how"], "msg": "How they confirmed it", "type": "value_error"})
    note = " ".join(str(data.get("note") or "").split())
    if len(note) > 300:
        errs.append({"loc": ["body", "note"], "msg": "At most 300 characters", "type": "value_error"})
    if errs:
        raise HTTPException(422, errs)
    entry = {"name": name, "relation": relation or None, "at": at.replace(second=0, microsecond=0).isoformat(),
             "how": data["how"], "note": note or None, "by": hr.id, "by_name": hr.name,
             "recorded_at": datetime.utcnow().isoformat(timespec="seconds")}
    a.confirmations = {**(a.confirmations or {}), who: entry}
    db.commit()
    _audit(db, "exit_alert_confirmed", hr.id, {"alert_id": a.id, "who": who, "how": entry["how"]}, a.exit_id, request)
    return alert_view(a)


# ─────────────────────────────────────────────────────────────── death, next of kin, documents posted

def death_notice(db: Session, case: ExitCase, hr: Employee) -> None:
    """A hidden announcement for the person's company: HR edits it and shows it in the feed when the family agrees."""
    from app.services import feed, org_scope
    emp = case.employee
    ent = org_scope.entity_of(db, emp)
    try:
        role = emp.designation or emp.department or "team member"
        text = (f"With deep sadness we share that our colleague {emp.name} ({role}) has passed away. Our thoughts "
                "are with their family. Details of any condolence meeting will follow.")
        p = feed.create_post(db, hr, "announcement", text, audience={"entity_ids": [ent.id]} if ent else None,
                             title=f"In memory of {emp.name}", subject_id=emp.id, commit=False)
        p.hidden, p.hidden_by, p.hidden_at = True, hr.id, datetime.utcnow()
        case.letters = {**(case.letters or {}), "notice_post": p.id}
        db.commit()
    except Exception:  # noqa: BLE001  (never stops the exit; HR can write the notice in the feed)
        db.rollback()
        log.exception("exit %s: death notice", case.id)


def _case_for_hr(case: ExitCase) -> ExitCase:
    if case.status not in ("approved", "completed"):
        raise HTTPException(409, f"This exit is {case.status}")
    return case


def save_kin(db: Session, case: ExitCase, hr: Employee, data: dict, request=None) -> ExitCase:
    family = exits.kin(data)
    if family is None:
        raise _err("name", "Give at least a name or a phone number")
    case.next_of_kin = family
    db.commit()
    _audit(db, "exit_next_of_kin_saved", hr.id, {"exit_id": case.id}, case.id, request)
    return case


def save_posted(db: Session, case: ExitCase, hr: Employee, posted_on: date, address: str, request=None) -> ExitCase:
    _case_for_hr(case)
    where = " ".join((address or "").split())
    if len(where) < 5:
        raise _err("address", "Write the address the documents went to")
    if posted_on > date.today():
        raise _err("posted_on", "Not a day in the future")
    case.letters = {**(case.letters or {}), "posted": {"on": posted_on.isoformat(), "address": where[:300],
                                                         "by": hr.id}}
    db.commit()
    _audit(db, "exit_documents_posted", hr.id, {"exit_id": case.id, "on": posted_on.isoformat()}, case.id, request)
    return case


def notice_shown(db: Session, post, hr: Employee | None, request=None) -> int | None:
    """§80: a death's all-staff notice shown in the feed is e-mailed to all active staff it reaches, once (again when
    e-mail was not set up the first time). The number e-mailed; None when the post is no death notice."""
    from html import escape

    from app.services import central_settings, feed, messaging
    if not getattr(post, "subject_id", None) or post.hidden:
        return None
    case = (db.query(ExitCase).execution_options(skip_scope=True)
            .filter(ExitCase.employee_id == post.subject_id, ExitCase.kind == "death").order_by(ExitCase.id.desc()).first())
    letters = (case.letters or {}) if case is not None else {}
    if case is None or letters.get("notice_post") != post.id:
        return None
    done = letters.get("notice_emailed") or {}
    if done and not done.get("email_off"):
        return done.get("count", 0)
    people = [e for e in feed.audience_members(db, post.audience) if e.id != post.subject_id]
    addresses = messaging.mail_addresses(people)
    ready = central_settings.email_ready(db)
    if addresses and ready:
        messaging.email_many_later(addresses, post.title or "Announcement",
                                   (f"<h3>{escape(post.title)}</h3>" if post.title else "") + f"<p>{escape(post.text or '')}</p>")
    sent = len(addresses) if ready else 0
    case.letters = {**letters, "notice_emailed": {"at": datetime.utcnow().isoformat(timespec="seconds"), "count": sent,
                                                  "email_off": not ready, "by": hr.id if hr else None}}
    db.commit()
    if ready:
        from app.services import exit_details
        exit_details._tick(db, case, exit_details.NOTICE_STEP, hr, {"emailed": sent}, "Shown and e-mailed")
    _audit(db, "exit_notice_emailed", hr.id if hr else None, {"exit_id": case.id, "post_id": post.id, "count": sent,
                                                              "email_off": not ready}, case.id, request)
    return sent


def show_death_notice(db: Session, case: ExitCase, hr: Employee, request=None) -> ExitCase:
    """§80: HR shows the notice from the exit: the feed, then the e-mail to all staff."""
    from app.models.feed import FeedPost
    from app.services import feed
    _case_for_hr(case)
    pid = (case.letters or {}).get("notice_post")
    post = db.get(FeedPost, pid) if pid else None
    if case.kind != "death" or post is None:
        raise HTTPException(409, "This exit has no notice to show: write one in the feed")
    if post.hidden:
        feed.set_post_hidden(db, hr, post.id, False, request=request)     # e-mailed from the feed's own hook
    else:
        notice_shown(db, post, hr, request)
    db.refresh(case)
    return case


# ─────────────────────────────────────────────────────────────── letters

def _fmt(amount: float) -> str:
    return f"{amount:,.2f}"


def acknowledgement_letter(db: Session, case: ExitCase, hr: Employee | None) -> int | None:
    """A resignation approved: what they hand back, any open loan, and the documents they will receive."""
    from app.models.compliance import EmployeeLoan
    from app.services import assets, india_compliance, org_scope
    try:
        emp = case.employee
        ctx = exits.letter_context(db, case)
        ctx["assets"] = [{"name": a.name, "tag": a.tag or ""} for a in assets.held_by(db, emp.id)]
        ctx["loans"] = [{"kind": loan.kind.title(), "balance": _fmt(india_compliance.loan_balance(loan))}
                        for loan in db.query(EmployeeLoan).filter(EmployeeLoan.employee_id == emp.id,
                                                                  EmployeeLoan.status == "active")
                        if india_compliance.loan_balance(loan) > 0.004]
        ent = org_scope.entity_of(db, emp)
        ctx["documents"] = ["Relieving letter", "Experience letter", "Full and final settlement statement"] + \
            (["Form 16 (tax certificate) for this year"] if india_compliance.is_indian(ent) else ["Salary certificate"])
        doc = exits.publish_letter(db, emp, "exit_acknowledgement_letter", ctx, hr.id if hr else None)
        case.letters = {**(case.letters or {}), "acknowledgement": doc.id}
        db.commit()
        return doc.id
    except Exception:  # noqa: BLE001  (the approval stands; HR can make letters again)
        db.rollback()
        log.exception("exit %s: acknowledgement letter", case.id)
        return None


def final_letter(db: Session, settlement, by: Employee | None) -> int | None:
    """The F&F approved: each payment and deduction; for a death, addressed to the next of kin."""
    try:
        case = db.query(ExitCase).filter(ExitCase.settlement_id == settlement.id).first()
        if case is None or case.hidden:              # a confidential exit: made when it is released
            return None
        from app.services import exit_details
        if exit_details.freeze_split(settlement):    # §80: the nominees' amounts by their shares
            db.commit()
        ctx = exits.letter_context(db, case)
        ctx["items"] = [{"label": i.get("label"), "amount": _fmt(float(i.get("amount") or 0)),
                         "detail": i.get("detail")} for i in settlement.items or []]
        ctx["total"] = _fmt(float(settlement.total or 0))
        ctx["currency_label"] = settlement.currency or ctx["currency_label"]
        ctx["payee"] = settlement.payee or None
        if ctx["payee"] and ctx["payee"].get("nominees"):
            ctx["payee"] = {**ctx["payee"], "nominees": [{**n, "amount_text": _fmt(float(n.get("amount") or 0))}
                                                         for n in ctx["payee"]["nominees"]]}
        doc = exits.publish_letter(db, case.employee, "final_settlement_letter", ctx, by.id if by else None)
        case.letters = {**(case.letters or {}), "final": doc.id}
        db.commit()
        return doc.id
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("settlement %s: final letter", settlement.id)
        return None


# ─────────────────────────────────────────────────────────────── the exit meeting

def invite_ics(case: ExitCase, at: datetime, minutes: int, place: str | None, note: str | None,
               title: str = "Exit meeting", uid: str | None = None) -> bytes:
    from app.services.calendar_feeds import _event, _fold
    stamp = datetime.utcnow().replace(microsecond=0)
    ev = _event(uid or f"exit-meeting-{case.id}", title, at, at + timedelta(minutes=minutes), stamp, all_day=False,
                description=note or None)
    if place:
        ev.insert(-1, f"LOCATION:{place}")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//HRMS//Exit meeting//EN", "METHOD:PUBLISH", *ev,
             "END:VCALENDAR"]
    return ("\r\n".join(_fold(x) for x in lines) + "\r\n").encode("utf-8")


def save_meeting(db: Session, case: ExitCase, hr: Employee, at: datetime, minutes: int, place: str | None,
                 note: str | None, send: bool, request=None) -> ExitCase:
    """The exit meeting in the person's site time; Send also e-mails it as a calendar file and tells them in the app."""
    _case_for_hr(case)
    if case.kind == "death":
        raise HTTPException(409, "No exit meeting for this kind of exit")
    if send and case.hidden:
        from app.core.errors import AppError
        raise AppError(409, "Release the exit before sending the meeting", code="exit_confidential")
    if at.date() < _today(db, case.employee) or at.date() > _today(db, case.employee) + timedelta(days=365):
        raise _err("at", "From today to a year ahead")
    m = {"at": at.replace(second=0, microsecond=0).isoformat(), "minutes": int(minutes),
         "place": (place or "").strip()[:120] or None, "note": (note or "").strip()[:300] or None}
    old = case.meeting or {}
    same = all(old.get(k) == m[k] for k in ("at", "minutes", "place"))
    m["sent_at"] = old.get("sent_at") if same else None          # changed since the invite: not sent yet
    case.meeting = m
    db.commit()
    if send:
        emp = case.employee
        text = (f"Your exit meeting is on {at:%d %b %Y at %H:%M} ({minutes} minutes)"
                + (f" at {m['place']}" if m["place"] else "") + "." + (f" {m['note']}" if m["note"] else ""))
        exits._tell(db, [emp.id], "Exit meeting", text, "/my-exit", hr.id)
        if emp.email:
            from app.services import messaging
            ics = invite_ics(case, at, minutes, m["place"], m["note"])
            messaging.notify_email(db, emp.email, "exit_meeting", "Your exit meeting", text, employee_id=emp.id,
                                   attachments=[("exit-meeting.ics", ics, "text/calendar")])
        case.meeting = {**m, "sent_at": datetime.utcnow().isoformat(timespec="seconds")}
        db.commit()
    _audit(db, "exit_meeting_saved", hr.id, {"exit_id": case.id, "at": m["at"], "sent": bool(send)}, case.id, request)
    return case


REDUNDANCY_MEETINGS = {"manager": "Redundancy meeting with the manager", "hr": "Redundancy meeting with HR"}


def save_redundancy_meeting(db: Session, case: ExitCase, hr: Employee, which: str, at: datetime, minutes: int,
                            place: str | None, note: str | None, send: bool, request=None) -> ExitCase:
    """§80: a redundancy's two meetings, the manager's first and then HR's; Send e-mails the invite to the person and
    the one who holds it, and tells the person in the app."""
    from app.core.errors import AppError
    _case_for_hr(case)
    if which not in REDUNDANCY_MEETINGS:
        raise HTTPException(404, "Unknown meeting")
    if case.kind != "redundancy":
        raise AppError(409, "These meetings are for a redundancy", code="not_redundancy")
    if send and case.hidden:
        raise AppError(409, "Release the exit before sending the meeting", code="exit_confidential")
    if at.date() < _today(db, case.employee) or at.date() > _today(db, case.employee) + timedelta(days=365):
        raise _err("at", "From today to a year ahead")
    at = at.replace(second=0, microsecond=0)
    held = dict(case.meetings or {})
    other = held.get("hr" if which == "manager" else "manager") or {}
    other_at = datetime.fromisoformat(other["at"]) if other.get("at") else None
    if which == "hr" and other_at is None:
        raise AppError(409, "Set the manager's meeting first: the manager tells the person before HR meets them",
                       code="manager_meeting_first")
    if which == "hr" and at <= other_at:
        raise _err("at", f"After the manager's meeting ({other_at:%d %b %Y %H:%M})")
    if which == "manager" and other_at is not None and at >= other_at:
        raise _err("at", f"Before HR's meeting ({other_at:%d %b %Y %H:%M})")
    host = case.employee.reporting_manager_id if which == "manager" else hr.id
    m = {"at": at.isoformat(), "minutes": int(minutes), "place": (place or "").strip()[:120] or None,
         "note": (note or "").strip()[:300] or None, "host_id": host}
    old = held.get(which) or {}
    m["sent_at"] = old.get("sent_at") if all(old.get(k) == m[k] for k in ("at", "minutes", "place")) else None
    case.meetings = {**held, which: m}
    db.commit()
    if send:
        emp = case.employee
        title = REDUNDANCY_MEETINGS[which]
        text = (f"{title}: {at:%d %b %Y at %H:%M} ({minutes} minutes)" + (f" at {m['place']}" if m["place"] else "")
                + "." + (f" {m['note']}" if m["note"] else ""))
        exits._tell(db, [emp.id] + ([host] if host and host != hr.id else []), "Exit meeting", text, "/my-exit", hr.id)
        from app.services import messaging
        ics = invite_ics(case, at, minutes, m["place"], m["note"], title=title, uid=f"exit-{which}-meeting-{case.id}")
        host_emp = db.get(Employee, host) if host else None
        for person in [emp] + ([host_emp] if host_emp is not None and host_emp.id != emp.id else []):
            for to in messaging.mail_addresses([person]):
                messaging.notify_email(db, to, "exit_meeting", title, text, employee_id=person.id,
                                       attachments=[(f"{which}-meeting.ics", ics, "text/calendar")])
        case.meetings = {**case.meetings, which: {**m, "sent_at": datetime.utcnow().isoformat(timespec="seconds")}}
        db.commit()
    _audit(db, "exit_meeting_saved", hr.id, {"exit_id": case.id, "meeting": which, "at": m["at"], "sent": bool(send)},
           case.id, request)
    return case


def meetings_for(db: Session, emp: Employee, first: date, last: date) -> list[tuple[int, datetime, int, str | None]]:
    """The person's own exit meetings in the window (calendar feed)."""
    out = []
    for c in exits.shown(db.query(ExitCase).filter(ExitCase.employee_id == emp.id)):
        m = c.meeting or {}
        try:
            at = datetime.fromisoformat(m["at"])
        except (KeyError, TypeError, ValueError):
            continue
        if first <= at.date() <= last:
            out.append((c.id, at, int(m.get("minutes") or 30), m.get("place")))
    return out


def redundancy_meetings_for(db: Session, emp: Employee, first: date, last: date) -> list[tuple]:
    """§81: a redundancy's meetings in the window (calendar feed): the person's own once the invite is sent, and the
    ones they hold (the manager's, HR's). (uid, summary, at, minutes, place)."""
    out = []
    for c in db.query(ExitCase).filter(ExitCase.kind == "redundancy", ExitCase.status.in_(OPEN),
                                       ExitCase.meetings.isnot(None)):
        for which, m in (c.meetings or {}).items():
            if not isinstance(m, dict) or not m.get("at"):
                continue
            try:
                at = datetime.fromisoformat(m["at"])
            except (TypeError, ValueError):
                continue
            if not first <= at.date() <= last:
                continue
            own = c.employee_id == emp.id and m.get("sent_at") and not c.hidden
            host = m.get("host_id") == emp.id and c.employee_id != emp.id
            if not (own or host):
                continue
            who = "your manager" if which == "manager" else "HR"
            title = f"Redundancy meeting with {who}" if own else f"Redundancy meeting: {c.employee.name}"
            out.append((f"redundancy-{c.id}-{which}", title, at, int(m.get("minutes") or 30), m.get("place")))
    return out


# ─────────────────────────────────────────────────────────────── benefits after the exit

def _add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return d.replace(year=y, month=m, day=day)
        except ValueError:
            continue
    return d


def cover_end(db: Session, emp: Employee, last_day: date) -> date:
    """69: health cover runs on after the last day for some kinds (Exit settings: redundancy 3, retirement 6 months)."""
    case = (db.query(ExitCase).filter(ExitCase.employee_id == emp.id, ExitCase.status.in_(("approved", "completed")),
                                      ExitCase.last_day == last_day)
            .order_by(ExitCase.id.desc()).first())
    months = int(exits.settings_of(db)["cover_months"].get(case.kind, 0)) if case is not None else 0
    return _add_months(last_day, months) if months else last_day
