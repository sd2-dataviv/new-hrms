"""
§79 (Phase 13): Jamaica's employer returns from the final payslips (regular and off-cycle; contractors left out).

  s01(db, ent, year, month)        the monthly return, due the 14th of the next month: a row per person (TRN, NIS
                                   number, gross emoluments, NIS / NHT / Education Tax both shares, PAYE, HEART,
                                   statutory income, pension), totals, HEART not due when the month's gross is at
                                   most heart_min_monthly_payroll, the people with no TRN or NIS number (kept in)
  s02(db, ent, year)               the calendar year's totals per person, due 31 March
  sheet / csv_bytes / xlsx_bytes   the files (full TRN and NIS numbers: the router audits each download)
  p24_pdf / make_p24s              the yearly certificate per person, published to their documents (made again:
                                   the year's earlier one is archived, not duplicated)
  due_of(ent, records)             the S01 due for the statutory dues register

Amounts are the payslips' social_items (jamaica_payroll.statutory); nothing is worked out again here.
"""
from __future__ import annotations

import calendar
import csv
import io
import os
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.org import LegalEntity
from app.services import excel, india_compliance, jamaica_payroll, org_scope, statutory_files

P24 = "p24_certificate"
NUM = ("gross", "statutory_income", "nis_employee", "nis_employer", "nht_employee", "nht_employer",
       "edtax_employee", "edtax_employer", "paye", "heart", "pension_employee")
PARTS = (("nis", "nis_employee", "employee"), ("nis", "nis_employer", "employer"),
         ("nht", "nht_employee", "employee"), ("nht", "nht_employer", "employer"),
         ("edtax", "edtax_employee", "employee"), ("edtax", "edtax_employer", "employer"),
         ("paye", "paye", "employee"), ("heart", "heart", "employer"), ("pension", "pension_employee", "employee"))
S01_CODES = ("nis", "nht", "edtax", "paye", "heart")          # paid to TAJ; the pension goes to its plan
HEADERS = ["TRN", "NIS number", "Name", "Gross emoluments", "Statutory income", "NIS employee", "NIS employer",
           "NHT employee", "NHT employer", "Education Tax employee", "Education Tax employer", "PAYE", "HEART",
           "Pension (employee)"]


def _reg(ent: LegalEntity, key: str) -> str:
    reg = {str(k).strip().lower(): str(v).strip() for k, v in (ent.registration or {}).items() if v}
    return reg.get(key, "")


def entity_view(ent: LegalEntity) -> dict:
    return {"id": ent.id, "name": ent.name, "trn": _reg(ent, "trn"), "nis_employer": _reg(ent, "nis_employer")}


def s01_due(year: int, month: int) -> date:
    return date(year + (month == 12), month % 12 + 1, 14)


def s02_due(year: int) -> date:
    return date(year + 1, 3, 31)


def _amounts(records) -> dict:
    out = dict.fromkeys(NUM, 0.0)
    for rec in records:
        gross = float(rec.gross_salary or 0)
        own = dict.fromkeys(NUM, 0.0)
        for code, key, side in PARTS:
            own[key] = float(jamaica_payroll.item(rec, code).get(side) or 0)
        # PAYE's wage is the statutory income; no PAYE line (no tax): Education Tax's wage is the same figure
        wage = jamaica_payroll.item(rec, "paye").get("wage", jamaica_payroll.item(rec, "edtax").get("wage"))
        own["statutory_income"] = float(wage) if wage is not None else max(
            0.0, gross - own["nis_employee"] - own["pension_employee"])
        own["gross"] = gross
        for k in NUM:
            out[k] += own[k]
    return {k: round(v, 2) for k, v in out.items()}


