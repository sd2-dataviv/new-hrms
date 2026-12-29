"""
Roadmap 26 B: the company's statutory dues (PF, ESI, TDS, PT and LWF by state) from the final payslips, their
challans, due dates, status, the estimated late cost, the calendar, reminders, the rates review, cross-checks.
Paying and filing stay on the portals (EPFO, ESIC and TDS have no public API for either).

  refresh(db, year, month)          dues from the month's final payslips (regular and off-cycle; held included)
  register / add_challan / delete_challan / calendar / remind / review_due / confirm_review / cross_checks
  pt_summary / return_rows          the PT summary; the quarter's TDS by challan (the salary TDS statement's data)
"""
from __future__ import annotations

import calendar as _cal
import json
import math
import re
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.compliance import EmployeeStatutory, StatutoryRate
from app.models.dues import DUE_KINDS, DUE_LABELS, StatutoryChallan, StatutoryDue
from app.models.employee import Employee
from app.models.payroll import PayrollRecord

SETTING = "statutory_dues"
DEFAULTS = {"tds_interest_month": 1.5, "tds_234e_day": 200.0, "pf_interest_year": 12.0, "pf_damages_year": 5.0,
            "esi_interest_year": 12.0, "review": None, "review_reminded": None}
REVIEW_MONTHS = (4, 10)
PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
RETURN_DUE = {1: (7, 31), 2: (10, 31), 3: (1, 31), 4: (5, 31)}       # quarter -> (month, day) of the following one


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def today() -> date:
    return date.today()


def settings_of(db: Session) -> dict:
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, SETTING)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    return {**DEFAULTS, **saved}


