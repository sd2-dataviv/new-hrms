"""Roadmap 36 A-B: contract labour under the OSH Code (or the old CLRA rules where a state still uses them).

  overview / save_site          contractors with their licence and headcount; each site's PE registration and rules
  work orders                   an agency's work at a site: dates, nature of work, cap, core flag (needs a reason)
  workers / save_worker         the register of contract workers (one ContractWorker row per agency employee)
  import_workers / template     the same fields from the contractor's sheet
  card_pdf / certificate_pdf    the employment card and the service certificate, in English or Hindi
  parity                        contract pay and hours against regular staff in the same job at the same site
  daily_check                   alerts: licence ending or lapsed, over a cap, worked after the order, the threshold

Forms differ by state and are not checked against the Gazette: HR confirms the formats with an advisor.
"""
from __future__ import annotations

import io
import os
import re
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.agency import Agency
from app.models.attendance import AttendanceLog
from app.models.compliance import EmployeeStatutory
from app.models.contract_labour import LABOUR_RULES, RELATIONS, ContractAlert, ContractWorker, ContractWorkOrder
from app.models.employee import Employee
from app.models.location import Location

THRESHOLD = 50                 # OSH Code: contract labour on any day of the last 12 months
LICENCE_WARN_DAYS = (60, 30, 7)
EVENT_KINDS = ("over_licence", "over_order", "after_order")      # stay open until HR marks them seen
LINK = "/contract-labour"


def today() -> date:
    return date.today()


def _iso(d) -> str | None:
    return d.isoformat() if d else None


def _text(v, n: int) -> str | None:
    v = (v or "").strip() if isinstance(v, str) else v
    return v[:n] if v else None


def rules_of(loc: Location | None) -> str:
    return (loc.labour_rules if loc and loc.labour_rules in LABOUR_RULES else "osh")


# ─────────────────────────────────────────────────────────────── headcount

def present_counts(db: Session, since: date, until: date, by: str) -> dict:
    """{(key, day): contract workers present}; by "agency", "site" or "order"."""
    col = {"agency": Employee.agency_id, "site": Employee.location_id, "order": ContractWorker.work_order_id}[by]
    q = (db.query(col, AttendanceLog.date, func.count(func.distinct(AttendanceLog.employee_id)))
         .join(Employee, Employee.id == AttendanceLog.employee_id)
         .filter(Employee.agency_id.isnot(None), AttendanceLog.login_time.isnot(None),
                 AttendanceLog.date >= since, AttendanceLog.date <= until))
    if by == "order":
        q = q.join(ContractWorker, ContractWorker.employee_id == Employee.id)
    return {(k, d): n for k, d, n in q.group_by(col, AttendanceLog.date) if k is not None}


def peaks(db: Session, by: str, on: date | None = None) -> dict:
    """{key: (most present on one day in the last 12 months, that day)}."""
    on = on or today()
    out: dict = {}
    for (k, d), n in present_counts(db, on - timedelta(days=365), on, by).items():
        if n > out.get(k, (0, None))[0]:
            out[k] = (n, d)
    return out


def _active_workers(db: Session) -> dict[int, int]:
    return dict(db.query(Employee.agency_id, func.count(Employee.id))
                .filter(Employee.agency_id.isnot(None), Employee.is_active == True)  # noqa: E712
                .group_by(Employee.agency_id).all())


def licence_status(a: Agency, on: date | None = None) -> str:
    on = on or today()
    if not a.licence_no:
        return "missing"
    if a.licence_expiry and a.licence_expiry < on:
        return "lapsed"
    if a.licence_expiry and (a.licence_expiry - on).days <= LICENCE_WARN_DAYS[0]:
        return "ending"
    return "ok"


def overview(db: Session) -> dict:
    t = today()
    staff = _active_workers(db)
    now = present_counts(db, t, t, "agency")
    a_peak, s_peak = peaks(db, "agency"), peaks(db, "site")
    agencies = []
    for a in db.query(Agency).filter(Agency.is_active == True).order_by(Agency.name):  # noqa: E712
        peak, peak_day = a_peak.get(a.id, (0, None))
        agencies.append({
            "id": a.id, "name": a.name, "licence_no": a.licence_no, "licence_from": _iso(a.licence_from),
            "licence_expiry": _iso(a.licence_expiry), "licence_max_workers": a.licence_max_workers,
            "licence_state": a.licence_state, "licence_work": a.licence_work, "pf_code": a.pf_code,
            "esic_code": a.esic_code, "deposit_note": a.deposit_note, "licence": licence_status(a, t),
            "days_left": (a.licence_expiry - t).days if a.licence_expiry else None,
            "workers": staff.get(a.id, 0), "present_today": now.get((a.id, t), 0),
            "peak_12m": peak, "peak_day": _iso(peak_day), "licence_needed": peak >= THRESHOLD})
    sites = []
    for loc in db.query(Location).filter(Location.is_active == True).order_by(Location.name):  # noqa: E712
        peak, peak_day = s_peak.get(loc.id, (0, None))
        sites.append({"id": loc.id, "name": loc.name, "state": loc.state, "pe_registration_no": loc.pe_registration_no,
                      "labour_rules": rules_of(loc), "peak_12m": peak, "peak_day": _iso(peak_day),
                      "registration_needed": peak >= THRESHOLD})
    return {"threshold": THRESHOLD, "agencies": agencies, "sites": sites,
            "open_alerts": db.query(func.count(ContractAlert.id)).filter(ContractAlert.resolved_at.is_(None)).scalar()}