def earlier(db: Session, employee_ids, *, year: int | None = None, upto: date | None = None,
            skip: set | None = None) -> list:
    """§83: the months the old payroll paid (Bulk Import, Year So Far (Jamaica)) as payslip-like rows for _amounts;
    skip: (employee_id, year, month) with an HRMS payslip, which counts instead."""
    from types import SimpleNamespace
    from app.models.payroll import YtdFigure
    q = db.query(YtdFigure).filter(YtdFigure.employee_id.in_(list(employee_ids) or [-1]))
    if year is not None:
        q = q.filter(YtdFigure.year == year)
    if upto is not None:
        q = q.filter(YtdFigure.year * 100 + YtdFigure.month <= upto.year * 100 + upto.month)
    return [SimpleNamespace(id=-f.id, employee_id=f.employee_id, year=f.year, month=f.month, gross_salary=f.gross,
                            social_items=f.social_items, run_kind="regular", is_contractor=False, status="final",
                            earlier=True)
            for f in q.order_by(YtdFigure.year, YtdFigure.month, YtdFigure.id)
            if f.social_items and (f.employee_id, f.year, f.month) not in (skip or set())]


def _earlier_rows(db: Session, ent: LegalEntity, year: int, skip: set) -> list[tuple[int, dict]]:
    """(month, row) of this company's people for the months the old payroll paid this year."""
    from app.models.compliance import EmployeeStatutory
    from app.models.payroll import YtdFigure
    ids = {i for (i,) in db.query(YtdFigure.employee_id).filter(YtdFigure.year == year).distinct()}
    people = {e.id: e for e in db.query(Employee).filter(Employee.id.in_(ids or [-1]))
              if (org_scope.entity_of(db, e) or ent).id == ent.id}
    stats = {s.employee_id: s for s in db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id.in_(
        list(people) or [-1]))}
    out = []
    for rec in earlier(db, people, year=year, skip=skip):
        e, st = people[rec.employee_id], stats.get(rec.employee_id)
        out.append((rec.month, {"employee_id": e.id, "name": e.name, "trn": _id(st, "trn"),
                                "nis_number": _id(st, "nis_number"), **_amounts([rec])}))
    return out


def _heart_floor(ent: LegalEntity) -> float:
    try:
        return float(india_compliance.rules_of(ent).get("heart_min_monthly_payroll") or 0)
    except (TypeError, ValueError):
        return 0.0


def _id(stat, field: str) -> str | None:
    v = getattr(stat, field, None) if stat is not None else None
    return (str(v).strip() or None) if v else None


def _month(db: Session, ent: LegalEntity, year: int, month: int) -> tuple[list[dict], bool, int]:
    """(a row per person, HEART due, draft payslips) for one month of one company."""
    rows, drafts = [], 0
    for r in statutory_files.month_rows(db, year, month, india_only=False, entity_id=ent.id, final_only=False):
        recs = [x for x in r.records if not x.is_contractor]
        finals = [x for x in recs if x.status == "final"]
        drafts += len(recs) - len(finals)
        a = _amounts(finals)
        if not any(a.values()):
            continue
        rows.append({"employee_id": r.employee.id, "name": r.employee.name, "trn": _id(r.stat, "trn"),
                     "nis_number": _id(r.stat, "nis_number"), **a})
    heart_due = round(sum(x["gross"] for x in rows), 2) > _heart_floor(ent)
    if not heart_due:
        for x in rows:
            x["heart"] = 0.0
    return rows, heart_due, drafts


def _totals(rows: list[dict]) -> dict:
    return {k: round(sum(x[k] for x in rows), 2) for k in NUM}


def _missing(rows: list[dict]) -> list[dict]:
    out = []
    for x in rows:
        gap = [n for n, k in (("TRN", "trn"), ("NIS number", "nis_number")) if not x[k]]
        if gap:
            out.append({"employee_id": x["employee_id"], "name": x["name"], "missing": gap})
    return out


def s01(db: Session, ent: LegalEntity, year: int, month: int) -> dict:
    rows, heart_due, drafts = _month(db, ent, year, month)
    rows.sort(key=lambda x: (x["name"] or "").lower())
    return {"entity": entity_view(ent), "year": year, "month": month, "due_date": s01_due(year, month).isoformat(),
            "drafts": drafts, "heart_due": heart_due, "rows": rows, "totals": _totals(rows), "missing": _missing(rows)}


