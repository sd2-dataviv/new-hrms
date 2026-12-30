"""
Phase 13: exits.

  notice_for(db, emp)                  the notice period: probation policy's, else the country's
  resign(db, emp, ...)                 the employee's resignation (earliest last day shown first)
  acknowledge / approve / withdraw     manager, then HR (who fixes the last day and the shortfall)
  start_by_hr(db, hr, emp, ...)        termination, end of contract, absconding, retirement, death, not confirmed
  clearance(db, case)                  the exit journey's tasks, and the charges they recorded
  interview / interview_summary        the exit interview (anonymous: only in totals)
  make_settlement(db, case, hr)        F&F prefilled (the existing settlement), a draft for HR
  make_letters(db, case, hr)           relieving + experience letters, published to their documents
  end_access(db, case, by)             end of the last day: login off, tokens revoked, face removed,
                                       punches refused, alumni access for 12 months
  run_due(db)                          the scheduler: access off for exits whose last day has passed
  release / end_access_now             69: a confidential exit told to the person; access off at once with
                                       tasks for IT, Security and Finance (more in exit_playbooks)
  jm_weekly / law_notice               §79: Jamaica's normal week's wage and the ETRP Act's notice pay in lieu
"""
from __future__ import annotations

import json
import logging
import os
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.exit import CONFIDENTIAL_KINDS, KINDS, OPEN, REASONS, SETTLEMENT_REASON, ExitCase
from app.services import org_scope

log = logging.getLogger(__name__)
SETTINGS_KEY = "exit"
NOTICE_DEFAULTS = {"IN": 30, "AE": 30, "SA": 60, "QA": 30, "KW": 90, "OM": 30, "BH": 30, "JM": 14}
GENDERS = ("male", "female")                        # §79: a company's retirement age may differ by these
ALUMNI_DAYS = 365
INTERVIEW_RATINGS = ("manager", "pay", "growth", "workload", "culture")
EXIT_TEMPLATE_FLAG = "journey_exit_template_seeded"
ABANDON_DAYS = 3                                    # 69: an alert after more than this many absent working days
RETIREMENT_AGE = 60                                 # 69: a company may set its own (0: none)
COVER_MONTHS = {"redundancy": 3, "retirement": 6}   # 69: health cover after the last day, by kind
BEFORE_RELEASE = ("security", "it")                 # 69: a confidential exit's steps before the person is told
PENSION_STATEMENT_DAYS = 5                          # §80: working days for the pension administrator's statement
COUNSELLING_TEXT_MAX = 4000


def _err(field: str, msg: str):
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


# ─────────────────────────────────────────────────────────────── settings and dates

