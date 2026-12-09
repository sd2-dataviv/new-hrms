"""Roadmap 36 D: contract labour registers and returns, per site and month, in the site's format pack.

  pack_of / set_pack     the site's pack: its rules (osh / clra) and state choose the default; HR can pick another
  register               one register's rows: contractors, workers, muster, wages, deductions, fines, advances, overtime
  to_xlsx / to_pdf       the file: the pack's headings, the law, where the wages came from, the advisor note
  slips_pdf              wage slips, one page per worker (English or Hindi)
  half_yearly / annual   the returns, prefilled (filed by hand on Shram Suvidha)

Wages come from the month's certified wage check (36 C) when there is one, else from attendance; the file says which.
"""
from __future__ import annotations

import io
import math
import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.agency import Agency
from app.models.attendance import AttendanceLog
from app.models.compliance import DEDUCTION_LABELS, EmployeeLoan, EmployeeStatutory, LoanRecovery, PayDeduction
from app.models.contract_labour import ContractWageCheck, ContractWorker, ContractWorkOrder
from app.models.employee import Employee
from app.models.location import Location
from app.services import register_packs as packs
from app.services.contract_labour import _field, _version, check_version, rules_of, today
from app.services.contract_wages import _bounds, _day_rate, _home, _mon, _r, attendance_rows, month_of

CODES = {"P": "Present", "HD": "Half Day", "L": "Leave", "H": "Holiday", "WO": "Weekly Off", "A": "Absent"}
MONEY = {"wages", "ot_pay", "other", "gross", "deductions", "net", "amount", "wages_payable", "normal_rate", "ot_rate",
         "repaid_total", "balance"}
WAGE_PARTS = {"wages", "overtime", "deductions", "fines", "advances"}
NIL = {"contractors": "No contractor at this site in the month", "workers": "No contract worker at this site in the month",
       "muster": "No contract worker at this site in the month", "wages": "No wages for the month",
       "deductions": "Nil: no deduction of this kind recorded for the month", "fines": "Nil: no fine recorded for the month",
       "advances": "Nil: no advance open in the month", "overtime": "Nil: no overtime worked in the month"}
CTRL = re.compile(r"[\x00-\x1f\x7f]")
SEX = {"male": "Male", "female": "Female", "other": "Other"}
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _q(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["query", field], "type": "value_error", "msg": msg}])


def period(year, month) -> tuple[int, int]:
    """A month from the query: 2020 to this month."""
    try:
        return month_of(year, month)
    except HTTPException as e:
        if isinstance(e.detail, list):
            for d in e.detail:
                d["loc"] = ["query", d["loc"][-1]]
        raise


def half_of(year: int, half: int) -> tuple[date, date]:
    if half not in (1, 2):
        raise _q("half", "Half-year 1 (January to June) or 2 (July to December)")
    first = date(year, 1 if half == 1 else 7, 1)
    if not 2020 <= year or first > today():
        raise _q("year", "A half-year from 2020 that has begun")
    return first, date(year, 6, 30) if half == 1 else date(year, 12, 31)


def year_of(year: int) -> tuple[date, date]:
    if not 2020 <= year <= today().year:
        raise _q("year", "A year from 2020 to this year")
    return date(year, 1, 1), date(year, 12, 31)


def site(db: Session, location_id: int) -> Location:
    loc = db.query(Location).filter(Location.id == location_id).first()          # in the HR's scope
    if loc is None:
        raise HTTPException(404, "Site not found")
    return loc


def agency(db: Session, agency_id: int | None) -> Agency | None:
    if not agency_id:
        return None
    a = db.query(Agency).filter(Agency.id == agency_id).first()
    if a is None:
        raise HTTPException(404, "Contractor not found")
    return a


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", s or "").strip("_")[:40] or "site"


# ─────────────────────────────────────────────────────────────── the pack

def pack_of(loc: Location) -> tuple[str, str]:
    """(the site's pack, the default from its rules and state)."""
    from app.services.india_compliance import state_name
    default = packs.default_key(rules_of(loc), state_name(loc.state)[0])
    return (loc.register_pack if loc.register_pack in packs.PACKS else default), default


def site_pack(loc: Location) -> dict:
    key, default = pack_of(loc)
    return {**packs.summary(key), "default": default, "default_label": packs.PACKS[default]["label"],
            "override": loc.register_pack in packs.PACKS, "version": _version(loc)}


def set_pack(db: Session, loc: Location, v, if_match: str | None) -> Location:
    check_version(loc, if_match, f"Site {loc.name}")
    if v in (None, ""):
        loc.register_pack = None
    elif isinstance(v, str) and v in packs.PACKS:
        loc.register_pack = v
    else:
        raise _field("pack", "Pick a format pack from the list")
    db.commit()
    db.refresh(loc)
    return loc


# ─────────────────────────────────────────────────────────────── who was on the site

def _address(v) -> str:
    if isinstance(v, dict):
        return ", ".join(str(v[k]).strip() for k in ("line", "city", "state", "pin", "country") if v.get(k))
    return str(v or "").strip()


def _as_date(v):
    return v.date() if isinstance(v, datetime) else v


def roster(db: Session, loc: Location, y: int, m: int, agency_id: int | None = None) -> list[dict]:
    """The contract workers at the site in the month: on the site in it, or punched there."""
    first, last = _bounds(y, m)
    q = (db.query(Employee, ContractWorker, ContractWorkOrder)
         .outerjoin(ContractWorker, ContractWorker.employee_id == Employee.id)
         .outerjoin(ContractWorkOrder, ContractWorkOrder.id == ContractWorker.work_order_id)
         .filter(Employee.agency_id.isnot(None)))
    if agency_id:
        q = q.filter(Employee.agency_id == agency_id)
    rows = q.all()
    ids = [e.id for e, _, _ in rows]
    punched = {i for (i,) in db.query(AttendanceLog.employee_id).filter(
        AttendanceLog.employee_id.in_(ids), AttendanceLog.login_time.isnot(None),
        AttendanceLog.date >= first, AttendanceLog.date <= last).distinct()} if ids else set()
    home = _home(db)
    out = []
    for e, w, o in rows:
        if ((o.location_id if o else None) or e.location_id or home) != loc.id:
            continue
        start = _as_date((w.joined_site_on if w and w.joined_site_on else None) or e.join_date)
        end = _as_date((w.left_site_on if w else None) or (None if e.is_active else e.last_working_day))
        on_site = (start is None or start <= last) and (end is None or end >= first) and (e.is_active or end is not None)
        if on_site or e.id in punched:
            out.append({"emp": e, "w": w, "o": o, "start": start, "end": end})
    out.sort(key=lambda r: ((r["emp"].agency.name if r["emp"].agency else "").lower(), (r["emp"].name or "").lower(),
                            r["emp"].id))
    for n, r in enumerate(out, 1):
        r["no"] = n
    return out


