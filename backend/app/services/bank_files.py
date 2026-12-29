"""
Roadmap 26 A: bank upload files in the client bank's own layout.

A layout is a list of columns, each a field (below) with the header the bank wants, plus the separator,
header / total rows, the date format, the file type and the payment-type codes (same bank, NEFT, RTGS, IMPS).
The presets follow the banks' common bulk-salary layouts; banks tune them per client agreement, so each is
marked "check with your bank" and the first real file is checked with the client's bank.

  FIELDS / PRESETS / ensure_presets / clean_layout / pay_type / render(layout, rows, account, value_date)

34 G: Gulf layouts (codes["region"] = "gulf"): IBAN instead of IFSC, the WPS columns (ID, basic, housing, other,
deductions), an optional file line (codes["file_record"]: a header or trailer such as the SIF's SCR) and an
optional extra line per person (codes["after_row"], e.g. the SIF's EVP). All in the existing JSON column.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.payout import BankFileLayout

FIELDS = {
    "name": "Beneficiary name", "account": "Beneficiary account number", "ifsc": "IFSC", "amount": "Amount",
    "narration": "Narration", "code": "Employee code", "email": "Email", "phone": "Mobile", "pay_type": "Payment type",
    "value_date": "Value date", "debit_account": "Debit account number", "bene_code": "Beneficiary code",
    "bank_name": "Beneficiary bank name", "ref": "Payment reference", "blank": "(blank)", "fixed": "(fixed text)",
    # 34 G: Gulf salary files
    "iban": "IBAN", "national_id": "Iqama / national ID (WPS person ID)", "basic": "Basic salary",
    "housing": "Housing allowance", "other_allowances": "Other allowances and earnings", "deductions": "Deductions",
    "bank_code": "Beneficiary bank code (SWIFT / routing)", "employer_id": "Employer MOL / establishment ID",
    "bank_customer_id": "Employer ID at the bank", "currency": "Currency", "period_start": "Pay period start",
    "period_end": "Pay period end", "days": "Days in the period", "fixed_pay": "Fixed pay", "variable_pay": "Variable pay",
    "leave_days": "Unpaid leave days", "overtime": "Overtime pay", "other_variable": "Other variable pay",
    "record_count": "Number of records", "total_amount": "Total amount", "file_ref": "File reference",
    "salary_month": "Salary month (MMYYYY)", "file_date": "File date", "file_time": "File time (HHMM)",
    "company_name": "Company name",
}
AMOUNTS = {"amount", "basic", "housing", "other_allowances", "deductions", "fixed_pay", "variable_pay", "overtime",
           "other_variable", "total_amount"}
INDIA_CODES = ("same_bank", "neft", "rtgs", "imps")
GULF_CODES = ("same_bank", "local")
GULF_COUNTRIES = ("AE", "SA", "QA", "KW", "OM", "BH")
IMPS_LIMIT = 500_000.0
RTGS_FROM = 200_000.0
CHECK = "Check with your bank before the first real file: banks tune their layout per client."
WPS_NOTE = ("From the MoL / SAMA WPS wages file spec (tab-separated: the establishment line, then a line per person). "
            "The bank's own upload may differ: check with your bank before the first run.")
SIF_NOTE = ("From the Emirates NBD group's SIF guide (EDR per person, EVP when there is variable pay, SCR last; "
            "named employer id + date + time .SIF). Check with your bank before the first run.")


def _cols(*pairs):
    return [{"field": f, "header": h} for f, h in pairs]


def _wps(bank: str, preset: str, name: str) -> dict:
    """A Saudi WPS payroll file for one bank (its SARIE id in [DEST-ID])."""
    return {"preset": preset, "name": name, "separator": "\t", "header_row": False, "file_type": "txt",
            "date_format": "%Y%m%d", "note": WPS_NOTE,
            "codes": {"same_bank": "", "local": "", "region": "gulf", "country": "SA", "decimal": ".",
                      "file_record": {"position": "first", "columns": [
                          {"field": "fixed", "header": "[DEST-ID]", "fixed": bank},
                          {"field": "bank_customer_id", "header": "[ESTB-ID]"},
                          {"field": "debit_account", "header": "[BANK-ACC]"},
                          {"field": "currency", "header": "[32A-CCY]"},
                          {"field": "value_date", "header": "[32A-VAL]"},
                          {"field": "total_amount", "header": "[32A-AMT]"},
                          {"field": "blank", "header": "[D-DATE]"},
                          {"field": "file_ref", "header": "[FILE-REF]"},
                          {"field": "blank", "header": "[FILE-REJCDE]"},
                          {"field": "employer_id", "header": "[MOL-ESTBID]"}]}},
            "columns": _cols(("amount", "[32B-AMT]"), ("iban", "[59-ACC]"), ("name", "[59-NAME]"),
                             ("bank_code", "[57-BANK]"), ("narration", "[70-DET]"), ("blank", "[RET-CODE]"),
                             ("basic", "[MOL-BAS]"), ("housing", "[MOL-HAL]"), ("other_allowances", "[MOL-OEA]"),
                             ("deductions", "[MOL-DED]"), ("national_id", "[MOL-ID]"), ("blank", "[TRN-REF]"),
                             ("blank", "[TRN-STATUS]"), ("blank", "[TRN-DATE]"))}


PRESETS = [
    {"preset": "generic", "name": "Generic NEFT (CSV)", "separator": ",", "header_row": True, "file_type": "csv",
     "date_format": "%d-%m-%Y", "codes": {"same_bank": "NEFT", "neft": "NEFT", "rtgs": "RTGS", "imps": "IMPS"},
     "columns": _cols(("name", "Beneficiary Name"), ("account", "Account Number"), ("ifsc", "IFSC"), ("amount", "Amount"),
                      ("narration", "Narration"), ("code", "Employee Code"))},
    {"preset": "hdfc", "name": "HDFC Bank (ENet bulk upload)", "separator": ",", "header_row": False, "file_type": "csv",
     "date_format": "%d/%m/%Y", "codes": {"same_bank": "I", "neft": "N", "rtgs": "R", "imps": "M"},
     "columns": _cols(("pay_type", "Transaction Type"), ("bene_code", "Beneficiary Code"),
                      ("account", "Beneficiary Account Number"), ("amount", "Instrument Amount"),
                      ("name", "Beneficiary Name"), ("blank", "Drawee Location"), ("blank", "Print Location"),
                      ("blank", "Bene Address 1"), ("blank", "Bene Address 2"), ("blank", "Bene Address 3"),
                      ("blank", "Bene Address 4"), ("blank", "Bene Address 5"), ("ref", "Instruction Reference Number"),
                      ("code", "Customer Reference Number"), ("narration", "Payment details 1"),
                      ("blank", "Payment details 2"), ("blank", "Payment details 3"), ("blank", "Payment details 4"),
                      ("blank", "Payment details 5"), ("blank", "Payment details 6"), ("blank", "Payment details 7"),
                      ("blank", "Cheque Number"), ("value_date", "Chq / Trn Date"), ("blank", "MICR Number"),
                      ("ifsc", "IFC Code"), ("bank_name", "Beneficiary Bank Name"), ("blank", "Beneficiary Bank Branch Name"),
                      ("email", "Beneficiary email id"))},
    {"preset": "icici", "name": "ICICI Bank (CIB bulk payment)", "separator": ",", "header_row": True, "file_type": "csv",
     "date_format": "%d/%m/%Y", "codes": {"same_bank": "I", "neft": "N", "rtgs": "R", "imps": "M"},
     "columns": _cols(("debit_account", "Debit Ac No"), ("account", "Beneficiary Ac No"), ("name", "Beneficiary Name"),
                      ("amount", "Amt"), ("pay_type", "Pay Mod"), ("value_date", "Date"), ("ifsc", "IFSC"),
                      ("blank", "Payable Location"), ("blank", "Print Location"), ("phone", "Bene Mobile No."),
                      ("email", "Bene Email ID"), ("blank", "Bene add1"), ("blank", "Bene add2"),
                      ("blank", "Bene add3"), ("blank", "Bene add4"), ("code", "Add Details 1"),
                      ("narration", "Remarks"))},
    {"preset": "sbi", "name": "State Bank of India (CMP bulk)", "separator": ",", "header_row": True, "file_type": "csv",
     "date_format": "%d/%m/%Y", "codes": {"same_bank": "DCR", "neft": "NEFT", "rtgs": "RTGS", "imps": "IMPS"},
     "columns": _cols(("name", "Beneficiary Name"), ("account", "Beneficiary Account No"), ("ifsc", "IFSC Code"),
                      ("amount", "Amount"), ("pay_type", "Payment Mode"), ("value_date", "Value Date"),
                      ("debit_account", "Debit Account No"), ("narration", "Narration"), ("code", "Reference"))},
    {"preset": "axis", "name": "Axis Bank (bulk upload)", "separator": ",", "header_row": True, "file_type": "csv",
     "date_format": "%d-%m-%Y", "codes": {"same_bank": "FT", "neft": "NEFT", "rtgs": "RTGS", "imps": "IMPS"},
     "columns": _cols(("pay_type", "Payment Mode"), ("debit_account", "Corporate Account No"), ("name", "Beneficiary Name"),
                      ("account", "Beneficiary Account No"), ("ifsc", "IFSC Code"), ("amount", "Amount"),
                      ("value_date", "Value Date"), ("narration", "Narration"), ("code", "Customer Reference No"),
                      ("email", "Beneficiary Email"))},
    {"preset": "kotak", "name": "Kotak Mahindra Bank (bulk)", "separator": ",", "header_row": True, "file_type": "csv",
     "date_format": "%d/%m/%Y", "codes": {"same_bank": "IFT", "neft": "NEFT", "rtgs": "RTGS", "imps": "IMPS"},
     "columns": _cols(("pay_type", "Payment Type"), ("ref", "Payment Ref No"), ("value_date", "Payment Date"),
                      ("debit_account", "Dr Ac No"), ("amount", "Amount"), ("name", "Bene Name"),
                      ("account", "Bene Acc No"), ("ifsc", "Bene IFSC"), ("narration", "Narration"),
                      ("code", "Bene Code"), ("email", "Bene Email"))},
    # 34 G: Saudi banks (MoL / SAMA WPS wages file) and Emirates NBD's SIF
    _wps("RJHI", "alrajhi", "Al Rajhi Bank (Saudi WPS payroll file)"),
    _wps("NCBK", "snb", "Saudi National Bank, SNB / AlAhli (Saudi WPS payroll file)"),
    _wps("SABB", "sab", "Saudi Awwal Bank, SAB / SABB (Saudi WPS payroll file)"),
    _wps("RIBL", "riyad", "Riyad Bank (Saudi WPS payroll file)"),
    {"preset": "enbd_sif", "name": "Emirates NBD (UAE WPS SIF)", "separator": ",", "header_row": False,
     "file_type": "txt", "date_format": "%Y-%m-%d", "note": SIF_NOTE,
     "codes": {"same_bank": "", "local": "", "region": "gulf", "country": "AE", "decimal": ".", "sif_name": True,
               "after_row": {"when": "variable_pay", "columns": [
                   {"field": "fixed", "header": "Record type", "fixed": "EVP"},
                   {"field": "national_id", "header": "Employee unique ID", "pad": 14},
                   {"field": "bank_code", "header": "Routing code of the agent"},
                   {"field": "fixed", "header": "Housing allowance", "fixed": "0.00"},
                   {"field": "fixed", "header": "Conveyance allowance", "fixed": "0.00"},
                   {"field": "fixed", "header": "Medical allowance", "fixed": "0.00"},
                   {"field": "fixed", "header": "Annual passage allowance", "fixed": "0.00"},
                   {"field": "overtime", "header": "Overtime allowances"},
                   {"field": "other_variable", "header": "All other allowances"},
                   {"field": "fixed", "header": "Leave encashment", "fixed": "0.00"}]},
               "file_record": {"position": "last", "columns": [
                   {"field": "fixed", "header": "Record type", "fixed": "SCR"},
                   {"field": "employer_id", "header": "Employer unique ID", "pad": 13},
                   {"field": "fixed", "header": "Bank code of the employer", "fixed": "302620122"},
                   {"field": "file_date", "header": "File creation date"},
                   {"field": "file_time", "header": "File creation time"},
                   {"field": "salary_month", "header": "Salary month"},
                   {"field": "record_count", "header": "EDR count"},
                   {"field": "total_amount", "header": "Total salary"},
                   {"field": "currency", "header": "Payment currency"},
                   {"field": "file_ref", "header": "Employer reference"}]}},
     "columns": [{"field": "fixed", "header": "Record type", "fixed": "EDR"},
                 {"field": "national_id", "header": "Employee unique ID", "pad": 14},
                 {"field": "bank_code", "header": "Agent ID (routing code)"},
                 {"field": "iban", "header": "Employee account with agent"},
                 {"field": "period_start", "header": "Pay start date"},
                 {"field": "period_end", "header": "Pay end date"},
                 {"field": "days", "header": "Days in period"},
                 {"field": "fixed_pay", "header": "Income fixed component"},
                 {"field": "variable_pay", "header": "Income variable component"},
                 {"field": "leave_days", "header": "Days on leave for period"}]},
    # §79: Jamaican salary uploads (JMD; "ifsc" carries the bank and branch code, e.g. 077035). CHECK applies.
    {"preset": "jm_ncb", "name": "NCB Jamaica (e-Link payroll upload)", "separator": ",", "header_row": False,
     "file_type": "csv", "date_format": "%d/%m/%Y", "codes": {"same_bank": "NCB", "neft": "ACH", "rtgs": "RTGS", "imps": "ACH"},
     "columns": _cols(("code", "Employee ID"), ("name", "Employee Name"), ("account", "Account Number"),
                      ("ifsc", "Bank and Branch Code"), ("amount", "Amount"))},
    {"preset": "jm_jn", "name": "JN Bank Jamaica (JN LIVE payroll CSV)", "separator": ",", "header_row": True,
     "file_type": "csv", "date_format": "%d/%m/%Y", "codes": {"same_bank": "JN", "neft": "ACH", "rtgs": "RTGS", "imps": "ACH"},
     "columns": _cols(("name", "Beneficiary Name"), ("account", "Account Number"), ("ifsc", "Bank and Branch Code"),
                      ("amount", "Amount"), ("narration", "Description"), ("code", "Reference"))},
    {"preset": "jm_scotia", "name": "Scotiabank Jamaica (payroll CSV)", "separator": ",", "header_row": True,
     "file_type": "csv", "date_format": "%d/%m/%Y", "codes": {"same_bank": "BNS", "neft": "ACH", "rtgs": "RTGS", "imps": "ACH"},
     "columns": _cols(("name", "Payee Name"), ("account", "Payee Account"), ("ifsc", "Bank and Transit Number"),
                      ("amount", "Amount"), ("value_date", "Payment Date"), ("code", "Payee Reference"),
                      ("narration", "Description"))},
    {"preset": "jm_ach", "name": "Jamaica ACH, generic (CSV)", "separator": ",", "header_row": True,
     "file_type": "csv", "date_format": "%Y-%m-%d", "codes": {"same_bank": "ON-US", "neft": "ACH", "rtgs": "RTGS", "imps": "ACH"},
     "columns": _cols(("name", "Receiver Name"), ("account", "Receiver Account"), ("ifsc", "Receiving Bank and Branch"),
                      ("amount", "Amount (JMD)"), ("pay_type", "Payment Type"), ("value_date", "Settlement Date"),
                      ("ref", "Individual ID"), ("narration", "Description"))},
]
# Saudi IBAN: characters 5-6 are the bank; its SARIE id for [57-BANK]
SA_IBAN_BANKS = {"05": "INMA", "10": "NCBK", "15": "ALBI", "20": "RIBL", "30": "ARNB", "40": "SAMB", "45": "SABB",
                 "50": "AAAL", "55": "BSFR", "60": "BJAZ", "65": "SIBC", "80": "RJHI"}
IBAN_LENGTHS = {"SA": 24, "AE": 23, "QA": 29, "KW": 30, "BH": 22, "OM": 23}


# ─────────────────────────────────────────────────────────────── IBAN

def iban_problem(iban: str | None, country: str | None = None) -> str | None:
    """None when the IBAN is right: its country's length (SA 24, AE 23, ...) and the mod-97 check digits."""
    s = re.sub(r"\s", "", iban or "").upper()
    if not s:
        return "No IBAN"
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", s):
        return "Not an IBAN (2 letters, 2 check digits, then the account)"
    want = IBAN_LENGTHS.get(s[:2])
    if want and len(s) != want:
        return f"A {s[:2]} IBAN has {want} characters ({s[:2]} + {want - 2}), this one {len(s)}"
    if country and country in IBAN_LENGTHS and s[:2] != country:              # WPS pays local accounts only
        return f"A {s[:2]} IBAN for a {country} payroll"
    n = int("".join(str(int(ch, 36)) for ch in s[4:] + s[:4]))
    if n % 97 != 1:
        return "The IBAN's check digits are wrong (a typing mistake?)"
    return None