def save_site(db: Session, loc: Location, body: dict) -> Location:
    if "pe_registration_no" in body:
        loc.pe_registration_no = _text(body.get("pe_registration_no"), 60)
    if "labour_rules" in body:
        r = body.get("labour_rules") or "osh"
        if r not in LABOUR_RULES:
            raise HTTPException(422, "Rules must be osh or clra")
        loc.labour_rules = r
    db.commit()
    return loc


# ─────────────────────────────────────────────────────────────── work orders

def order_view(o: ContractWorkOrder, present: int | None = None, assigned: int | None = None) -> dict:
    t = today()
    state = ("ended" if o.ends_on and o.ends_on < t else "not_started" if o.starts_on > t else
             "closed" if not o.is_active else "running")
    return {"id": o.id, "agency_id": o.agency_id, "agency": o.agency.name if o.agency else None,
            "location_id": o.location_id, "location": o.location.name if o.location else None, "number": o.number,
            "nature_of_work": o.nature_of_work, "starts_on": _iso(o.starts_on), "ends_on": _iso(o.ends_on),
            "max_workers": o.max_workers, "core": o.core, "core_reason": o.core_reason, "is_active": o.is_active,
            "state": state, "present_today": present, "assigned": assigned}


def orders(db: Session, agency_id: int | None = None) -> list[dict]:
    t = today()
    q = db.query(ContractWorkOrder)
    if agency_id:
        q = q.filter(ContractWorkOrder.agency_id == agency_id)
    now = present_counts(db, t, t, "order")
    assigned = dict(db.query(ContractWorker.work_order_id, func.count(ContractWorker.id))
                    .join(Employee, Employee.id == ContractWorker.employee_id)
                    .filter(Employee.is_active == True, ContractWorker.work_order_id.isnot(None))  # noqa: E712
                    .group_by(ContractWorker.work_order_id).all())
    return [order_view(o, now.get((o.id, t), 0), assigned.get(o.id, 0))
            for o in q.order_by(ContractWorkOrder.is_active.desc(), ContractWorkOrder.starts_on.desc())]


def _date(v, field: str) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        raise HTTPException(422, f"{field}: use a date like 2026-12-31")


def save_order(db: Session, user: Employee, body: dict, o: ContractWorkOrder | None = None) -> ContractWorkOrder:
    new = o is None
    o = o or ContractWorkOrder(created_by=user.id)
    has = (lambda k: new or k in body)
    if has("agency_id"):
        a = db.get(Agency, body.get("agency_id") or 0)
        if a is None or not a.is_active:
            raise HTTPException(422, "Pick an active contractor")
        if not new and a.id != o.agency_id:
            raise HTTPException(422, "A work order stays with its contractor; close it and make a new one")
        o.agency_id = a.id
    if has("location_id"):
        loc = db.get(Location, body.get("location_id") or 0)
        if loc is None or not loc.is_active:
            raise HTTPException(422, "Pick an active site")
        o.location_id = loc.id
    if has("number"):
        n = _text(body.get("number"), 40)
        if not n:
            raise HTTPException(422, "Give the work order a number")
        dup = db.query(ContractWorkOrder.id).filter(ContractWorkOrder.agency_id == o.agency_id,
                                                    func.lower(ContractWorkOrder.number) == n.lower())
        if o.id:
            dup = dup.filter(ContractWorkOrder.id != o.id)
        if dup.first():
            raise HTTPException(409, f"This contractor already has work order {n}")
        o.number = n
    if has("nature_of_work"):
        w = _text(body.get("nature_of_work"), 200)
        if not w or len(w) < 3:
            raise HTTPException(422, "Say what work the contract workers do")
        o.nature_of_work = w
    if has("starts_on"):
        o.starts_on = _date(body.get("starts_on"), "Starts on")
        if o.starts_on is None:
            raise HTTPException(422, "Starts on is needed")
    if has("ends_on"):
        o.ends_on = _date(body.get("ends_on"), "Ends on")
    if o.ends_on and o.ends_on < o.starts_on:
        raise HTTPException(422, "Ends on is before Starts on")
    if has("max_workers"):
        m = body.get("max_workers")
        if m in (None, ""):
            o.max_workers = None
        else:
            try:
                m = int(m)
            except (TypeError, ValueError):
                raise HTTPException(422, "Most workers must be a whole number")
            if m < 1 or m > 100000:
                raise HTTPException(422, "Most workers must be 1 or more")
            o.max_workers = m
    if has("core"):
        o.core = bool(body.get("core"))
    if has("core_reason"):
        o.core_reason = _text(body.get("core_reason"), 2000)
    if o.core and len(o.core_reason or "") < 10:
        raise HTTPException(422, "Contract labour in a core activity is allowed only in the listed cases: "
                                 "say which one applies (10 characters or more)")
    if not o.core:
        o.core_reason = None
    if not new and "is_active" in body:
        o.is_active = bool(body.get("is_active"))
    if new:
        db.add(o)
    db.commit()
    return o