def settings_of(db: Session) -> dict:
    row = db.get(AppSetting, SETTINGS_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    return {"notice_days": {**NOTICE_DEFAULTS, **(saved.get("notice_days") or {})},
            "alumni_days": int(saved.get("alumni_days") or ALUMNI_DAYS),
            "abandon_days": int(saved.get("abandon_days", ABANDON_DAYS)),
            "retirement_age": int(saved.get("retirement_age", RETIREMENT_AGE)),
            "retirement_ages": {str(k): int(v) for k, v in (saved.get("retirement_ages") or {}).items()},
            "retirement_ages_by_gender": {str(k): {g: int(n) for g, n in (v or {}).items() if g in GENDERS}  # §79
                                          for k, v in (saved.get("retirement_ages_by_gender") or {}).items()},
            "cover_months": {**COVER_MONTHS, **(saved.get("cover_months") or {})},
            "welfare_amounts": {str(k): float(v) for k, v in (saved.get("welfare_amounts") or {}).items()},  # §77
            "pension_statement_days": int(saved.get("pension_statement_days", PENSION_STATEMENT_DAYS)),     # §80
            "interview_form": saved.get("interview_form") or None,                                         # §80
            "counselling": {"text": str((saved.get("counselling") or {}).get("text") or ""),
                            "file": (saved.get("counselling") or {}).get("file") or None}}


WELFARE_MAX = 10_000_000


def welfare_amount_for(db: Session, emp: Employee) -> float:
    """§77: the company's funeral and welfare support on a death in service; 0 = none."""
    ent = org_scope.entity_of(db, emp)
    return float(settings_of(db)["welfare_amounts"].get(str(ent.id), 0)) if ent else 0.0


def _age_ok(v) -> bool:
    return not isinstance(v, bool) and isinstance(v, int) and (v == 0 or 45 <= v <= 80)


def retirement_age_for(db: Session, emp: Employee) -> int:
    """69: the company's retirement age, else the default; 0: none. §79: the company's age for their gender wins."""
    s = settings_of(db)
    ent = org_scope.entity_of(db, emp)
    if ent is not None:
        by_gender = s["retirement_ages_by_gender"].get(str(ent.id), {}).get((emp.gender or "").strip().lower())
        if by_gender is not None:
            return by_gender
    own = s["retirement_ages"].get(str(ent.id)) if ent else None
    return s["retirement_age"] if own is None else own


def jm_weekly(emp: Employee, rules: dict) -> tuple[float, str]:
    """§79: a normal week's wage and how: the month x 12 / 52, a day's rate x 5, an hour's x the week's hours."""
    basis = emp.pay_basis or "monthly"
    if basis == "monthly":
        from app.services import jamaica_payroll
        monthly = float(emp.monthly_salary or 0)
        return round(jamaica_payroll.weekly_wage(monthly), 2), f"monthly pay {monthly:,.2f} x 12 / 52"
    rate = float(emp.pay_rate or 0)
    if basis == "hourly":
        hours = float(rules.get("minimum_wage_weekly_hours") or 40)
        return round(rate * hours, 2), f"hourly rate {rate:,.2f} x {hours:g} hours"
    return round(rate * 5, 2), f"daily rate {rate:,.2f} x 5 days"


def law_notice(db: Session, emp: Employee, last_day: date, reason: str) -> tuple[int, float, float]:
    """§79: notice pay in lieu by law, (calendar days, weeks, years of service): Jamaica's employer notice for the
    service (ETRP Act) on a redundancy; (0, 0, years) elsewhere."""
    from app.services import india_compliance, jamaica_payroll
    ent = org_scope.entity_of(db, emp)
    years = jamaica_payroll.service_years(india_compliance.to_date(emp.join_date), last_day)
    if reason != "redundancy" or not jamaica_payroll.is_jamaica(ent):
        return 0, 0.0, years
    weeks = jamaica_payroll.notice_weeks(india_compliance.rules_of(ent), years)
    return int(round(weeks * 7)), weeks, years


LAST_DAY_SLACK = 180          # a resignation's last day: at most this long after the notice ends


def save_settings(db: Session, changes: dict) -> dict:
    cur = settings_of(db)
    errs = []
    for k, v in (changes.get("notice_days") or {}).items():
        if k not in NOTICE_DEFAULTS:
            errs.append({"loc": ["body", "notice_days", k], "msg": "Not a known employee type", "type": "value_error"})
        elif isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 180:
            errs.append({"loc": ["body", "notice_days", k], "msg": "0 to 180 days", "type": "value_error"})
        else:
            cur["notice_days"][k] = v
    if changes.get("alumni_days") is not None:
        v = changes["alumni_days"]
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 3 * 365:
            errs.append({"loc": ["body", "alumni_days"], "msg": "0 to 1095 days", "type": "value_error"})
        else:
            cur["alumni_days"] = v
    if changes.get("abandon_days") is not None:              # 69
        v = changes["abandon_days"]
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 30:
            errs.append({"loc": ["body", "abandon_days"], "msg": "0 (off) to 30 working days", "type": "value_error"})
        else:
            cur["abandon_days"] = v
    if changes.get("retirement_age") is not None:
        if not _age_ok(changes["retirement_age"]):
            errs.append({"loc": ["body", "retirement_age"], "msg": "0 (none) or 45 to 80", "type": "value_error"})
        else:
            cur["retirement_age"] = changes["retirement_age"]
    if changes.get("retirement_ages") is not None:
        from app.models.org import LegalEntity
        known = {str(i) for (i,) in db.query(LegalEntity.id)}
        for k, v in changes["retirement_ages"].items():
            if str(k) not in known:
                errs.append({"loc": ["body", "retirement_ages", k], "msg": "Not a known company", "type": "value_error"})
            elif v is None:
                cur["retirement_ages"].pop(str(k), None)
            elif not _age_ok(v):
                errs.append({"loc": ["body", "retirement_ages", k], "msg": "0 (none) or 45 to 80", "type": "value_error"})
            else:
                cur["retirement_ages"][str(k)] = v
    if changes.get("retirement_ages_by_gender") is not None:     # §79: {company id: {male: age, female: age}}
        from app.models.org import LegalEntity
        known = {str(i) for (i,) in db.query(LegalEntity.id)}
        for k, v in changes["retirement_ages_by_gender"].items():
            loc = ["body", "retirement_ages_by_gender", k]
            if str(k) not in known:
                errs.append({"loc": loc, "msg": "Not a known company", "type": "value_error"})
                continue
            if v is None:
                cur["retirement_ages_by_gender"].pop(str(k), None)
                continue
            if not isinstance(v, dict):
                errs.append({"loc": loc, "msg": "An age for male and for female", "type": "value_error"})
                continue
            ages = dict(cur["retirement_ages_by_gender"].get(str(k), {}))
            for g, n in v.items():
                if g not in GENDERS:
                    errs.append({"loc": [*loc, g], "msg": "male or female", "type": "value_error"})
                elif n is None:
                    ages.pop(g, None)
                elif not _age_ok(n):
                    errs.append({"loc": [*loc, g], "msg": "0 (none) or 45 to 80", "type": "value_error"})
                else:
                    ages[g] = n
            if ages:
                cur["retirement_ages_by_gender"][str(k)] = ages
            else:
                cur["retirement_ages_by_gender"].pop(str(k), None)
    for k, v in (changes.get("cover_months") or {}).items():
        if k not in KINDS:
            errs.append({"loc": ["body", "cover_months", k], "msg": "Not a kind of exit", "type": "value_error"})
        elif isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 24:
            errs.append({"loc": ["body", "cover_months", k], "msg": "0 to 24 months", "type": "value_error"})
        else:
            cur["cover_months"][k] = v
    if changes.get("welfare_amounts") is not None:          # §77
        from app.models.org import LegalEntity
        known = {str(i) for (i,) in db.query(LegalEntity.id)}
        for k, v in changes["welfare_amounts"].items():
            if str(k) not in known:
                errs.append({"loc": ["body", "welfare_amounts", k], "msg": "Not a known company", "type": "value_error"})
            elif v is None or v == 0:
                cur["welfare_amounts"].pop(str(k), None)
            elif isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v <= WELFARE_MAX:
                errs.append({"loc": ["body", "welfare_amounts", k], "msg": "0 (none) to 10,000,000",
                             "type": "value_error"})
            else:
                cur["welfare_amounts"][str(k)] = round(float(v), 2)
    if changes.get("pension_statement_days") is not None:   # §80
        v = changes["pension_statement_days"]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 30:
            errs.append({"loc": ["body", "pension_statement_days"], "msg": "1 to 30 working days", "type": "value_error"})
        else:
            cur["pension_statement_days"] = v
    if changes.get("interview_form") is not None:           # §80: {} = the five ratings
        from app.services import exit_details
        try:
            cur["interview_form"] = exit_details.clean_form(changes["interview_form"])
        except HTTPException as e:
            errs.extend(e.detail if isinstance(e.detail, list) else [])
    if changes.get("counselling_text") is not None:         # §80
        text = str(changes["counselling_text"]).strip()
        if len(text) > COUNSELLING_TEXT_MAX:
            errs.append({"loc": ["body", "counselling_text"], "msg": f"At most {COUNSELLING_TEXT_MAX} characters",
                         "type": "value_error"})
        else:
            cur["counselling"] = {**cur["counselling"], "text": text}
    if "counselling_file" in changes:                       # §80: set by the upload, never by the form
        cur["counselling"] = {**cur["counselling"], "file": changes["counselling_file"]}
    if errs:                                                # refused, never changed in silence
        raise HTTPException(422, errs)
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    return cur


def today_for(db: Session, emp: Employee) -> date:
    from app.services import location_service
    loc = location_service.location_for(db, emp)
    return location_service.now_in(loc.timezone if loc else location_service.FALLBACK_TIMEZONE).date()


def notice_for(db: Session, emp: Employee) -> int:
    """During probation: the probation policy's notice; otherwise the country's (Exit settings)."""
    if (emp.employment_status or "") == "probation":
        try:
            from app.services import probation
            return int(probation.policy_for(db, emp).notice_days or 0)
        except Exception:  # noqa: BLE001
            pass
    from app.services import org_scope
    ent = org_scope.entity_of(db, emp)
    return int(settings_of(db)["notice_days"].get(ent.country if ent else "IN", 30))


def open_case(db: Session, emp_id: int) -> ExitCase | None:
    return (db.query(ExitCase).filter(ExitCase.employee_id == emp_id, ExitCase.status.in_(OPEN))
            .order_by(ExitCase.id.desc()).first())


def _hr(db: Session, emp: Employee | None = None) -> list[Employee]:
    """Active HR; with emp, only the HR whose companies cover that person."""
    rows = (db.query(Employee).execution_options(skip_scope=True)
            .filter(Employee.role == "admin", Employee.is_active == True).all())  # noqa: E712
    if emp is None:
        return rows
    from app.services import org_scope
    ids = set(org_scope.hr_covering(db, emp))
    return [h for h in rows if h.id in ids]


def _hr_of(db: Session, case: ExitCase) -> list[Employee]:
    """HR covering the person leaving; §78 C: a restricted exit's are only the HR named on it."""
    from app.services import case_access
    rows = _hr(db, case.employee)
    ok = case_access.allowed(db, "exit", case.id, {h.id for h in rows})
    return [h for h in rows if h.id in ok]


def _tell(db: Session, ids, title: str, message: str, link: str, by: int | None = None,
          event: str | None = "exit_update") -> None:
    """69: pushed as a neutral "Exit update" (event None: as an approval waiting)."""
    from app.services.notification_service import notify
    for pid in {i for i in ids if i}:
        notify(db, pid, title=title, message=message, category="approval", link=link, created_by=by, commit=False,
               event=event)
    db.commit()


def hidden_journey_ids(db: Session) -> set[int]:
    """69: the journeys of confidential exits not released yet."""
    return {j for (j,) in db.query(ExitCase.journey_id).filter(
        ExitCase.confidential == True, ExitCase.released_at.is_(None), ExitCase.journey_id.isnot(None),  # noqa: E712
        ExitCase.status.in_(OPEN))}


def shown(query):
    """69: a query of exits without the confidential ones not released yet (for anyone but HR)."""
    from sqlalchemy import or_
    return query.filter(or_(ExitCase.confidential == False, ExitCase.released_at.isnot(None)))  # noqa: E712


def _emit(db: Session, event: str, case: ExitCase, **extra) -> None:
    from app.services import webhooks
    e = case.employee
    webhooks.emit(db, event, {"exit_id": case.id, "employee_id": e.id, "employee_code": e.employee_code, "name": e.name,
                              "department": e.department, "kind": case.kind,
                              "last_day": case.last_day.isoformat() if case.last_day else None, **extra})


# ─────────────────────────────────────────────────────────────── the request

def resign(db: Session, emp: Employee, reason_code: str | None, reason: str | None, requested_last_day: date | None) -> ExitCase:
    if open_case(db, emp.id):
        raise HTTPException(409, "You already have a resignation in progress")
    if reason_code and reason_code not in REASONS:
        raise _err("reason_code", "Choose a reason")
    today = today_for(db, emp)
    if requested_last_day is not None and requested_last_day < today:
        raise _err("requested_last_day", "The last day can't be in the past")
    days = notice_for(db, emp)
    earliest = today + timedelta(days=days)
    if requested_last_day is not None and requested_last_day > earliest + timedelta(days=LAST_DAY_SLACK):
        raise _err("requested_last_day", f"At most {LAST_DAY_SLACK} days after the notice ends "
                                         f"({earliest + timedelta(days=LAST_DAY_SLACK):%d %b %Y})")
    text = (reason or "").strip()
    if not reason_code and len(text) < 5:                 # 42: a stray request doesn't start an exit
        raise _err("reason" if text else "reason_code",
                   "Write a little more (5+ characters)" if text else "Choose a reason or write one")
    if reason_code == "other" and len(text) < 5:
        raise _err("reason", "Say what the other reason is (5+ characters)")
    case = ExitCase(employee_id=emp.id, kind="resignation", started_by="employee", reason_code=reason_code,
                    reason=(reason or "").strip()[:2000] or None, status="requested", notice_days=days,
                    requested_last_day=requested_last_day or earliest, earliest_last_day=earliest,
                    manager_id=emp.reporting_manager_id, created_by=emp.id)
    db.add(case)
    try:
        db.commit()
    except IntegrityError:                                # another tab resigned at the same moment
        db.rollback()
        raise HTTPException(409, "You already have a resignation in progress")
    db.refresh(case)
    _emit(db, "resignation.submitted", case)
    who = [emp.reporting_manager_id] if emp.reporting_manager_id else []
    _tell(db, who + [h.id for h in _hr(db, emp)], "Resignation", f"{emp.name} resigned; wants {case.requested_last_day:%d %b %Y} "
          f"as the last day (notice: {days} days, earliest {earliest:%d %b %Y}).", f"/exits/{case.id}", emp.id, event=None)
    return case


def withdraw(db: Session, case: ExitCase, user: Employee, note: str | None) -> ExitCase:
    if case.status not in ("requested", "acknowledged"):
        raise HTTPException(409, "It can be withdrawn only before HR approves it" if case.status == "approved"
                            else f"This exit is {case.status}")
    if user.id != case.employee_id and user.role != "admin":
        raise HTTPException(403, "Only the employee (or HR) can withdraw it")
    case.status, case.closed_note = "withdrawn", (note or "").strip()[:300] or None
    db.commit()
    _tell(db, [case.manager_id] + [h.id for h in _hr_of(db, case)], "Resignation withdrawn",
          f"{case.employee.name} withdrew their resignation.", f"/exits/{case.id}", user.id)
    return case


def acknowledge(db: Session, case: ExitCase, user: Employee, note: str | None, proposed_last_day: date | None) -> ExitCase:
    from app.core.dependencies import is_manager_of
    if case.status != "requested":
        raise HTTPException(409, f"This exit is {case.status}")
    if user.role != "admin" and not is_manager_of(user, case.employee_id, db):
        raise HTTPException(403, "Only their manager (or HR) can acknowledge it")
    if user.id == case.employee_id:
        raise HTTPException(403, "You can't acknowledge your own resignation")
    if proposed_last_day is not None and proposed_last_day < today_for(db, case.employee):
        raise _err("proposed_last_day", "The last day can't be in the past")
    if proposed_last_day is not None and proposed_last_day > today_for(db, case.employee) + timedelta(days=365):
        raise _err("proposed_last_day", "At most a year from today")
    case.status, case.manager_note, case.manager_last_day, case.manager_at = \
        "acknowledged", (note or "").strip()[:500] or None, proposed_last_day, datetime.utcnow()
    case.manager_id = user.id if user.role != "admin" else case.manager_id
    db.commit()
    _tell(db, [h.id for h in _hr_of(db, case)], "Resignation acknowledged",
          f"{case.employee.name}'s manager acknowledged it" + (f" and proposes {proposed_last_day:%d %b %Y}" if proposed_last_day else "")
          + ". HR approves the last day.", f"/exits/{case.id}", user.id)
    return case


def _shortfall(case: ExitCase, last_day: date) -> int:
    if case.kind != "resignation" or not case.earliest_last_day:
        return 0
    return max(0, (case.earliest_last_day - last_day).days)


def _for_them(items: list | None) -> list:
    """F&F lines as the person sees them: without the hints meant for HR ("... (Employees page)")."""
    import re
    return [{**i, "detail": re.sub(r"\s*\([^()]*\bpage\)\s*$", "", i["detail"])} if isinstance(i, dict) and i.get("detail") else i
            for i in (items or [])]


def resigned_on(db: Session, case: ExitCase) -> date | None:
    """The day (site time) the person sent their resignation."""
    if case.kind != "resignation" or not case.created_at:
        return None
    from app.services import location_service
    at = case.created_at if case.created_at.tzinfo else case.created_at.replace(tzinfo=timezone.utc)  # stored as UTC
    return location_service.local_time(at, location_service.timezone_for(db, case.employee)).date()


def _check_last_day(db: Session, case: ExitCase, last_day: date) -> None:
    """HR may set a past last day (someone stopped coming), but not one before they resigned:
    payroll stops at the last day, so days they worked would go unpaid."""
    if last_day < today_for(db, case.employee) - timedelta(days=60):
        raise _err("last_day", "More than 60 days in the past: check the date")
    if last_day > today_for(db, case.employee) + timedelta(days=365):
        raise _err("last_day", "At most a year from today")
    joined = case.employee.join_date
    joined = joined.date() if isinstance(joined, datetime) else joined
    if joined and last_day < joined:                                   # 37 B4
        raise _err("last_day", f"The last day can't be before they joined ({joined:%d %b %Y})")
    sent = resigned_on(db, case)
    if sent and last_day < sent:
        raise _err("last_day", f"The last day can't be before they resigned ({sent:%d %b %Y})")


def _set_reports_to(db: Session, case: ExitCase, reports_to_id: int | None) -> None:
    """37 B4: who the leaver's direct reports move to at the end (default: the leaver's own manager)."""
    if reports_to_id is None:
        return
    from app.routers.employees import check_manager
    if reports_to_id == case.employee_id:
        raise _err("reports_to_id", "Choose someone other than the person leaving")
    try:
        check_manager(db, None, reports_to_id)
    except HTTPException as e:
        raise _err("reports_to_id", e.detail[0]["msg"] if isinstance(e.detail, list) else str(e.detail))
    case.reports_to_id = reports_to_id


def approve(db: Session, case: ExitCase, hr: Employee, last_day: date, shortfall: str, note: str | None,
            reports_to_id: int | None = None) -> ExitCase:
    if case.status not in ("requested", "acknowledged"):
        raise HTTPException(409, f"This exit is {case.status}")
    if case.employee_id == hr.id:
        raise HTTPException(403, "Another HR person approves your own exit")
    _check_last_day(db, case, last_day)
    _set_reports_to(db, case, reports_to_id)
    days = _shortfall(case, last_day)
    if days and shortfall not in ("waived", "recovered"):
        raise _err("shortfall", f"{days} day(s) short of the notice: waive them, or recover them in F&F")
    case.last_day, case.shortfall_days = last_day, days
    case.shortfall = shortfall if days else "none"
    case.status, case.hr_by, case.hr_at, case.hr_note = "approved", hr.id, datetime.utcnow(), (note or "").strip()[:500] or None
    _set_leaving(db, case, hr)
    db.commit()
    if case.hidden:                                    # 69: only HR knows until it is released
        _tell(db, [h.id for h in _hr_of(db, case) if h.id != hr.id], "Confidential exit",
              f"{case.employee.name}: a confidential exit was recorded. Security and IT steps have started; "
              "the person and their manager are told when HR releases it.", f"/exits/{case.id}", hr.id)
        return case
    _announce(db, case, hr)
    if case.kind == "resignation":                     # 69: what to hand back, what they will get
        from app.services import exit_playbooks
        exit_playbooks.acknowledgement_letter(db, case, hr)
    return case


def _announce(db: Session, case: ExitCase, by: Employee | None) -> None:
    """The person and their manager are told, and the outside systems; never a person who has died."""
    _emit(db, "resignation.approved" if case.kind == "resignation" else "exit.started", case)
    emp, last_day, days = case.employee, case.last_day, case.shortfall_days
    by_id = by.id if by else None
    if case.kind == "death":
        _tell(db, [case.manager_id] + [h.id for h in _hr_of(db, case) if h.id != by_id], "Exit recorded",
              f"{emp.name}: HR has recorded their death in service.", f"/exits/{case.id}", by_id)
        return
    _tell(db, [case.employee_id, case.manager_id], "Exit approved",
          f"Last working day: {last_day:%d %b %Y}." + (f" Notice short by {days} day(s): {case.shortfall}." if days else ""),
          f"/exits/{case.id}", by_id)
    from app.services import messaging
    messaging.notify_employee(db, emp, "hr_message",
                              message=f"your last working day is {last_day:%d %b %Y}. HR will share the next steps.")
    if case.kind == "redundancy":                      # §80: HR's counselling and support information
        from app.services import exit_details
        exit_details.share_counselling(db, case, by, quiet=True)


def _set_leaving(db: Session, case: ExitCase, by: Employee | None) -> None:
    """The person is on notice; the exit journey (clearance) runs to the last day. 69: a confidential exit
    changes nothing on the profile and starts only the Security and IT steps until it is released."""
    emp = case.employee
    if not case.hidden:
        emp.employment_status = "notice"
        emp.last_working_day = case.last_day
    from app.models.journey import Journey
    from app.services import journeys
    seed_exit_template(db)
    j = case.journey
    if j is not None and j.status == "active":
        journeys.reschedule(db, j, case.last_day)
        _after_journey(db, case)
        return
    if db.query(Journey.id).filter(Journey.employee_id == emp.id, Journey.kind == "exit", Journey.status == "active").first():
        return
    try:
        j = journeys.start(db, "exit", emp, case.last_day, created_by=by.id if by else None, commit=False,
                           exit_kind=case.kind,
                           keep=(lambda s: s.owner in BEFORE_RELEASE and s.title not in AFTER_RELEASE)
                           if case.hidden else None)
        db.flush()
        case.journey = j                                       # not only the id: case.journey was read as None above
        _after_journey(db, case)
    except HTTPException as e:                                 # no exit template fits: HR adds one
        log.warning("exit %s: no journey: %s", case.id, e.detail)


def _after_journey(db: Session, case: ExitCase) -> None:
    """§80: the health card step says kept or destroyed; the pension statement keeps its own due day."""
    from app.services import exit_details
    try:
        exit_details.after_journey(db, case)
    except Exception:  # noqa: BLE001  (a hint never stops the exit)
        log.exception("exit %s: step details", case.id)


def kin(raw) -> dict | None:
    """69: next of kin as saved: name, relation, phone, email, address; None when it says nothing."""
    if not isinstance(raw, dict):
        return None
    lim = {"name": 120, "relation": 60, "phone": 30, "email": 120, "address": 300}
    out = {k: str(raw.get(k) or "").strip()[:n] for k, n in lim.items()}
    out = {k: v for k, v in out.items() if v}
    return out if (out.get("name") or out.get("phone")) else None


def start_by_hr(db: Session, hr: Employee, emp: Employee, kind: str, reason: str | None, last_day: date,
                note: str | None = None, reports_to_id: int | None = None, *, confidential: bool = False,
                notice_pay_days: int | None = 0, next_of_kin: dict | None = None) -> ExitCase:
    if kind not in KINDS or kind == "resignation":
        raise _err("kind", "Termination, redundancy, end of contract, absconding, retirement, death, not confirmed or other")
    if confidential and kind not in CONFIDENTIAL_KINDS:
        raise _err("confidential", "Only a termination, a redundancy or not confirmed after probation stays confidential")
    if emp.id == hr.id:
        raise HTTPException(403, "Another HR person starts your own exit")
    if not emp.is_active:
        raise HTTPException(409, f"{emp.name} has already left")
    if open_case(db, emp.id):
        raise HTTPException(409, f"{emp.name} already has an exit in progress")
    family = kin(next_of_kin) or (kin(emp.emergency_contact) if kind in ("death", "absconding") else None)
    if notice_pay_days is None:                            # §79: not given: the law's notice (Jamaica), else none
        notice_pay_days = law_notice(db, emp, last_day, SETTLEMENT_REASON.get(kind, "other"))[0]
    case = ExitCase(employee_id=emp.id, kind=kind, started_by="hr", reason=(reason or "").strip()[:2000] or None,
                    status="requested", notice_days=notice_for(db, emp), manager_id=emp.reporting_manager_id,
                    created_by=hr.id, confidential=bool(confidential), notice_pay_days=int(notice_pay_days or 0),
                    next_of_kin=family)
    db.add(case)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"{emp.name} already has an exit in progress")
    case = approve(db, case, hr, last_day, "none", note, reports_to_id)
    if kind == "death":                                    # 69: a notice for HR to finish and publish
        from app.services import exit_playbooks
        exit_playbooks.death_notice(db, case, hr)
    return case


