"""
Roadmap 26 B: the salary TDS statement as the text file Protean's FVU validates, in "File Format for Salary TDS
File - Form Number 138 (24Q) - Q1 to Q3 (Version 1.1) for Tax Year 2026-27 onwards" (Protean, read 2026-11-27).
Q4's format is not released yet; earlier years (the 1961 Act's 24Q) are not made here.

ASCII, one record a line ending CRLF, "^" between fields (a record has one "^" fewer than its fields), amounts with
2 decimals (challan totals: whole rupees + ".00"), dates ddmmyyyy. Records: FH (18 fields), BH (72), then each CD
(30) followed by its DD (45). DDs: one per person and month with TDS, mapped to that month's challans (CIN).
"""
from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date

from fastapi import HTTPException
from sqlalchemy.orm import Session

RPU_NAME = "HRMS payroll"
FIELDS = {"FH": 18, "BH": 72, "CD": 30, "DD": 45}
SECTION_EMPLOYEE = "1002"            # Annexure 2: payments to employees other than Govt. employees (section 392)
MINOR_HEAD = "200"                   # Annexure 7: TDS payable by taxpayer
STATE_CODES = {
    "ANDAMAN AND NICOBAR ISLANDS": "01", "ANDHRA PRADESH": "02", "ARUNACHAL PRADESH": "03", "ASSAM": "04",
    "BIHAR": "05", "CHANDIGARH": "06", "DADRA & NAGAR HAVELI AND DAMAN & DIU": "07", "DELHI": "09", "GOA": "10",
    "GUJARAT": "11", "HARYANA": "12", "HIMACHAL PRADESH": "13", "JAMMU & KASHMIR": "14", "KARNATAKA": "15",
    "KERALA": "16", "LAKSHWADEEP": "17", "MADHYA PRADESH": "18", "MAHARASHTRA": "19", "MANIPUR": "20",
    "MEGHALAYA": "21", "MIZORAM": "22", "NAGALAND": "23", "ODISHA": "24", "PONDICHERRY": "25", "PUNJAB": "26",
    "RAJASTHAN": "27", "SIKKIM": "28", "TAMIL NADU": "29", "TRIPURA": "30", "UTTAR PRADESH": "31",
    "WEST BENGAL": "32", "CHHATTISGARH": "33", "UTTARAKHAND": "34", "JHARKHAND": "35", "TELANGANA": "36",
    "LADAKH": "37"}
DEDUCTOR_TYPES = {"K": "Company", "M": "Branch / Division of Company", "P": "Association of Person (AOP)",
                  "T": "Association of Person (Trust)", "F": "Firm", "B": "Body of Individuals",
                  "Q": "Individual/HUF", "J": "Artificial Juridical Person", "A": "Central Government",
                  "S": "State Government", "D": "Statutory body (Central Govt.)", "E": "Statutory body (State Govt.)",
                  "G": "Autonomous body (Central Govt.)", "H": "Autonomous body (State Govt.)",
                  "L": "Local Authority (Central Govt.)", "N": "Local Authority (State Govt.)"}
PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
TAN_RE = re.compile(r"^[A-Z]{4}[0-9]{5}[A-Z]$")
# what the deductor block needs (entity.registration["tds_deductor"]); TAN and PAN from the registration itself
DEDUCTOR_FIELDS = {
    "address1": "Address line 1 (flat / door / block)", "address2": "Post office", "address3": "Road / street",
    "address4": "Area / locality", "address5": "District", "state": "State", "pin": "PIN code", "email": "Email",
    "phone": "Phone (10 digits)", "deductor_type": "Deductor category", "person_name": "Responsible person",
    "person_designation": "Their designation", "person_pan": "Their PAN", "person_address1": "Their address line 1",
    "person_state": "Their state", "person_pin": "Their PIN code", "person_email": "Their email",
    "person_phone": "Their phone (10 digits)", "gstin": "GSTIN (optional)"}
REQUIRED = ("address1", "state", "pin", "email", "phone", "deductor_type", "person_name", "person_designation",
            "person_pan", "person_address1", "person_state", "person_pin", "person_email", "person_phone")


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def text(v, size: int) -> str:
    """ASCII only (accents dropped), no "^" or line breaks, at most `size` characters."""
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode()
    s = re.sub(r"[\^\r\n\t]", " ", s)
    return re.sub(r"\s+", " ", s).strip()[:size]


def amount(v) -> str:
    return f"{float(v or 0):.2f}"