# ─────────────────────────────────────────────────────────────── the register of contract workers

_REQUIRED = (("relative_name", "Father's / spouse's name"), ("gender", "Gender"), ("date_of_birth", "Date of birth"),
             ("permanent_address", "Permanent address"), ("joined_site_on", "Joined the site on"),
             ("nature_of_work", "Nature of work"), ("work_order", "Work order"), ("aadhaar_last4", "ID (Aadhaar)"),
             ("uan", "UAN"))


def _row(db: Session, emp: Employee, create: bool = False) -> ContractWorker | None:
    w = db.query(ContractWorker).filter(ContractWorker.employee_id == emp.id).first()
    if w is None and create:
        w = ContractWorker(employee_id=emp.id)
        db.add(w)
        db.flush()
    return w


def worker_view(emp: Employee, w: ContractWorker | None, st: EmployeeStatutory | None) -> dict:
    o = w.work_order if w else None
    v = {"employee_id": emp.id, "name": emp.name, "employee_code": emp.employee_code, "agency_id": emp.agency_id,
         "agency": emp.agency.name if emp.agency else None, "designation": emp.designation,
         "location_id": emp.location_id, "is_active": emp.is_active, "gender": emp.gender,
         "date_of_birth": _iso(emp.date_of_birth), "work_order_id": o.id if o else None,
         "work_order": o.number if o else None, "relative_name": w.relative_name if w else None,
         "relation": w.relation if w else None, "aadhaar_last4": w.aadhaar_last4 if w else None,
         "permanent_address": (w.permanent_address if w and w.permanent_address else emp.address),
         "joined_site_on": _iso((w.joined_site_on if w and w.joined_site_on else None) or emp.join_date),
         "nature_of_work": (w.nature_of_work if w and w.nature_of_work else (o.nature_of_work if o else None)),
         "left_site_on": _iso(w.left_site_on if w else None) or _iso(None if emp.is_active else emp.last_working_day),
         "card_no": w.card_no if w else None, "certificate_no": w.certificate_no if w else None,
         "uan": st.uan if st else None, "esic_ip": st.esic_ip if st else None}
    v["missing"] = [label for k, label in _REQUIRED if not v.get(k)]
    return v


def workers(db: Session, agency_id: int | None = None, work_order_id: int | None = None,
            include_left: bool = False) -> list[dict]:
    q = db.query(Employee).filter(Employee.agency_id.isnot(None))
    if agency_id:
        q = q.filter(Employee.agency_id == agency_id)
    if not include_left:
        q = q.filter(Employee.is_active == True)  # noqa: E712
    emps = q.order_by(Employee.name).all()
    ids = [e.id for e in emps] or [-1]
    rows = {w.employee_id: w for w in db.query(ContractWorker).filter(ContractWorker.employee_id.in_(ids))}
    st = {s.employee_id: s for s in db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id.in_(ids))}
    out = [worker_view(e, rows.get(e.id), st.get(e.id)) for e in emps]
    if work_order_id:
        out = [v for v in out if v["work_order_id"] == work_order_id]
    return out


def contract_employee(db: Session, employee_id: int) -> Employee:
    e = db.get(Employee, employee_id)
    if e is None or not e.agency_id:
        raise HTTPException(404, "Contract worker not found")
    return e


