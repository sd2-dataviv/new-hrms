"""Roadmap 36 C: the principal employer's monthly check of a contractor's wages, per site.

  run_from_attendance / upload_sheet   the wage sheet: priced from our attendance, or HR's Excel of the contractor's
  checks                               the state minimum for the skill grade, overtime at double rate, deductions within
                                       half the wages, paid by the 7th (under 1,000 workers) or the 10th
  parse_ecr / parse_esi / match        the contractor's ECR (EPFO text file) and ESI list against the workers who punched
  upload_proof / certify               the bank file or signed wage register, then HR's named representative certifies
  bill_compliance / approve_override   the contractor's bill shows what is missing; the HR Head may approve anyway
  due_alerts                           a month not certified by the 12th raises an alert (cleared once certified)

Formats are not checked against the Gazette: HR confirms them with an advisor.
"""
from __future__ import annotations

import calendar
import io
import math
import os
import re
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.agency import Agency
from app.models.attendance import AttendanceLog
from app.models.compliance import ContractorChallan, EmployeeStatutory
from app.models.contract_labour import (PROOF_KINDS, STATUTORY_KINDS, ContractAlert, ContractStatutoryFile,
                                        ContractWageCheck, ContractWorker, ContractWorkOrder)
from app.models.employee import Employee
from app.models.location import Location
from app.services.contract_labour import _field, _id, _plain, _unscoped, check_version, today

DUE_DAY_SMALL, DUE_DAY_LARGE, LARGE = 7, 10, 1000
CHECK_BY_DAY = 12
DEDUCTION_SHARE = 0.5
OT_RATE = 2.0
TOLERANCE = 1.0
MAX_AMOUNT = 100_000_000
SHEET_MAX = 5 * 1024 * 1024
ECR_MAX = 2 * 1024 * 1024
PROOF_MAX = 10 * 1024 * 1024
MAX_LINES = 50_000
MAX_ERRORS = 200
CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
BASES = ("daily", "monthly", "hourly")
FINDINGS = {"min_wage": "Below the minimum wage", "overtime": "Overtime below double rate",
            "deductions": "Deductions over half", "net": "Net does not add up", "no_minimum": "No minimum wage set",
            "no_grade": "No skill grade"}
PROOF_LABEL = {"bank_file": "Bank File", "wage_register": "Signed Wage Register"}
LINK = "/contract-labour"


def _iso(d) -> str | None:
    return d.isoformat() if d else None


def _stamp(d) -> str | None:
    return d.isoformat() + "Z" if d else None


def _r(x) -> float:
    return round(float(x or 0), 2)


def _money(x: float) -> str:
    return f"₹{x:,.2f}"


def _mon(y: int, m: int) -> str:
    return f"{date(y, m, 1):%b %Y}"


def _bounds(y: int, m: int) -> tuple[date, date]:
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def _clean(s: str) -> str:
    return CTRL.sub("", s or "")


def month_of(year, month) -> tuple[int, int]:
    """A month from a body or form: 2020 to this month."""
    def _int(v, field):
        if isinstance(v, bool):
            raise _field(field, "A whole number")
        try:
            return int(str(v).strip())
        except (TypeError, ValueError):
            raise _field(field, "A whole number") from None
    y, m = _int(year, "year"), _int(month, "month")
    if not 1 <= m <= 12:
        raise _field("month", "A month from 1 to 12")
    if not 2020 <= y <= 2100:
        raise _field("year", "A year from 2020")
    t = today()
    if (y, m) > (t.year, t.month):
        raise _field("month", "Not a month in the future")
    return y, m


def agency_of(db: Session, v) -> Agency:
    a = db.query(Agency).filter(Agency.id == _id(v, "agency_id", "Pick the contractor")).first()
    if a is None:
        raise _field("agency_id", "Pick the contractor")
    return a


def site_of(db: Session, v) -> Location:
    loc = db.query(Location).filter(Location.id == _id(v, "location_id", "Pick the site")).first()   # in scope
    if loc is None:
        raise _field("location_id", "Pick the site")
    return loc


def _home(db: Session) -> int | None:
    return db.query(Location.id).execution_options(skip_scope=True).filter(Location.is_default == True).scalar()  # noqa: E712


# ─────────────────────────────────────────────────────────────── who worked where

def _site_col():
    return func.coalesce(ContractWorkOrder.location_id, Employee.location_id)


def punched_pairs(db: Session, y: int, m: int, agency_id: int | None = None) -> dict[tuple[int, int], int]:
    """{(agency, site): contract workers who punched in the month}; a worker's site is their work order's."""
    first, last = _bounds(y, m)
    site = _site_col()
    q = (db.query(Employee.agency_id, site, func.count(func.distinct(AttendanceLog.employee_id)))
         .select_from(AttendanceLog).join(Employee, Employee.id == AttendanceLog.employee_id)
         .outerjoin(ContractWorker, ContractWorker.employee_id == Employee.id)
         .outerjoin(ContractWorkOrder, ContractWorkOrder.id == ContractWorker.work_order_id)
         .filter(Employee.agency_id.isnot(None), AttendanceLog.login_time.isnot(None),
                 AttendanceLog.date >= first, AttendanceLog.date <= last))
    if agency_id:
        q = q.filter(Employee.agency_id == agency_id)
    home = None
    out: dict = {}
    for aid, sid, n in q.group_by(Employee.agency_id, site):
        if sid is None:
            home = home or _home(db)
            sid = home
        if sid is not None:
            out[(aid, sid)] = out.get((aid, sid), 0) + n
    return out