def rupees(v) -> str:
    """Challan totals: whole rupees, written with .00."""
    return f"{round(float(v or 0)):.0f}.00"


def ddmmyyyy(d: date) -> str:
    return d.strftime("%d%m%Y")


def state_code(name: str | None) -> str | None:
    if not name:
        return None
    if re.fullmatch(r"\d{2}", str(name)):
        return str(name)
    return STATE_CODES.get(str(name).strip().upper().replace(" & ", " & "))


def record(kind: str, values: dict[int, str]) -> str:
    """The record's fields by number (1-based); the rest empty."""
    n = FIELDS[kind]
    return "^".join(str(values.get(i, "")) for i in range(1, n + 1))


# ─────────────────────────────────────────────────────────────── the deductor's details

def deductor_of(entity) -> dict:
    reg = (entity.registration or {}) if entity is not None else {}
    return {"tan": (reg.get("TAN") or reg.get("tan") or "").upper(), "pan": (reg.get("PAN") or reg.get("pan") or "").upper(),
            "name": (entity.legal_name or entity.name) if entity is not None else "", **(reg.get("tds_deductor") or {})}


def clean_deductor(data: dict) -> dict:
    out = {}
    for k in DEDUCTOR_FIELDS:
        v = str(data.get(k) or "").strip()
        out[k] = v or None
    for k in ("state", "person_state"):
        if out[k] and state_code(out[k]) is None:
            raise _err([k], "A state, as in the list")
    for k in ("pin", "person_pin"):
        if out[k] and not re.fullmatch(r"[1-9]\d{5}", out[k]):
            raise _err([k], "A 6-digit PIN code")
    for k in ("phone", "person_phone"):
        if out[k]:
            digits = re.sub(r"\D", "", out[k])[-10:]
            if len(digits) != 10:
                raise _err([k], "10 digits, without +91")
            out[k] = digits
    for k in ("email", "person_email"):
        if out[k] and not re.fullmatch(r"[^@\s\^]+@[^@\s\^]+\.[^@\s\^]+", out[k]):
            raise _err([k], "An email address")
    if out["person_pan"]:
        out["person_pan"] = out["person_pan"].upper()
        if not PAN_RE.match(out["person_pan"]):
            raise _err(["person_pan"], "A PAN such as ABCDE1234F")
    if out["deductor_type"] and out["deductor_type"] not in DEDUCTOR_TYPES:
        raise _err(["deductor_type"], "One of the categories")
    if out["gstin"] and not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]", out["gstin"].upper()):
        raise _err(["gstin"], "A 15-character GSTIN")
    return out


def missing(ded: dict) -> list[str]:
    out = [DEDUCTOR_FIELDS[k] for k in REQUIRED if not ded.get(k)]
    if not TAN_RE.match(ded.get("tan") or ""):
        out.insert(0, "TAN (Organisation → company → registration)")
    if not (PAN_RE.match(ded.get("pan") or "") or ded.get("pan") == "PANNOTREQD"):
        out.insert(0, "PAN of the company (Organisation → company → registration)")
    return out


# ─────────────────────────────────────────────────────────────── the file

def assign(data: dict) -> tuple[list, dict[int, list], list]:
    """(challans sorted, {challan index: people}, people without a challan): each month's deductees on that month's
    challans, each person whole on one challan, the first with room."""
    people = [p for p in data["people"] if p["tds"] > 0]
    challans = sorted(data["challans"], key=lambda c: (c["month"], c["paid_on"], c["cin"]))
    left = {i: float(c["amount"]) for i, c in enumerate(challans)}
    mapped: dict[int, list] = {i: [] for i in range(len(challans))}
    unmapped = []
    for p in sorted(people, key=lambda x: (x["month"], x["name"])):
        idx = next((i for i, c in enumerate(challans) if c["month"] == p["month"] and left[i] + 0.004 >= p["tds"]), None)
        if idx is None:
            idx = next((i for i, c in enumerate(challans) if c["month"] == p["month"]), None)
        if idx is None:
            unmapped.append(p)
            continue
        mapped[idx].append(p)
        left[idx] -= p["tds"]
    return challans, mapped, unmapped