def save_worker(db: Session, user: Employee, emp: Employee, body: dict, commit: bool = True) -> dict:
    w = _row(db, emp, create=True)
    if "work_order_id" in body:
        oid = body.get("work_order_id")
        if oid in (None, ""):
            w.work_order_id = None
        else:
            o = db.get(ContractWorkOrder, oid)
            if o is None or o.agency_id != emp.agency_id:
                raise HTTPException(422, "Pick a work order of this worker's contractor")
            w.work_order_id = o.id
    if "relative_name" in body:
        w.relative_name = _text(body.get("relative_name"), 120)
    if "relation" in body:
        r = body.get("relation") or None
        if r is not None and r not in RELATIONS:
            raise HTTPException(422, "Relation must be father, spouse, mother or guardian")
        w.relation = r
    if "aadhaar_last4" in body:
        a = re.sub(r"\D", "", str(body.get("aadhaar_last4") or ""))
        if a and len(a) != 4:
            raise HTTPException(422, "Keep only the last 4 digits of the Aadhaar number")
        w.aadhaar_last4 = a or None
    if "permanent_address" in body:
        w.permanent_address = _text(body.get("permanent_address"), 1000)
    if "joined_site_on" in body:
        w.joined_site_on = _date(body.get("joined_site_on"), "Joined the site on")
        if w.joined_site_on and w.joined_site_on > today():
            raise HTTPException(422, "Joined the site on is in the future")
    if "nature_of_work" in body:
        w.nature_of_work = _text(body.get("nature_of_work"), 200)
    if "left_site_on" in body:
        w.left_site_on = _date(body.get("left_site_on"), "Left the site on")
    joined = w.joined_site_on or emp.join_date
    if w.left_site_on and joined and w.left_site_on < joined:
        raise HTTPException(422, "Left the site on is before the day they joined")
    w.updated_by = user.id
    if commit:
        db.commit()
    st = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == emp.id).first()
    return worker_view(emp, w, st)


# ─────────────────────────────────────────────────────────────── import from the contractor's sheet

COLUMNS = ["Employee code", "Work order no", "Father / spouse name", "Relation (father / spouse / mother / guardian)",
           "Aadhaar last 4 digits", "Permanent address", "Joined site on (YYYY-MM-DD)", "Nature of work",
           "Left site on (YYYY-MM-DD)"]
_KEYS = ["code", "order", "relative_name", "relation", "aadhaar_last4", "permanent_address", "joined_site_on",
         "nature_of_work", "left_site_on"]


def template() -> bytes:
    from app.services import excel
    book = excel.Book()
    book.sheet("Contract workers", COLUMNS, [["W1001", "WO-17", "Ramesh Kumar", "father", "1234",
                                              "Village Rampur, Dist. Pune", "2026-04-01", "Loading and unloading", ""]],
               note="Keep only the last 4 digits of the Aadhaar number. Leave a cell empty to keep what is saved.")
    return book.bytes()


def import_workers(db: Session, user: Employee, data: bytes, agency_id: int | None = None) -> dict:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Upload the sheet as .xlsx (download the template)")
    rows = list(wb.worksheets[0].iter_rows(values_only=True))
    start = next((i + 1 for i, r in enumerate(rows[:10]) if r and str(r[0] or "").strip().lower() == "employee code"), None)
    if start is None:
        raise HTTPException(400, "The first column must be headed 'Employee code' (download the template)")
    updated, errors = 0, []
    for n, r in enumerate(rows[start:], start=start + 1):
        if not r or not any(c not in (None, "") for c in r):
            continue
        vals = dict(zip(_KEYS, list(r) + [None] * len(_KEYS)))
        code = str(vals.pop("code") or "").strip()
        emp = (db.query(Employee).filter(func.lower(Employee.employee_code) == code.lower(),
                                         Employee.agency_id.isnot(None)).first() if code else None)
        if emp is None or (agency_id and emp.agency_id != agency_id):
            errors.append({"row": n, "error": f"No contract worker with code {code or '(empty)'}"})
            continue
        body = {k: v for k, v in vals.items() if v not in (None, "") and k != "order"}
        if vals.get("order") not in (None, ""):
            o = (db.query(ContractWorkOrder).filter(ContractWorkOrder.agency_id == emp.agency_id,
                                                    func.lower(ContractWorkOrder.number) == str(vals["order"]).strip().lower())
                 .first())
            if o is None:
                errors.append({"row": n, "error": f"No work order {vals['order']} for this worker's contractor"})
                continue
            body["work_order_id"] = o.id
        if "aadhaar_last4" in body:
            body["aadhaar_last4"] = str(body["aadhaar_last4"]).split(".")[0][-4:].zfill(4)
        if "relation" in body:
            body["relation"] = str(body["relation"]).strip().lower()
        sp = db.begin_nested()
        try:
            save_worker(db, user, emp, body, commit=False)
            sp.commit()
            updated += 1
        except HTTPException as e:
            sp.rollback()
            errors.append({"row": n, "error": str(e.detail)})
    db.commit()
    return {"updated": updated, "errors": errors}


# ─────────────────────────────────────────────────────────────── parity