def iban_bank(iban: str | None) -> str:
    """The bank part of an IBAN: SA 2 characters, AE 3 (else 4)."""
    s = re.sub(r"\s", "", iban or "").upper()
    return s[4:6] if s[:2] == "SA" else s[4:7] if s[:2] == "AE" else s[4:8]


def region(layout) -> str:
    codes = (layout.get("codes") if isinstance(layout, dict) else layout.codes) or {}
    return "gulf" if codes.get("region") == "gulf" else "india"


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def ensure_presets(db: Session) -> None:
    have = {p for (p,) in db.query(BankFileLayout.preset).filter(BankFileLayout.preset.isnot(None))}
    added = False
    for p in PRESETS:
        if p["preset"] not in have:
            db.add(BankFileLayout(**{k: v for k, v in p.items() if k != "note"}, total_row=False,
                                  note=p.get("note") or CHECK, is_active=True))
            added = True
    if added:
        db.commit()


def layout_view(l: BankFileLayout) -> dict:
    return {"id": l.id, "name": l.name, "preset": l.preset, "columns": l.columns or [], "separator": l.separator,
            "header_row": l.header_row, "total_row": l.total_row, "date_format": l.date_format,
            "file_type": l.file_type, "codes": l.codes or {}, "note": l.note, "is_active": l.is_active,
            "region": region(l), "country": (l.codes or {}).get("country") or None,
            "response": response_spec(l)}