def day_codes(db: Session, loc: Location, entries: list[dict], y: int, m: int) -> tuple[dict, dict]:
    """({employee: [code per day]}, {employee: {day: overtime minutes}}): P, HD, L, H, WO, A; blank off the site."""
    from app.models.holiday import Holiday
    from app.models.leave import LeaveRequest
    from app.services.shift_service import ShiftResolver
    first, last = _bounds(y, m)
    ids = [r["emp"].id for r in entries]
    if not ids:
        return {}, {}
    logs = {(g.employee_id, g.date): g for g in db.query(AttendanceLog).filter(
        AttendanceLog.employee_id.in_(ids), AttendanceLog.date >= first, AttendanceLog.date <= last)}
    leave = set()
    for lr in db.query(LeaveRequest).filter(LeaveRequest.employee_id.in_(ids), LeaveRequest.status == "approved",
                                            LeaveRequest.start_date <= last, LeaveRequest.end_date >= first):
        d = max(lr.start_date, first)
        while d <= min(lr.end_date, last):
            leave.add((lr.employee_id, d))
            d += timedelta(days=1)
    holidays = {h.date for h in db.query(Holiday).filter(
        Holiday.date >= first, Holiday.date <= last, or_(Holiday.location_id.is_(None), Holiday.location_id == loc.id))}
    shifts = ShiftResolver(db).prefetch(ids)
    t = today()
    codes, ot = {}, {}
    for r in entries:
        e, row, mins = r["emp"], [], {}
        for d in range(1, last.day + 1):
            day = date(y, m, d)
            g = logs.get((e.id, day))
            if g is not None and g.login_time is not None:
                row.append("HD" if g.is_half_day else "P")
                if g.overtime_minutes:
                    mins[d] = g.overtime_minutes
            elif day > t or (r["start"] and day < r["start"]) or (r["end"] and day > r["end"]):
                row.append("")
            elif (e.id, day) in leave:
                row.append("L")
            elif day in holidays:
                row.append("H")
            elif shifts.is_off(e.id, day):
                row.append("WO")
            else:
                row.append("A")
        codes[e.id], ot[e.id] = row, mins
    return codes, ot


def sheets(db: Session, loc: Location, y: int, m: int, agencies: list[Agency]) -> dict[int, dict]:
    """Each contractor's wage sheet: the certified check when there is one, else priced from attendance."""
    checks = {c.agency_id: c for c in db.query(ContractWageCheck).filter(
        ContractWageCheck.location_id == loc.id, ContractWageCheck.year == y, ContractWageCheck.month == m,
        ContractWageCheck.agency_id.in_([a.id for a in agencies] or [0]))}
    out = {}
    for a in agencies:
        c = checks.get(a.id)
        if c is not None and c.certified_at:
            how = "the contractor's Excel" if c.source == "upload" else "attendance"
            out[a.id] = {"source": "certified", "rows": list(c.rows or []), "paid_on": c.paid_on,
                         "label": f"{a.name}: the certified wage sheet (from {how}), certified by {c.certified_name} "
                                  f"on {c.certified_at:%d %b %Y}"}
        else:
            out[a.id] = {"source": "attendance", "rows": attendance_rows(db, a, loc, y, m), "paid_on": None,
                         "label": f"{a.name}: from attendance (the wage check for {_mon(y, m)} is not certified)"}
    return out


def source_of(db: Session, loc: Location, y: int, m: int, agency_ids: list[int]) -> dict[int, str]:
    """Without pricing anything: "certified" or "attendance" per contractor."""
    done = {aid for (aid,) in db.query(ContractWageCheck.agency_id).filter(
        ContractWageCheck.location_id == loc.id, ContractWageCheck.year == y, ContractWageCheck.month == m,
        ContractWageCheck.certified_at.isnot(None), ContractWageCheck.agency_id.in_(agency_ids or [0]))}
    return {aid: "certified" if aid in done else "attendance" for aid in agency_ids}


# ─────────────────────────────────────────────────────────────── one register

class _Month:
    """What the registers of one site and month share; the wage sheets are priced only when a register needs them."""

    def __init__(self, db: Session, loc: Location, y: int, m: int, a: Agency | None = None):
        from app.services.org_scope import entity_of_location
        self.db, self.loc, self.y, self.m, self.agency = db, loc, y, m, a
        self.first, self.last = _bounds(y, m)
        self.entries = roster(db, loc, y, m, a.id if a else None)
        self.by_emp = {r["emp"].id: r for r in self.entries}
        self.entity = entity_of_location(db, loc)
        self._sheets = self._codes = None
        ids = list(self.by_emp)
        self.stat = {s.employee_id: s for s in db.query(EmployeeStatutory).filter(
            EmployeeStatutory.employee_id.in_(ids))} if ids else {}

    @property
    def agencies(self) -> list[Agency]:
        seen = {}
        for r in self.entries:
            if r["emp"].agency is not None:
                seen.setdefault(r["emp"].agency.id, r["emp"].agency)
        if self.agency is not None:
            seen.setdefault(self.agency.id, self.agency)
        return sorted(seen.values(), key=lambda a: a.name.lower())

    @property
    def sheets(self) -> dict[int, dict]:
        if self._sheets is None:
            self._sheets = sheets(self.db, self.loc, self.y, self.m, self.agencies)
        return self._sheets

    def sheet_row(self, emp_id: int) -> tuple[dict | None, dict | None]:
        for s in self.sheets.values():
            for row in s["rows"]:
                if row.get("employee_id") == emp_id:
                    return row, s
        return None, None

    @property
    def codes(self) -> tuple[dict, dict]:
        if self._codes is None:
            self._codes = day_codes(self.db, self.loc, self.entries, self.y, self.m)
        return self._codes

    def person(self, emp_id: int) -> dict:
        r = self.by_emp.get(emp_id)
        if r is None:
            e = self.db.get(Employee, emp_id)
            if e is None:                         # removed since the sheet was certified
                return {"code": "", "name": "", "contractor": "", "relative": "", "work": "", "reg_no": ""}
            w = self.db.query(ContractWorker).filter(ContractWorker.employee_id == emp_id).first()
            r = {"emp": e, "w": w, "o": w.work_order if w else None, "start": None, "end": None, "no": None}
        e, w, o = r["emp"], r["w"], r["o"]
        st = self.stat.get(emp_id)
        sex = SEX.get((e.gender or "").lower(), "")
        age = None
        if e.date_of_birth:
            b = e.date_of_birth
            age = self.last.year - b.year - ((self.last.month, self.last.day) < (b.month, b.day))
        rel = (w.relative_name if w else None) or ""
        return {"code": e.employee_code or "", "name": e.name or "", "contractor": e.agency.name if e.agency else "",
                "relative": f"{rel} ({w.relation})" if rel and w and w.relation else rel, "sex": sex,
                "age_sex": " / ".join(x for x in (str(age) if age is not None else "", sex[:1]) if x),
                "dob": e.date_of_birth, "grade": (e.skill_grade or "").replace("_", " ").title(),
                "work": (w.nature_of_work if w and w.nature_of_work else None) or (o.nature_of_work if o else None)
                        or e.designation or "",
                "joined": r["start"], "left": r["end"] or "", "card_no": (w.card_no if w else None) or "",
                "aadhaar": f"XXXX XXXX {w.aadhaar_last4}" if w and w.aadhaar_last4 else "",
                "permanent_address": _address(w.permanent_address if w and w.permanent_address else e.address),
                "local_address": _address(e.address), "uan": (st.uan if st else None) or "",
                "esic": (st.esic_ip if st else None) or "", "reg_no": r["no"] or "", "sign": "", "initials": "",
                "remarks": ""}

    def sources(self) -> list[str]:
        return [s["label"] for s in self.sheets.values()]