def site_workers(db: Session, agency_id: int, site_id: int, y: int, m: int) -> list[Employee]:
    first, last = _bounds(y, m)
    worked = (db.query(AttendanceLog.employee_id).filter(AttendanceLog.date >= first, AttendanceLog.date <= last,
                                                         AttendanceLog.login_time.isnot(None)))
    rows = (db.query(Employee, ContractWorkOrder.location_id)
            .outerjoin(ContractWorker, ContractWorker.employee_id == Employee.id)
            .outerjoin(ContractWorkOrder, ContractWorkOrder.id == ContractWorker.work_order_id)
            .filter(Employee.agency_id == agency_id, Employee.id.in_(worked))
            .order_by(Employee.name).all())
    home = _home(db)
    return [e for e, oloc in rows if (oloc or e.location_id or home) == site_id]


def headcount(db: Session, agency_id: int, y: int, m: int) -> int:
    """The contractor's workers who punched in the month, at every site (for the pay-by day)."""
    first, last = _bounds(y, m)
    with _unscoped(db):
        return (db.query(func.count(func.distinct(AttendanceLog.employee_id)))
                .join(Employee, Employee.id == AttendanceLog.employee_id)
                .filter(Employee.agency_id == agency_id, AttendanceLog.login_time.isnot(None),
                        AttendanceLog.date >= first, AttendanceLog.date <= last).scalar() or 0)


def due_on(db: Session, agency_id: int, y: int, m: int) -> dict:
    n = headcount(db, agency_id, y, m)
    day = DUE_DAY_LARGE if n >= LARGE else DUE_DAY_SMALL
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    return {"on": date(ny, nm, day), "day": day, "headcount": n}


# ─────────────────────────────────────────────────────────────── the checks

def minimum_for(db: Session, state: str | None, grade: str | None, on: date):
    from sqlalchemy import or_

    from app.models.org import MinimumWage
    from app.services.india_compliance import state_name
    if not state or not grade:
        return None
    full = state_name(state)[0] or state
    return (db.query(MinimumWage)
            .filter(or_(MinimumWage.state.ilike(state), MinimumWage.state.ilike(full)), MinimumWage.skill_grade == grade,
                    MinimumWage.effective_from <= on)
            .order_by(MinimumWage.effective_from.desc()).first())


def _day_rate(rate, basis: str | None) -> float | None:
    if not rate:
        return None
    rate = float(rate)
    return rate if basis == "daily" else rate * 8 if basis == "hourly" else rate / 26


def row_findings(row: dict, mw, state: str | None) -> list[dict]:
    """One worker's month against the rules; row: days, wages, ot_hours, ot_pay, deductions, net, rate, basis, grade."""
    out = []
    basis, rate = row.get("basis"), row.get("rate")
    if not rate and row.get("days"):
        rate, basis = row["wages"] / row["days"], "daily"
    day = _day_rate(rate, basis)
    grade = (row.get("grade") or "").replace("_", "-")
    if not row.get("grade"):
        out.append({"code": "no_grade", "msg": "No skill grade on the worker: the minimum wage is not checked"})
    elif mw is None:
        out.append({"code": "no_minimum", "msg": f"No minimum wage set for {state or 'this site'}, {grade} "
                                                 "(Compliance → Minimum Wages)"})
    elif basis == "monthly" and mw.monthly and rate:
        if float(rate) < mw.monthly - 0.005:
            out.append({"code": "min_wage", "msg": f"Paid {_money(float(rate))} a month; the {state} minimum for "
                                                   f"{grade} is {_money(mw.monthly)}"})
    elif day is not None:
        least = mw.daily or (mw.monthly or 0) / 26
        if least and day < least - 0.005:
            out.append({"code": "min_wage", "msg": f"Paid {_money(day)} a day; the {state} minimum for {grade} is "
                                                   f"{_money(least)}"})
    if row.get("ot_hours") and day:
        due = round(OT_RATE * day / 8 * row["ot_hours"], 2)
        if row.get("ot_pay", 0) + TOLERANCE < due:
            out.append({"code": "overtime", "msg": f"Overtime {_money(row.get('ot_pay', 0))} for {row['ot_hours']:g} h; "
                                                   f"at double rate it is {_money(due)}"})
    earned = row.get("wages", 0) + row.get("ot_pay", 0)
    if row.get("deductions", 0) > DEDUCTION_SHARE * earned + 0.005:
        out.append({"code": "deductions", "msg": f"Deductions {_money(row['deductions'])} are over half of the wages "
                                                 f"({_money(earned)})"})
    if row.get("net") is not None:
        want = round(earned - row.get("deductions", 0), 2)
        if abs(row["net"] - want) > TOLERANCE:
            out.append({"code": "net", "msg": f"Net {_money(row['net'])} differs from wages + overtime - deductions "
                                              f"({_money(want)})"})
    return out


def _summarise(db: Session, c: ContractWageCheck) -> dict:
    by: dict = {}
    for r in c.rows or []:
        for f in r.get("findings") or []:
            by[f["code"]] = by.get(f["code"], 0) + 1
    rows = c.rows or []
    return {"workers": len(rows), "with_findings": sum(1 for r in rows if r.get("findings")), "by_code": by,
            "wages": _r(sum(r.get("wages", 0) + r.get("ot_pay", 0) for r in rows)),
            "net": _r(sum(r.get("net") or 0 for r in rows))}