def layouts(db: Session) -> list[dict]:
    ensure_presets(db)
    return [layout_view(l) for l in db.query(BankFileLayout).order_by(BankFileLayout.preset.is_(None),
                                                                        BankFileLayout.id)]


def _clean_columns(cols, loc: list) -> list[dict]:
    if not isinstance(cols, list) or not cols or len(cols) > 60:
        raise _err(loc, "Between 1 and 60 columns")
    out = []
    for i, c in enumerate(cols):
        f = (c or {}).get("field")
        if f not in FIELDS:
            raise _err([*loc, i, "field"], "One of the fields")
        header = str(c.get("header") or FIELDS[f]).strip()[:60]
        col = {"field": f, "header": header}
        if f == "fixed":
            col["fixed"] = str(c.get("fixed") or "").strip()[:60]
        if c.get("pad"):
            try:
                pad = int(c["pad"])
            except (TypeError, ValueError):
                raise _err([*loc, i, "pad"], "A width, 1 to 35") from None
            if not 1 <= pad <= 35:
                raise _err([*loc, i, "pad"], "A width, 1 to 35")
            col["pad"] = pad                                  # zeros on the left up to this width
        out.append(col)
    return out


def clean_layout(data: dict) -> dict:
    name = str(data.get("name") or "").strip()[:80]
    if len(name) < 2:
        raise _err(["name"], "A name, e.g. Our HDFC layout")
    out = _clean_columns(data.get("columns"), ["columns"])
    given = data.get("codes") or {}
    gulf = given.get("region") == "gulf"
    have = {c["field"] for c in out}
    if gulf:
        if "iban" not in have:
            raise _err(["columns"], "A Gulf layout needs the IBAN column")
        if not have & {"amount", "fixed_pay"}:
            raise _err(["columns"], "A Gulf layout needs the amount (or fixed pay) column")
    else:
        for need in ("account", "ifsc", "amount"):
            if need not in have:
                raise _err(["columns"], f"A layout needs the {FIELDS[need].lower()} column")
    sep = data.get("separator") or ","
    if sep not in (",", "|", ";", "\t", "^", "~"):
        raise _err(["separator"], "Comma, pipe, semicolon, tab, ^ or ~")
    file_type = data.get("file_type") or "csv"
    if file_type not in ("csv", "txt", "xlsx"):
        raise _err(["file_type"], "csv, txt or xlsx")
    fmt = str(data.get("date_format") or "%d/%m/%Y")
    try:
        date(2026, 1, 31).strftime(fmt)
    except ValueError:
        raise _err(["date_format"], "A date format such as %d/%m/%Y") from None
    codes = {k: str(given.get(k) or "").strip()[:10] for k in (GULF_CODES if gulf else INDIA_CODES)}
    if gulf:
        country = str(given.get("country") or "").upper()
        if country and country not in GULF_COUNTRIES:
            raise _err(["codes", "country"], "AE, SA, QA, KW, OM or BH")
        codes.update({"region": "gulf", "country": country or None,
                      "decimal": "," if given.get("decimal") == "," else ".", "sif_name": bool(given.get("sif_name"))})
        fr = given.get("file_record")
        if fr:
            if (fr or {}).get("position") not in ("first", "last"):
                raise _err(["codes", "file_record", "position"], "first or last")
            codes["file_record"] = {"position": fr["position"],
                                    "columns": _clean_columns(fr.get("columns"), ["codes", "file_record", "columns"])}
        ar = given.get("after_row")
        if ar:
            if (ar or {}).get("when") not in AMOUNTS:
                raise _err(["codes", "after_row", "when"], "An amount field")
            codes["after_row"] = {"when": ar["when"],
                                  "columns": _clean_columns(ar.get("columns"), ["codes", "after_row", "columns"])}
    return {"name": name, "columns": out, "separator": sep, "header_row": bool(data.get("header_row", True)),
            "total_row": bool(data.get("total_row", False)), "date_format": fmt, "file_type": file_type,
            "codes": codes, "note": (str(data.get("note") or "").strip()[:300]) or None}


