"""
34 H: files for ClearTax TDS (it has no API to push to). ClearTax's own import templates live inside its app and
are not published, so these workbooks mirror the official fields instead, one header row a sheet:

  tds_24q(...)    the quarter's salary TDS statement: deductor, challans (Form 138 / 24Q "CD" fields) and
                  deductees (the "DD" fields), each deductee on its challan as in the Form 138 file
  form16_b(...)   Form 16 Part B (Form 130 from tax year 2026-27): per person the salary, exemptions, deductions,
                  tax with its rebate / surcharge / cess, and the TDS, plus a sheet of Chapter VI-A lines
Copy the columns into ClearTax's template (or map them on its import screen); the names follow the forms.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.services import excel, form138, income_tax, statutory_dues, tax_declarations

READ_ME = ("Made by the HRMS for ClearTax TDS. ClearTax's import template is not public: these columns follow the "
           "official Form 138 (24Q) / Form 16 Part B fields. Map or copy them into ClearTax's template; check the "
           "first import.")


def _ddmmyyyy(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def _section(fy_start: int) -> str:
    return form138.SECTION_EMPLOYEE if fy_start >= 2026 else "192"      # the 2025 Act's code from tax year 2026-27


def tds_24q(db: Session, entity, fy_start: int, quarter: int) -> tuple[bytes, dict]:
    data = statutory_dues.return_rows(db, fy_start, quarter)
    challans, mapped, unmapped = form138.assign(data)
    ded = form138.deductor_of(entity)
    sec = _section(fy_start)
    form = "138 (24Q)" if fy_start >= 2026 else "24Q"
    book = excel.Book()
    book.sheet("Deductor", ["TAN", "PAN", "Deductor name", "Form", "Financial year", "Quarter", "Address 1",
                            "Address 2", "Address 3", "Address 4", "Address 5", "State", "PIN", "Email", "Phone",
                            "Deductor category", "Responsible person", "Designation", "Responsible person PAN",
                            "GSTIN"],
               [[ded.get("tan") or "", ded.get("pan") or "", ded.get("name") or "", form, data["fy"], f"Q{quarter}",
                 *[ded.get(k) or "" for k in ("address1", "address2", "address3", "address4", "address5", "state",
                                              "pin", "email", "phone", "deductor_type", "person_name",
                                              "person_designation", "person_pan", "gstin")]]])
    used = [i for i in range(len(challans)) if mapped[i]] + [i for i in range(len(challans)) if not mapped[i]]
    sr = {i: n for n, i in enumerate(used, 1)}
    rows = []
    for i in used:
        c = challans[i]
        tds = round(sum(p["tds"] for p in mapped[i]), 2)
        rows.append([sr[i], c["month"], sec, tds, 0, 0, 0, 0, 0, round(float(c["amount"]), 2), c["bsr_code"] or "",
                     _ddmmyyyy(c["paid_on"]), c["serial"] or "", c["cin"] or "", form138.MINOR_HEAD, "Challan", "N"])
    book.sheet("Challans", ["Challan Sr. No.", "Month", "Section code", "TDS", "Surcharge", "Health & education cess",
                            "Interest", "Fee", "Others", "Total deposited", "BSR code", "Date of deposit",
                            "Challan serial no.", "CIN", "Minor head", "Deposited by", "Nil challan"], rows)
    people, n = [], 0
    for i in used:
        for p in mapped[i]:
            n += 1
            people.append((n, sr[i], p))
    for p in unmapped:
        n += 1
        people.append((n, "", p))
    book.sheet("Deductees", ["Deductee Sr. No.", "Challan Sr. No.", "Employee ref. no.", "PAN", "Name", "Section code",
                             "Date of payment / credit", "Amount paid / credited", "TDS", "Surcharge",
                             "Health & education cess", "Total tax deducted", "Total tax deposited",
                             "Date of deduction", "Date of deposit", "Higher rate (no PAN)", "Month"],
               [[k, s, p["code"] or str(p["employee_id"]),
                 p["pan"] if form138.PAN_RE.match(p["pan"] or "") else "PANNOTAVBL", p["name"], sec,
                 _ddmmyyyy(p["paid_on"]), p["paid"], p["tds"], 0, 0, p["tds"], p["tds"] if s else 0,
                 _ddmmyyyy(p["paid_on"]), _ddmmyyyy(challans[used[s - 1]]["paid_on"]) if s else "",
                 "" if form138.PAN_RE.match(p["pan"] or "") else "Y", p["month"]] for k, s, p in people])
    book.sheet("Read me", ["Note"], [[READ_ME], ["Deductees with no challan (blank Challan Sr. No.) need one before "
                                                 "filing: add the challans under Dues & challans."]])
    return book.bytes(), {"fy": data["fy"], "challans": len(challans), "deductees": n, "unmapped": len(unmapped),
                          "tds": round(sum(p["tds"] for _, _, p in people), 2)}


def _tax_parts(taxable: float, r: dict) -> dict:
    """annual_tax split into the Part B lines: slab tax, the 87A rebate, surcharge and cess."""
    taxable = max(0.0, float(taxable))
    slab = income_tax._slab_tax(taxable, r["slabs"])
    after = slab
    if taxable <= r["rebate_limit"]:
        after = max(0.0, slab - r["rebate_max"])
    elif r.get("marginal_relief"):
        after = min(slab, taxable - r["rebate_limit"])
    rate = 0.0
    for above, s in r.get("surcharge") or []:
        if taxable > above:
            rate = s
    surcharge = after * rate
    cess = (after + surcharge) * r["cess"]
    return {"slab": round(slab, 2), "rebate": round(slab - after, 2), "surcharge": round(surcharge, 2),
            "cess": round(cess, 2)}


def people_of_year(db: Session, fy: str, entity_id: int | None = None) -> list:
    from app.models.employee import Employee
    from app.models.payroll import PayrollRecord
    from app.services import org_scope
    y = tax_declarations._start(fy)
    keys = [y * 100 + m for m in range(4, 13)] + [(y + 1) * 100 + m for m in range(1, 4)]
    ids = sorted({i for (i,) in db.query(PayrollRecord.employee_id).filter(
        PayrollRecord.status == "final", PayrollRecord.is_contractor.isnot(True),
        (PayrollRecord.year * 100 + PayrollRecord.month).in_(keys))})
    out = []
    for i in ids:
        e = db.get(Employee, i)
        if e is None or not tax_declarations.applies(db, e):
            continue
        if entity_id:
            ent = org_scope.entity_of(db, e)
            if ent is None or ent.id != entity_id:
                continue
        out.append(e)
    return out


def form16_b(db: Session, fy: str, entity_id: int | None = None) -> tuple[bytes, dict]:
    rows, via = [], []
    for e in people_of_year(db, fy, entity_id):
        s = tax_declarations.statement(db, e, fy)
        lines = {x["code"]: x["counted"] for x in s["deductions"]}
        r = income_tax.rules_for(db, fy, s["regime"])
        parts = _tax_parts(s["taxable"], r)
        hra, pt, hp = lines.get("hra", 0.0), lines.get("pt", 0.0), lines.get("24b", 0.0)
        salary = round(s["gross"] + s["previous_employer_income"] - hra - s["standard_deduction"] - pt, 2)
        via_lines = {k: v for k, v in lines.items() if k not in ("hra", "pt", "24b")}
        emp = s["employee"]
        pan = (emp.get("pan") or "").upper()
        rows.append([emp["employee_code"] or str(e.id), pan, emp["name"], emp.get("designation") or "", fy,
                     "New (115BAC)" if s["regime"] != "old" else "Old", s["gross"], 0, 0, s["gross"],
                     s["previous_employer_income"], hra, round(s["gross"] + s["previous_employer_income"] - hra, 2),
                     s["standard_deduction"], 0, pt, round(s["standard_deduction"] + pt, 2), max(salary, 0.0),
                     -hp, 0, round(max(salary, 0.0) - hp, 2), round(sum(via_lines.values()), 2), s["taxable"],
                     parts["slab"], parts["rebate"], parts["surcharge"], parts["cess"], s["tax"], 0, s["tax"], s["tds"],
                     s["previous_employer_tds"], s["balance"]])
        for x in s["deductions"]:
            if x["code"] in via_lines:
                via.append([emp["employee_code"] or str(e.id), pan, emp["name"], x["code"].upper(), x["label"],
                            x["declared"], x["counted"]])
    book = excel.Book()
    book.sheet("Form 16 Part B", [
        "Employee ref. no.", "PAN", "Name", "Designation", "Financial year", "Tax regime",
        "Salary u/s 17(1)", "Perquisites u/s 17(2)", "Profits in lieu of salary u/s 17(3)", "Gross salary",
        "Salary from other employers", "Exempt allowances u/s 10 (HRA)", "Total salary",
        "Standard deduction u/s 16(ia)", "Entertainment allowance u/s 16(ii)", "Professional tax u/s 16(iii)",
        "Total deductions u/s 16", "Income chargeable under Salaries", "Income from house property",
        "Income from other sources", "Gross total income", "Chapter VI-A deductions", "Total taxable income",
        "Tax on total income", "Rebate u/s 87A", "Surcharge", "Health & education cess", "Tax payable",
        "Relief u/s 89", "Net tax payable", "TDS by this employer", "TDS by previous employers",
        "Balance (payable / refundable)"], rows)
    book.sheet("Chapter VI-A", ["Employee ref. no.", "PAN", "Name", "Section", "Description", "Gross amount",
                                "Deductible amount"], via)
    book.sheet("Read me", ["Note"], [[READ_ME], ["From the finalised payslips and the accepted declarations, as on "
                                                 "each person's yearly tax statement."]])
    return book.bytes(), {"fy": fy, "people": len(rows)}