def save_settings(db: Session, changes: dict) -> dict:
    from app.models.app_setting import AppSetting
    cur = {**settings_of(db), **changes}
    row = db.get(AppSetting, SETTING)
    if row is None:
        db.add(AppSetting(key=SETTING, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    return cur


# ─────────────────────────────────────────────────────────────── due dates

def _next(year: int, month: int) -> tuple[int, int]:
    return (year + (month == 12), month % 12 + 1)


def _due_day(db: Session, kind: str, state: str, on: date) -> int:
    r = (db.query(StatutoryRate).filter(StatutoryRate.kind == kind, StatutoryRate.state.ilike(state),
                                        StatutoryRate.effective_from <= on)
         .order_by(StatutoryRate.effective_from.desc()).first()) if state else None
    try:
        return max(1, min(28, int((r.data or {}).get("due_day") or 15))) if r is not None else 15
    except (TypeError, ValueError):
        return 15


def due_date(db: Session, kind: str, state: str, year: int, month: int) -> date:
    ny, nm = _next(year, month)
    if kind in ("tds", "tds_ns"):                        # 28 H: TDS on contractors / fees too
        return date(ny, 4, 30) if month == 3 else date(ny, nm, 7)
    if kind in ("pf", "esi"):
        return date(ny, nm, 15)
    if kind == "s01":                                    # §79: Jamaica's S01, the 14th
        return date(ny, nm, 14)
    return date(ny, nm, _due_day(db, kind, state, date(year, month, 1)))


# ─────────────────────────────────────────────────────────────── computing

def _records(db: Session, year: int, month: int) -> list[PayrollRecord]:
    return (db.query(PayrollRecord).filter(PayrollRecord.year == year, PayrollRecord.month == month,
                                           PayrollRecord.status == "final").all())


def refresh(db: Session, year: int, month: int) -> list[StatutoryDue]:
    """Company-wide even for an HR Head limited to some entities (a scoped sum would zero the others' dues)."""
    from app.services import org_scope
    with org_scope.unscoped(db):
        return _refresh(db, year, month)


def _refresh(db: Session, year: int, month: int) -> list[StatutoryDue]:
    """The month's dues from its final payslips; a due already paid whose amount grows turns part / short-paid."""
    from app.services import india_compliance, jamaica_payroll, org_scope
    sums: dict[tuple, dict] = {}
    jm: dict[int, tuple] = {}

    def add(ent_id, kind, state, amount, people_key, **detail):
        if not amount:
            return
        k = (ent_id, kind, state)
        s = sums.setdefault(k, {"amount": 0.0, "people": set(), "detail": {}})
        s["amount"] += float(amount)
        s["people"].add(people_key)
        for dk, dv in detail.items():
            s["detail"][dk] = round(s["detail"].get(dk, 0.0) + float(dv or 0), 2)
    for r in _records(db, year, month):
        e = r.employee
        if e is None or r.is_contractor:
            continue
        ent = org_scope.entity_of(db, e)
        if jamaica_payroll.is_jamaica(ent):              # §79: one S01 due a company (below)
            jm.setdefault(ent.id, (ent, []))[1].append(r)
            continue
        if not india_compliance.is_indian(ent):
            continue
        eid = ent.id if ent is not None else None
        add(eid, "pf", "", float(r.employee_pf or 0) + float(r.employer_pf or 0), e.id,
            employee=r.employee_pf, employer=r.employer_pf)
        add(eid, "esi", "", float(r.esi or 0) + float(r.employer_esi or 0), e.id, employee=r.esi,
            employer=r.employer_esi)
        add(eid, "tds", "", r.tds, e.id)
        state = india_compliance.state_of(db, e) or ""
        add(eid, "pt", state, r.professional_tax, e.id)
        add(eid, "lwf", state, float(r.lwf_employee or 0) + float(r.lwf_employer or 0), e.id,
            employee=r.lwf_employee, employer=r.lwf_employer)
    from app.services import payee_tds                    # 28 H: TDS on contractors' / freelancers' bills
    for eid, (amount, payees) in payee_tds.month_tds(db, year, month).items():
        if amount:
            sums[(eid, "tds_ns", "")] = {"amount": amount, "people": set(range(payees)), "detail": {}}
    from app.services import jamaica_returns
    for eid, (ent, recs) in jm.items():
        amount, who, detail = jamaica_returns.due_of(ent, recs)
        if amount:
            sums[(eid, "s01", "")] = {"amount": amount, "people": who, "detail": detail}
    existing = {(d.entity_id, d.kind, d.state): d for d in db.query(StatutoryDue).filter(
        StatutoryDue.year == year, StatutoryDue.month == month)}
    now = datetime.utcnow()
    out = []
    for k, s in sums.items():
        d = existing.pop(k, None)
        if d is None:
            d = StatutoryDue(entity_id=k[0], kind=k[1], state=k[2], year=year, month=month,
                             due_date=due_date(db, k[1], k[2], year, month))
            db.add(d)
        d.amount, d.people, d.detail, d.computed_at = round(s["amount"], 2), len(s["people"]), s["detail"] or None, now
        out.append(d)
    for d in existing.values():                       # nothing due any more (a payslip reopened): kept if paid
        d.amount, d.people, d.computed_at = 0.0, 0, now
        if not d.challans:
            db.delete(d)
        else:
            out.append(d)
    db.flush()
    for d in out:
        set_status(d)
    db.commit()
    return out


def paid_of(d: StatutoryDue) -> float:
    return round(sum(float(c.amount or 0) for c in d.challans), 2)


def set_status(d: StatutoryDue, on: date | None = None) -> str:
    on = on or today()
    paid = paid_of(d)
    if d.amount > 0.5 and paid >= d.amount - 0.5:
        d.status = "late" if any(c.paid_on > d.due_date for c in d.challans) else "paid"
        d.short_after_paid = None
    elif paid > 0:
        d.status = "part"
        d.short_after_paid = round(d.amount - paid, 2)
    else:
        d.status = "overdue" if on > d.due_date else "due"
        d.short_after_paid = None
    return d.status


def late_cost(d: StatutoryDue, rates: dict, on: date | None = None) -> float | None:
    """An estimate (an advisor confirms): TDS 1.5 % a month or part; PF 12 % a year + damages; ESI 12 % a year.
    PT / LWF: per state, not estimated."""
    on = on or today()
    if d.kind not in ("tds", "tds_ns", "pf", "esi"):
        return None
    pieces = [(float(c.amount), c.paid_on) for c in d.challans if c.paid_on > d.due_date]
    unpaid = round(d.amount - paid_of(d), 2)
    if unpaid > 0.5 and on > d.due_date:
        pieces.append((unpaid, on))
    total = 0.0
    for amount, when in pieces:
        days = (when - d.due_date).days
        if days <= 0:
            continue
        if d.kind in ("tds", "tds_ns"):
            total += amount * float(rates["tds_interest_month"]) / 100 * math.ceil(days / 30)
        elif d.kind == "pf":
            total += amount * (float(rates["pf_interest_year"]) + float(rates["pf_damages_year"])) / 100 * days / 365
        else:
            total += amount * float(rates["esi_interest_year"]) / 100 * days / 365
    return round(total, 2) if total else 0.0


# ─────────────────────────────────────────────────────────────── views and challans

def due_view(d: StatutoryDue, rates: dict, names: dict | None = None) -> dict:
    return {"id": d.id, "entity_id": d.entity_id, "kind": d.kind, "kind_label": DUE_LABELS.get(d.kind, d.kind),
            "state": d.state or None, "year": d.year, "month": d.month, "amount": d.amount, "people": d.people,
            "detail": d.detail or {}, "due_date": d.due_date.isoformat(), "status": d.status, "paid": paid_of(d),
            "short": d.short_after_paid, "late_cost": late_cost(d, rates),
            "challans": [{"id": c.id, "reference": c.reference, "bsr_code": c.bsr_code, "serial": c.serial,
                          "amount": c.amount, "paid_on": c.paid_on.isoformat(), "late": c.paid_on > d.due_date,
                          "has_file": bool(c.file_path), "file_name": c.file_name, "note": c.note,
                          "by": (names or {}).get(c.created_by)} for c in d.challans]}


def register(db: Session, year: int | None = None, month: int | None = None, kind: str | None = None,
             status: str | None = None, entity_id: int | None = None) -> list[dict]:
    if year and month:
        refresh(db, year, month)
    q = db.query(StatutoryDue)
    if year:
        q = q.filter(StatutoryDue.year == year)
    if month:
        q = q.filter(StatutoryDue.month == month)
    if kind:
        q = q.filter(StatutoryDue.kind == kind)
    if entity_id:
        q = q.filter(StatutoryDue.entity_id == entity_id)
    rows = q.order_by(StatutoryDue.due_date.desc(), StatutoryDue.kind, StatutoryDue.state).limit(500).all()
    for d in rows:
        set_status(d)
    db.commit()
    if status:
        rows = [d for d in rows if d.status == status]
    rates = settings_of(db)
    ids = {c.created_by for d in rows for c in d.challans if c.created_by}
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(ids or [-1]))}
    return [due_view(d, rates, names) for d in rows]