def _year(db: Session, ent: LegalEntity, year: int) -> tuple[list[dict], dict[int, list[int]]]:
    """(the year's row per person, each one's months paid); HEART only for the months it was due. §83: with the
    months the old payroll paid (never in their S01: the old system filed those)."""
    pairs = [(m, x) for m in range(1, 13) for x in _month(db, ent, year, m)[0]]
    pairs += _earlier_rows(db, ent, year, {(x["employee_id"], year, m) for m, x in pairs})
    by: dict[int, dict] = {}
    months: dict[int, list[int]] = {}
    for m, x in sorted(pairs, key=lambda p: p[0]):
        months.setdefault(x["employee_id"], []).append(m)
        cur = by.get(x["employee_id"])
        if cur is None:
            by[x["employee_id"]] = x
            continue
        for k in NUM:
            cur[k] = round(cur[k] + x[k], 2)
        cur["trn"], cur["nis_number"] = cur["trn"] or x["trn"], cur["nis_number"] or x["nis_number"]
    return sorted(by.values(), key=lambda x: (x["name"] or "").lower()), months


def s02(db: Session, ent: LegalEntity, year: int) -> dict:
    rows, _ = _year(db, ent, year)
    return {"entity": entity_view(ent), "year": year, "due_date": s02_due(year).isoformat(), "rows": rows,
            "totals": _totals(rows), "missing": _missing(rows)}


# ─────────────────────────────────────────────────────────────── files

def sheet(report: dict) -> tuple[list[str], list[list], str]:
    """Headers, rows (with a total row) and a note, the TRN and NIS numbers in full."""
    ent, t = report["entity"], report["totals"]
    data = [[x["trn"] or "", x["nis_number"] or "", x["name"], *[x[k] for k in NUM]] for x in report["rows"]]
    data.append(["", "", "TOTAL", *[t[k] for k in NUM]])
    when = (f"S01 {calendar.month_name[report['month']]} {report['year']}" if "month" in report
            else f"S02 {report['year']}")
    note = (f"{ent['name']} (TRN {ent['trn'] or 'not entered'}, NIS {ent['nis_employer'] or 'not entered'}): {when}, "
            f"due {date.fromisoformat(report['due_date']):%d %b %Y}. Amounts in JMD; "
            "check the layout with TAJ e-Services.")
    if report.get("heart_due") is False:
        note += " HEART not due: the month's payroll is under the threshold."
    if report["missing"]:
        note += f" {len(report['missing'])} without a TRN or NIS number."
    return HEADERS, data, note


def xlsx_bytes(report: dict, title: str) -> bytes:
    headers, data, note = sheet(report)
    book = excel.Book()
    book.sheet(title, headers, data, note=note)
    return book.bytes()


def csv_bytes(report: dict) -> bytes:
    headers, data, _ = sheet(report)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    for row in data:
        w.writerow([excel.csv_safe(v) if isinstance(v, str) else f"{v:.2f}" for v in row])
    return buf.getvalue().encode("utf-8-sig")


# ─────────────────────────────────────────────────────────────── P24

def _period(join, months: list[int], year: int, last) -> str:
    start = date(year, min(months), 1)
    if join is not None and (join.date() if isinstance(join, datetime) else join) > start:
        start = join.date() if isinstance(join, datetime) else join
    m = max(months)
    end = date(year, m, calendar.monthrange(year, m)[1])
    if last is not None and start <= last < end:
        end = last
    return f"{start:%d %B %Y} to {end:%d %B %Y}"


def p24_pdf(ent: LegalEntity, emp: Employee, row: dict, months: list[int], year: int,
            signer: str | None = None) -> tuple[str, bytes]:
    from app.services import document_service
    company = org_scope.letterhead(ent)
    ctx = {"company": company, "currency": ent.currency or "JMD", "currency_label": ent.currency or "JMD",
           "today": datetime.utcnow().strftime("%d %B %Y"), "year": year,
           "ref_no": f"P24/{year}/{org_scope.initials(company)}/{emp.id:05d}",
           "employer": entity_view(ent), "nht_employer": _reg(ent, "nht_employer"),
           "employee": {"name": emp.name, "code": emp.employee_code or "", "trn": row["trn"] or "",
                        "nis_number": row["nis_number"] or "", "designation": emp.designation or ""},
           "period": _period(emp.join_date, months, year, emp.last_working_day), "r": row,
           "signer_name": signer or "Payroll", "signer_designation": "For the employer"}
    html = document_service._jinja_env.get_template("p24_certificate.html").render(**ctx)
    return html, document_service.html_to_pdf(html)