def release(db: Session, case: ExitCase, hr: Employee) -> ExitCase:
    """69: a confidential exit told: the profile shows the notice, the rest of the steps start, leave after the
    last day ends, the person and their manager are told."""
    from app.core.errors import AppError
    from app.services import journeys
    if not case.confidential:
        raise AppError(409, "This exit is not confidential", code="exit_not_confidential")
    if case.released_at is not None:
        raise AppError(409, "This exit was already released", code="exit_not_confidential")
    if case.status != "approved":
        raise HTTPException(409, f"This exit is {case.status}")
    if case.employee_id == hr.id:
        raise HTTPException(403, "Another HR person releases your own exit")
    case.released_at, case.released_by = datetime.utcnow(), hr.id
    _set_leaving(db, case, hr)
    if case.journey is not None and case.journey.status == "active":
        journeys.add_steps(db, case.journey, exit_kind=case.kind)
        _after_journey(db, case)
    if case.last_day:
        close_open_requests(db, case.employee, case.last_day, hr.id, "Cancelled at exit (after the last working day)")
    db.commit()
    _announce(db, case, hr)
    if case.settlement_id and not (case.letters or {}).get("final"):     # an F&F approved while it was hidden
        from app.models.compliance import FinalSettlement
        from app.services import exit_playbooks
        s = db.get(FinalSettlement, case.settlement_id)
        if s is not None and s.status == "approved":
            exit_playbooks.final_letter(db, s, hr)
    return case