def check_findings(db: Session, c: ContractWageCheck, due: dict | None = None) -> list[dict]:
    """The month's findings beyond each worker: paid late, or no payment date after the due day."""
    due = due or due_on(db, c.agency_id, c.year, c.month)
    rule = f"by the {due['day']}th ({'1,000 or more' if due['day'] == DUE_DAY_LARGE else 'under 1,000'} workers)"
    if c.paid_on and c.paid_on > due["on"]:
        return [{"code": "paid_late", "msg": f"Paid on {c.paid_on:%d %b %Y}: due {rule}, {due['on']:%d %b %Y}"}]
    if not c.paid_on and today() > due["on"]:
        return [{"code": "paid_on_missing", "msg": f"No payment date yet: wages were due {rule}, {due['on']:%d %b %Y}"}]
    return []


def _commit(db: Session) -> None:
    from sqlalchemy.exc import IntegrityError
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Someone else saved this wage check just now: reload and try again") from None


def _lock(c: ContractWageCheck) -> None:
    if c.certified_at:
        raise HTTPException(409, f"Certified on {c.certified_at:%d %b %Y}: this wage check can't change")


def _get_or_new(db: Session, user: Employee, a: Agency, loc: Location, y: int, m: int,
                if_match: str | None) -> ContractWageCheck:
    c = (db.query(ContractWageCheck).filter(ContractWageCheck.agency_id == a.id, ContractWageCheck.location_id == loc.id,
                                            ContractWageCheck.year == y, ContractWageCheck.month == m).first())
    if c is None:
        c = ContractWageCheck(agency_id=a.id, location_id=loc.id, year=y, month=m, rows=[], created_by=user.id)
        db.add(c)
        return c
    _lock(c)
    check_version(c, if_match, f"The wage check of {a.name} for {_mon(y, m)}")
    return c


def _finish(db: Session, c: ContractWageCheck, rows: list[dict], loc: Location, y: int, m: int) -> None:
    on = _bounds(y, m)[1]
    cache: dict = {}
    for r in rows:
        key = r.get("grade")
        if key not in cache:
            cache[key] = minimum_for(db, loc.state, key, on)
        r["findings"] = row_findings(r, cache[key], loc.state)
    c.rows = rows
    c.summary = _summarise(db, c)
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(c, "rows")


def attendance_rows(db: Session, a: Agency, loc: Location, y: int, m: int) -> list[dict]:
    """The contractor statement for the site: each worker priced from our attendance (not stored as payroll)."""
    from app.services import payroll_service
    rows = []
    for e in site_workers(db, a.id, loc.id, y, m):
        try:
            f, _ = payroll_service.calculate(db, e, m, y)
        except ValueError:
            continue
        ot_pay = _r(f.get("overtime_pay"))
        gross = _r(f.get("gross_salary"))
        back = _r(f.get("reimbursement"))
        net = _r(f.get("net_salary")) - back
        basis = e.pay_basis or "monthly"
        rows.append({"employee_id": e.id, "code": e.employee_code, "name": e.name, "grade": e.skill_grade,
                     "days": _r(f.get("paid_days")), "wages": _r(gross - ot_pay),
                     "ot_hours": _r((f.get("_overtime_minutes") or 0) / 60), "ot_pay": ot_pay,
                     "deductions": _r(max(gross - net, 0)), "net": _r(net), "basis": basis,
                     "rate": _r(e.pay_rate if basis != "monthly" else e.monthly_salary) or None})
    return rows


def run_from_attendance(db: Session, user: Employee, a: Agency, loc: Location, y: int, m: int,
                        if_match: str | None = None) -> ContractWageCheck:
    c = _get_or_new(db, user, a, loc, y, m, if_match)
    rows = attendance_rows(db, a, loc, y, m)
    if not rows:
        db.rollback()
        raise HTTPException(409, f"No worker of {a.name} punched at {loc.name} in {_mon(y, m)}: nothing to check")
    c.source, c.sheet_name = "attendance", None
    _finish(db, c, rows, loc, y, m)
    _commit(db)
    db.refresh(c)
    return c


# ─────────────────────────────────────────────────────────────── the contractor's sheet (Excel)

COLUMNS = ["Employee code", "Name", "Days worked", "Wages (basic + DA + allowances)", "Overtime hours", "Overtime pay",
           "Deductions", "Net paid", "Rate", "Rate per (day / month / hour)"]
_KEYS = ["code", "name", "days", "wages", "ot_hours", "ot_pay", "deductions", "net", "rate", "basis"]
_LIMITS = {"days": (0, 31), "wages": (0, MAX_AMOUNT), "ot_hours": (0, 400), "ot_pay": (0, MAX_AMOUNT),
           "deductions": (0, MAX_AMOUNT), "net": (0, MAX_AMOUNT), "rate": (0, MAX_AMOUNT)}
_LABELS = dict(zip(_KEYS, COLUMNS))


def template() -> bytes:
    from app.services import excel
    book = excel.Book()
    book.sheet("Wage sheet", COLUMNS, [["W1001", "Ramesh Kumar", 26, 15600, 8, 1200, 500, 16300, 600, "day"]],
               note="One row per worker for the month at this site. Leave Rate empty to use wages / days.")
    return book.bytes()


def _num(v, key: str) -> float | None:
    if v in (None, ""):
        return None
    if isinstance(v, bool):
        raise ValueError(f"{_LABELS[key]}: a number")
    if isinstance(v, str):
        v = v.replace(",", "").strip()
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{_LABELS[key]}: a number") from None
    lo, hi = _LIMITS[key]
    if not math.isfinite(x) or x < lo or x > hi:
        raise ValueError(f"{_LABELS[key]}: {lo:g} to {hi:,.0f}")
    return round(x, 2)