def clean_challan(d: StatutoryDue, data: dict) -> dict:
    try:
        amount = round(float(data.get("amount")), 2)
    except (TypeError, ValueError):
        raise _err(["amount"], "The amount paid") from None
    if not math.isfinite(amount) or amount <= 0:
        raise _err(["amount"], "More than 0")
    if amount > 10_000_000_000:
        raise _err(["amount"], "At most 10,00,00,00,000")
    paid_on = data.get("paid_on")
    if isinstance(paid_on, str):
        try:
            paid_on = date.fromisoformat(paid_on)
        except ValueError:
            paid_on = None
    if not isinstance(paid_on, date):
        raise _err(["paid_on"], "The day it was paid")
    if paid_on > today():
        raise _err(["paid_on"], "Not a day in the future")
    if d.due_date and paid_on < d.due_date - timedelta(days=400):
        raise _err(["paid_on"], "More than a year before the due date: check the day")
    out = {"amount": amount, "paid_on": paid_on, "note": (str(data.get("note") or "").strip()[:300]) or None,
           "bsr_code": None, "serial": None}
    ref = re.sub(r"\s", "", str(data.get("reference") or ""))
    if d.kind in ("tds", "tds_ns"):                          # CIN = BSR code (7) + date + challan serial (5)
        bsr = re.sub(r"\D", "", str(data.get("bsr_code") or ""))
        serial = re.sub(r"\D", "", str(data.get("serial") or ""))
        if len(bsr) != 7:
            raise _err(["bsr_code"], "The bank's 7-digit BSR code (on the challan)")
        if not 1 <= len(serial) <= 5:
            raise _err(["serial"], "The challan serial number (up to 5 digits)")
        serial = serial.zfill(5)
        out.update(bsr_code=bsr, serial=serial, reference=f"{bsr}{paid_on:%d%m%Y}{serial}")
    else:
        if not re.fullmatch(r"[A-Za-z0-9/\-]{4,40}", ref):
            raise _err(["reference"], {"pf": "The TRRN on the PF challan", "esi": "The ESI challan number"}.get(
                d.kind, "The receipt number"))
        out["reference"] = ref
    return out