URGENT_TASKS = (("it", "Urgent exit: check every account and device is switched off"),
                ("security", "Urgent exit: block the badge and gate; collect the ID card"),
                ("finance", "Urgent exit: stop pending payments, advances and company cards"))


def end_access_now(db: Session, case: ExitCase, hr: Employee) -> ExitCase:
    """69: End Access Now: login (alumni too), sessions and face off at once; IT, Security and Finance each get a
    task today. A confidential exit is released first (the person will notice). A second press changes nothing."""
    from app.models.journey import Journey, JourneyTask
    from app.services import journeys
    from app.services.notification_service import notify
    if case.access_off_at:
        return case
    if case.status != "approved":
        raise HTTPException(409, "Only an approved exit can end access")
    emp = case.employee
    today = today_for(db, emp)
    if case.last_day is None or case.last_day > today:
        case.last_day = today
    if case.hidden:
        release(db, case, hr)
    j = case.journey if case.journey is not None and case.journey.status == "active" else None
    if j is None:
        j = Journey(kind="exit", template_id=None, template_name="Urgent exit", employee_id=emp.id,
                    anchor_date=case.last_day, created_by=hr.id)
        db.add(j)
        db.flush()
        case.journey = j
    for owner, title in URGENT_TASKS:
        who = journeys.resolve(db, owner, emp, j)
        j.tasks.append(JourneyTask(step_id=None, sort=0, title=title, owner=owner, type="checklist", required=True,
                                   help="End Access Now was pressed: do it today.", config={}, offset_days=0,
                                   due_date=date.today(), assignee_id=who))
        for pid in ([who] if who else [h.id for h in _hr_of(db, case)]):
            notify(db, pid, title="Urgent exit", message=f"{emp.name}: {title.split(': ', 1)[1]}", category="task",
                   link="/journeys?tab=tasks", created_by=hr.id, commit=False, event="exit_update")
    end_access(db, case, hr)
    case.alumni_until = None                                   # no alumni sign-in after an urgent exit either
    db.commit()
    return case


def change_last_day(db: Session, case: ExitCase, hr: Employee, last_day: date, shortfall: str | None) -> ExitCase:
    if case.status != "approved":
        raise HTTPException(409, f"This exit is {case.status}")
    _check_last_day(db, case, last_day)
    days = _shortfall(case, last_day)
    if days and (shortfall or case.shortfall) not in ("waived", "recovered"):
        raise _err("shortfall", f"{days} day(s) short of the notice: waive them, or recover them in F&F")
    case.last_day, case.shortfall_days = last_day, days
    case.shortfall = (shortfall or case.shortfall) if days else "none"
    _set_leaving(db, case, hr)
    db.commit()
    return case


def suggestions(db: Session) -> list[dict]:
    """On notice (e.g. not confirmed in probation) but no exit yet: one click to start it."""
    rows = db.query(Employee).filter(Employee.is_active == True, Employee.employment_status == "notice").all()  # noqa: E712
    out = []
    for e in rows:
        if open_case(db, e.id) is None:
            out.append({"employee_id": e.id, "name": e.name, "employee_code": e.employee_code,
                        "kind": "not_confirmed", "reason": "Not confirmed after probation"})
    return out


# ─────────────────────────────────────────────────────────────── clearance and charges