def _day_rate(e: Employee) -> float | None:
    if e.pay_basis == "daily":
        return e.pay_rate
    if e.pay_basis == "hourly":
        return round((e.pay_rate or 0) * 8, 2) if e.pay_rate else None
    return round(e.monthly_salary / 26, 2) if e.monthly_salary else None


def parity(db: Session, days: int = 30) -> list[dict]:
    """Contract workers paid less, or working longer, than regular staff in the same job at the same site."""
    since = today() - timedelta(days=days)
    staff = db.query(Employee).filter(Employee.is_active == True, Employee.designation.isnot(None)).all()  # noqa: E712
    mins = dict(db.query(AttendanceLog.employee_id, func.avg(AttendanceLog.worked_minutes))
                .filter(AttendanceLog.date >= since, AttendanceLog.worked_minutes.isnot(None))
                .group_by(AttendanceLog.employee_id).all())
    groups: dict = {}
    for e in staff:
        key = (e.location_id, e.designation.strip().lower())
        groups.setdefault(key, {"regular": [], "contract": []})["contract" if e.agency_id else "regular"].append(e)
    out = []
    for (loc, _), g in groups.items():
        if not g["regular"] or not g["contract"]:
            continue
        rates = [r for r in (_day_rate(e) for e in g["regular"]) if r]
        hours = [float(mins[e.id]) for e in g["regular"] if mins.get(e.id)]
        low = min(rates) if rates else None
        avg_h = sum(hours) / len(hours) if hours else None
        for e in g["contract"]:
            rate, h = _day_rate(e), (float(mins[e.id]) if mins.get(e.id) else None)
            pay_gap = bool(low and rate and rate < low)
            hours_gap = bool(avg_h and h and h > avg_h + 60)
            if pay_gap or hours_gap:
                out.append({"employee_id": e.id, "name": e.name, "employee_code": e.employee_code,
                            "agency": e.agency.name if e.agency else None, "designation": e.designation,
                            "location_id": loc, "day_rate": rate, "regular_lowest_day_rate": low,
                            "avg_minutes": round(h) if h else None,
                            "regular_avg_minutes": round(avg_h) if avg_h else None,
                            "pay_gap": pay_gap, "hours_gap": hours_gap})
    return sorted(out, key=lambda x: (x["designation"] or "", x["name"]))


# ─────────────────────────────────────────────────────────────── alerts

def _hr_ids(db: Session) -> list[int]:
    from app.core.permissions import area_level, custom_role_of
    return [e.id for e in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
            if custom_role_of(e) is None or area_level(e, "compliance") != "none"]


def _raise(db: Session, found: dict, kind: str, ref: str, message: str, notify_now: bool = False, **cols) -> None:
    found.setdefault(kind, set()).add(ref)
    a = db.query(ContractAlert).filter(ContractAlert.kind == kind, ContractAlert.ref == ref).first()
    if a is None:
        a = ContractAlert(kind=kind, ref=ref, message=message[:300], link=cols.pop("link", LINK), **cols)
        db.add(a)
        notify_now = True
    elif a.resolved_at is not None and kind not in EVENT_KINDS:
        a.resolved_at = None
        notify_now = True
    a.message = message[:300]
    if notify_now:
        from app.services.notification_service import notify
        for uid in _hr_ids(db):
            notify(db, uid, title="Contract labour", message=message[:300], category="compliance",
                   link=a.link or LINK, commit=False)


