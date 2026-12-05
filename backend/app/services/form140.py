"""
Roadmap 28 H: the non-salary TDS statement as the text file Protean's FVU validates, in "File Format for Non-Salary
TDS File - Form Number 140 (26Q) - Q1 to Q4 (Version 1.1) for Tax Year 2026-27 and onwards" (Protean, read
2026-11-27). The same record shapes as Form 138 (form138.py): FH (file type NS1), BH (form 140), CD, DD; a DD also
carries the rate (4 decimals), the section code (Annexure 2: 1023 / 1024 contract work, 1026 technical, 1027
professional) and a remark (Annexure 6: A lower-deduction certificate, C no PAN).
"""
from __future__ import annotations

import calendar
from datetime import date

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.services import form138
from app.services.form138 import PAN_RE, amount, ddmmyyyy, record, rupees, state_code, text


def build(db: Session, entity, fy_start: int, quarter: int, seq: int, previous_token: str | None = None,
          created: date | None = None) -> tuple[str, dict]:
    import re

    from app.services import payee_tds, statutory_dues
    if fy_start < 2026:
        raise HTTPException(409, "Form 140 is for tax year 2026-27 onwards; earlier years use the 1961 Act's 26Q "
                                 "(prepare it in Protean's RPU)")
    ded = form138.deductor_of(entity)
    gaps = form138.missing(ded)
    if gaps:
        raise HTTPException(409, "Fill in the TDS deductor details first: " + ", ".join(gaps))
    token = re.sub(r"\D", "", previous_token or "")
    if previous_token and len(token) != 15:
        raise form138._err(["previous_token"], "The 15-digit token number of the previous regular statement")
    data = payee_tds.return_rows(db, fy_start, quarter)
    months = statutory_dues.quarter_months(fy_start, quarter)
    first = date(*months[0], 1)
    last = date(*months[-1], calendar.monthrange(*months[-1])[1])
    bills = [b for b in data["bills"] if b["tds"] > 0]
    challans = sorted(data["challans"], key=lambda c: (c["month"], c["paid_on"], c["cin"]))
    left = {i: float(c["amount"]) for i, c in enumerate(challans)}
    mapped: dict[int, list] = {i: [] for i in range(len(challans))}
    unmapped = []
    for b in bills:
        idx = next((i for i, c in enumerate(challans) if c["month"] == b["month"] and left[i] + 0.004 >= b["tds"]), None)
        if idx is None:
            idx = next((i for i, c in enumerate(challans) if c["month"] == b["month"]), None)
        if idx is None:
            unmapped.append(b)
            continue
        mapped[idx].append(b)
        left[idx] -= b["tds"]
    if unmapped:
        names = ", ".join(sorted({f"{u['payee']} ({u['month']})" for u in unmapped})[:8])
        raise HTTPException(409, f"No TDS challan (contractors / fees) for {names}: add the challans first")
    used = [i for i in range(len(challans)) if mapped[i]]
    if not used:
        raise HTTPException(409, "No TDS on contractors or fees in this quarter: Form 140 needs at least one deductee")
    created = created or date.today()
    tax_year = f"{fy_start}{str(fy_start + 1)[-2:]}"
    ay = f"{fy_start + 1}{str(fy_start + 2)[-2:]}"
    lines, n = [], 0

    def add(kind, values):
        nonlocal n
        n += 1
        values[1] = str(n)
        lines.append(record(kind, values))
    add("FH", {2: "FH", 3: "NS1", 4: "R", 5: ddmmyyyy(created), 6: str(seq), 7: "D", 8: ded["tan"], 9: "1",
               10: form138.RPU_NAME})
    total_deposit = sum(round(float(challans[i]["amount"])) for i in used)
    add("BH", {2: "BH", 3: "1", 4: str(len(used)), 5: "140", 9: token, 13: ded["tan"], 15: ded["pan"], 16: ay,
               17: tax_year, 18: f"Q{quarter}", 19: text(ded["name"], 75), 20: "INDIA", 21: text(ded["address1"], 25),
               22: text(ded.get("address2"), 25), 23: text(ded.get("address3"), 25), 24: text(ded.get("address4"), 25),
               25: text(ded.get("address5"), 25), 26: state_code(ded["state"]), 27: ded["pin"],
               28: text(ded["email"], 75), 29: "91", 30: ded["phone"], 32: ded["deductor_type"],
               33: text(ded["person_name"], 75), 34: text(ded["person_designation"], 20),
               35: text(ded["person_address1"], 25), 40: state_code(ded["person_state"]), 41: ded["person_pin"],
               42: text(ded["person_email"], 75), 43: "INDIA", 44: "91", 45: ded["person_phone"],
               47: f"{total_deposit:.0f}.00", 52: "Y" if token else "N", 59: ded["person_pan"],
               69: (ded.get("gstin") or "").upper()})
    dd_no = 0
    for cd_no, i in enumerate(used, 1):
        c = challans[i]
        rows = mapped[i]
        paid_on = date.fromisoformat(c["paid_on"])
        tds_sum = round(sum(b["tds"] for b in rows), 2)
        add("CD", {2: "CD", 3: "1", 4: str(cd_no), 5: str(len(rows)), 6: "N", 8: rupees(c["amount"]), 9: "0.00",
                   10: "0.00", 11: "0.00", 12: rupees(c["amount"]), 13: "C", 15: c["bsr_code"],
                   17: str(int(c["serial"])), 19: ddmmyyyy(paid_on), 21: amount(tds_sum), 22: amount(tds_sum),
                   23: form138.MINOR_HEAD, 24: "0.00", 25: "0.00"})
        for b in rows:
            dd_no += 1
            pan = b["pan"] if PAN_RE.match(b["pan"] or "") else "PANNOTAVBL"
            on = min(max(date.fromisoformat(b["date"]), first), last)
            remark = "C" if pan == "PANNOTAVBL" else (b["remark"] if b["remark"] in ("A",) else "")
            add("DD", {2: "DD", 3: "1", 4: str(dd_no), 5: str(cd_no), 6: "O", 8: pan, 9: text(b["payee"], 75),
                       15: b["section_code"], 18: "Y", 19: ddmmyyyy(on), 20: amount(b["amount"]),
                       24: amount(b["tds"]), 25: amount(b["tds"]), 27: ddmmyyyy(on), 28: f"{float(b['rate']):.4f}",
                       32: remark, 33: (b.get("certificate") or "") if remark == "A" else ""})
    body = "\r\n".join(lines) + "\r\n"
    return body, {"lines": n, "challans": len(used), "deductees": dd_no, "tds": round(sum(b["tds"] for b in bills), 2),
                  "deposit": float(total_deposit), "tax_year": tax_year, "quarter": quarter}