def _open_book(data: bytes, what: str):
    from openpyxl import load_workbook
    if data[:2] != b"PK":
        raise HTTPException(400, f"Upload the {what} as .xlsx")
    try:
        return load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001
        raise HTTPException(400, f"Upload the {what} as .xlsx") from None


def read_sheet(db: Session, a: Agency, data: bytes) -> tuple[list[dict], list[dict]]:
    wb = _open_book(data, "wage sheet")
    rows = list(wb.worksheets[0].iter_rows(values_only=True, max_row=MAX_LINES + 12))
    start = next((i + 1 for i, r in enumerate(rows[:10]) if r and _clean(str(r[0] or "")).strip().lower() == "employee code"),
                 None)
    if start is None:
        raise HTTPException(400, "The first column must be headed 'Employee code' (download the template)")
    staff = {(e.employee_code or "").strip().lower(): e for e in
             db.query(Employee).filter(Employee.agency_id == a.id, Employee.employee_code.isnot(None))}
    out, errors, seen = [], [], {}
    for n, r in enumerate(rows[start:], start=start + 1):
        if not r or not any(c not in (None, "") for c in r):
            continue
        vals = dict(zip(_KEYS, list(r) + [None] * len(_KEYS)))
        code = _clean(str(vals["code"] or "")).strip()
        e = staff.get(code.lower())
        if e is None:
            errors.append({"row": n, "column": COLUMNS[0], "error": f"No worker of {a.name} with code {code or '(empty)'}"})
            continue
        if e.id in seen:
            errors.append({"row": n, "column": COLUMNS[0], "error": f"{code} is on row {seen[e.id]} already"})
            continue
        try:
            nums = {k: _num(vals[k], k) for k in _LIMITS}
        except ValueError as ex:
            k = next(k for k in _LIMITS if str(ex).startswith(_LABELS[k]))
            errors.append({"row": n, "column": _LABELS[k], "error": str(ex)})
            continue
        if nums["wages"] is None or nums["days"] is None:
            k = "days" if nums["days"] is None else "wages"
            errors.append({"row": n, "column": _LABELS[k], "error": f"{_LABELS[k]}: needed"})
            continue
        word = _clean(str(vals["basis"] or "")).strip().lower()
        basis = {"day": "daily", "daily": "daily", "month": "monthly", "monthly": "monthly", "hour": "hourly",
                 "hourly": "hourly"}.get(word) if word else None
        if word and basis is None:
            errors.append({"row": n, "column": _LABELS["basis"], "error": "Rate per: day, month or hour"})
            continue
        if nums["rate"] and basis is None:
            basis = e.pay_basis or "daily"
        seen[e.id] = n
        out.append({"employee_id": e.id, "code": e.employee_code, "name": e.name, "grade": e.skill_grade,
                    "days": nums["days"], "wages": nums["wages"], "ot_hours": nums["ot_hours"] or 0.0,
                    "ot_pay": nums["ot_pay"] or 0.0, "deductions": nums["deductions"] or 0.0, "net": nums["net"],
                    "rate": nums["rate"] or None, "basis": basis if nums["rate"] else None})
        if len(errors) >= MAX_ERRORS:
            break
    return out, errors


def upload_sheet(db: Session, user: Employee, a: Agency, loc: Location, y: int, m: int, name: str, data: bytes,
                 if_match: str | None = None) -> dict:
    rows, errors = read_sheet(db, a, data)
    if not rows:
        return {"saved": 0, "errors": errors, "check": None}
    c = _get_or_new(db, user, a, loc, y, m, if_match)
    c.source, c.sheet_name = "upload", (_clean(name or "")[:200] or "sheet.xlsx")
    _finish(db, c, rows, loc, y, m)
    _commit(db)
    db.refresh(c)
    return {"saved": len(rows), "errors": errors, "check": c}


# ─────────────────────────────────────────────────────────────── ECR and the ESI list

def _amount(v) -> float | None:
    if v in (None, ""):
        return None
    if isinstance(v, bool):
        return None
    try:
        x = float(str(v).replace(",", "").strip())
    except ValueError:
        return None
    return round(x, 2) if math.isfinite(x) and 0 <= x <= MAX_AMOUNT else None


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def parse_ecr(data: bytes) -> tuple[list[dict], list[dict]]:
    """EPFO ECR: UAN#~#name#~#gross wages#~#EPF wages#~#EPS wages#~#EDLI wages#~#...#~#NCP days#~#refund."""
    if len(data) > ECR_MAX:
        raise HTTPException(400, "The ECR file must be under 2 MB")
    if not data.strip():
        raise HTTPException(400, "The ECR file is empty")
    if data[:2] == b"PK" or data[:4] == b"%PDF" or b"\x00" in data[:4096]:
        raise HTTPException(400, "Upload the ECR as the EPFO text file (fields separated by #~#)")
    lines = _clean(_decode(data)).splitlines()
    if len(lines) > MAX_LINES:
        raise HTTPException(400, f"At most {MAX_LINES:,} lines")
    rows, errors, seen, first = [], [], {}, True
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split("#~#")]
        uan = parts[0].replace(" ", "")
        if first and not uan.isdigit():
            first = False
            continue
        first = False
        if len(parts) < 4:
            errors.append({"row": n, "column": "Line", "error": "Not an ECR line: fields are separated by #~#"})
        elif not re.fullmatch(r"\d{12}", uan):
            errors.append({"row": n, "column": "UAN", "error": "UAN: 12 digits"})
        elif uan in seen:
            errors.append({"row": n, "column": "UAN", "error": f"UAN {uan} is on line {seen[uan]} already"})
        elif _amount(parts[2]) is None:
            errors.append({"row": n, "column": "Gross wages", "error": "Gross wages: an amount"})
        elif _amount(parts[3]) is None:
            errors.append({"row": n, "column": "EPF wages", "error": "EPF wages: an amount"})
        else:
            ncp = parts[9] if len(parts) > 9 else ""
            days_off = int(ncp) if ncp.isdigit() and int(ncp) <= 31 else None
            seen[uan] = n
            rows.append({"no": uan, "name": parts[1][:120], "gross": _amount(parts[2]), "wages": _amount(parts[3]),
                         "days_off": days_off})
        if len(errors) >= MAX_ERRORS:
            break
    return rows, errors