def add_challan(db: Session, hr: Employee, d: StatutoryDue, data: dict, file_name: str | None = None,
                file_path: str | None = None, request=None) -> dict:
    clean = clean_challan(d, data)
    if any(x.reference == clean["reference"] for x in d.challans):
        raise _err(["reference"], "This challan is already recorded on this due")
    c = StatutoryChallan(due_id=d.id, created_by=hr.id, file_name=file_name, file_path=file_path, **clean)
    db.add(c)
    db.flush()
    db.refresh(d)
    set_status(d)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "statutory_challan_added", hr.id, {"due_id": d.id, "kind": d.kind, "reference": c.reference,
                                                      "amount": c.amount, "paid_on": c.paid_on.isoformat()},
               request=request, resource_type="statutory_due", resource_id=d.id)
    return due_view(d, settings_of(db))


def delete_challan(db: Session, hr: Employee, c: StatutoryChallan, request=None) -> dict:
    import os
    d = c.due
    path, ref = c.file_path, c.reference
    db.delete(c)
    db.flush()
    db.refresh(d)
    set_status(d)
    db.commit()
    if path and os.path.exists(path):                       # the file goes only once the row is gone
        os.remove(path)
    from app.services.audit_service import log_action
    log_action(db, "statutory_challan_removed", hr.id, {"due_id": d.id, "reference": ref},
               request=request, resource_type="statutory_due", resource_id=d.id)
    return due_view(d, settings_of(db))


# ─────────────────────────────────────────────────────────────── calendar and reminders

def return_dues(year: int, month: int) -> list[dict]:
    """The salary TDS statement (Form 138, earlier 24Q) and Form 130 (earlier Form 16) due in this month."""
    out = []
    for q, (m, day) in RETURN_DUE.items():
        if m == month:
            out.append({"kind": "return", "label": f"Salary TDS statement Q{q} (Form 138, earlier 24Q)",
                        "due_date": date(year, m, day).isoformat()})
    if month == 6:
        out.append({"kind": "certificate", "label": "Salary TDS certificates (Form 130, earlier Form 16)",
                    "due_date": date(year, 6, 15).isoformat()})
    return out


def calendar_month(db: Session, year: int, month: int) -> dict:
    first, last = date(year, month, 1), date(year, month, _cal.monthrange(year, month)[1])
    py, pm = (year - (month == 1), (month - 2) % 12 + 1)
    refresh(db, py, pm)                                       # most of a month's dues come from the month before
    rows = (db.query(StatutoryDue).filter(StatutoryDue.due_date >= first, StatutoryDue.due_date <= last)
            .order_by(StatutoryDue.due_date).all())
    rates = settings_of(db)
    from app.models.agency import Agency                     # 36 A: contractors' licences ending this month
    licences = [{"agency_id": a.id, "agency": a.name, "licence_no": a.licence_no, "date": a.licence_expiry.isoformat()}
                for a in db.query(Agency).filter(Agency.is_active == True, Agency.licence_expiry >= first,  # noqa: E712
                                                 Agency.licence_expiry <= last).order_by(Agency.licence_expiry)]
    returns = return_dues(year, month)
    if month == 3:                                            # §79: Jamaica's yearly return and certificates
        from app.models.org import LegalEntity
        from app.services import jamaica_payroll
        if db.query(LegalEntity.id).filter(LegalEntity.is_active == True,  # noqa: E712
                                           LegalEntity.payroll_pack == jamaica_payroll.PACK).first():
            returns += [{"kind": "return", "label": f"S02 annual return for {year - 1} (Jamaica)",
                         "due_date": date(year, 3, 31).isoformat()},
                        {"kind": "certificate", "label": f"P24 certificates for {year - 1} (Jamaica)",
                         "due_date": date(year, 3, 31).isoformat()}]
    return {"year": year, "month": month, "dues": [due_view(d, rates) for d in rows],
            "returns": returns, "licences": licences}


def due_soon(db: Session, days: int = 7) -> list[dict]:
    t = today()
    rows = (db.query(StatutoryDue).filter(StatutoryDue.due_date <= t + timedelta(days=days),
                                          StatutoryDue.status.in_(("due", "part", "overdue")))
            .order_by(StatutoryDue.due_date).limit(50).all())
    rates = settings_of(db)
    return [due_view(d, rates) for d in rows]


def _pay_hr(db: Session) -> list[int]:
    from app.core.dependencies import hr_area_allowed
    return [e.id for e in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
            if hr_area_allowed(e, "pay")]