def _rate_text(rate, basis, words: dict | None = None) -> str:
    if not rate:
        return ""
    per = (words or {"daily": "day", "hourly": "hour", "monthly": "month"}).get(basis or "", "")
    return f"{float(rate):,.2f}{' / ' + per if per else ''}"


def _contractors(mo: _Month) -> list[dict]:
    q = (mo.db.query(ContractWorkOrder).filter(
        ContractWorkOrder.location_id == mo.loc.id, ContractWorkOrder.starts_on <= mo.last,
        or_(ContractWorkOrder.ends_on.is_(None), ContractWorkOrder.ends_on >= mo.first)))
    if mo.agency:
        q = q.filter(ContractWorkOrder.agency_id == mo.agency.id)
    count = Counter(r["emp"].agency_id for r in mo.entries)
    rows, seen = [], set()

    def who(a: Agency) -> str:
        bits = [x for x in (a.contact_person, a.phone, a.email) if x]
        return f"{a.name}{' (' + ', '.join(bits) + ')' if bits else ''}"

    def licence(a: Agency) -> str:
        if not a.licence_no:
            return ""
        return f"{a.licence_no}{', valid to ' + a.licence_expiry.strftime('%d %b %Y') if a.licence_expiry else ''}"

    def codes(a: Agency) -> str:
        return " / ".join(x for x in (a.pf_code, a.esic_code) if x)

    for o in sorted(q.all(), key=lambda o: (o.agency.name.lower(), o.number)):
        a = o.agency
        seen.add(a.id)
        rows.append({"contractor": who(a), "licence": licence(a), "codes": codes(a), "order_no": o.number,
                     "work": o.nature_of_work, "location": mo.loc.name, "from": o.starts_on, "to": o.ends_on or "Open",
                     "max_workers": o.max_workers or a.licence_max_workers or "", "workers": count.get(a.id, 0)})
    for a in mo.agencies:
        if a.id not in seen:
            rows.append({"contractor": who(a), "licence": licence(a), "codes": codes(a),
                         "order_no": "No work order at this site", "work": a.licence_work or "", "location": mo.loc.name,
                         "from": "", "to": "", "max_workers": a.licence_max_workers or "", "workers": count.get(a.id, 0)})
    return rows


def _workers(mo: _Month) -> list[dict]:
    from app.models.exit import ExitCase
    ids = [r["emp"].id for r in mo.entries if r["end"]]
    why = {}
    if ids:
        for x in mo.db.query(ExitCase).filter(ExitCase.employee_id.in_(ids)).order_by(ExitCase.id):
            why[x.employee_id] = (x.kind or "").replace("_", " ").capitalize()
    out = []
    for r in mo.entries:
        p = mo.person(r["emp"].id)
        p["left_reason"] = why.get(r["emp"].id, "") if r["end"] else ""
        out.append(p)
    return out


def _muster(mo: _Month) -> list[dict]:
    codes, ot = mo.codes
    out = []
    for r in mo.entries:
        eid = r["emp"].id
        row, c = mo.person(eid), codes.get(eid, [])
        row.update({f"d{d}": v for d, v in enumerate(c, 1)})
        row["present"] = c.count("P") + c.count("HD") * 0.5
        row["leave"] = c.count("L")
        row["ot_hours"] = _r(sum(ot.get(eid, {}).values()) / 60)
        out.append(row)
    return out


def _wages(mo: _Month) -> list[dict]:
    codes = mo.codes[0]
    out = []
    for a in mo.agencies:
        s = mo.sheets.get(a.id)
        for w in (s["rows"] if s else []):
            eid = w.get("employee_id")
            row = mo.person(eid) if eid else {}
            row["code"], row["name"] = row.get("code") or w.get("code") or "", row.get("name") or w.get("name") or ""
            row["contractor"] = row.get("contractor") or a.name
            wages, ot_pay, ded = _r(w.get("wages")), _r(w.get("ot_pay")), _r(w.get("deductions"))
            net = _r(w["net"]) if w.get("net") is not None else _r(wages + ot_pay - ded)
            row.update({"days": w.get("days") or 0, "units": "", "rate": _rate_text(w.get("rate"), w.get("basis")),
                        "wages": wages, "ot_hours": _r(w.get("ot_hours")), "ot_pay": ot_pay, "other": 0.0,
                        "gross": _r(wages + ot_pay), "deductions": ded, "net": net, "paid_on": s["paid_on"] or ""})
            row.update({f"d{d}": v for d, v in enumerate(codes.get(eid, []), 1)})
            out.append(row)
    return out


def _totals(rows: list[dict], keys: list[str]) -> dict:
    t = {"name": "Total", "sl": ""}
    for k in keys:
        if k in MONEY or k in ("days", "ot_hours", "present", "leave"):
            t[k] = _r(sum(float(r.get(k) or 0) for r in rows if isinstance(r.get(k), (int, float))))
    return t


def _paid(mo: _Month, eid: int):
    _, s = mo.sheet_row(eid)
    return (s["paid_on"] if s and s["paid_on"] else "")