def _head(v) -> str:
    return " ".join(_clean(str(v or "")).lower().replace(".", " ").split())


def parse_esi(data: bytes) -> tuple[list[dict], list[dict]]:
    """The ESI monthly contribution list: IP Number, IP Name, No. of Days, Total Monthly Wages."""
    if len(data) > SHEET_MAX:
        raise HTTPException(400, "The ESI list must be under 5 MB")
    wb = _open_book(data, "ESI list")
    rows = list(wb.worksheets[0].iter_rows(values_only=True, max_row=MAX_LINES + 12))
    start = cols = None
    for i, r in enumerate(rows[:10]):
        heads = [_head(c) for c in (r or [])]
        ip = next((j for j, h in enumerate(heads) if "ip number" in h or "insurance number" in h or h in ("ip no", "ip")), None)
        if ip is not None:
            start = i + 1
            cols = {"ip": ip, "name": next((j for j, h in enumerate(heads) if "name" in h), None),
                    "days": next((j for j, h in enumerate(heads) if "days" in h), None),
                    "wages": next((j for j, h in enumerate(heads) if "wages" in h), None)}
            break
    if start is None or cols["wages"] is None:
        raise HTTPException(400, "The ESI list needs the columns IP Number and Total Monthly Wages")
    out, errors, seen = [], [], {}
    for n, r in enumerate(rows[start:], start=start + 1):
        if not r or not any(c not in (None, "") for c in r):
            continue
        cell = lambda k: r[cols[k]] if cols[k] is not None and cols[k] < len(r) else None  # noqa: E731
        ip = cell("ip")
        ip = str(int(ip)) if isinstance(ip, (int, float)) and not isinstance(ip, bool) and float(ip).is_integer() \
            else _clean(str(ip or "")).strip()
        if not re.fullmatch(r"\d{10}", ip):
            errors.append({"row": n, "column": "IP Number", "error": "IP number: 10 digits"})
        elif ip in seen:
            errors.append({"row": n, "column": "IP Number", "error": f"IP number {ip} is on row {seen[ip]} already"})
        elif _amount(cell("wages")) is None:
            errors.append({"row": n, "column": "Total Monthly Wages", "error": "Total monthly wages: an amount"})
        else:
            d = _amount(cell("days"))
            seen[ip] = n
            out.append({"no": ip, "name": _clean(str(cell("name") or ""))[:120], "gross": _amount(cell("wages")),
                        "days": d if d is not None and d <= 31 else None})
        if len(errors) >= MAX_ERRORS:
            break
    return out, errors


def _dir() -> str:
    from app.routers.employees import EMPLOYEE_DOCS_DIR
    d = os.path.join(EMPLOYEE_DOCS_DIR, "_contract_wages")
    os.makedirs(d, exist_ok=True)
    return d


def _replace_file(old: str | None, path: str, data: bytes) -> None:
    from app.services import filestore
    filestore.write(path, data)
    if old and old != path and os.path.exists(old):
        os.remove(old)


def upload_statutory(db: Session, user: Employee, a: Agency, y: int, m: int, kind: str, name: str,
                     data: bytes) -> ContractStatutoryFile:
    if kind not in STATUTORY_KINDS:
        raise _field("kind", "ECR or ESI list")
    rows, errors = parse_ecr(data) if kind == "ecr" else parse_esi(data)
    if not rows:
        raise HTTPException(422, [{"loc": ["body", "file"], "type": "value_error",
                                   "msg": "No line could be read: " + "; ".join(f"line {e['row']}: {e['error']}"
                                                                                for e in errors[:3]) if errors
                                   else "No line could be read"}])
    f = (db.query(ContractStatutoryFile).filter(ContractStatutoryFile.agency_id == a.id, ContractStatutoryFile.year == y,
                                                ContractStatutoryFile.month == m, ContractStatutoryFile.kind == kind)
         .first())
    if f is None:
        f = ContractStatutoryFile(agency_id=a.id, year=y, month=m, kind=kind)
        db.add(f)
    ext = ".txt" if kind == "ecr" else ".xlsx"
    path = os.path.join(_dir(), f"{a.id}_{y}{m:02d}_{kind}_{datetime.utcnow():%Y%m%d%H%M%S%f}{ext}")
    _replace_file(f.file_path, path, data)
    f.file_path, f.file_name = path, (_clean(name or "")[:200] or f"{kind}{ext}")
    f.rows, f.errors, f.uploaded_by = rows, errors, user.id
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(f, "rows")
    _commit(db)
    db.refresh(f)
    return f