PERSONAL_KINDS = [k for k in KINDS if k not in ("death", "absconding")]     # 69: steps that need the person
EXIT_STEPS = [
    {"title": "Close system accounts, collect laptop / assets", "owner": "it", "offset_days": 0, "type": "checklist",
     "required": True, "help": "Record a charge if something is not returned.", "config": {}},
    {"title": "Remove from the punch machine and the face cameras", "owner": "it", "offset_days": 0, "type": "checklist",
     "required": True, "help": "Face recognition is switched off automatically at the end of the last day.", "config": {}},
    {"title": "Collect ID card and locker key", "owner": "admin", "offset_days": 0, "type": "checklist", "required": True,
     "help": None, "config": {}},
    {"title": "Collect the PPE issued (see the list)", "owner": "stores", "offset_days": 0, "type": "checklist",
     "required": True, "help": "The PPE register for this person is on the exit page. Charge for anything not returned.",
     "config": {}},
    {"title": "Loans and advances checked", "owner": "finance", "offset_days": -2, "type": "checklist", "required": True,
     "help": "Open loan balances are recovered in F&F automatically.", "config": {}},
    {"title": "Handover done", "owner": "manager", "offset_days": -1, "type": "checklist", "required": True,
     "help": None, "config": {"exit_kinds": PERSONAL_KINDS}},
    {"title": "Exit interview offered", "owner": "hr", "offset_days": -3, "type": "checklist", "required": False,
     "help": "The employee fills it in on their exit page (optional; may be anonymous).",
     "config": {"exit_kinds": PERSONAL_KINDS}},
]
# 37 B4: also added to existing exit templates by migration d9f1b3c5e7a2
EXIT_STEPS_37 = [
    {"title": "Reassign direct reports", "owner": "hr", "offset_days": -1, "type": "checklist", "required": True,
     "help": "At the end of the last day any reportees left move to the manager chosen at approval "
             "(default: this person's own manager).", "config": {}},
    {"title": "Close open leave requests", "owner": "hr", "offset_days": -1, "type": "checklist", "required": False,
     "help": "Leave after the last day is cancelled automatically when access ends.", "config": {}},
]
# 69: steps for some kinds only (also added to existing exit templates by migration f3a5c7e9b1d4)
EXIT_STEPS_69 = [
    {"title": "Security: switch off the badge, gate and building access", "owner": "security", "offset_days": 0,
     "type": "checklist", "required": True, "help": "Before the person is told, for a confidential exit.",
     "config": {"exit_kinds": ["termination", "not_confirmed", "redundancy", "absconding"]}},
    {"title": "Notice to the labour office", "owner": "hr", "offset_days": -7, "type": "checklist", "required": True,
     "help": "Where the law asks for it (India: retrenchment notice to the government).",
     "config": {"exit_kinds": ["redundancy"]}},
    {"title": "Redundancy letter handed over", "owner": "hr", "offset_days": -7, "type": "checklist", "required": True,
     "help": "Notice pay and redundancy pay are in the F&F.", "config": {"exit_kinds": ["redundancy"]}},
    {"title": "Contact the next of kin", "owner": "hr", "offset_days": 0, "type": "checklist", "required": True,
     "help": "Their details are on the exit page.", "config": {"exit_kinds": ["death"]}},
    {"title": "Welfare and funeral support request", "owner": "hr", "offset_days": 0, "type": "checklist",
     "required": False, "help": "The company's welfare or funeral help, if any.", "config": {"exit_kinds": ["death"]}},
    {"title": "Documents and payments to the next of kin", "owner": "hr", "offset_days": 0, "type": "checklist",
     "required": True, "help": "The F&F is paid to the next of kin.", "config": {"exit_kinds": ["death"]}},
    {"title": "Documents posted to the last known address", "owner": "hr", "offset_days": 0, "type": "checklist",
     "required": True, "help": "Record the date and address on the exit page (Documents Posted).",
     "config": {"exit_kinds": ["absconding"]}},
    {"title": "Pension and insurer exit notice", "owner": "hr", "offset_days": -7, "type": "checklist",
     "required": False, "help": "Tell the pension fund and the insurer.",
     "config": {"exit_kinds": ["retirement", "resignation", "termination", "redundancy", "end_of_contract"]}},  # §77
]
# §77 (§66 phase 11): the same steps go onto existing templates through migration 1a9a4798ecac
EXIT_STEPS_77 = [
    {"title": "Transfer or close the company phone number", "owner": "it", "offset_days": 0, "type": "checklist",
     "required": False, "help": "Move the number to the person or close it, and check the SIM is back.", "config": {}},
    {"title": "Fixed-asset transfer notice to Finance", "owner": "finance", "offset_days": 0, "type": "checklist",
     "required": False, "help": "Tell Finance which company assets the person held and who holds them now.",
     "config": {}},
    {"title": "Share counselling and support information", "owner": "hr", "offset_days": -7, "type": "checklist",
     "required": False, "help": "Outplacement, counselling and how the redundancy pay is worked out.",
     "config": {"exit_kinds": ["redundancy"]}},
]
HEALTH_CARD_STEP = "Health card kept or destroyed"
HOME_SECURITY_STEP = "Cancel or transfer home security and vehicle tracking"
CHECKLIST_STEP = "Separation checklist signed"
AFTER_RELEASE = (HOME_SECURITY_STEP,)              # §80: a Security step that waits until the person is told
# §80 (phase 14): the SOP's items and steps; the same go onto existing exit templates through the phase's migration
EXIT_STEPS_80 = [
    {"title": "Collect the building access cards", "owner": "admin", "offset_days": 0, "type": "checklist",
     "required": True, "help": "Every building's access card or pass; hand them to Security.", "config": {}},
    {"title": "Collect the company credit card and bank tokens", "owner": "finance", "offset_days": 0,
     "type": "checklist", "required": False, "help": "Cancel the card; the tokens go back to Finance.", "config": {}},
    {"title": "Collect the toll pass", "owner": "admin", "offset_days": 0, "type": "checklist", "required": False,
     "help": "Return it to the highway authority, or transfer it.", "config": {}},
    {"title": "Collect the name badge", "owner": "admin", "offset_days": 0, "type": "checklist", "required": False,
     "help": None, "config": {}},
    {"title": "Collect the parking pass or sticker", "owner": "admin", "offset_days": 0, "type": "checklist",
     "required": False, "help": "A parking pass from the assets register is listed under Assets to Return.",
     "config": {}},
    {"title": "Collect the keys (office, desk or drawer, company vehicle)", "owner": "admin", "offset_days": 0,
     "type": "checklist", "required": False, "help": None, "config": {}},
    {"title": "Return the company vehicle", "owner": "admin", "offset_days": 0, "type": "checklist",
     "required": False, "help": "With its keys and papers; note the mileage and the condition.", "config": {}},
    {"title": "Uniforms: logos cut off, or uniforms returned", "owner": "stores", "offset_days": 0,
     "type": "checklist", "required": False, "help": None, "config": {}},
    {"title": HEALTH_CARD_STEP, "owner": "hr", "offset_days": 0, "type": "checklist", "required": False,
     "help": "Kept while health cover runs on after the last day (Exit Settings); otherwise destroyed.", "config": {}},
    {"title": HOME_SECURITY_STEP, "owner": "security", "offset_days": 0, "type": "checklist", "required": False,
     "help": "Cancel the service, or transfer it to the person's own account when they ask.", "config": {}},
    {"title": "Redundancy meeting with the manager", "owner": "manager", "offset_days": -30, "type": "checklist",
     "required": True, "help": "The manager tells the person first; set it on the exit page (Redundancy Meetings).",
     "config": {"exit_kinds": ["redundancy"]}},
    {"title": "Redundancy meeting with HR", "owner": "hr", "offset_days": -29, "type": "checklist", "required": True,
     "help": "After the manager's meeting: the redundancy package and the documents to come.",
     "config": {"exit_kinds": ["redundancy"]}},
    {"title": CHECKLIST_STEP, "owner": "hr", "offset_days": 0, "type": "checklist", "required": False,
     "help": "Exits → the exit → Separation Checklist: the person signs for the items returned.",
     "config": {"exit_kinds": PERSONAL_KINDS}},
    {"title": "Final documents e-mailed to the address on file", "owner": "hr", "offset_days": 0,
     "type": "checklist", "required": False, "help": "As well as posting them (Exits → the exit → E-mail Documents).",
     "config": {"exit_kinds": ["absconding"]}},
    {"title": "All-staff notice shown and e-mailed", "owner": "hr", "offset_days": 0, "type": "checklist",
     "required": False, "help": "Exits → the exit → Show the Notice: the feed and an e-mail to all staff.",
     "config": {"exit_kinds": ["death"]}},
]
EXIT_STEPS += EXIT_STEPS_37 + EXIT_STEPS_69 + EXIT_STEPS_77 + EXIT_STEPS_80


# 48 B6: for office sites; a factory keeps the one above (PPE, locker, gate)
OFFICE_EXIT_STEPS = [
    {"title": "Switch off email and calendar; set the forwarding", "owner": "it", "offset_days": 0, "type": "checklist",
     "required": True, "help": "At the end of the last day.", "config": {}},
    {"title": "Remove from Slack / Teams and other chat", "owner": "it", "offset_days": 0, "type": "checklist",
     "required": True, "help": None, "config": {}},
    {"title": "Remove GitHub and code access; rotate shared keys", "owner": "it", "offset_days": 0, "type": "checklist",
     "required": True, "help": None, "config": {}},
    {"title": "Remove cloud, database and VPN access", "owner": "it", "offset_days": 0, "type": "checklist",
     "required": True, "help": None, "config": {}},
    {"title": "Collect the laptop, charger and phone; wipe them", "owner": "it", "offset_days": 0, "type": "checklist",
     "required": True, "help": "Record a charge if something is not returned.", "config": {}},
    {"title": "Collect the ID and access card", "owner": "admin", "offset_days": 0, "type": "checklist", "required": True,
     "help": None, "config": {}},
    {"title": "Loans, advances and expenses checked", "owner": "finance", "offset_days": -2, "type": "checklist",
     "required": True, "help": "Open loan balances are recovered in F&F automatically.", "config": {}},
    {"title": "Handover done (documents, repositories, passwords in the vault)", "owner": "manager", "offset_days": -1,
     "type": "checklist", "required": True, "help": None, "config": {"exit_kinds": PERSONAL_KINDS}},
    {"title": "Exit interview offered", "owner": "hr", "offset_days": -3, "type": "checklist", "required": False,
     "help": "The employee fills it in on their exit page (optional; may be anonymous).",
     "config": {"exit_kinds": PERSONAL_KINDS}},
] + EXIT_STEPS_37 + EXIT_STEPS_69 + EXIT_STEPS_77 + EXIT_STEPS_80
OFFICE_EXIT ="Exit clearance (office / IT)"
OFFICE_EXIT_FLAG = "journeys.exit_office"


def _seed_office_exit(db: Session) -> None:
    """On for office sites, unless HR already made the exit steps their own: then it waits switched off."""
    if db.get(AppSetting, OFFICE_EXIT_FLAG) is not None:
        return
    from app.models.journey import JourneyStep, JourneyTemplate
    mine = db.query(JourneyTemplate).filter(JourneyTemplate.kind == "exit").all()
    starter = {s["title"] for s in EXIT_STEPS}
    untouched = len(mine) == 1 and {s.title for s in mine[0].steps} <= starter and not mine[0].conditions
    t = JourneyTemplate(kind="exit", name=OFFICE_EXIT, conditions={"site_type": "office"}, is_active=untouched,
                        description="Clearance for an office: accounts, code and cloud access, the laptop.")
    t.steps = [JourneyStep(sort=(i + 1) * 10, **s) for i, s in enumerate(OFFICE_EXIT_STEPS)]
    db.add(t)
    db.add(AppSetting(key=OFFICE_EXIT_FLAG, value="true"))
    db.flush()


def seed_exit_template(db: Session) -> None:
    """The starter exit (clearance) templates, once."""
    _seed_exit(db)
    _seed_office_exit(db)


def _seed_exit(db: Session) -> None:
    if db.get(AppSetting, EXIT_TEMPLATE_FLAG) is not None:
        return
    from app.models.journey import JourneyStep, JourneyTemplate
    if not db.query(JourneyTemplate.id).filter(JourneyTemplate.kind == "exit").first():
        t = JourneyTemplate(kind="exit", name="Exit clearance", conditions={},
                            description="Clearance before the last day: IT, Admin, Stores, Finance, the manager.")
        t.steps = [JourneyStep(sort=(i + 1) * 10, **s) for i, s in enumerate(EXIT_STEPS)]
        db.add(t)
    db.add(AppSetting(key=EXIT_TEMPLATE_FLAG, value="true"))
    db.flush()


def clearance(db: Session, case: ExitCase) -> dict:
    j = case.journey
    tasks = list(j.tasks) if j else []
    charges = []
    for t in tasks:
        ch = (t.evidence or {}).get("charge")
        if ch and t.status == "done":
            charges.append({"task_id": t.id, "label": ch.get("label") or t.title, "amount": float(ch.get("amount") or 0)})
    open_ = [t for t in tasks if t.status in ("open", "blocked")]
    return {"journey_id": j.id if j else None, "total": len(tasks), "open": len(open_),
            "open_titles": [t.title for t in open_][:10], "charges": charges,
            "done": bool(tasks) and not open_}