def _deductions(mo: _Month, kinds: list[str]) -> list[dict]:
    ids = list(mo.by_emp)
    if not ids:
        return []
    found = (mo.db.query(PayDeduction).filter(PayDeduction.employee_id.in_(ids), PayDeduction.year == mo.y,
                                              PayDeduction.month == mo.m, PayDeduction.kind.in_(kinds))
             .order_by(PayDeduction.employee_id, PayDeduction.id).all())
    out = []
    for d in sorted(found, key=lambda d: mo.by_emp[d.employee_id]["no"]):
        row = mo.person(d.employee_id)
        w, _ = mo.sheet_row(d.employee_id)
        label = DEDUCTION_LABELS.get(d.kind, d.kind)
        row.update({"nature": label, "particulars": d.note or label, "act": d.note or label, "happened": "",
                    "cause": "", "witness": "", "amount": _r(d.amount), "instalments": 1,
                    "wage_period": _mon(mo.y, mo.m),
                    "wages_payable": _r(_r(w.get("wages")) + _r(w.get("ot_pay"))) if w else "",
                    "recovered": _paid(mo, d.employee_id), "realised": _paid(mo, d.employee_id)})
        out.append(row)
    return out


def _advances(mo: _Month, kinds: list[str], clra: bool) -> list[dict]:
    ids = list(mo.by_emp)
    if not ids:
        return []
    loans = (mo.db.query(EmployeeLoan).filter(EmployeeLoan.employee_id.in_(ids), EmployeeLoan.kind.in_(kinds),
                                              EmployeeLoan.status != "cancelled",
                                              EmployeeLoan.created_at < mo.last + timedelta(days=1)).all())
    rec = defaultdict(list)
    if loans:
        for x in mo.db.query(LoanRecovery).filter(LoanRecovery.loan_id.in_([ln.id for ln in loans])):
            rec[x.loan_id].append(x)
    out = []
    for ln in sorted(loans, key=lambda ln: (mo.by_emp[ln.employee_id]["no"], ln.id)):
        upto = [x for x in rec[ln.id] if (x.year, x.month) <= (mo.y, mo.m)]
        now = [x for x in upto if (x.year, x.month) == (mo.y, mo.m)]
        given = ln.created_at.date()
        paid = _r(sum(x.amount for x in upto))
        balance = _r(ln.amount - paid)
        if ln.status != "active" and not now and given < mo.first:
            continue                          # settled before this month
        if balance <= 0 and not now and given < mo.first:
            continue
        row = mo.person(ln.employee_id)
        w, _ = mo.sheet_row(ln.employee_id)
        repaid = _r(sum(x.amount for x in now))
        last = max(upto, key=lambda x: (x.year, x.month)) if upto and balance <= 0.004 else None
        row.update({"kind": ln.kind.capitalize(), "advance": f"{given:%d %b %Y}: {ln.amount:,.2f}",
                    "purpose": ln.reason or "", "instalments": math.ceil(ln.amount / ln.instalment) if ln.instalment else "",
                    "repaid": (f"{_mon(mo.y, mo.m)}: {repaid:,.2f}" if repaid else "") if clra else repaid,
                    "repaid_total": paid, "balance": max(balance, 0.0),
                    "last_repaid": _mon(last.year, last.month) if last else "", "wage_period": _mon(mo.y, mo.m),
                    "wages_payable": _r(_r(w.get("wages")) + _r(w.get("ot_pay"))) if w else ""})
        out.append(row)
    return out


def _overtime(mo: _Month) -> list[dict]:
    ot = mo.codes[1]
    out = []
    for r in mo.entries:
        eid = r["emp"].id
        mins = ot.get(eid, {})
        w, s = mo.sheet_row(eid)
        hours = _r(w.get("ot_hours")) if w and w.get("ot_hours") else _r(sum(mins.values()) / 60)
        if not hours and not (w and w.get("ot_pay")):
            continue
        rate, basis = (w.get("rate"), w.get("basis")) if w and w.get("rate") else (
            r["emp"].pay_rate if (r["emp"].pay_basis or "monthly") != "monthly" else r["emp"].monthly_salary,
            r["emp"].pay_basis or "monthly")
        day = _day_rate(rate, basis)
        hourly = _r(day / 8) if day else ""
        row = mo.person(eid)
        row.update({"ot_dates": ", ".join(f"{d:02d}" for d in sorted(mins)), "ot_hours": hours, "normal_rate": hourly,
                    "ot_rate": _r(hourly * 2) if hourly != "" else "", "ot_pay": _r(w.get("ot_pay")) if w else "",
                    "paid_on": (s["paid_on"] or "") if s else ""})
        out.append(row)
    return out


def register(db: Session, loc: Location, part: str, y: int, m: int, a: Agency | None = None,
             key: str | None = None) -> dict:
    """{title, lines, heads, keys, rows, totals, part}: one register in the site's pack (or `key`)."""
    key = key or pack_of(loc)[0]
    pack = packs.PACKS[key]
    spec = pack["registers"][part]
    mo = _Month(db, loc, y, m, a)
    clra = pack["rules"] == "clra"
    if part == "contractors":
        rows = _contractors(mo)
    elif part == "workers":
        rows = _workers(mo)
    elif part == "muster":
        rows = _muster(mo)
    elif part == "wages":
        rows = _wages(mo)
    elif part in ("deductions", "fines"):
        rows = _deductions(mo, spec["kinds"])
    elif part == "advances":
        rows = _advances(mo, spec["kinds"], clra)
    else:
        rows = _overtime(mo)
    for n, r in enumerate(rows, 1):
        r["sl"] = n
    cols = packs.columns(pack, part, mo.last.day)
    keys = [k for k, _ in cols]
    lines = _lines(mo, pack, part)
    if part in WAGE_PARTS and mo._sheets is not None:
        lines += [f"Wages: {x}" for x in mo.sources()]
    if part in ("muster",) or (part == "wages" and any(k.startswith("d") and k[1:].isdigit() for k in keys)):
        lines.append("Codes: " + " · ".join(f"{k} {v}" for k, v in CODES.items()))
    return {"part": part, "pack": key, "title": _title(pack, part), "lines": lines, "heads": [h for _, h in cols],
            "keys": keys, "rows": rows, "totals": _totals(rows, keys) if part == "wages" and rows else None,
            "nil": NIL[part], "advisor": pack["advisor"],
            "name": f"{part}_{_slug(loc.name)}_{y}-{m:02d}"}


def _title(pack: dict, part: str) -> str:
    r = pack["registers"][part]
    return f"{r['title']}{' (' + r['form'] + ')' if r.get('form') else ''}"