def statutory_view(f: ContractStatutoryFile | None) -> dict | None:
    if f is None:
        return None
    return {"id": f.id, "kind": f.kind, "file_name": f.file_name, "rows": len(f.rows or []),
            "errors": (f.errors or [])[:MAX_ERRORS], "uploaded_at": _stamp(f.updated_at or f.created_at)}


def _files(db: Session, agency_id: int, y: int, m: int) -> dict[str, ContractStatutoryFile]:
    return {f.kind: f for f in db.query(ContractStatutoryFile).filter(
        ContractStatutoryFile.agency_id == agency_id, ContractStatutoryFile.year == y, ContractStatutoryFile.month == m)}


def match(db: Session, workers: list[dict], f: ContractStatutoryFile | None, kind: str) -> dict | None:
    """Workers who punched against the file: missing, paid on less than the sheet, or no UAN / IP number."""
    if f is None:
        return None
    from app.services import india_compliance, org_scope
    limit = float(india_compliance.rules_of(org_scope.default_entity(db)).get("esi_wage_limit") or 21000)
    ids = [w["employee_id"] for w in workers]
    st = {s.employee_id: s for s in db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id.in_(ids or [-1]))}
    filed = {r["no"]: r for r in f.rows or []}
    ours, missing, below, no_number, not_covered = set(), [], [], [], 0
    for w in workers:
        s = st.get(w["employee_id"])
        no = (s.uan if kind == "ecr" else s.esic_ip) if s else None
        gross = w.get("gross")
        if kind == "esi" and gross is not None and gross > limit:
            not_covered += 1
            continue
        who = {"employee_id": w["employee_id"], "name": w["name"], "code": w.get("code")}
        if not no:
            no_number.append(who)
        elif no not in filed:
            missing.append({**who, "no": no})
        else:
            ours.add(no)
            if gross is not None and (filed[no].get("gross") or 0) + TOLERANCE < gross:
                below.append({**who, "no": no, "filed": filed[no].get("gross"), "sheet": gross})
    return {"missing": missing, "below": below, "no_number": no_number, "others": len(set(filed) - ours),
            "not_covered": not_covered, "matched": len(ours)}


# ─────────────────────────────────────────────────────────────── paid proof and certification

def set_paid_on(db: Session, c: ContractWageCheck, v, if_match: str | None) -> ContractWageCheck:
    _lock(c)
    check_version(c, if_match, "This wage check")
    if v in (None, ""):
        c.paid_on = None
    else:
        try:
            d = v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
        except ValueError:
            raise _field("paid_on", "A date") from None
        first = _bounds(c.year, c.month)[0]
        if d < first:
            raise _field("paid_on", f"On or after {first:%d %b %Y}")
        if d > today():
            raise _field("paid_on", "Not a day in the future")
        c.paid_on = d
    db.commit()
    db.refresh(c)
    return c


def _proof_ext(name: str, data: bytes) -> str:
    from app.routers.dues import file_kind
    ext = os.path.splitext(name or "")[1].lower()
    kind = file_kind(data)
    if kind:
        return ".jpg" if kind == "jpg" else f".{kind}"
    if ext == ".xlsx" and data[:2] == b"PK":
        return ".xlsx"
    if ext in (".csv", ".txt") and b"\x00" not in data[:4096]:
        try:
            data[:4096].decode("utf-8")
        except UnicodeDecodeError:
            try:
                data[:4096].decode("cp1252")
            except UnicodeDecodeError:
                return ""
        return ext
    return ""


def upload_proof(db: Session, user: Employee, c: ContractWageCheck, kind: str, name: str, data: bytes,
                 if_match: str | None = None) -> ContractWageCheck:
    _lock(c)
    check_version(c, if_match, "This wage check")
    if kind not in PROOF_KINDS:
        raise _field("kind", "Bank file or signed wage register")
    if not data:
        raise _field("file", "The file is empty")
    if len(data) > PROOF_MAX:
        raise _field("file", "The file must be under 10 MB")
    ext = _proof_ext(name, data)
    if not ext:
        raise _field("file", "A PDF, JPG or PNG (signed register), or the bank file as XLSX, CSV or TXT")
    path = os.path.join(_dir(), f"{c.agency_id}_{c.location_id}_{c.year}{c.month:02d}_proof_"
                                f"{datetime.utcnow():%Y%m%d%H%M%S%f}{ext}")
    _replace_file(c.proof_path, path, data)
    c.proof_path, c.proof_kind = path, kind
    c.proof_name = _clean(name or "")[:200] or f"proof{ext}"
    c.proof_by, c.proof_at = user.id, datetime.utcnow()
    db.commit()
    db.refresh(c)
    return c