def daily_check(db: Session, on: date | None = None) -> dict:
    """Yesterday's and today's attendance, and the licences and orders as they are now."""
    on = on or today()
    found: dict = {}
    days = (on - timedelta(days=1), on)
    agencies = {a.id: a for a in db.query(Agency).filter(Agency.is_active == True)}  # noqa: E712
    staff = _active_workers(db)

    for a in agencies.values():
        if not staff.get(a.id) or not a.licence_expiry:
            continue
        left = (a.licence_expiry - on).days
        if left < 0:
            _raise(db, found, "licence_lapsed", f"{a.id}:{a.licence_expiry}",
                   f"{a.name}: the contract labour licence ended on {a.licence_expiry:%d %b %Y}, "
                   f"and {staff[a.id]} of its workers are still active", agency_id=a.id)
        elif left <= LICENCE_WARN_DAYS[0]:
            _raise(db, found, "licence_ending", f"{a.id}:{a.licence_expiry}",
                   f"{a.name}: the contract labour licence ends on {a.licence_expiry:%d %b %Y} ({left} days)",
                   notify_now=left in LICENCE_WARN_DAYS, agency_id=a.id)

    by_agency = present_counts(db, days[0], days[1], "agency")
    for (aid, d), n in by_agency.items():
        a = agencies.get(aid)
        if a and a.licence_max_workers and n > a.licence_max_workers:
            _raise(db, found, "over_licence", f"{aid}:{d}",
                   f"{a.name}: {n} workers on {d:%d %b}, the licence allows {a.licence_max_workers}",
                   agency_id=aid, on_day=d)

    orders_ = {o.id: o for o in db.query(ContractWorkOrder)}
    for (oid, d), n in present_counts(db, days[0], days[1], "order").items():
        o = orders_.get(oid)
        if o and o.max_workers and n > o.max_workers:
            _raise(db, found, "over_order", f"{oid}:{d}",
                   f"{o.agency.name if o.agency else 'Contractor'} work order {o.number}: {n} workers on {d:%d %b}, "
                   f"the order allows {o.max_workers}", agency_id=o.agency_id, work_order_id=oid, on_day=d)

    late = (db.query(Employee, ContractWorkOrder, AttendanceLog.date)
            .join(ContractWorker, ContractWorker.employee_id == Employee.id)
            .join(ContractWorkOrder, ContractWorkOrder.id == ContractWorker.work_order_id)
            .join(AttendanceLog, AttendanceLog.employee_id == Employee.id)
            .filter(AttendanceLog.date >= days[0], AttendanceLog.date <= days[1], AttendanceLog.login_time.isnot(None),
                    ContractWorkOrder.ends_on.isnot(None), AttendanceLog.date > ContractWorkOrder.ends_on))
    for e, o, d in late:
        _raise(db, found, "after_order", f"{e.id}:{o.id}",
               f"{e.name} ({o.agency.name if o.agency else 'contractor'}) worked on {d:%d %b} after work order "
               f"{o.number} ended on {o.ends_on:%d %b %Y}", agency_id=o.agency_id, work_order_id=o.id,
               employee_id=e.id, on_day=d)

    for aid, (n, d) in peaks(db, "agency", on).items():
        a = agencies.get(aid)
        if a and n >= THRESHOLD and not a.licence_no:
            _raise(db, found, "threshold", f"agency:{aid}",
                   f"{a.name} had {n} contract workers on {d:%d %b %Y}: a contractor licence is needed from {THRESHOLD}",
                   agency_id=aid)
    sites = {s.id: s for s in db.query(Location)}
    for lid, (n, d) in peaks(db, "site", on).items():
        s = sites.get(lid)
        if s and n >= THRESHOLD and not s.pe_registration_no:
            _raise(db, found, "threshold", f"site:{lid}",
                   f"{s.name} had {n} contract workers on {d:%d %b %Y}: the principal employer's registration "
                   f"is needed from {THRESHOLD}")

    loose = (db.query(func.count(func.distinct(AttendanceLog.employee_id)))
             .join(Employee, Employee.id == AttendanceLog.employee_id)
             .outerjoin(ContractWorker, ContractWorker.employee_id == Employee.id)
             .filter(Employee.agency_id.isnot(None), AttendanceLog.date >= days[0], AttendanceLog.login_time.isnot(None),
                     ContractWorker.work_order_id.is_(None)).scalar() or 0)
    if loose:
        _raise(db, found, "no_order", "all",
               f"{loose} contract worker(s) worked without a work order: add them to one", link=f"{LINK}?tab=workers")

    resolved = 0
    for a in db.query(ContractAlert).filter(ContractAlert.resolved_at.is_(None),
                                            ContractAlert.kind.notin_(EVENT_KINDS)):
        if a.ref not in found.get(a.kind, set()):
            a.resolved_at = datetime.utcnow()
            resolved += 1
    db.commit()
    return {"open": sum(len(v) for v in found.values()), "resolved": resolved}


def alert_view(a: ContractAlert) -> dict:
    return {"id": a.id, "kind": a.kind, "message": a.message, "link": a.link, "agency_id": a.agency_id,
            "work_order_id": a.work_order_id, "employee_id": a.employee_id, "on_day": _iso(a.on_day),
            "created_at": a.created_at.isoformat() + "Z" if a.created_at else None,
            "resolved_at": a.resolved_at.isoformat() + "Z" if a.resolved_at else None}


def alerts(db: Session, open_only: bool = True) -> list[dict]:
    q = db.query(ContractAlert)
    if open_only:
        q = q.filter(ContractAlert.resolved_at.is_(None))
    return [alert_view(a) for a in q.order_by(ContractAlert.created_at.desc()).limit(500)]


def inbox_items(db: Session, user: Employee) -> list[dict]:
    if user.role != "admin":
        return []
    out = []
    for a in (db.query(ContractAlert).filter(ContractAlert.resolved_at.is_(None))
              .order_by(ContractAlert.created_at.desc()).limit(50)):
        out.append({"kind": "contract_labour", "id": a.id, "title": "Contract labour", "subtitle": a.message,
                    "employee": None, "created_at": a.created_at.isoformat() + "Z" if a.created_at else None,
                    "overdue": a.kind in ("licence_lapsed", "after_order", "over_licence"),
                    "link": f"{LINK}?tab=alerts", "actions": []})
    return out