# Phase 7: the bank's response file. A row is matched on the field the bank echoes (our reference, the employee code
# or the WPS person ID) and the amount; its status word says paid or failed.
RESPONSE_MATCH = ("ref", "code", "national_id")
RESPONSE_COLUMNS = {"match": "Reference", "status": "Status", "utr": "UTR", "reason": "Reason", "amount": "Amount"}
RESPONSE_PAID = ["paid", "success", "successful", "processed", "credited", "completed", "executed"]
RESPONSE_FAILED = ["failed", "failure", "rejected", "returned", "error", "cancelled", "unpaid"]


def response_spec(layout, gulf_format: str | None = None) -> dict:
    """The response file for files in this layout (a Gulf WPS or list file: matched on the WPS person ID)."""
    saved = (getattr(layout, "response", None) if layout is not None else None) or {}
    fields = {c["field"] for c in (layout.columns or [])} if layout is not None else set()
    auto = ("national_id" if gulf_format in ("sif", "list") or "national_id" in fields
            else "ref" if "ref" in fields else "code")
    return {"match": saved.get("match") if saved.get("match") in RESPONSE_MATCH else auto,
            "columns": {**RESPONSE_COLUMNS, **{k: v for k, v in (saved.get("columns") or {}).items()
                                               if k in RESPONSE_COLUMNS and v}},
            "paid": saved.get("paid") or RESPONSE_PAID, "failed": saved.get("failed") or RESPONSE_FAILED}