def _lines(mo: _Month, pack: dict, part: str) -> list[str]:
    ent, loc = mo.entity, mo.loc
    pe = (ent.legal_name or ent.name) if ent else ""
    out = [packs.reference(pack, part),
           f"Principal employer: {pe or '-'} · Site: {loc.name}"
           f"{' · Registration no. ' + loc.pe_registration_no if loc.pe_registration_no else ''}"]
    if mo.agency is not None:
        out.append(f"Contractor: {mo.agency.name}{' · Licence no. ' + mo.agency.licence_no if mo.agency.licence_no else ''}")
    out.append(f"Month: {mo.first:%B %Y} · Format pack: {pack['label']}")
    return out


# ─────────────────────────────────────────────────────────────── Excel and PDF

def safe_text(v):
    """Text for a cell: no control characters (a tab or line break becomes a space)."""
    if not isinstance(v, str):
        return v
    return CTRL.sub(lambda x: " " if x.group() in "\t\r\n" else "", v)


def _formula_like(s) -> bool:
    if not isinstance(s, str) or s[:1] not in ("=", "+", "-", "@"):
        return False
    try:
        float(s)
        return False
    except ValueError:
        return True


def _write(ws, row: int, col: int, v):
    """A cell that stays data: text starting with = + - @ is kept as text and marked so Excel won't run it on edit."""
    from app.services.excel import _put
    v = safe_text(v)
    cell = _put(ws, row, col, v)
    if _formula_like(v):
        cell.data_type = "s"
        cell.quotePrefix = True
    return cell


def _cell(k: str, v):
    if isinstance(v, date):
        return v.strftime("%d %b %Y")
    if v is None:
        return ""
    return v


def _text(k: str, v) -> str:
    v = _cell(k, v)
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, (int, float)):
        if k in MONEY:
            return f"{v:,.2f}"
        return f"{v:g}"
    return str(v)