def _publish(db: Session, emp: Employee, year: int, html: str, pdf: bytes, by_id: int):
    """The year's P24 among the person's documents; that year's earlier one archived (other years kept)."""
    from app.models.document import Document
    from app.routers.documents import DOCS_DIR
    from app.services import filestore, signature_service
    prefix = f"{P24}_{year}_{emp.id}_"
    siblings = db.query(Document).filter(Document.employee_id == emp.id, Document.document_type == P24).all()
    same = [d for d in siblings if d.filename.startswith(prefix)]
    previous = max((d for d in same if d.status != "revoked"), key=lambda d: d.version, default=None)
    for d in same:
        if d.status in ("draft", "published"):
            d.status = "archived"
    version = 1 + max([d.version for d in siblings] or [0])
    now = datetime.utcnow()
    name = f"{prefix}v{version}_{now:%Y%m%d_%H%M%S}.pdf"
    path = os.path.join(DOCS_DIR, name)
    filestore.write(path, pdf, scan=False)
    doc = Document(employee_id=emp.id, document_type=P24, filename=name, file_path=path, created_by=by_id,
                   html_content=html, status="published", published_at=now, published_by=by_id, version=version,
                   supersedes=previous.id if previous else None, is_confidential=True,
                   content_hash=signature_service.content_hash(pdf))
    db.add(doc)
    db.flush()
    return doc, previous is None


def make_p24s(db: Session, ent: LegalEntity, year: int, hr: Employee) -> dict:
    from app.services.notification_service import notify
    rows, months = _year(db, ent, year)
    made, skipped, fresh = [], [], []
    for row in rows:
        emp = db.get(Employee, row["employee_id"])
        if emp is None:
            continue
        if not row["trn"]:
            skipped.append({"employee_id": emp.id, "name": emp.name,
                            "reason": "No TRN: add it on the statutory details, then make the P24s again"})
            continue
        html, pdf = p24_pdf(ent, emp, row, months[emp.id], year, hr.name)
        doc, new = _publish(db, emp, year, html, pdf, hr.id)
        made.append(doc.id)
        if new:
            fresh.append(emp.id)
    db.commit()
    for eid in fresh:
        notify(db, eid, title="New document available", category="document", link="/documents", created_by=hr.id,
               message=f"Your P24 certificate for {year} is ready to download.")
    return {"made": len(made), "skipped": skipped, "document_ids": made}


def p24_for(db: Session, ent: LegalEntity, emp: Employee, year: int) -> tuple[dict, list[int]] | None:
    """One person's year (row, months paid), or None when they have no final pay that year here."""
    rows, months = _year(db, ent, year)
    row = next((x for x in rows if x["employee_id"] == emp.id), None)
    return (row, months[emp.id]) if row else None


# ─────────────────────────────────────────────────────────────── the dues register

def due_of(ent: LegalEntity, records: list) -> tuple[float, set, dict]:
    """The month's S01 due of one company from its final payslips: (amount, people, detail by code)."""
    a = _amounts(records)
    if a["gross"] <= _heart_floor(ent):
        a["heart"] = 0.0
    employee = round(a["nis_employee"] + a["nht_employee"] + a["edtax_employee"] + a["paye"], 2)
    employer = round(a["nis_employer"] + a["nht_employer"] + a["edtax_employer"] + a["heart"], 2)
    detail = {"employee": employee, "employer": employer,
              "nis": round(a["nis_employee"] + a["nis_employer"], 2),
              "nht": round(a["nht_employee"] + a["nht_employer"], 2),
              "edtax": round(a["edtax_employee"] + a["edtax_employer"], 2), "paye": a["paye"], "heart": a["heart"]}
    people = {r.employee_id for r in records if any(jamaica_payroll.item(r, c) for c in S01_CODES)}
    return round(employee + employer, 2), people, detail