def certify(db: Session, user: Employee, c: ContractWageCheck, body: dict, if_match: str | None = None) -> ContractWageCheck:
    from app.services.candidates import drawing_bytes
    _lock(c)
    check_version(c, if_match, "This wage check")
    if not c.rows:
        raise HTTPException(409, "Run the wage check first")
    if not c.proof_path:
        raise HTTPException(409, "Upload the bank file or the signed wage register first")
    if not c.paid_on:
        raise HTTPException(409, "Enter the day the wages were paid first")
    name = _plain(body.get("name"), 120, "name", "Name")
    if not name or len(name) < 2:
        raise _field("name", "The representative's name")
    role = _plain(body.get("designation"), 120, "designation", "Designation")
    if body.get("confirm") is not True:
        raise _field("confirm", "Tick to certify that the wages were paid")
    try:
        png = drawing_bytes(body.get("drawing"))
    except HTTPException:
        raise _field("drawing", "Sign in the box") from None
    if png is None:
        raise _field("drawing", "Sign in the box")
    path = os.path.join(_dir(), f"sig_{c.id}_{datetime.utcnow():%Y%m%d%H%M%S%f}.png")
    _replace_file(c.signature_path, path, png)
    c.signature_path, c.certified_name, c.certified_role = path, name, role
    c.certified_by, c.certified_at = user.id, datetime.utcnow()
    with _unscoped(db):
        for al in db.query(ContractAlert).filter(ContractAlert.kind == "wage_check_due",
                                                 ContractAlert.ref == _alert_ref(c.agency_id, c.location_id, c.year, c.month),
                                                 ContractAlert.resolved_at.is_(None)):
            al.resolved_at = datetime.utcnow()
    db.commit()
    db.refresh(c)
    return c


# ─────────────────────────────────────────────────────────────── views

def check_view(db: Session, c: ContractWageCheck, due: dict | None = None) -> dict:
    who = {e.id: e.name for e in db.query(Employee).execution_options(skip_scope=True)
           .filter(Employee.id.in_([i for i in (c.proof_by, c.certified_by) if i] or [-1]))}
    return {"id": c.id, "agency_id": c.agency_id, "location_id": c.location_id, "year": c.year, "month": c.month,
            "source": c.source, "sheet_name": c.sheet_name, "rows": c.rows or [], "summary": c.summary or {},
            "findings": check_findings(db, c, due), "paid_on": _iso(c.paid_on),
            "proof": {"kind": c.proof_kind, "label": PROOF_LABEL.get(c.proof_kind), "file_name": c.proof_name,
                      "by": who.get(c.proof_by), "at": _stamp(c.proof_at)} if c.proof_path else None,
            "certified": {"name": c.certified_name, "designation": c.certified_role, "by": who.get(c.certified_by),
                          "at": _stamp(c.certified_at)} if c.certified_at else None,
            "locked": bool(c.certified_at), "run_at": _stamp(c.updated_at), "version": c.updated_at.isoformat()}


def _challans(db: Session, agency_ids: list[int], y: int, m: int) -> dict[int, set]:
    out: dict = {}
    for aid, kind in db.query(ContractorChallan.agency_id, ContractorChallan.kind).filter(
            ContractorChallan.agency_id.in_(agency_ids or [-1]), ContractorChallan.year == y, ContractorChallan.month == m):
        out.setdefault(aid, set()).add(kind)
    return out


def _status(c: ContractWageCheck | None) -> str:
    return "not_run" if c is None else "certified" if c.certified_at else "run"


def month_overview(db: Session, y: int, m: int) -> dict:
    pairs = punched_pairs(db, y, m)
    checks = {(c.agency_id, c.location_id): c for c in db.query(ContractWageCheck).filter(
        ContractWageCheck.year == y, ContractWageCheck.month == m)}
    sites = {s.id: s for s in db.query(Location).filter(Location.id.in_({k[1] for k in (set(pairs) | set(checks))} or [-1]))}
    keys = [k for k in set(pairs) | set(checks) if k[1] in sites]
    agencies = {a.id: a for a in db.query(Agency).filter(Agency.id.in_({k[0] for k in keys} or [-1]))}
    challans = _challans(db, list(agencies), y, m)
    files: dict = {}
    for f in db.query(ContractStatutoryFile).filter(ContractStatutoryFile.agency_id.in_(list(agencies) or [-1]),
                                                    ContractStatutoryFile.year == y, ContractStatutoryFile.month == m):
        files.setdefault(f.agency_id, set()).add(f.kind)
    rows = []
    for aid, sid in keys:
        a, s, c = agencies.get(aid), sites[sid], checks.get((aid, sid))
        if a is None:
            continue
        summary = (c.summary or {}) if c else {}
        rows.append({"agency_id": aid, "agency": a.name, "location_id": sid, "location": s.name,
                     "punched": pairs.get((aid, sid), 0), "status": _status(c),
                     "with_findings": summary.get("with_findings", 0) if c else None,
                     "workers": summary.get("workers", 0) if c else None,
                     "pf_challan": "pf" in challans.get(aid, set()), "esi_challan": "esi" in challans.get(aid, set()),
                     "ecr": "ecr" in files.get(aid, set()), "esi_list": "esi" in files.get(aid, set())})
    rows.sort(key=lambda r: (r["agency"].lower(), r["location"].lower()))
    return {"year": y, "month": m, "rows": rows}


def detail(db: Session, a: Agency, loc: Location, y: int, m: int) -> dict:
    c = (db.query(ContractWageCheck).filter(ContractWageCheck.agency_id == a.id, ContractWageCheck.location_id == loc.id,
                                            ContractWageCheck.year == y, ContractWageCheck.month == m).first())
    due = due_on(db, a.id, y, m)
    staff = site_workers(db, a.id, loc.id, y, m)
    if c is not None and c.rows:
        workers = [{"employee_id": r["employee_id"], "name": r["name"], "code": r.get("code"),
                    "gross": _r(r.get("wages", 0) + r.get("ot_pay", 0))} for r in c.rows]
    else:
        workers = [{"employee_id": e.id, "name": e.name, "code": e.employee_code, "gross": None} for e in staff]
    files = _files(db, a.id, y, m)
    ch = _challans(db, [a.id], y, m).get(a.id, set())
    return {"agency": {"id": a.id, "name": a.name}, "site": {"id": loc.id, "name": loc.name, "state": loc.state},
            "year": y, "month": m, "punched": len(staff),
            "due": {"on": _iso(due["on"]), "day": due["day"], "headcount": due["headcount"]},
            "challans": {"pf": "pf" in ch, "esi": "esi" in ch},
            "check": check_view(db, c, due) if c else None,
            "ecr": {"file": statutory_view(files.get("ecr")), "match": match(db, workers, files.get("ecr"), "ecr")},
            "esi": {"file": statutory_view(files.get("esi")), "match": match(db, workers, files.get("esi"), "esi")}}