# ─────────────────────────────────────────────────────────────── the employment card and the service certificate

TEXTS = {
    "en": {"card": "Employment card", "certificate": "Service certificate", "principal": "Principal employer",
           "site": "Site", "registration": "Registration no.", "contractor": "Contractor", "licence": "Licence no.",
           "valid": "valid to", "worker": "Name", "relative": "Father's / spouse's name", "code": "Worker code",
           "card_no": "Card no.", "work": "Nature of work", "wage": "Wage rate", "from": "From", "to": "To",
           "days": "Days worked", "issued": "Issued on", "sign": "Signature of the contractor",
           "law_osh": "Occupational Safety, Health and Working Conditions Code, 2020",
           "law_clra": "Contract Labour (Regulation and Abolition) Central Rules, 1971 (Form {form})",
           "per_day": "per day", "per_hour": "per hour", "per_month": "per month", "dash": "-"},
    "hi": {"card": "रोज़गार कार्ड", "certificate": "सेवा प्रमाण पत्र", "principal": "प्रधान नियोक्ता", "site": "साइट",
           "registration": "पंजीकरण सं.", "contractor": "ठेकेदार", "licence": "लाइसेंस सं.", "valid": "तक मान्य",
           "worker": "नाम", "relative": "पिता / पति / पत्नी का नाम", "code": "कर्मचारी कोड", "card_no": "कार्ड सं.",
           "work": "काम का प्रकार", "wage": "मज़दूरी दर", "from": "से", "to": "तक", "days": "काम के दिन",
           "issued": "जारी करने की तारीख", "sign": "ठेकेदार के हस्ताक्षर",
           "law_osh": "व्यावसायिक सुरक्षा, स्वास्थ्य और कार्य दशा संहिता, 2020",
           "law_clra": "ठेका श्रम (विनियमन और उन्मूलन) केंद्रीय नियम, 1971 (फ़ॉर्म {form})",
           "per_day": "प्रति दिन", "per_hour": "प्रति घंटा", "per_month": "प्रति माह", "dash": "-"},
}


def _pdf(lang: str, fmt=(148, 105)):
    from app.core.langs import FONTS
    from app.services.payslip_pdf import FONT_DIR, ShapedPDF, _vera
    pdf = ShapedPDF(orientation="L" if fmt[0] > fmt[1] else "P", format=fmt)
    regular, bold = _vera()
    pdf.add_font("vera", "", regular)
    pdf.add_font("vera", "B", bold)
    fam = "vera"
    if lang != "en" and lang in FONTS:
        name, script, language = FONTS[lang]
        pdf.add_font("main", "", os.path.join(FONT_DIR, f"{name}-Regular.ttf"))
        pdf.add_font("main", "B", os.path.join(FONT_DIR, f"{name}-Bold.ttf"))
        pdf.set_fallback_fonts(["vera"], exact_match=False)
        pdf.set_text_shaping(use_shaping_engine=True, script=script, language=language)
        pdf.shaped, fam = True, "main"
    pdf.set_auto_page_break(False)
    pdf.set_margins(8, 8, 8)
    pdf.add_page()
    return pdf, fam


def _wage(e: Employee, T: dict) -> str:
    if e.pay_basis == "daily" and e.pay_rate:
        return f"INR {e.pay_rate:,.2f} {T['per_day']}"
    if e.pay_basis == "hourly" and e.pay_rate:
        return f"INR {e.pay_rate:,.2f} {T['per_hour']}"
    return f"INR {e.monthly_salary:,.2f} {T['per_month']}" if e.monthly_salary else T["dash"]


def _parties(db: Session, emp: Employee, w: ContractWorker) -> tuple:
    from app.services.org_scope import entity_of_location
    o = w.work_order
    loc = (o.location if o else None) or (db.get(Location, emp.location_id) if emp.location_id else None)
    ent = entity_of_location(db, loc)
    return o, loc, ent, emp.agency


def _next_no(db: Session, col, prefix: str) -> str:
    n = db.query(func.count(col)).filter(col.isnot(None)).scalar() or 0
    while True:
        n += 1
        no = f"{prefix}-{n:06d}"
        if not db.query(ContractWorker.id).filter(col == no).first():
            return no


def _lines(pdf, fam: str, rows: list[tuple[str, str]], x: float, w_label: float, w_value: float, h: float = 6):
    for k, v in rows:
        pdf.set_x(x)
        pdf.set_font(fam, "", 8)
        pdf.cell(w_label, h, k)
        pdf.set_font(fam, "B", 9)
        pdf.cell(w_value, h, (v or "-")[:70], new_x="LMARGIN", new_y="NEXT")


