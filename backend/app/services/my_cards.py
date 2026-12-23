"""
61 (47 E): the employee's assistant on their Home. A few cards worked out from the person's own data, each with
a next step drafted for them; nothing is sent or changed until they press it themselves. In the app only.

  checkout   a day of the last week with a check-in and no check-out: a correction drafted with the time the
             camera last saw them (else the shift's end); Send asks their approver as any correction does
  leave      the last 45 days of the year: yearly leave that will lapse (more than carries over); comp-off
             days that expire within 30 days
  document   their passport, visa or other ID expiring within 60 days
  payslip    a payslip made final in the last 30 days: open it, or ask the assistant to explain it

  cards(db, emp)             the cards not dismissed, most urgent first
  dismiss(db, emp, key)      "Not Now": that card stays away (a new day or month makes a new card)
"""
from __future__ import annotations

import calendar
import json
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.employee import Employee

LOOK_BACK_DAYS = 7
LEAVE_DAYS = 45
COMP_OFF_DAYS = 30
DOC_DAYS = 60
PAYSLIP_DAYS = 30
KEEP_DISMISSED = 200
ORDER = ("checkout", "document", "leave", "payslip")


def _key(emp_id: int) -> str:
    return f"my_cards:dismissed:{emp_id}"


def _dismissed(db: Session, emp_id: int) -> list[str]:
    row = db.get(AppSetting, _key(emp_id))
    try:
        v = json.loads(row.value) if row and row.value else []
    except ValueError:
        v = []
    return v if isinstance(v, list) else []


def dismiss(db: Session, emp: Employee, key: str) -> None:
    keys = [k for k in _dismissed(db, emp.id) if k != key][-(KEEP_DISMISSED - 1):] + [key[:80]]
    row = db.get(AppSetting, _key(emp.id))
    if row is None:
        db.add(AppSetting(key=_key(emp.id), value=json.dumps(keys)))
    else:
        row.value = json.dumps(keys)
    db.commit()


def _hm(t) -> str:
    return t.strftime("%H:%M")


def _checkouts(db: Session, emp: Employee, now: datetime) -> list[dict]:
    from app.models.attendance import AttendanceLog
    from app.models.timesheet import AttendanceCorrection
    from app.services import timesheet_service
    from app.services.agents.attendance_agent import _checkout
    from app.services.shift_service import ShiftResolver
    today = now.date()
    logs = (db.query(AttendanceLog).filter(AttendanceLog.employee_id == emp.id, AttendanceLog.login_time.isnot(None),
                                           AttendanceLog.logout_time.is_(None),
                                           AttendanceLog.date >= today - timedelta(days=LOOK_BACK_DAYS),
                                           AttendanceLog.date < today).order_by(AttendanceLog.date.desc()).all())
    asked = {c.date for c in db.query(AttendanceCorrection.date).filter(
        AttendanceCorrection.employee_id == emp.id, AttendanceCorrection.status == "pending",
        AttendanceCorrection.date >= today - timedelta(days=LOOK_BACK_DAYS))}
    shifts, out = ShiftResolver(db), []
    for log in logs:
        if log.date in asked or timesheet_service.is_locked(db, emp.id, log.date):
            continue
        at, why = _checkout(db, emp.id, log.date, shifts, now)
        if at is None:
            continue
        out.append({"key": f"checkout:{log.date.isoformat()}", "kind": "checkout", "tone": "warning",
                    "title": f"No Check-out on {log.date:%a %d %b}",
                    "text": f"You checked in at {_hm(log.login_time)} but there is no check-out. A correction is "
                            f"ready with {_hm(at)} ({why}). Change the time if it is wrong, then send it to your "
                            "approver.",
                    "action": {"type": "correction", "date": log.date.isoformat(), "logout_time": _hm(at),
                               "reason": f"I forgot to check out; I left at about {_hm(at)}."}})
    return out