def ppe_register(db: Session, emp: Employee) -> list[dict]:
    from app.models.shopfloor import PPEIssue
    return [{"id": p.id, "item": p.item, "size": p.size, "quantity": p.quantity,
             "issued_on": p.issued_on.isoformat() if p.issued_on else None}
            for p in db.query(PPEIssue).filter(PPEIssue.employee_id == emp.id).order_by(PPEIssue.issued_on.desc()).limit(50)]


# ─────────────────────────────────────────────────────────────── the exit interview

def save_interview(db: Session, case: ExitCase, user: Employee, data: dict) -> ExitCase:
    if user.id != case.employee_id:
        raise HTTPException(403, "Only the person leaving fills in their exit interview")
    if case.status not in ("requested", "acknowledged", "approved"):
        raise HTTPException(409, f"This exit is {case.status}")
    from app.services import exit_details
    form = exit_details.form_for(db, case)                    # §80: HR's form; none: the five ratings
    if form is not None:
        main = data.get("main_reason")
        if main and main not in REASONS:
            raise HTTPException(422, [{"loc": ["body", "main_reason"], "msg": "Choose a reason", "type": "value_error"}])
        case.interview = {"form": form, "answers": exit_details.clean_answers(form, data.get("answers")),
                          "main_reason": main, "would_return": data.get("would_return"),
                          "comments": (data.get("comments") or "").strip()[:2000] or None,
                          "anonymous": bool(data.get("anonymous")), "at": datetime.utcnow().isoformat(timespec="seconds")}
        db.commit()
        return case
    ratings = {}
    errors = []
    for k in INTERVIEW_RATINGS:
        v = (data.get("ratings") or {}).get(k)
        if v in (None, ""):
            continue
        try:
            n = int(v)
        except (TypeError, ValueError):
            n = 0
        if not 1 <= n <= 5:
            errors.append({"loc": ["body", "ratings", k], "msg": "1 to 5", "type": "value_error"})
        ratings[k] = n
    main = data.get("main_reason")
    if main and main not in REASONS:
        errors.append({"loc": ["body", "main_reason"], "msg": "Choose a reason", "type": "value_error"})
    if errors:
        raise HTTPException(422, errors)
    case.interview = {"main_reason": main, "ratings": ratings, "would_return": data.get("would_return"),
                      "comments": (data.get("comments") or "").strip()[:2000] or None,
                      "anonymous": bool(data.get("anonymous")), "at": datetime.utcnow().isoformat(timespec="seconds")}
    db.commit()
    return case


def interview_view(case: ExitCase, viewer: Employee) -> dict | None:
    """The person sees theirs; HR sees it unless anonymous; managers never."""
    iv = case.interview
    if not iv:
        return None
    if viewer.id == case.employee_id:
        return iv
    if viewer.role == "admin":
        return {"anonymous": True, "at": iv.get("at")} if iv.get("anonymous") else iv
    return {"done": True}


def interview_summary(db: Session, start: date | None, end: date | None) -> dict:
    q = db.query(ExitCase).filter(ExitCase.interview.isnot(None))
    rows = [c for c in q if (not start or c.created_at.date() >= start) and (not end or c.created_at.date() <= end)]
    reasons, sums, counts, back = {}, {k: 0 for k in INTERVIEW_RATINGS}, {k: 0 for k in INTERVIEW_RATINGS}, [0, 0]
    for c in rows:
        iv = c.interview or {}
        if iv.get("main_reason"):
            reasons[iv["main_reason"]] = reasons.get(iv["main_reason"], 0) + 1
        for k, v in (iv.get("ratings") or {}).items():
            if k in sums:
                sums[k] += v
                counts[k] += 1
        if iv.get("would_return") is True:
            back[0] += 1
        elif iv.get("would_return") is False:
            back[1] += 1
    from app.services import exit_details
    return {"responses": len(rows), "reasons": dict(sorted(reasons.items(), key=lambda x: -x[1])),
            "average": {k: round(sums[k] / counts[k], 2) if counts[k] else None for k in INTERVIEW_RATINGS},
            "would_return": {"yes": back[0], "no": back[1]},
            "sections": exit_details.form_totals([c.interview for c in rows])}            # §80


# ─────────────────────────────────────────────────────────────── F&F and letters

def make_settlement(db: Session, case: ExitCase, hr: Employee, override: str | None) -> dict:
    from app.models.compliance import FinalSettlement
    from app.routers.compliance import ExtraItem, SettlementIn, _settlement
    if case.status not in ("approved", "completed"):
        raise HTTPException(409, "HR approves the exit (and its last day) first")
    if case.settlement_id:
        s = db.get(FinalSettlement, case.settlement_id)
        if s is not None:
            raise HTTPException(409, f"The F&F is already made ({s.status}); open it under Compliance → F&F")
    c = clearance(db, case)
    if c["open"] and not (override or "").strip():
        raise HTTPException(409, f"Clearance is not finished ({c['open']} open: {', '.join(c['open_titles'][:3])}). "
                                 "Finish it, or give a reason to go ahead.")
    emp = case.employee
    welfare = welfare_amount_for(db, emp) if case.kind == "death" else 0           # §77
    payload = SettlementIn(employee_id=emp.id, last_working_day=case.last_day,
                           reason=SETTLEMENT_REASON.get(case.kind, "other"),
                           notice_shortfall_days=case.shortfall_days if case.shortfall == "recovered" else 0,
                           notice_pay_days=case.notice_pay_days or 0,
                           extra_items=[ExtraItem(label=f"Clearance: {x['label']}"[:120], amount=-abs(x["amount"]))
                                        for x in c["charges"] if x["amount"]]
                           + ([ExtraItem(label="Funeral and welfare support", amount=welfare)] if welfare > 0 else []),
                           notes=f"From exit #{case.id}" + (f" (clearance open: {override.strip()[:200]})" if c["open"] else ""))
    items, warnings, currency = _settlement(db, emp, payload)
    s = FinalSettlement(employee_id=emp.id, last_working_day=case.last_day, reason=payload.reason, items=items,
                        total=round(sum(float(i["amount"]) for i in items), 2), currency=currency, status="draft",
                        notes=payload.notes, created_by=hr.id,
                        payee=case.next_of_kin if case.kind == "death" else None)   # 69: names the next of kin
    db.add(s)
    db.flush()
    case.settlement_id = s.id
    case.settlement_override = (override or "").strip()[:300] or None if c["open"] else None
    db.commit()
    return {"settlement_id": s.id, "total": s.total, "currency": currency, "items": items, "warnings": warnings}


def letter_context(db: Session, case: ExitCase) -> dict:
    """What an exit letter template reads: the company, the person, their manager, the dates."""
    emp = case.employee
    ent = org_scope.entity_of(db, emp)
    m = db.get(Employee, emp.reporting_manager_id) if emp.reporting_manager_id else None
    return {"company": org_scope.letterhead(ent),
            "employee": {"id": emp.id, "name": emp.name, "department": emp.department, "designation": emp.designation,
                         "join_date": emp.join_date.strftime("%d %B %Y") if emp.join_date else "", "email": emp.email,
                         "phone": emp.phone or "", "employment_type": (emp.employment_type or "").replace("_", " ").title(),
                         "monthly_salary": emp.monthly_salary or 0, "code": emp.employee_code},
            "manager_name": m.name if m else "HR Manager", "manager_designation": m.designation if m else "HR Department",
            "today": datetime.utcnow().strftime("%d %B %Y"),
            "last_working_day": case.last_day.strftime("%d %B %Y") if case.last_day else "",
            "note": "", "ref_no": f"EXT/{datetime.utcnow():%Y}/{emp.id:05d}", "currency": ent.currency if ent else "INR",
            "currency_label": "Rs." if not ent or ent.currency == "INR" else ent.currency, "leave_balance": {},
            "message": "", "subject": "", "remarks": "", "position": emp.designation, "start_date": "",
            "new_position": "", "effective_date": "", "revised_salary": ""}


def publish_letter(db: Session, emp: Employee, kind: str, ctx: dict, by_id: int | None, status: str = "published",
                   pdf: bytes | None = None, html: str | None = None):
    """A letter rendered to PDF and published to the person's documents (older versions archived). No commit.
    §77: status "draft" keeps it for HR only (the labour office notice). §80: `pdf` a PDF made elsewhere (a signed
    copy, a letter with a file added)."""
    from app.models.document import Document
    from app.routers.documents import DOCS_DIR
    from app.services import document_service, filestore, signature_service
    if pdf is None:
        html = document_service.render_html(kind, ctx)
        pdf = document_service.html_to_pdf(html)
    version = 1 + max([d.version for d in db.query(Document).filter(Document.employee_id == emp.id,
                                                                     Document.document_type == kind)] or [0])
    for old in db.query(Document).filter(Document.employee_id == emp.id, Document.document_type == kind,
                                         Document.status.in_(("draft", "published"))):
        old.status = "archived"
    name = f"{kind}_{emp.id}_v{version}_{datetime.utcnow():%Y%m%d_%H%M%S}.pdf"
    path = os.path.join(DOCS_DIR, name)
    filestore.write(path, pdf, scan=False)                       # 28 O: encrypted at rest
    out = status == "published"
    doc = Document(employee_id=emp.id, document_type=kind, filename=name, file_path=path, created_by=by_id,
                   html_content=html, status=status, published_at=datetime.utcnow() if out else None,
                   published_by=by_id if out else None,
                   version=version, content_hash=signature_service.content_hash(pdf))
    db.add(doc)
    db.flush()
    return doc