def build(db: Session, entity, fy_start: int, quarter: int, seq: int, previous_token: str | None = None,
          created: date | None = None) -> tuple[str, dict]:
    """(the file's text, a summary). Raises 422 / 409 with what to fix."""
    from app.services import statutory_dues
    if fy_start < 2026:
        raise HTTPException(409, "Form 138 is for tax year 2026-27 onwards; earlier years use the 1961 Act's 24Q "
                                 "(prepare it in Protean's RPU)")
    if quarter == 4:
        raise HTTPException(409, "Protean has not released Form 138's Q4 file format yet: prepare Q4 in its RPU "
                                 "from the quarter data (Excel) until then")
    ded = deductor_of(entity)
    gaps = missing(ded)
    if gaps:
        raise HTTPException(409, "Fill in the TDS deductor details first: " + ", ".join(gaps))
    token = re.sub(r"\D", "", previous_token or "")
    if previous_token and len(token) != 15:
        raise _err(["previous_token"], "The 15-digit token number of the previous regular statement")
    data = statutory_dues.return_rows(db, fy_start, quarter)
    months = statutory_dues.quarter_months(fy_start, quarter)
    first = date(*months[0], 1)
    last = date(*months[-1], calendar.monthrange(*months[-1])[1])
    people = [p for p in data["people"] if p["tds"] > 0]
    challans, mapped, unmapped = assign(data)
    if unmapped:
        names = ", ".join(sorted({f"{u['name']} ({u['month']})" for u in unmapped})[:8])
        raise HTTPException(409, f"No TDS challan for {names}: add the challans (Dues & challans) first")
    used = [i for i in range(len(challans)) if mapped[i]]
    if not used:
        raise HTTPException(409, "No TDS deducted in this quarter: Form 138 needs at least one deductee")
    created = created or date.today()
    tax_year = f"{fy_start}{str(fy_start + 1)[-2:]}"
    ay = f"{fy_start + 1}{str(fy_start + 2)[-2:]}"
    lines, n = [], 0

    def add(kind, values):
        nonlocal n
        n += 1
        values[1] = str(n)
        lines.append(record(kind, values))
    add("FH", {2: "FH", 3: "SL1", 4: "R", 5: ddmmyyyy(created), 6: str(seq), 7: "D", 8: ded["tan"], 9: "1",
               10: RPU_NAME})
    total_deposit = sum(round(float(challans[i]["amount"])) for i in used)
    add("BH", {2: "BH", 3: "1", 4: str(len(used)), 5: "138", 9: token if token else "", 13: ded["tan"],
               15: ded["pan"], 16: ay, 17: tax_year, 18: f"Q{quarter}", 19: text(ded["name"], 75), 20: "INDIA",
               21: text(ded["address1"], 25), 22: text(ded.get("address2"), 25), 23: text(ded.get("address3"), 25),
               24: text(ded.get("address4"), 25), 25: text(ded.get("address5"), 25), 26: state_code(ded["state"]),
               27: ded["pin"], 28: text(ded["email"], 75), 29: "91", 30: ded["phone"], 32: ded["deductor_type"],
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
        tds_sum = round(sum(p["tds"] for p in rows), 2)
        add("CD", {2: "CD", 3: "1", 4: str(cd_no), 5: str(len(rows)), 6: "N", 8: rupees(c["amount"]), 9: "0.00",
                   10: "0.00", 11: "0.00", 12: rupees(c["amount"]), 13: "C", 15: c["bsr_code"],
                   17: str(int(c["serial"])), 19: ddmmyyyy(paid_on), 21: amount(tds_sum), 22: amount(tds_sum),
                   23: MINOR_HEAD, 24: "0.00", 25: "0.00"})
        for p in rows:
            dd_no += 1
            pan = p["pan"] if PAN_RE.match(p["pan"] or "") else "PANNOTAVBL"
            on = min(max(date.fromisoformat(p["paid_on"]), first), last)
            add("DD", {2: "DD", 3: "1", 4: str(dd_no), 5: str(cd_no), 6: "O", 8: pan, 9: text(p["name"], 75),
                       15: SECTION_EMPLOYEE, 18: "Y", 19: ddmmyyyy(on), 20: amount(max(p["paid"], 0.01)),
                       24: amount(p["tds"]), 25: amount(p["tds"]), 27: ddmmyyyy(on), 29: ddmmyyyy(paid_on),
                       32: "C" if pan == "PANNOTAVBL" else ""})
    body = "\r\n".join(lines) + "\r\n"
    return body, {"lines": n, "challans": len(used), "deductees": dd_no, "tds": round(sum(p["tds"] for p in people), 2),
                  "deposit": float(total_deposit), "tax_year": tax_year, "quarter": quarter}