def check_or_404(db: Session, check_id: int) -> ContractWageCheck:
    c = db.query(ContractWageCheck).filter(ContractWageCheck.id == check_id).first()       # in the HR's scope
    if c is None:
        raise HTTPException(404, "Wage check not found")
    return c


# ─────────────────────────────────────────────────────────────── the contractor's bill

def bill_month(b) -> tuple[int, int]:
    ac = b.agency_check or {}
    if ac.get("year") and ac.get("month"):
        return int(ac["year"]), int(ac["month"])
    d = b.bill_date
    return (d.year - 1, 12) if d.month == 1 else (d.year, d.month - 1)


def bill_compliance(db: Session, b) -> dict | None:
    """What a contractor's bill month lacks: PF / ESI challans, the ECR, the wage check of each site worked."""
    p = b.payee
    if p is None or p.kind != "agency" or not p.agency_id or b.category != "contractor" or b.status == "cancelled":
        return None
    y, m = bill_month(b)
    with _unscoped(db):
        pairs = punched_pairs(db, y, m, p.agency_id)
        sites = sorted({sid for (_, sid) in pairs if not b.location_id or sid == b.location_id})
        missing = []
        if sites:
            ch = _challans(db, [p.agency_id], y, m).get(p.agency_id, set())
            missing += [label for k, label in (("pf", "PF challan"), ("esi", "ESI challan")) if k not in ch]
            if "ecr" not in _files(db, p.agency_id, y, m):
                missing.append("ECR")
            done = {sid for (sid,) in db.query(ContractWageCheck.location_id).filter(
                ContractWageCheck.agency_id == p.agency_id, ContractWageCheck.year == y, ContractWageCheck.month == m)}
            names = dict(db.query(Location.id, Location.name).filter(Location.id.in_(sites)).all())
            missing += [f"Wage check ({names.get(s, 'site')})" for s in sites if s not in done]
    return {"year": y, "month": m, "label": _mon(y, m), "missing": missing, "ok": not missing,
            "override": b.compliance_override}


def approve_override(db: Session, hr: Employee, b, reason: str | None) -> dict | None:
    """Warn only: a bill whose month lacks compliance is approved by the HR Head (Full HR) with a reason."""
    c = bill_compliance(db, b)
    if not c or c["ok"]:
        return None
    from app.core.permissions import hr_role_of
    what = f"Compliance for {c['label']} is missing ({', '.join(c['missing'])})"
    if hr_role_of(hr) != "full":
        raise HTTPException(403, f"{what}: only the HR Head (Full HR) can approve this bill, with a reason")
    reason = _clean(str(reason or "")).strip()
    if len(reason) < 5:
        raise HTTPException(422, [{"loc": ["body", "compliance_reason"], "type": "value_error",
                                   "msg": f"{what}: say why it is approved anyway"}])
    b.compliance_override = {"by": hr.id, "by_name": hr.name, "at": _stamp(datetime.utcnow()), "reason": reason[:300],
                             "missing": c["missing"], "year": c["year"], "month": c["month"]}
    return b.compliance_override


# ─────────────────────────────────────────────────────────────── alerts

def _alert_ref(aid: int, sid: int, y: int, m: int) -> str:
    return f"wages:{aid}:{sid}:{y}-{m:02d}"


def due_alerts(db: Session, found: dict, on: date) -> None:
    """Last month once the 12th has passed, and the month before it until done: a check not certified."""
    from app.services.contract_labour import _raise
    py, pm = (on.year - 1, 12) if on.month == 1 else (on.year, on.month - 1)
    qy, qm = (py - 1, 12) if pm == 1 else (py, pm - 1)
    months = ([(py, pm)] if on.day >= CHECK_BY_DAY else []) + [(qy, qm)]
    names_a = dict(db.query(Agency.id, Agency.name).all())
    names_s = dict(db.query(Location.id, Location.name).all())
    for y, m in months:
        done = {(a, s): cert for a, s, cert in db.query(ContractWageCheck.agency_id, ContractWageCheck.location_id,
                                                         ContractWageCheck.certified_at)
                .filter(ContractWageCheck.year == y, ContractWageCheck.month == m)}
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        by = date(ny, nm, CHECK_BY_DAY)
        for (aid, sid) in punched_pairs(db, y, m):
            if (aid, sid) in done and done[(aid, sid)] is not None:
                continue
            state = "is not certified" if (aid, sid) in done else "is not done"
            _raise(db, found, "wage_check_due", _alert_ref(aid, sid, y, m),
                   f"{names_a.get(aid, 'Contractor')} at {names_s.get(sid, 'site')}: the wage check for {_mon(y, m)} "
                   f"{state} (due by {by:%d %b %Y})", site_id=sid, agency_id=aid,
                   link=f"{LINK}?tab=wages&month={y}-{m:02d}&agency={aid}&site={sid}")