def make_letters(db: Session, case: ExitCase, hr: Employee) -> dict:
    """Relieving + experience letters, published to the person's documents."""
    if case.status not in ("approved", "completed") or not case.last_day:
        raise HTTPException(409, "HR approves the exit (and its last day) first")
    from app.core.errors import AppError
    if case.kind in ("death", "absconding"):                              # 69: not for absconding either
        raise AppError(409, "No relieving or experience letter for this kind of exit", code="letters_refused")
    if case.hidden:                                                       # 69: their documents would show it
        raise AppError(409, "Release the exit before making its letters", code="exit_confidential")
    ctx = letter_context(db, case)
    out = dict(case.letters or {})
    for kind in ("relieving_letter", "experience_letter"):
        out[kind.replace("_letter", "")] = publish_letter(db, case.employee, kind, ctx, hr.id).id
    case.letters = out
    db.commit()
    return out


# ─────────────────────────────────────────────────────────────── access off, alumni

def end_access(db: Session, case: ExitCase, by: Employee | None) -> ExitCase:
    from app.models.refresh_token import RefreshToken
    from app.services import face_model
    emp = case.employee
    if case.access_off_at:
        return case
    never_told = case.hidden                                   # 69: the last day passed before HR released it
    if never_told:
        case.released_at, case.released_by = datetime.utcnow(), by.id if by else None
    emp.is_active = False
    emp.employment_status = "exited"
    emp.last_working_day = case.last_day or emp.last_working_day
    db.query(RefreshToken).filter(RefreshToken.employee_id == emp.id).delete()
    case.access_off_at = datetime.utcnow()
    case.alumni_until = (case.last_day or date.today()) + timedelta(days=settings_of(db)["alumni_days"])
    case.status = "completed"
    _hand_over(db, case, by)
    if case.journey is not None and case.journey.status == "active":
        open_titles = [t.title for t in case.journey.tasks if t.status in ("open", "blocked")]
        if open_titles:
            case.closed_note = f"Clearance still open at the end: {', '.join(open_titles)}"[:300]
    db.commit()
    try:                                                        # face recognition stops knowing them
        face_model.delete(db, emp.email)
    except Exception as e:  # noqa: BLE001  (the model may be down; HR sees the note)
        log.warning("exit %s: face not removed: %s", case.id, e)
    _emit(db, "employee.exited", case)
    from app.services import webhooks
    webhooks.emit(db, "employee.deactivated", webhooks.employee_data(emp))
    _tell(db, [h.id for h in _hr_of(db, case)], "Access ended", f"{emp.name}'s login and access ended (last day "
          f"{case.last_day:%d %b %Y})." + (" This confidential exit was never released: tell them yourself."
                                          if never_told else ""), f"/exits/{case.id}", by.id if by else None)
    return case


def close_open_requests(db: Session, emp: Employee, last: date, by_id: int | None, note: str) -> list:
    """Someone leaving: leave running past their last day and profile changes still waiting are cancelled.
    Returns the leave cancelled. No commit."""
    from app.models.leave import LeaveRequest
    from app.models.profile_change import ProfileChangeRequest
    from app.services import leave_policy
    open_leave = (db.query(LeaveRequest)
                  .filter(LeaveRequest.employee_id == emp.id, LeaveRequest.end_date > last,
                          LeaveRequest.status.in_(("pending", "pending_hr", "approved"))).all())
    for lr in open_leave:
        leave_policy.cancel(db, lr, by_id, note)
    for pc in (db.query(ProfileChangeRequest)
               .filter(ProfileChangeRequest.employee_id == emp.id, ProfileChangeRequest.status == "pending")):
        pc.status, pc.decided_by, pc.decided_at = "cancelled", by_id, datetime.utcnow()
    return open_leave


def _hand_over(db: Session, case: ExitCase, by: Employee | None) -> None:
    """37 B4: reportees move to the chosen manager (default: the leaver's own); leave after the last day ends."""
    emp = case.employee
    to = case.reports_to_id or emp.reporting_manager_id
    if to == emp.id:
        to = None
    moved = (db.query(Employee).execution_options(skip_scope=True)
             .filter(Employee.reporting_manager_id == emp.id, Employee.id != emp.id).all())
    for r in moved:
        r.reporting_manager_id = to
    last = case.last_day or date.today()
    open_leave = close_open_requests(db, emp, last, by.id if by else None,
                                     "Cancelled at exit (after the last working day)")
    if moved or open_leave:
        from app.services.audit_service import log_action
        log_action(db, "exit_handover", by.id if by else None,
                   {"exit_id": case.id, "reportees": [r.id for r in moved], "to": to,
                    "leave_cancelled": [lr.id for lr in open_leave]}, resource_type="exit", resource_id=case.id)


def run_due(db: Session) -> int:
    """Exits whose last day has ended (site time): access off."""
    n = 0
    for case in db.query(ExitCase).filter(ExitCase.status == "approved", ExitCase.access_off_at.is_(None)).all():
        try:
            if case.last_day and case.last_day < today_for(db, case.employee):
                end_access(db, case, None)
                n += 1
        except Exception:  # noqa: BLE001
            db.rollback()
            log.exception("exit %s: end access", case.id)
    return n


def is_alumni(db: Session, emp: Employee) -> bool:
    if emp.is_active:
        return False
    case = (db.query(ExitCase).filter(ExitCase.employee_id == emp.id, ExitCase.status == "completed")
            .order_by(ExitCase.id.desc()).first())
    return bool(case and case.alumni_until and case.alumni_until >= date.today()
                and case.kind not in ("absconding", "death"))


# ─────────────────────────────────────────────────────────────── views

def view(db: Session, case: ExitCase, viewer: Employee) -> dict:
    e = case.employee
    hr = viewer.role == "admin"
    out = {"id": case.id, "kind": case.kind, "started_by": case.started_by, "status": case.status,
           "employee": {"id": e.id, "name": e.name, "employee_code": e.employee_code, "designation": e.designation,
                        "department": e.department},
           "reason_code": case.reason_code, "reason": case.reason if (hr or viewer.id == e.id) else None,
           "notice_days": case.notice_days,
           "requested_last_day": case.requested_last_day.isoformat() if case.requested_last_day else None,
           "earliest_last_day": case.earliest_last_day.isoformat() if case.earliest_last_day else None,
           "last_day": case.last_day.isoformat() if case.last_day else None,
           "shortfall_days": case.shortfall_days, "shortfall": case.shortfall,
           "manager": {"id": case.manager_id, "name": case.manager.name if case.manager else None},
           "reports_to_id": case.reports_to_id,
           "manager_note": case.manager_note,
           "manager_at": case.manager_at.isoformat() if case.manager_at else None,
           "hr_at": case.hr_at.isoformat() if case.hr_at else None,
           "manager_last_day": case.manager_last_day.isoformat() if case.manager_last_day else None,
           "hr_note": case.hr_note if hr else None, "closed_note": case.closed_note,
           "journey_id": case.journey_id, "settlement_id": case.settlement_id if (hr or viewer.id == e.id) else None,
           "letters": case.letters or {}, "access_off_at": case.access_off_at.isoformat() if case.access_off_at else None,
           "alumni_until": case.alumni_until.isoformat() if case.alumni_until else None,
           "interview": interview_view(case, viewer),
           "created_at": case.created_at.isoformat() if case.created_at else None,
           "meeting": case.meeting if (hr or viewer.id == e.id) else None}
    if hr or viewer.id == e.id:                                # §77: like the reason, not the manager's
        from app.services import exit_extras
        out["resignation_file"] = exit_extras.resignation_letter_view(case)
    if hr:                                                     # §77: the leaving tax statement is India's
        from app.services import india_compliance, jamaica_payroll, org_scope
        ent_e = org_scope.entity_of(db, e)
        out["india"] = india_compliance.is_indian(ent_e)
        out["jamaica"] = jamaica_payroll.is_jamaica(ent_e)    # §79: the P45 and the NIS letter
    if hr:                                                     # 69
        from app.services import case_access
        out.update(confidential=bool(case.confidential), hidden=case.hidden,
                   released_at=case.released_at.isoformat() if case.released_at else None,
                   next_of_kin=case.next_of_kin, notice_pay_days=case.notice_pay_days or 0,
                   restricted=case_access.is_restricted(db, "exit", case.id))          # §78 C
    if viewer.id == e.id and case.settlement_id:              # their F&F statement, once approved
        from app.models.compliance import FinalSettlement
        s = db.get(FinalSettlement, case.settlement_id)
        out["settlement"] = ({"status": s.status, "total": s.total, "currency": s.currency, "items": _for_them(s.items),
                              "last_working_day": s.last_working_day.isoformat()}
                             if s is not None and s.status == "approved" else None)
    from app.services import org_scope
    ent = org_scope.entity_of(db, e)
    if hr or viewer.id == case.manager_id:
        out["clearance"] = {**clearance(db, case), "currency": ent.currency if ent else "INR"}
    elif viewer.id == e.id:                                    # the person leaving: how far clearance is
        c = clearance(db, case)
        out["clearance"] = {"open": c["open"], "total": c["total"], "done": c["done"]}
    if hr or viewer.id in (e.id, case.manager_id):             # Phase 14 C: what they hold, to return
        from app.services import assets
        out["assets"] = [assets.view(db, a) for a in assets.held_by(db, e.id)]
    if hr:
        out["ppe"] = ppe_register(db, e)
        out["settlement_override"] = case.settlement_override
        if case.settlement_id:
            from app.models.compliance import FinalSettlement
            s = db.get(FinalSettlement, case.settlement_id)
            from app.core.dependencies import hr_may         # the amount is pay: HR with pay access only
            out["settlement_summary"] = ({"id": s.id, "status": s.status, "currency": s.currency,
                                          "total": s.total if hr_may(viewer, "pay") else None}
                                         if s is not None else None)
    from app.services import exit_details                      # §80
    out.update(exit_details.view_extras(db, case, viewer))
    return out