def clean_response(raw) -> dict | None:
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise _err(["response"], "The response file's columns")
    out = {}
    if raw.get("match"):
        if raw["match"] not in RESPONSE_MATCH:
            raise _err(["response", "match"], "Our reference, the employee code or the WPS person ID")
        out["match"] = raw["match"]
    cols = raw.get("columns") or {}
    if not isinstance(cols, dict):
        raise _err(["response", "columns"], "The column headers")
    out["columns"] = {k: str(cols[k]).strip()[:60] for k in RESPONSE_COLUMNS if str(cols.get(k) or "").strip()}
    for k in ("paid", "failed"):
        words = raw.get(k) or []
        if not isinstance(words, list) or len(words) > 20 or any(not str(w).strip() for w in words):
            raise _err(["response", k], "Up to 20 words")
        if words:
            out[k] = sorted({str(w).strip().lower()[:30] for w in words})
    return out or None


def pay_type(amount: float, bene_ifsc: str | None, debit_ifsc: str | None) -> str:
    """same_bank / imps / neft / rtgs: same bank when the IFSC's bank code (first 4) matches the debit account's;
    IMPS up to 5 lakh, else RTGS (2 lakh and over)."""
    if bene_ifsc and debit_ifsc and bene_ifsc[:4].upper() == debit_ifsc[:4].upper():
        return "same_bank"
    if amount <= IMPS_LIMIT:
        return "imps"
    return "rtgs" if amount >= RTGS_FROM else "neft"