def _leave(db: Session, emp: Employee, today: date) -> list[dict]:
    from app.models.leave import LeaveBalance
    from app.services import leave_policy, leave_types
    out = []
    year_end = date(today.year, 12, 31)
    if (year_end - today).days <= LEAVE_DAYS:
        caps = leave_policy.carry_caps(db)
        cat = leave_types.catalog(db)
        rows = {r.leave_type: r for r in db.query(LeaveBalance).filter(LeaveBalance.employee_id == emp.id,
                                                                       LeaveBalance.year == today.year)}
        for code, cap in caps.items():
            lt = cat.get(code)
            if lt is None or not lt.active or code not in rows:
                continue
            lapse = round(leave_policy.unused_days(db, emp, code, today.year, rows[code]) - cap, 1)
            if lapse >= 1:
                name = leave_types.label(db, code, cat=cat)
                keep = f"only {cap:g} day(s) carry over" if cap else "none carry over"
                out.append({"key": f"leave:{code}:{today.year}", "kind": "leave", "tone": "info",
                            "title": f"{lapse:g} {name} Day(s) Lapse on 31 Dec",
                            "text": f"You have {lapse:g} more {name} day(s) than carry over to next year ({keep}). "
                                    "Plan them before the year ends.",
                            "action": {"type": "link", "to": "/leaves", "label": "Apply for Leave"}})
    co = leave_policy.comp_off_balance(db, emp.id, today)
    nxt = co["next_expiry"]
    if co["remaining_days"] > 0 and nxt is not None and (nxt - today).days <= COMP_OFF_DAYS:
        out.append({"key": f"compoff:{nxt.isoformat()}", "kind": "leave", "tone": "info",
                    "title": f"Comp-off Expires on {nxt:%d %b}",
                    "text": f"You have {co['remaining_days']:g} comp-off day(s); the first of them expire on "
                            f"{nxt:%d %b %Y}. Use them before then.",
                    "action": {"type": "link", "to": "/leaves", "label": "Apply for Leave"}})
    return out


def _documents(db: Session, emp: Employee, today: date) -> list[dict]:
    from app.models.org import ID_DOCUMENT_LABELS, EmployeeIdDocument
    out = []
    for d in (db.query(EmployeeIdDocument).filter(EmployeeIdDocument.employee_id == emp.id,
                                                  EmployeeIdDocument.superseded == False,  # noqa: E712
                                                  EmployeeIdDocument.expiry_date.isnot(None),
                                                  EmployeeIdDocument.expiry_date <= today + timedelta(days=DOC_DAYS))
              .order_by(EmployeeIdDocument.expiry_date)):
        name = ID_DOCUMENT_LABELS.get(d.kind, d.kind.replace("_", " "))
        gone = d.expiry_date < today
        out.append({"key": f"document:{d.id}:{d.expiry_date.isoformat()}", "kind": "document", "tone": "warning",
                    "title": f"Your {name} {'Expired' if gone else 'Expires'} on {d.expiry_date:%d %b %Y}",
                    "text": ("Upload the renewed one so HR can check it." if gone else
                             f"{(d.expiry_date - today).days} day(s) left. Renew it in time and upload the new one "
                             "so HR can check it."),
                    "action": {"type": "link", "to": "/my-documents", "label": "Upload the New One"}})
    return out


def _payslip(db: Session, emp: Employee, now: datetime) -> list[dict]:
    from app.models.payroll import PayrollRecord
    from app.services import ai_chat, ai_policy
    r = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id, PayrollRecord.status == "final",
                                        PayrollRecord.run_kind == "regular",
                                        PayrollRecord.finalized_at >= now - timedelta(days=PAYSLIP_DAYS))
         .order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc()).first())
    if r is None:
        return []
    month = f"{calendar.month_name[r.month]} {r.year}"
    ask = ai_chat.allowed(db, emp) and ai_policy.for_user(db, emp)["pay"]
    return [{"key": f"payslip:{r.year}-{r.month:02d}", "kind": "payslip", "tone": "info",
             "title": f"Your {month} Payslip Is Ready",
             "text": "Open it to see your pay and deductions" + (", or ask the assistant to explain any line." if ask
                                                                  else "."),
             "action": {"type": "ask", "question": f"Explain my payslip for {month}: what each line is and why my "
                                                   "net pay is what it is.", "label": "Explain It",
                        "link": "/payroll", "link_label": "Open Payslip"} if ask else
                       {"type": "link", "to": "/payroll", "label": "Open Payslip"}}]


def cards(db: Session, emp: Employee) -> list[dict]:
    from app.services import location_service
    now = location_service.now_in(location_service.timezone_for(db, emp)).replace(tzinfo=None)
    today = now.date()
    found = [*_checkouts(db, emp, now), *_documents(db, emp, today), *_leave(db, emp, today), *_payslip(db, emp, now)]
    hidden = set(_dismissed(db, emp.id))
    return sorted((c for c in found if c["key"] not in hidden), key=lambda c: ORDER.index(c["kind"]))