def remind(db: Session, on: date | None = None) -> int:
    """3 days before, on the day, then every 3 days while overdue (decision 1); each step once."""
    from app.services.notification_service import notify
    on = on or today()
    y, m = (on.year - (on.month == 1), (on.month - 2) % 12 + 1)
    refresh(db, y, m)
    sent = 0
    overdue = []
    hr = _pay_hr(db)
    for d in db.query(StatutoryDue).filter(StatutoryDue.status.in_(("due", "part", "overdue"))):
        gap = (d.due_date - on).days
        step = ("before" if gap == 3 else "on_day" if gap == 0 else
                f"overdue:{on.isoformat()}" if gap < 0 and (-gap) % 3 == 0 else None)
        if step is None or step in (d.reminded or []):
            continue
        left = round(d.amount - paid_of(d), 2)
        what = f"{DUE_LABELS[d.kind]}{' ' + d.state if d.state else ''} for {_cal.month_abbr[d.month]} {d.year}"
        cur = "JMD" if d.kind == "s01" else "INR"
        text = (f"{what}: {cur} {left:,.2f} is due on {d.due_date:%d %b}." if gap >= 0 else
                f"{what}: {cur} {left:,.2f} was due on {d.due_date:%d %b} and is not paid.")
        for uid in hr:
            notify(db, uid, title="Statutory due" if gap >= 0 else "Statutory due overdue", message=text,
                   category="compliance", link="/compliance?tab=dues")
        first_overdue = step.startswith("overdue:") and not any(str(x).startswith("overdue:") for x in d.reminded or [])
        d.reminded = (d.reminded or []) + [step]
        sent += 1
        if first_overdue:
            overdue.append((d, left, what))
    db.commit()
    from app.services import webhooks                       # 28 P: once, when a due first goes overdue
    for d, left, what in overdue:
        webhooks.emit(db, "statutory_due.overdue", {"due_id": d.id, "kind": d.kind, "state": d.state, "year": d.year,
                                                    "month": d.month, "due_date": d.due_date.isoformat(),
                                                    "amount": d.amount, "unpaid": left, "what": what})
    return sent


def review_due(db: Session, on: date | None = None) -> dict:
    on = on or today()
    s = settings_of(db)
    last = date.fromisoformat(s["review"]["at"][:10]) if s.get("review") else None
    window = f"{on.year}-{on.month:02d}" if on.month in REVIEW_MONTHS else None
    due = bool(window) and (last is None or (on - last).days > 120)
    return {"due": due, "last": s.get("review"), "window": window}


def remind_review(db: Session, on: date | None = None) -> bool:
    from app.services.notification_service import notify
    on = on or today()
    r = review_due(db, on)
    if not r["due"] or settings_of(db).get("review_reminded") == r["window"]:
        return False
    for uid in _pay_hr(db):
        notify(db, uid, title="Check the statutory rates",
               message="April / October: check the PF and ESI limits, PT slabs, LWF, minimum wages and tax slabs, "
                       "then confirm on Compliance → Dues & challans.", category="compliance",
               link="/compliance?tab=dues")
    save_settings(db, {"review_reminded": r["window"]})
    return True


def confirm_review(db: Session, hr: Employee, note: str | None = None) -> dict:
    s = save_settings(db, {"review": {"at": today().isoformat(), "by": hr.name,
                                      "note": (note or "").strip()[:300] or None}})
    from app.services.audit_service import log_action
    log_action(db, "statutory_rates_reviewed", hr.id, {"note": note}, resource_type="compliance")
    return s["review"]


# ─────────────────────────────────────────────────────────────── cross-checks, the quarter, PT

def quarter_months(fy_start: int, quarter: int) -> list[tuple[int, int]]:
    months = [(fy_start, m) for m in range(4, 13)] + [(fy_start + 1, m) for m in range(1, 4)]
    return months[(quarter - 1) * 3: quarter * 3]