def _money(v, dp: int, dec: str) -> str:
    s = f"{round(float(v or 0), dp):.{dp}f}"
    return s.replace(".", ",") if dec == "," else s


def _line(cols: list[dict], vals: dict, dp: int, dec: str) -> list[str]:
    out = []
    for c in cols:
        f = c["field"]
        if f == "fixed":
            out.append(c.get("fixed") or "")
            continue
        v = vals.get(f)
        s = _money(v, dp, dec) if f in AMOUNTS and v not in (None, "") else str(v or "")
        if c.get("pad") and s:
            s = s.rjust(int(c["pad"]), "0")
        out.append(s)
    return out


def render(layout: BankFileLayout, rows: list[dict], debit_account: str | None, debit_ifsc: str | None,
           value_date: date, ctx: dict | None = None) -> tuple[bytes, str]:
    """rows: [{name, account, ifsc, amount, narration, code, email, phone, bank_name, ref, bene_code}] (Gulf: also
    iban, national_id, basic, housing, ...). ctx (Gulf): the file's values {employer_id, bank_customer_id, currency,
    dp, file_ref, salary_month, company_name, now}. Returns (bytes, extension)."""
    codes = layout.codes or {}
    gulf = codes.get("region") == "gulf"
    ctx = ctx or {}
    dp = int(ctx.get("dp") or 2)
    dec = codes.get("decimal") or "."
    now = ctx.get("now") or datetime.now()
    total_amount = round(sum(float(r.get("amount") or 0) for r in rows), dp)
    common = {**{k: v for k, v in ctx.items() if k not in ("dp", "now")},
              "value_date": value_date.strftime(layout.date_format), "debit_account": debit_account or "",
              "blank": "", "record_count": str(len(rows)), "total_amount": total_amount,
              "file_date": now.strftime(layout.date_format), "file_time": now.strftime("%H%M")}
    table = []
    after = codes.get("after_row") if gulf else None
    for r in rows:
        if gulf:
            same = debit_account and iban_bank(r.get("iban")) == iban_bank(debit_account)
            kind = "same_bank" if same else "local"
        else:
            kind = pay_type(float(r["amount"]), r.get("ifsc"), debit_ifsc)
        vals = {**common, **r, "pay_type": codes.get(kind) or kind.upper()}
        for k in ("period_start", "period_end"):
            if isinstance(vals.get(k), date):
                vals[k] = vals[k].strftime(layout.date_format)
        table.append(_line(layout.columns or [], vals, dp, dec))
        if after and float(r.get(after["when"]) or 0) > 0:
            table.append(_line(after["columns"], vals, dp, dec))
    header = [c["header"] for c in (layout.columns or [])]
    total = None
    if layout.total_row:
        total = ["" for _ in header]
        for i, c in enumerate(layout.columns or []):
            if c["field"] == "amount":
                total[i] = _money(total_amount, dp, dec)
            elif c["field"] == "name":
                total[i] = f"TOTAL ({len(rows)})"
    fr = codes.get("file_record") if gulf else None
    file_line = _line(fr["columns"], common, dp, dec) if fr else None
    first = [file_line] if fr and fr["position"] == "first" else []
    last = [file_line] if fr and fr["position"] == "last" else []
    if layout.file_type == "xlsx":
        from app.services import excel
        book = excel.Book()
        book.sheet("Payments", header, first + table + ([total] if total else []) + last)
        return book.bytes(), "xlsx"
    from app.services.excel import csv_safe
    out = io.StringIO()
    w = csv.writer(out, delimiter=layout.separator, lineterminator="\r\n")
    for row in first:
        w.writerow([csv_safe(v) for v in row])
    if layout.header_row:
        w.writerow(header)
    for row in table:
        w.writerow([csv_safe(v) for v in row])
    if total:
        w.writerow(total)
    for row in last:
        w.writerow([csv_safe(v) for v in row])
    return out.getvalue().encode("utf-8"), ("txt" if layout.file_type == "txt" else "csv")