def to_xlsx(doc: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    from app.services.excel import HEADER_FILL
    wb = Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\[\]:*?/\\]", "", doc["title"])[:31] or "Register"
    r = 1
    _write(ws, r, 1, (doc["title"])).font = Font(bold=True, size=13)
    for line in doc["lines"]:
        r += 1
        _write(ws, r, 1, (line)).font = Font(size=9, color="333333")
    r += 1
    _write(ws, r, 1, (doc["advisor"])).font = Font(italic=True, bold=True, color="B45309")
    r += 2
    head = r
    for c, h in enumerate(doc["heads"], 1):
        cell = _write(ws, r, c, (h))
        cell.font, cell.fill = Font(bold=True), HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    rows = doc["rows"] or [{"sl": "", doc["keys"][1] if len(doc["keys"]) > 1 else "sl": doc["nil"]}]
    for row in rows + ([doc["totals"]] if doc.get("totals") else []):
        r += 1
        for c, k in enumerate(doc["keys"], 1):
            v = _cell(k, row.get(k, ""))
            cell = _write(ws, r, c, (v))
            if isinstance(v, float) and k in MONEY:
                cell.number_format = "#,##0.00"
            if row is doc.get("totals"):
                cell.font = Font(bold=True)
    for c, k in enumerate(doc["keys"], 1):
        if k.startswith("d") and k[1:].isdigit():
            width = 4.5
        else:
            width = min(max(len(str(doc["heads"][c - 1])) // 2 + 4, 10), 40)
        ws.column_dimensions[get_column_letter(c)].width = width
    ws.freeze_panes = ws.cell(row=head + 1, column=3)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _register_pdf_class():
    from fpdf import FPDF

    class RegisterPDF(FPDF):
        advisor = ""

        def footer(self):
            self.set_y(-9)
            self.set_font("vera", "", 6.5)
            self.cell(0, 4, f"{self.advisor}   Page {self.page_no()}/{{nb}}", align="C")

    return RegisterPDF


def _new_pdf(advisor: str, orientation: str = "L"):
    from app.services.payslip_pdf import FONT_DIR, _vera
    pdf = _register_pdf_class()(orientation=orientation, format="A4")
    regular, bold = _vera()
    pdf.add_font("vera", "", regular)
    pdf.add_font("vera", "B", bold)
    pdf.add_font("deva", "", os.path.join(FONT_DIR, "NotoSansDevanagari-Regular.ttf"))
    pdf.add_font("deva", "B", os.path.join(FONT_DIR, "NotoSansDevanagari-Bold.ttf"))
    pdf.set_fallback_fonts(["deva"], exact_match=False)            # names typed in Hindi
    pdf.advisor = advisor
    pdf.alias_nb_pages()
    pdf.set_margins(8, 8, 8)
    pdf.set_auto_page_break(True, margin=12)
    pdf.add_page()
    return pdf


def _head_lines(pdf, doc: dict) -> None:
    pdf.set_font("vera", "B", 12)
    pdf.multi_cell(0, 6, doc["title"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("vera", "", 7.5)
    for line in doc["lines"]:
        pdf.multi_cell(0, 4, line, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("vera", "B", 7.5)
    pdf.set_text_color(180, 83, 9)
    pdf.multi_cell(0, 4.5, doc["advisor"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)
    pdf.ln(1.5)


WIDE = {"name": 3.2, "contractor": 3, "permanent_address": 4, "local_address": 3.5, "work": 2.6, "act": 3,
        "particulars": 3, "purpose": 2.6, "advance": 2.4, "ot_dates": 3, "sl": 0.9}


def to_pdf(doc: dict) -> bytes:
    from fpdf.fonts import FontFace
    pdf = _new_pdf(doc["advisor"])
    _head_lines(pdf, doc)
    n = len(doc["keys"])
    size = 5.2 if n > 30 else 6.2 if n > 14 else 7.2
    widths = [0.75 if k.startswith("d") and k[1:].isdigit() else WIDE.get(k, 1.8) for k in doc["keys"]]
    pdf.set_font("vera", "", size)
    rows = doc["rows"] or [{doc["keys"][1] if n > 1 else "sl": doc["nil"]}]
    with pdf.table(col_widths=widths, text_align="LEFT", line_height=size * 0.55, padding=0.6, width=pdf.epw,
                   headings_style=FontFace(emphasis="BOLD", fill_color=(232, 238, 252)), repeat_headings=1) as t:
        hr = t.row()
        for h in doc["heads"]:
            hr.cell(h)
        for row in rows + ([doc["totals"]] if doc.get("totals") else []):
            tr = t.row()
            for k in doc["keys"]:
                tr.cell(_text(k, row.get(k, "")))
    return bytes(pdf.output())


# ─────────────────────────────────────────────────────────────── wage slips

SLIP = {
    "en": {"title": "Wage Slip", "contractor": "Name and address of the contractor",
           "establishment": "Name and address of the establishment", "work": "Nature and location of work",
           "worker": "Name of the workman", "relative": "Father's / husband's name", "code": "Worker code",
           "period": "For the month of", "days": "No. of days worked", "units": "Units worked (piece rate)",
           "rate": "Rate of daily wages / piece rate", "wages": "Basic wages and dearness allowance",
           "ot": "Overtime wages", "gross": "Gross wages payable", "deductions": "Deductions, if any",
           "net": "Net amount of wages paid", "paid_on": "Paid on", "source": "Wages from",
           "certified": "the certified wage sheet", "attendance": "attendance (not certified)",
           "sign": "Signature of the contractor or his representative", "hours": "h",
           "per": {"daily": "day", "hourly": "hour", "monthly": "month"}},
    "hi": {"title": "मज़दूरी पर्ची", "contractor": "ठेकेदार का नाम और पता", "establishment": "प्रतिष्ठान का नाम और पता",
           "work": "काम का प्रकार और स्थान", "worker": "कर्मकार का नाम", "relative": "पिता / पति का नाम",
           "code": "कर्मचारी कोड", "period": "महीना", "days": "काम के दिन", "units": "पीस रेट पर काम की इकाइयाँ",
           "rate": "दैनिक मज़दूरी / पीस रेट", "wages": "मूल मज़दूरी और महँगाई भत्ता", "ot": "ओवरटाइम मज़दूरी",
           "gross": "कुल देय मज़दूरी", "deductions": "कटौती, यदि कोई हो", "net": "भुगतान की गई शुद्ध मज़दूरी",
           "paid_on": "भुगतान की तारीख", "source": "मज़दूरी का आधार", "certified": "प्रमाणित मज़दूरी शीट",
           "attendance": "उपस्थिति (प्रमाणित नहीं)", "sign": "ठेकेदार या उसके प्रतिनिधि के हस्ताक्षर", "hours": "घंटे",
           "per": {"daily": "दिन", "hourly": "घंटा", "monthly": "माह"}},
}
ADVISOR_HI = "सलाहकार से पुष्टि करें: यह प्रारूप राजपत्र से नहीं मिलाया गया है।"


def slips_pdf(db: Session, loc: Location, y: int, m: int, a: Agency | None = None, employee_id: int | None = None,
              lang: str = "en") -> tuple[bytes, int]:
    """(the PDF, slips in it): one A5 page per worker with wages in the month."""
    from app.services.contract_labour import _pdf
    from app.services.payslip_pdf import FONT_DIR
    lang = lang if lang in packs.SLIP_LANGS else "en"
    T = SLIP[lang]
    key = pack_of(loc)[0]
    pack = packs.PACKS[key]
    mo = _Month(db, loc, y, m, a)
    rows = []
    for ag in mo.agencies:
        s = mo.sheets.get(ag.id)
        for w in (s["rows"] if s else []):
            if employee_id is None or w.get("employee_id") == employee_id:
                rows.append((ag, s, w))
    if not rows:
        who = (db.get(Employee, employee_id).name if employee_id and db.get(Employee, employee_id) else None)
        raise HTTPException(409, f"No wages for {who or 'any worker'} at {loc.name} in {_mon(y, m)}: no slip to make")
    pdf, fam = _pdf(lang, (148, 210))
    if fam == "vera":
        pdf.add_font("deva", "", os.path.join(FONT_DIR, "NotoSansDevanagari-Regular.ttf"))
        pdf.set_fallback_fonts(["deva"], exact_match=False)
    pdf.set_margins(10, 10, 10)
    ent = mo.entity
    pe = (ent.legal_name or ent.name) if ent else "-"
    form = pack["registers"]["slip"].get("form")
    for i, (ag, s, w) in enumerate(rows):
        if i:
            pdf.add_page()
        pdf.set_xy(10, 10)
        eid = w.get("employee_id")
        p = mo.person(eid) if eid else {"relative": "", "work": ""}
        p["name"], p["code"] = p.get("name") or w.get("name") or "", p.get("code") or w.get("code") or ""
        wages, ot_pay, ded = _r(w.get("wages")), _r(w.get("ot_pay")), _r(w.get("deductions"))
        net = _r(w["net"]) if w.get("net") is not None else _r(wages + ot_pay - ded)
        pdf.set_font(fam, "B", 13)
        pdf.cell(0, 7, f"{T['title']}{' (' + form + ')' if form else ''}", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("vera", "", 6.5)
        pdf.multi_cell(0, 3.5, packs.reference(pack, "slip"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
        money = lambda x: f"INR {x:,.2f}"                     # noqa: E731
        lines = [(T["contractor"], f"{ag.name}{' · ' + ag.licence_no if ag.licence_no else ''}"),
                 (T["establishment"], f"{pe} · {loc.name}"), (T["work"], f"{p['work'] or '-'} · {loc.name}"),
                 (T["worker"], p["name"]), (T["relative"], p["relative"]), (T["code"], p["code"]),
                 (T["period"], f"{mo.first:%B %Y}"), (T["days"], f"{float(w.get('days') or 0):g}"),
                 (T["units"], "-"), (T["rate"], _rate_text(w.get("rate"), w.get("basis"), T["per"]) or "-"),
                 (T["wages"], money(wages)),
                 (T["ot"], f"{money(ot_pay)} ({_r(w.get('ot_hours')):g} {T['hours']})"),
                 (T["gross"], money(_r(wages + ot_pay))), (T["deductions"], money(ded)), (T["net"], money(net)),
                 (T["paid_on"], s["paid_on"].strftime("%d %b %Y") if s["paid_on"] else "-"),
                 (T["source"], T[s["source"]])]
        for label, value in lines:
            pdf.set_x(10)
            pdf.set_font(fam, "", 8)
            pdf.cell(58, 6.4, label)
            pdf.set_font(fam, "B", 9)
            pdf.cell(70, 6.4, (value or "-")[:60], new_x="LMARGIN", new_y="NEXT")
        pdf.set_xy(70, 182)
        pdf.set_font(fam, "", 7)
        pdf.cell(68, 4, T["sign"], border="T", align="C")
        pdf.set_xy(10, 192)
        pdf.set_font(fam, "B", 6.5)
        pdf.set_text_color(180, 83, 9)
        pdf.multi_cell(128, 3.5, ADVISOR_HI if lang == "hi" else packs.ADVISOR, new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)
    return bytes(pdf.output()), len(rows)


# ─────────────────────────────────────────────────────────────── the returns

def _site_logs(db: Session, loc: Location, first: date, last: date, agency_id: int | None = None,
               contract_only: bool = True) -> list[tuple]:
    """[(employee, agency, day, overtime minutes, gender)] for punches at the site."""
    home = _home(db)
    site = func.coalesce(ContractWorkOrder.location_id, Employee.location_id, home) if home else \
        func.coalesce(ContractWorkOrder.location_id, Employee.location_id)
    q = (db.query(AttendanceLog.employee_id, Employee.agency_id, AttendanceLog.date, AttendanceLog.overtime_minutes,
                  Employee.gender)
         .join(Employee, Employee.id == AttendanceLog.employee_id)
         .outerjoin(ContractWorker, ContractWorker.employee_id == Employee.id)
         .outerjoin(ContractWorkOrder, ContractWorkOrder.id == ContractWorker.work_order_id)
         .filter(AttendanceLog.login_time.isnot(None), AttendanceLog.date >= first, AttendanceLog.date <= last,
                 site == loc.id))
    if contract_only:
        q = q.filter(Employee.agency_id.isnot(None))
    if agency_id:
        q = q.filter(Employee.agency_id == agency_id)
    return q.all()


def _peak(logs: list[tuple]) -> tuple[int, int, int, int]:
    """(most on any day, most men, most women, most others)."""
    per = defaultdict(Counter)
    for eid, _, day, _, g in logs:
        per[day][(g or "").lower() if (g or "").lower() in ("male", "female") else "other"] += 1
    if not per:
        return 0, 0, 0, 0
    return (max(sum(c.values()) for c in per.values()), max(c["male"] for c in per.values()),
            max(c["female"] for c in per.values()), max(c["other"] for c in per.values()))


def _orders_span(db: Session, loc: Location, first: date, last: date, agency_id: int | None) -> str:
    q = db.query(ContractWorkOrder).filter(ContractWorkOrder.location_id == loc.id, ContractWorkOrder.starts_on <= last,
                                           or_(ContractWorkOrder.ends_on.is_(None), ContractWorkOrder.ends_on >= first))
    if agency_id:
        q = q.filter(ContractWorkOrder.agency_id == agency_id)
    orders = q.all()
    if not orders:
        return "No work order at this site"
    start = min(o.starts_on for o in orders)
    end = None if any(o.ends_on is None for o in orders) else max(o.ends_on for o in orders)
    return f"{start:%d %b %Y} to {end:%d %b %Y}" if end else f"{start:%d %b %Y} (open)"


def _shift_text(db: Session, a: Agency) -> tuple[str, str]:
    from app.services.shift_service import default_shift
    sh = a.default_shift or default_shift(db)
    if sh is None:
        return packs.FILL, packs.FILL
    start = sh.start_time.hour * 60 + sh.start_time.minute
    end = sh.end_time.hour * 60 + sh.end_time.minute
    spread = (end - start) % (24 * 60) or 24 * 60
    offs = ", ".join(DAYS[d] for d in sorted(sh.weekly_offs or []) if 0 <= d <= 6) or "None"
    return f"{sh.start_time:%H:%M} to {sh.end_time:%H:%M} (spread over {spread / 60:g} h)", offs


def _who_where(db: Session, loc: Location):
    from app.services.org_scope import entity_of_location
    ent = entity_of_location(db, loc)
    pe = (ent.legal_name or ent.name) if ent else "-"
    pe_full = f"{pe}{', ' + ent.address if ent and ent.address else ''}"
    est = f"{loc.name}{', ' + loc.state if loc.state else ''}"
    return pe, pe_full, est


def half_yearly(db: Session, loc: Location, a: Agency, year: int, half: int, key: str | None = None) -> dict:
    first, last = half_of(year, half)
    key = key or pack_of(loc)[0]
    pack = packs.PACKS[key]
    spec = pack["registers"]["half_yearly"]
    t = today()
    logs = _site_logs(db, loc, first, last, a.id)
    every = _site_logs(db, loc, first, last, contract_only=False)
    peak, men, women, other = _peak(logs)
    hours, offs = _shift_text(db, a)
    months, gross, ded = [], 0.0, 0.0
    m = first.month
    while m <= last.month and date(year, m, 1) <= t:
        s = sheets(db, loc, year, m, [a])[a.id]
        g = sum(_r(r.get("wages")) + _r(r.get("ot_pay")) for r in s["rows"])
        d = sum(_r(r.get("deductions")) for r in s["rows"])
        n = sum(_r(r["net"]) if r.get("net") is not None else _r(r.get("wages")) + _r(r.get("ot_pay")) - _r(r.get("deductions"))
                for r in s["rows"])
        days_m = sum(1 for x in logs if x[2].month == m)
        months.append({"month": _mon(year, m), "source": "Certified" if s["source"] == "certified" else "From attendance",
                       "workers": len(s["rows"]), "mandays": days_m, "gross": _r(g), "deductions": _r(d), "net": _r(n)})
        gross, ded = gross + g, ded + d
        m += 1
    pe, pe_full, est = _who_where(db, loc)
    bits = [x for x in (a.contact_person, a.phone, a.email) if x]
    values = {"contractor": f"{a.name}{' (' + ', '.join(bits) + ')' if bits else ''}", "establishment": est,
              "principal": pe_full,
              "licence": f"{a.licence_no or '-'}{', valid to ' + a.licence_expiry.strftime('%d %b %Y') if a.licence_expiry else ''}",
              "period": _orders_span(db, loc, first, last, a.id),
              "days_pe": len({x[2] for x in every}), "days_contractor": len({x[2] for x in logs}),
              "max_total": peak, "max_men": men, "max_women": women, "max_other": other, "hours": hours,
              "weekly_off": offs, "weekly_off_paid": packs.FILL, "ot_hours": _r(sum((x[3] or 0) for x in logs) / 60),
              "mandays": len({(x[0], x[2]) for x in logs}), "wages": _r(gross), "deductions": _r(ded)}
    for k in ("canteen", "rest_rooms", "drinking_water", "creche", "first_aid"):
        values[k] = packs.FILL
    lines = [packs.reference(pack, "half_yearly"),
             f"Half-year: {first:%d %b %Y} to {last:%d %b %Y} · Format pack: {pack['label']}",
             "Prefilled from HRMS: check it, fill the blanks and file it by hand on the Shram Suvidha portal."]
    if last > t:
        lines.append(f"The half-year is not over: figures up to {t:%d %b %Y}.")
    return {"part": "half_yearly", "pack": key, "title": _title(pack, "half_yearly"), "lines": lines,
            "items": [(k, label, values.get(k, "")) for k, label in spec["items"]],
            "heads": [h for _, h in spec["columns"]], "keys": [k for k, _ in spec["columns"]], "rows": months,
            "totals": None, "nil": "No month in the half-year yet", "advisor": pack["advisor"],
            "name": f"half_yearly_{_slug(a.name)}_{_slug(loc.name)}_{year}-H{half}"}


def annual(db: Session, loc: Location, year: int, key: str | None = None) -> dict:
    first, last = year_of(year)
    key = key or pack_of(loc)[0]
    pack = packs.PACKS[key]
    spec = pack["registers"]["annual"]
    logs = _site_logs(db, loc, first, last)
    by = defaultdict(list)
    for x in logs:
        by[x[1]].append(x)
    agencies = {a.id: a for a in db.query(Agency).filter(Agency.id.in_(list(by) or [0]))}
    rows = []
    for aid in sorted(by, key=lambda i: agencies[i].name.lower() if i in agencies else ""):
        a = agencies.get(aid)
        if a is None:
            continue
        lg = by[aid]
        rows.append({"contractor": a.name, "licence": a.licence_no or "", "period": _orders_span(db, loc, first, last, aid),
                     "max_total": _peak(lg)[0], "days": len({x[2] for x in lg}), "mandays": len({(x[0], x[2]) for x in lg})})
    for n, r in enumerate(rows, 1):
        r["sl"] = n
    pe, pe_full, est = _who_where(db, loc)
    values = {"principal": pe_full, "establishment": est, "registration": loc.pe_registration_no or packs.FILL,
              "manager": packs.FILL, "contractors": len(rows), "days": len({x[2] for x in logs}),
              "max_total": _peak(logs)[0], "mandays": len({(x[0], x[2]) for x in logs})}
    t = today()
    lines = [packs.reference(pack, "annual"), f"Year: {year} · Format pack: {pack['label']}",
             "Prefilled from HRMS: check it, fill the blanks and file it by hand on the Shram Suvidha portal."]
    if last > t:
        lines.append(f"The year is not over: figures up to {t:%d %b %Y}.")
    return {"part": "annual", "pack": key, "title": _title(pack, "annual"), "lines": lines,
            "items": [(k, label, values.get(k, "")) for k, label in spec["items"]],
            "heads": [h for _, h in spec["columns"]], "keys": [k for k, _ in spec["columns"]], "rows": rows,
            "totals": None, "nil": "No contract labour at this site in the year", "advisor": pack["advisor"],
            "name": f"annual_{_slug(loc.name)}_{year}"}


def return_xlsx(doc: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    from app.services.excel import HEADER_FILL
    wb = Workbook()
    ws = wb.active
    ws.title = "Return"
    r = 1
    _write(ws, r, 1, (doc["title"])).font = Font(bold=True, size=13)
    for line in doc["lines"]:
        r += 1
        _write(ws, r, 1, (line)).font = Font(size=9, color="333333")
    r += 1
    _write(ws, r, 1, (doc["advisor"])).font = Font(italic=True, bold=True, color="B45309")
    r += 2
    for c, h in enumerate(("No.", "Item", "Value"), 1):
        cell = _write(ws, r, c, h)
        cell.font, cell.fill = Font(bold=True), HEADER_FILL
    for n, (k, label, v) in enumerate(doc["items"], 1):
        r += 1
        _write(ws, r, 1, n)
        _write(ws, r, 2, (label))
        cell = _write(ws, r, 3, (_cell(k, v)))
        if k in ("wages", "deductions") and isinstance(v, float):
            cell.number_format = "#,##0.00"
    r += 2
    for c, h in enumerate(doc["heads"], 1):
        cell = _write(ws, r, c, (h))
        cell.font, cell.fill = Font(bold=True), HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    for row in doc["rows"] or [{doc["keys"][0]: doc["nil"]}]:
        r += 1
        for c, k in enumerate(doc["keys"], 1):
            _write(ws, r, c, (_cell(k, row.get(k, ""))))
    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 60
    ws.column_dimensions["C"].width = 48
    for col in "DEFG":
        ws.column_dimensions[col].width = 16
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def return_pdf(doc: dict) -> bytes:
    from fpdf.fonts import FontFace
    pdf = _new_pdf(doc["advisor"], "P")
    _head_lines(pdf, doc)
    pdf.set_font("vera", "", 8)
    with pdf.table(col_widths=(0.6, 5, 4), text_align="LEFT", line_height=4.2, padding=0.8, width=pdf.epw,
                   headings_style=FontFace(emphasis="BOLD", fill_color=(232, 238, 252))) as t:
        hr = t.row()
        for h in ("No.", "Item", "Value"):
            hr.cell(h)
        for n, (k, label, v) in enumerate(doc["items"], 1):
            tr = t.row()
            tr.cell(str(n))
            tr.cell(label)
            tr.cell(_text(k if k in ("wages", "deductions") else "", v))
    pdf.ln(4)
    pdf.set_font("vera", "", 7)
    with pdf.table(text_align="LEFT", line_height=3.8, padding=0.6, width=pdf.epw,
                   headings_style=FontFace(emphasis="BOLD", fill_color=(232, 238, 252))) as t:
        hr = t.row()
        for h in doc["heads"]:
            hr.cell(h)
        for row in doc["rows"] or [{doc["keys"][0]: doc["nil"]}]:
            tr = t.row()
            for k in doc["keys"]:
                tr.cell(_text(k, row.get(k, "")))
    return bytes(pdf.output())


# ─────────────────────────────────────────────────────────────── the screen

def preview(db: Session, loc: Location, y: int, m: int, a: Agency | None = None) -> dict:
    """What the Registers tab shows: the site's pack, each contractor's wage source and the workers (nothing priced)."""
    entries = roster(db, loc, y, m, a.id if a else None)
    count = Counter(r["emp"].agency_id for r in entries)
    ags = {r["emp"].agency.id: r["emp"].agency for r in entries if r["emp"].agency is not None}
    if a is not None:
        ags.setdefault(a.id, a)
    src = source_of(db, loc, y, m, list(ags))
    return {"site": {"id": loc.id, "name": loc.name, "state": loc.state, "labour_rules": rules_of(loc),
                     "pe_registration_no": loc.pe_registration_no},
            "year": y, "month": m, "label": _mon(y, m), "pack": site_pack(loc),
            "packs": [{"key": k, "label": p["label"], "rules": p["rules"], "state": p["state"]}
                      for k, p in packs.PACKS.items()],
            "agencies": [{"id": x.id, "name": x.name, "workers": count.get(x.id, 0), "source": src.get(x.id)}
                         for x in sorted(ags.values(), key=lambda x: x.name.lower())],
            "workers": [{"employee_id": r["emp"].id, "code": r["emp"].employee_code, "name": r["emp"].name,
                         "agency_id": r["emp"].agency_id, "agency": r["emp"].agency.name if r["emp"].agency else None}
                        for r in entries],
            "slip_langs": list(packs.SLIP_LANGS), "advisor": packs.ADVISOR}