def cross_checks(db: Session, fy_start: int, quarter: int) -> dict:
    months = quarter_months(fy_start, quarter)
    recs = [r for y, m in months for r in _records(db, y, m) if r.employee is not None and not r.is_contractor]
    for y, m in months:
        refresh(db, y, m)
    deducted = round(sum(float(r.tds or 0) for r in recs), 2)
    tds_dues = [d for d in db.query(StatutoryDue).filter(StatutoryDue.kind == "tds")
                if (d.year, d.month) in months]
    deposited = round(sum(paid_of(d) for d in tds_dues), 2)
    stats = {s.employee_id: s for s in db.query(EmployeeStatutory).filter(
        EmployeeStatutory.employee_id.in_([r.employee_id for r in recs] or [-1]))}
    issues = []
    seen = set()
    for r in recs:
        s, e = stats.get(r.employee_id), r.employee
        key = e.id
        if (r.tds or 0) > 0 and key not in seen and not (s and s.pan and PAN_RE.match(s.pan.upper())):
            issues.append({"kind": "pan", "employee_id": e.id, "name": e.name,
                           "text": "No valid PAN: TDS should be at least 20 % (section 206AA / its 2025 Act equivalent)"})
        if (r.employee_pf or 0) > 0 and not (s and s.uan) and ("uan", key) not in seen:
            issues.append({"kind": "uan", "employee_id": e.id, "name": e.name, "text": "PF deducted but no UAN"})
            seen.add(("uan", key))
        if (r.esi or 0) > 0 and not (s and s.esic_ip) and ("ip", key) not in seen:
            issues.append({"kind": "esic", "employee_id": e.id, "name": e.name, "text": "ESI deducted but no ESIC IP"})
            seen.add(("ip", key))
        seen.add(key)
    for d in db.query(StatutoryDue).filter(StatutoryDue.status.in_(("part", "late", "overdue"))):
        if (d.year, d.month) in months:
            issues.append({"kind": d.status, "due_id": d.id,
                           "text": f"{DUE_LABELS[d.kind]}{' ' + d.state if d.state else ''} "
                                   f"{_cal.month_abbr[d.month]} {d.year}: {d.status}"})
    return {"fy": f"{fy_start}-{str(fy_start + 1)[-2:]}", "quarter": quarter, "tds_deducted": deducted,
            "tds_deposited": deposited, "difference": round(deducted - deposited, 2), "issues": issues}


def return_rows(db: Session, fy_start: int, quarter: int) -> dict:
    """The quarter's salary TDS by challan (CIN) and person: the data of Form 138 (earlier 24Q)."""
    months = quarter_months(fy_start, quarter)
    challans = []
    for d in db.query(StatutoryDue).filter(StatutoryDue.kind == "tds"):
        if (d.year, d.month) in months:
            for c in d.challans:
                challans.append({"due_id": d.id, "month": f"{d.year}-{d.month:02d}", "cin": c.reference,
                                 "bsr_code": c.bsr_code, "serial": c.serial, "paid_on": c.paid_on.isoformat(),
                                 "amount": c.amount})
    people = []
    stats = {}
    for y, m in months:
        for r in _records(db, y, m):
            if r.employee is None or r.is_contractor or not (r.tds or r.gross_salary):
                continue
            if r.employee_id not in stats:
                stats[r.employee_id] = (db.query(EmployeeStatutory)
                                        .filter(EmployeeStatutory.employee_id == r.employee_id).first())
            s = stats[r.employee_id]
            people.append({"month": f"{y}-{m:02d}", "employee_id": r.employee_id, "code": r.employee.employee_code,
                           "name": r.employee.name, "pan": (s.pan or "").upper() if s else "",
                           "paid": round(float(r.gross_salary or 0), 2), "tds": round(float(r.tds or 0), 2),
                           "paid_on": (r.pay_date or (r.finalized_at.date() if r.finalized_at else date(y, m, 1))).isoformat(),
                           "kind": getattr(r, "run_kind", "regular")})
    return {"fy": f"{fy_start}-{str(fy_start + 1)[-2:]}", "quarter": quarter, "challans": challans, "people": people,
            "tds_people": round(sum(p["tds"] for p in people), 2),
            "tds_challans": round(sum(c["amount"] for c in challans), 2)}


def pt_summary(db: Session, year: int, month: int) -> bytes:
    from app.services import excel, india_compliance
    by: dict[tuple, dict] = {}
    for r in _records(db, year, month):
        if r.employee is None or not r.professional_tax:
            continue
        st = india_compliance.state_of(db, r.employee) or "(no state)"
        k = (st, float(r.professional_tax))
        x = by.setdefault(k, {"people": 0, "amount": 0.0})
        x["people"] += 1
        x["amount"] += float(r.professional_tax)
    rows = [[st, slab, v["people"], round(v["amount"], 2)] for (st, slab), v in sorted(by.items())]
    book = excel.Book()
    book.sheet("PT summary", ["State", "PT a person", "People", "Total"], rows,
               note=f"Professional tax deducted, {_cal.month_name[month]} {year} (for the state returns)")
    return book.bytes()