def card_pdf(db: Session, emp: Employee, lang: str = "en") -> bytes:
    import segno
    lang = lang if lang in TEXTS else "en"
    T = TEXTS[lang]
    w = _row(db, emp, create=True)
    if not w.card_no:
        w.card_no = _next_no(db, ContractWorker.card_no, "EC")
        db.commit()
    v = worker_view(emp, w, db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == emp.id).first())
    o, loc, ent, a = _parties(db, emp, w)
    pdf, fam = _pdf(lang)
    pdf.set_font(fam, "B", 13)
    pdf.cell(0, 7, T["card"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(fam, "", 7)
    law = T["law_osh"] if rules_of(loc) == "osh" else T["law_clra"].format(form="XIV")
    pdf.cell(0, 4, law, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    rows = [(T["principal"], (ent.legal_name or ent.name) if ent else None),
            (T["site"], f"{loc.name}{' · ' + T['registration'] + ' ' + loc.pe_registration_no if loc and loc.pe_registration_no else ''}"
             if loc else None),
            (T["contractor"], f"{a.name}{' · ' + T['licence'] + ' ' + a.licence_no if a and a.licence_no else ''}"
             f"{' (' + T['valid'] + ' ' + a.licence_expiry.strftime('%d %b %Y') + ')' if a and a.licence_expiry else ''}"
             if a else None),
            (T["worker"], emp.name), (T["relative"], v["relative_name"]), (T["code"], emp.employee_code),
            (T["card_no"], w.card_no), (T["work"], v["nature_of_work"]), (T["wage"], _wage(emp, T)),
            (T["from"], v["joined_site_on"]), (T["to"], o.ends_on.isoformat() if o and o.ends_on else None)]
    _lines(pdf, fam, rows, 8, 34, 70, 5.6)
    buf = io.BytesIO()
    segno.make(f"{w.card_no}|{emp.employee_code or emp.id}", error="m").save(buf, kind="png", scale=5, border=1)
    buf.seek(0)
    pdf.image(buf, x=114, y=28, w=28, h=28)
    pdf.set_xy(100, 92)
    pdf.set_font(fam, "", 7)
    pdf.cell(42, 4, T["sign"], border="T", align="C")
    return bytes(pdf.output())


def certificate_pdf(db: Session, emp: Employee, lang: str = "en") -> bytes:
    lang = lang if lang in TEXTS else "en"
    T = TEXTS[lang]
    w = _row(db, emp, create=True)
    left = w.left_site_on or (None if emp.is_active else emp.last_working_day)
    if not left:
        raise HTTPException(409, "Set the day the worker left the site first")
    if not w.certificate_no:
        w.certificate_no = _next_no(db, ContractWorker.certificate_no, "SC")
        if not w.left_site_on:
            w.left_site_on = left
        db.commit()
    v = worker_view(emp, w, db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == emp.id).first())
    o, loc, ent, a = _parties(db, emp, w)
    joined = w.joined_site_on or emp.join_date
    worked = (db.query(func.count(AttendanceLog.id)).filter(AttendanceLog.employee_id == emp.id,
                                                            AttendanceLog.login_time.isnot(None),
                                                            AttendanceLog.date >= (joined or date(1900, 1, 1)),
                                                            AttendanceLog.date <= left).scalar() or 0)
    pdf, fam = _pdf(lang, (210, 297))
    pdf.set_margins(18, 18, 18)
    pdf.set_xy(18, 20)
    pdf.set_font(fam, "B", 16)
    pdf.cell(0, 10, T["certificate"], align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(fam, "", 8)
    pdf.cell(0, 5, T["law_osh"] if rules_of(loc) == "osh" else T["law_clra"].format(form="XV"), align="C",
             new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)
    rows = [(T["principal"], (ent.legal_name or ent.name) if ent else None),
            (T["site"], f"{loc.name}{' · ' + T['registration'] + ' ' + loc.pe_registration_no if loc and loc.pe_registration_no else ''}"
             if loc else None),
            (T["contractor"], f"{a.name}{' · ' + T['licence'] + ' ' + a.licence_no if a and a.licence_no else ''}"
             if a else None),
            (T["worker"], emp.name), (T["relative"], v["relative_name"]), (T["code"], emp.employee_code),
            (T["card_no"], w.certificate_no), (T["work"], v["nature_of_work"]), (T["wage"], _wage(emp, T)),
            (T["from"], joined.isoformat() if joined else None), (T["to"], left.isoformat()),
            (T["days"], str(worked)), (T["issued"], today().isoformat())]
    _lines(pdf, fam, rows, 18, 55, 115, 8)
    pdf.ln(24)
    pdf.set_x(120)
    pdf.cell(70, 6, T["sign"], border="T", align="C")
    return bytes(pdf.output())