# ─────────────────────────────────────────────────────────────── roadmap 21: cancel, rehire

REHIRE_WARN_KINDS = ("absconding", "termination")


def _status_back(emp: Employee, today: date) -> str:
    """After a cancelled exit: still on probation if it hasn't ended (and they weren't confirmed)."""
    if emp.probation_end and emp.probation_end >= today and not emp.confirmed_on:
        return "probation"
    return "confirmed"


def cancel(db: Session, case: ExitCase, hr: Employee, reason: str | None) -> ExitCase:
    """An approved exit called off (they stay, e.g. a counter-offer), while the access is still on."""
    if case.employee_id == hr.id:
        raise HTTPException(403, "Another HR person cancels your own exit")
    if case.status in ("requested", "acknowledged"):
        raise HTTPException(409, "It isn't approved yet: withdraw it instead")
    if case.status == "completed" or case.access_off_at:
        raise HTTPException(409, "Their access has already ended: use Rehire to bring them back")
    if case.status != "approved":
        raise HTTPException(409, f"This exit is {case.status}")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise _err("reason", "Write why the exit is cancelled")
    emp = case.employee
    was_hidden = case.hidden
    case.status, case.closed_note = "cancelled", reason[:300]
    if not was_hidden:                                       # 69: a confidential exit never changed the profile
        emp.last_working_day = None
        emp.employment_status = _status_back(emp, today_for(db, emp))
    j = case.journey
    if j is not None and j.status == "active":
        now = datetime.utcnow()
        for t in j.tasks:
            if t.status in ("open", "blocked"):
                t.status, t.done_at, t.done_by, t.note = "skipped", now, hr.id, "The exit was cancelled"
        j.status = "cancelled"
    db.commit()
    if was_hidden:                                           # 69: they were never told
        _tell(db, [h.id for h in _hr_of(db, case) if h.id != hr.id], "Exit cancelled",
              f"{emp.name}'s confidential exit was cancelled. {reason[:200]}", f"/exits/{case.id}", hr.id)
        return case
    _tell(db, [emp.id, case.manager_id] + [h.id for h in _hr_of(db, case) if h.id != hr.id], "Exit cancelled",
          f"{emp.name}'s exit was cancelled: they stay. {reason[:200]}", f"/exits/{case.id}", hr.id)
    from app.services import webhooks
    webhooks.emit(db, "employee.updated", {**webhooks.employee_data(emp),
                                           "fields": ["last_working_day", "employment_status"]})
    return case


def last_exit(db: Session, emp: Employee) -> ExitCase | None:
    return (db.query(ExitCase).filter(ExitCase.employee_id == emp.id, ExitCase.status == "completed")
            .order_by(ExitCase.id.desc()).first())


def needs_rehire(emp: Employee) -> bool:
    """Someone who left through an exit (a last working day, or exited): only Rehire brings them back."""
    return not emp.is_active and (emp.last_working_day is not None or emp.employment_status == "exited")


def rehire(db: Session, emp: Employee, hr: Employee, *, join_date: date | None = None,
           location_id: int | None = None, designation: str | None = None, monthly_salary: float | None = None,
           probation: bool = True, employee_code: str | None = None, confirm: bool = False,
           request=None) -> dict:
    """Bring back someone who left: the same record, a new joining day (payroll, attendance and leave
    start from it), the old last working day cleared, a "rehire" entry in the job history, fresh leave
    for this year, a set-password link (or a temporary password without an email), a face task for HR.
    {employee_id, join_date, employment_status, invite | temp_password, warning}."""
    import secrets as _secrets

    from app.core.security import hash_password
    from app.models.job import JobChange
    from app.models.leave import LeaveBalance
    from app.models.location import Location
    from app.services import job_changes, notification_service, password_links, webhooks
    from app.services import probation as probation_svc
    if emp.is_active:
        raise HTTPException(409, f"{emp.name} is already active")
    if emp.id == hr.id:
        raise HTTPException(403, "Another HR person rehires you")
    case = last_exit(db, emp)
    if case is not None and case.kind in REHIRE_WARN_KINDS and not confirm:
        from app.core.errors import AppError
        why = f" ({case.reason[:120]})" if case.reason else ""
        raise AppError(409, f"{emp.name} left by {case.kind.replace('_', ' ')}{why}. Confirm to rehire anyway.",
                       code="rehire_confirm")
    today = today_for(db, emp)
    joined = join_date or today
    last = emp.last_working_day or (case.last_day if case is not None else None)
    if last is not None and joined < last:                  # never before the old stint ended
        raise _err("join_date", f"On or after their last working day ({last:%d %b %Y})")
    if joined > today + timedelta(days=365):
        raise _err("join_date", "At most a year from today")
    if monthly_salary is not None:
        from app.schemas.employee import MAX_MONTHLY_SALARY
        if not 0 <= monthly_salary <= MAX_MONTHLY_SALARY:
            raise _err("monthly_salary", f"0 to {MAX_MONTHLY_SALARY:,} a month")
    if location_id is not None:
        loc = db.query(Location).filter(Location.id == location_id).first()
        if loc is None or not loc.is_active:
            raise _err("location_id", "Choose an active site")
        emp.location_id = loc.id
    code = (employee_code or "").strip().upper()
    if code and code != (emp.employee_code or "").upper():
        from sqlalchemy import func
        taken = (db.query(Employee.id).execution_options(skip_scope=True)
                 .filter(func.upper(Employee.employee_code) == code, Employee.id != emp.id).first())
        if taken:
            raise _err("employee_code", f"Employee code {code} is already taken")
        emp.employee_code = code
    before = job_changes.snapshot(emp)
    old = {"join_date": emp.join_date.date().isoformat() if emp.join_date else None,
           "last_working_day": emp.last_working_day.isoformat() if emp.last_working_day else None,
           "exit_id": case.id if case else None, "exit_kind": case.kind if case else None}
    if designation and designation.strip():
        emp.designation = designation.strip()[:100]
    if monthly_salary is not None:
        emp.monthly_salary = float(monthly_salary)
    emp.is_active = True
    emp.last_working_day = None
    emp.join_date = datetime.combine(joined, datetime.min.time())
    emp.must_change_password = False
    # the old stint's open probation reviews end; a new probation from the new joining day
    for r in probation_svc._open(db, emp):
        r.status = "cancelled"
    emp.employment_status = "confirmed"
    if probation:
        probation_svc.start(db, emp, start_day=joined, commit=False)
    else:
        emp.confirmed_on, emp.probation_end = joined, None
    # fresh leave from the new joining day: this year's (and later) balances are made again
    db.query(LeaveBalance).filter(LeaveBalance.employee_id == emp.id, LeaveBalance.year >= joined.year).delete()
    after = job_changes.snapshot(emp)
    changed = {k: after[k] for k in after if before.get(k) != after.get(k)}
    ts = datetime.utcnow()
    db.add(JobChange(employee_id=emp.id, kind="rehire", effective_date=joined,
                     before={**old, **{k: before.get(k) for k in changed}},
                     after={"join_date": joined.isoformat(), **changed}, status="applied",
                     proposed_by=hr.id, decided_by=hr.id, decided_at=ts, applied_at=ts, source="manual",
                     reason="Rehired"))
    temp = None
    emp.hashed_password = hash_password(_secrets.token_urlsafe(32))      # the old password is not reused
    if emp.has_email:
        emp.password_pending_at = ts
    else:
        from app.services.bulk_import import temp_password
        temp = temp_password()
        emp.hashed_password, emp.must_change_password = hash_password(temp), True
    db.commit()
    db.refresh(emp)
    invite = None
    if emp.has_email:
        out = password_links.issue(db, emp, "invite", request=request, by_employee=hr.id)
        invite = {"emailed": out["emailed"], "url": None if out["emailed"] else out["url"],
                  "expires_at": out["expires_at"]}
    for h in _hr(db, emp):
        notification_service.notify(db, h.id, "Enrol a face again",
                                    f"{emp.name} was rehired. Their face was removed when they left: enrol it "
                                    "again so the cameras know them.", category="attendance",
                                    link="/face-attendance", created_by=hr.id, commit=False)
    db.commit()
    webhooks.emit(db, "employee.rehired", {**webhooks.employee_data(emp), "previous": old})
    warning = (f"Rehired after {case.kind.replace('_', ' ')}."
               if case is not None and case.kind in REHIRE_WARN_KINDS else None)
    return {"employee_id": emp.id, "join_date": joined.isoformat(), "employment_status": emp.employment_status,
            "invite": invite, "temp_password": temp, "warning": warning}
