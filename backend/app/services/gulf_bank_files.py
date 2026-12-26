"""
34 G / Phase 7: a Gulf company's salary file, made only from an approved payment batch (services/payouts.py).

  settings_of / save_settings   the paying IBAN, the bank layout and the limits (company_bank_accounts, as India's),
                                the employer's IDs and the file format (app_settings "gulf_bank_files")
  file_format                   sif (UAE, Qatar, Oman WPS), layout (the bank's own; Saudi Arabia) or list (Kuwait,
                                Bahrain salary list)
  person_problem                why a person can't be paid by the company's file (no WPS ID, a wrong IBAN, ...)
  people(db, ent, year, month)  the month's final pay as layout rows, and who is left out
  sif_text / qatar_sif_text / oman_sif_text / salary_list_text   the WPS and list formats from payslip rows
  batch_file(db, ent, rows, year, month, now, value_date)        (file name, bytes, media type) of a batch
"""
from __future__ import annotations

import calendar
import csv
import io
import json
import re
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.app_setting import AppSetting
from app.models.org import LegalEntity
from app.models.payout import BankFileLayout
from app.services import bank_files, excel, gulf_payroll, india_compliance, statutory_files

KEY = "gulf_bank_files"
COUNTRY_OF_PACK = {"uae": "AE", "ksa": "SA", "qatar": "QA", "kuwait": "KW", "oman": "OM", "bahrain": "BH"}
FORMATS_OF_PACK = {"uae": ("sif", "layout"), "qatar": ("sif", "layout"), "oman": ("sif", "layout"),
                   "ksa": ("layout",), "kuwait": ("list", "layout"), "bahrain": ("list", "layout")}
FORMAT_LABELS = {"sif": "WPS salary file (SIF)", "layout": "The bank's own layout", "list": "Bank salary list"}


def _err(loc: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", loc], "msg": msg, "type": "value_error"}])


def _all(db: Session) -> dict:
    row = db.get(AppSetting, KEY)
    try:
        return json.loads(row.value) if row and row.value else {}
    except ValueError:
        return {}


def mol_id(ent: LegalEntity, saved: dict | None = None) -> str:
    """The employer's MOL / establishment ID: as saved here, else the WPS ids on the country rules, else a
    registration line named MOL / MOHRE / establishment."""
    if (saved or {}).get("mol_id"):
        return saved["mol_id"]
    rules = india_compliance.rules_of(ent)
    for k in ("wps_employer_id", "wps_payer_id"):
        if rules.get(k):
            return str(rules[k])
    for k, v in (ent.registration or {}).items():
        if re.search(r"mol|mohre|establishment", str(k), re.I) and v:
            return str(v).strip()
    return ""


def file_format(db: Session, ent: LegalEntity, saved: dict | None = None) -> str:
    allowed = FORMATS_OF_PACK.get(ent.payroll_pack, ("layout",))
    s = saved if saved is not None else (_all(db).get(str(ent.id)) or {})
    return s.get("file_format") if s.get("file_format") in allowed else allowed[0]


def settings_of(db: Session, ent: LegalEntity, viewer=None) -> dict:
    from app.services import field_security, payouts
    s = _all(db).get(str(ent.id)) or {}
    acct = payouts.account_for(db, ent.id)
    person, batch = payouts.limits_of(acct, ent.currency)
    iban = acct.account_number if acct is not None else None       # §66 phase 6: masked for everyone, as India's
    return {"entity_id": ent.id, "layout_id": acct.layout_id if acct is not None else None,
            "debit_iban": payouts.mask(iban) or "",
            "can_reveal": bool(iban and field_security.may_reveal(db, viewer, "bank_account")),
            "bank_customer_id": s.get("bank_customer_id") or "", "mol_id": s.get("mol_id") or "",
            "mol_id_used": mol_id(ent, s), "country": COUNTRY_OF_PACK.get(ent.payroll_pack),
            "currency": ent.currency, "file_format": file_format(db, ent, s),
            "formats": [{"value": f, "label": FORMAT_LABELS[f]} for f in FORMATS_OF_PACK.get(ent.payroll_pack, ("layout",))],
            "per_person_limit": person, "per_batch_limit": batch}


def save_settings(db: Session, ent: LegalEntity, data: dict, hr=None) -> dict:
    from app.models.payout import CompanyBankAccount
    from app.services import field_security, payouts
    country = COUNTRY_OF_PACK.get(ent.payroll_pack)
    s = dict(_all(db).get(str(ent.id)) or {})
    s.pop("debit_iban", None)                          # Phase 7 moved it to company_bank_accounts: no plain copy
    acct = payouts.account_for(db, ent.id)
    if acct is None:
        person, batch = payouts.default_limits(ent.currency)
        acct = CompanyBankAccount(entity_id=ent.id, provider="none", per_person_limit=person, per_batch_limit=batch)
        db.add(acct)
    if "layout_id" in data:
        lid = int(data["layout_id"]) if data["layout_id"] else None
        if lid:
            layout = db.get(BankFileLayout, lid)
            if layout is None:
                raise _err("layout_id", "That layout was not found")
            if bank_files.region(layout) != "gulf":
                raise _err("layout_id", "An Indian layout: pick a Gulf one (IBAN)")
            lc = (layout.codes or {}).get("country")
            if lc and lc != country:
                raise _err("layout_id", f"A layout for {lc}, this company pays in {country}")
        acct.layout_id = lid
    if "debit_iban" in data and not field_security.looks_masked(data["debit_iban"]):  # a masked value keeps the IBAN
        v = re.sub(r"\s", "", str(data["debit_iban"] or "")).upper()
        if v:
            why = bank_files.iban_problem(v, country)
            if why:
                raise _err("debit_iban", why)
        acct.account_number = v or None
    for k, size in (("bank_customer_id", 20), ("mol_id", 20)):
        if k in data:
            v = str(data[k] or "").strip()
            if v and not re.fullmatch(r"[A-Za-z0-9 ./-]{1,%d}" % size, v):
                raise _err(k, f"Letters, digits, '.', '/' or '-', at most {size}")
            s[k] = v or None
    if data.get("file_format"):
        if data["file_format"] not in FORMATS_OF_PACK.get(ent.payroll_pack, ("layout",)):
            raise _err("file_format", "One of the formats this country's banks take")
        s["file_format"] = data["file_format"]
    for k in ("per_person_limit", "per_batch_limit"):
        if data.get(k) is not None:
            try:
                v = float(data[k])
            except (TypeError, ValueError):
                raise _err(k, "A number") from None
            if v <= 0:
                raise _err(k, "More than 0")
            setattr(acct, k, v)
    if hr is not None:
        acct.updated_by = hr.id
    every = _all(db)
    every[str(ent.id)] = s
    row = db.get(AppSetting, KEY)
    if row is None:
        db.add(AppSetting(key=KEY, value=json.dumps(every)))
    else:
        row.value = json.dumps(every)
    db.commit()
    return settings_of(db, ent, hr)


def bank_code(st, country: str | None) -> str:
    """The person's bank code: as saved (routing code / SARIE id / SWIFT), else from a Saudi IBAN."""
    if st is not None and st.bank_routing_code:
        return st.bank_routing_code
    iban = re.sub(r"\s", "", (st.iban if st is not None else "") or "").upper()
    if iban[:2] == "SA":
        return bank_files.SA_IBAN_BANKS.get(iban[4:6], "")
    return ""


def person_problem(st, ent: LegalEntity, fmt: str) -> str | None:
    """Why this person can't be paid by the company's Gulf file (None: they can)."""
    if st is not None and getattr(st, "payment_mode", None) == "cash":
        return "Paid in cash"
    if st is None or not st.wps_person_id:
        return "No Iqama / national ID (WPS person ID)"
    why = bank_files.iban_problem(st.iban, COUNTRY_OF_PACK.get(ent.payroll_pack))
    if why:
        return why
    if fmt == "sif" and not st.bank_routing_code:
        return "No bank routing code (the WPS file needs it)"
    return None


def layout_rows(ent: LegalEntity, rows: list, year: int, month: int) -> list[dict]:
    """Payslip rows as the layout builder's values (the WPS columns: basic, housing, other, deductions, ...)."""
    country = COUNTRY_OF_PACK.get(ent.payroll_pack)
    dp = gulf_payroll.money_dp(ent.currency)
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    label = f"Salary {calendar.month_abbr[month]} {year}"
    out = []
    for r in rows:
        st, e, rec = r.stat, r.employee, r.record
        iban = re.sub(r"\s", "", st.iban or "").upper()
        net = round(float(rec.net_salary or 0), dp)
        gross = float(rec.gross_salary or 0)
        basic = round(float(rec.basic_salary or 0), dp)
        housing = round(sum(float(i.get("amount") or 0) for i in rec.allowance_items or []
                            if i.get("kind") == "housing"), dp)
        deductions = round(max(0.0, gross - net), dp)
        other = round(net + deductions - basic - housing, dp)          # basic + housing + other - deductions = net
        fixed = round(float(rec.basic_salary or 0) + float(rec.allowances_total or 0), dp)
        fixed, variable = (max(0.0, net), 0.0) if net <= fixed else (fixed, round(net - fixed, dp))
        ot = round(min(variable, float(rec.overtime_pay or 0)), dp)
        out.append({"name": e.name, "account": iban, "iban": iban, "ifsc": "", "amount": net,
                    "national_id": st.wps_person_id, "bank_code": bank_code(st, country), "basic": basic,
                    "housing": housing, "other_allowances": other, "deductions": deductions,
                    "fixed_pay": fixed, "variable_pay": variable, "overtime": ot,
                    "other_variable": round(variable - ot, dp), "period_start": first, "period_end": last,
                    "days": str(rec.days_in_month or (last - first).days + 1),
                    "leave_days": str(int(round(float(rec.lop_days or 0)))), "narration": label,
                    "code": e.employee_code or str(e.id), "email": e.email or "", "phone": getattr(e, "phone", "") or "",
                    "bank_name": getattr(st, "bank_name", "") or "", "ref": f"SAL{year}{month:02d}{e.id}",
                    "bene_code": e.employee_code or str(e.id), "currency": ent.currency})
    return out


def people(db: Session, ent: LegalEntity, year: int, month: int) -> tuple[list[dict], list[dict]]:
    """(rows for the layout, left out [{employee_id, name, why}]) from the month's final pay (held salaries and
    contractors left out, as in the other Gulf files)."""
    fmt = file_format(db, ent)
    keep, left = [], []
    for r in statutory_files.month_rows(db, year, month, india_only=False, entity_id=ent.id):
        if r.record.is_contractor or not statutory_files.to_pay(r):
            continue
        why = person_problem(r.stat, ent, fmt)
        if why:
            left.append({"employee_id": r.employee.id, "name": r.employee.name, "why": why})
        else:
            keep.append(r)
    return layout_rows(ent, keep, year, month), left


def layout_for(db: Session, ent: LegalEntity, layout_id: int | None = None) -> BankFileLayout:
    from app.services import payouts
    acct = payouts.account_for(db, ent.id)
    lid = layout_id or (acct.layout_id if acct is not None else None)
    if not lid:
        raise HTTPException(409, "Pick the bank's layout first (Compliance → Gulf → bank file settings)")
    layout = db.get(BankFileLayout, int(lid))
    if layout is None or bank_files.region(layout) != "gulf":
        raise HTTPException(409, "Pick a Gulf bank layout (IBAN) for this company")
    return layout


# ─────────────────────────────────────────────────────────────── the WPS and list formats

def _person_ok(pack: str, st) -> bool:
    if not (st and st.wps_person_id and st.iban):
        return False
    return bool(st.bank_routing_code) if pack in ("uae", "qatar", "oman") else True


def _amt(x, dp: int) -> str:
    return f"{round(float(x or 0), dp):.{dp}f}"


_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")


def _cell(v) -> str:
    """Text that would start a spreadsheet formula (= + - @, a tab or CR) is shown as text; numbers stay."""
    t = "" if v is None else str(v)
    return t if _NUMBER.fullmatch(t) else str(excel.csv_safe(t))


def _csv(cells) -> str:
    return ",".join(_cell(c).replace(",", " ").replace("\n", " ") for c in cells)


def _split(rec) -> tuple[float, float]:
    """(fixed, variable) of what is paid: fixed = basic + allowances, variable = the rest of the net."""
    net = round(float(rec.net_salary or 0), 2)
    fixed = round(float(rec.basic_salary or 0) + float(rec.allowances_total or 0), 2)
    if net <= fixed:
        return max(0.0, net), 0.0
    return fixed, round(net - fixed, 2)


def sif_text(ent: LegalEntity, rows, year: int, month: int, now: datetime) -> tuple[str, str, list]:
    rules = india_compliance.rules_of(ent)
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    lines, missing, total, edrs = [], [], 0.0, 0
    for r in rows:
        st = r.stat
        if not (st and st.wps_person_id and st.iban and st.bank_routing_code):
            missing.append({"employee_id": r.employee.id, "name": r.employee.name})
            continue
        fixed, variable = _split(r.record)
        total += fixed + variable
        pid = st.wps_person_id.zfill(14)
        lines.append(",".join(["EDR", pid, st.bank_routing_code, st.iban, first.isoformat(),
                               last.isoformat(), str(r.record.days_in_month or (last - first).days + 1),
                               f"{fixed:.2f}", f"{variable:.2f}", str(int(round(float(r.record.lop_days or 0))))]))
        edrs += 1
        if variable > 0:
            # Phase 9: the variable pay's breakdown (EVP), required by banks when variable > 0:
            # housing, conveyance, medical, annual passage, overtime, all other, leave encashment
            ot = min(variable, round(float(r.record.overtime_pay or 0), 2))
            lines.append(",".join(["EVP", pid, st.bank_routing_code, "0.00", "0.00", "0.00", "0.00", f"{ot:.2f}",
                                   f"{round(variable - ot, 2):.2f}", "0.00"]))
    employer = (rules.get("wps_employer_id") or "").zfill(13) if rules.get("wps_employer_id") else ""
    lines.append(",".join(["SCR", employer, rules.get("wps_bank_routing_code") or "", now.date().isoformat(),
                           now.strftime("%H%M"), f"{month:02d}{year}", str(edrs), f"{total:.2f}", "AED",
                           _cell(ent.name[:35]).replace(",", " ")]))
    name = f"{employer or 'EMPLOYER'}{now:%y%m%d%H%M%S}.SIF"
    return name, "\n".join(lines) + "\n", missing


QATAR_HEADER = ["Employer EID", "File Creation Date", "File Creation Time", "Payer EID", "Payer QID",
                "Payer Bank Short Name", "Payer IBAN", "Salary Year and Month", "Total Salaries", "Total Records",
                "SIF Version"]
QATAR_RECORD = ["Record Sequence", "Employee QID", "Employee Visa ID", "Employee Name", "Employee Bank Short Name",
                "Employee Account", "Salary Frequency", "Number of Working days", "Net Salary", "Basic Salary",
                "Extra hours", "Extra income", "Deductions", "Payment Type", "Notes / Comments", "Housing Allowance",
                "Food Allowance", "Transportation Allowance", "Over Time Allowance", "Deduction Reason Code",
                "Extra Field 1", "Extra Field 2"]


def _rfc4180(rows: list[list]) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerows([[_cell(c) for c in row] for row in rows])
    return buf.getvalue()


def qatar_sif_text(ent: LegalEntity, rows, year: int, month: int, now: datetime) -> tuple[str, str, list]:
    """Qatar WPS (Qatar Central Bank; the layout in CBQ's "WPS File Format Specifications"):
    row 1 header labels, row 2 header values, row 3 record labels, then one record per
    employee. RFC 4180 CSV. Check the SIF version with the client's bank."""
    rules, dp = india_compliance.rules_of(ent), gulf_payroll.money_dp(ent.currency)
    recs, missing, total = [], [], 0.0
    for r in rows:
        if not _person_ok("qatar", r.stat):
            missing.append({"employee_id": r.employee.id, "name": r.employee.name})
            continue
        rec = r.record
        net = round(float(rec.net_salary or 0), dp)
        total += net
        allow = {i.get("kind"): float(i.get("amount") or 0) for i in rec.allowance_items or []}
        extra = float(rec.gross_salary or 0) - float(rec.basic_salary or 0)
        ded = round(float(rec.gross_salary or 0) - net, dp)
        pid = (r.stat.wps_person_id or "").strip()
        qid, visa = (pid, "") if pid.isdigit() and len(pid) == 11 else ("", pid)    # a QID has 11 digits
        recs.append([f"{len(recs) + 1:06d}", qid, visa, r.employee.name[:70], (r.stat.bank_routing_code or "")[:4],
                     r.stat.iban, "M", int(round(float(rec.paid_days or 0))), _amt(net, dp), _amt(rec.basic_salary, dp),
                     f"{min(float(rec.overtime_hours or 0), 9.99):.2f}", _amt(max(0.0, extra), dp), _amt(ded, dp),
                     "Normal Payment", "Deductions as per the payslip" if ded else "",
                     _amt(allow.get("housing", 0), dp), _amt(allow.get("food", 0), dp),
                     _amt(allow.get("transport", 0), dp), _amt(rec.overtime_pay, dp), "99" if ded else "", "", ""])
    payer = rules.get("wps_payer_id") or ""
    text = _rfc4180([QATAR_HEADER,
                     [payer, f"{now:%Y%m%d}", f"{now:%H%M}", payer, "", (rules.get("wps_payer_bank") or "")[:4],
                      rules.get("wps_payer_iban") or "", f"{year}{month:02d}", _amt(total, dp), len(recs), "1"],
                     QATAR_RECORD, *recs])
    name = f"SIF_{payer or 'EMPLOYER'}_{rules.get('wps_payer_bank') or 'BANK'}_{now:%Y%m%d}_{now:%H%M}.csv"
    return name, text, missing


def oman_sif_text(ent: LegalEntity, rows, year: int, month: int, now: datetime, seq: int = 1) -> tuple[str, str, list]:
    """Oman WPS (Central Bank of Oman): the employer line, then one line per
    employee (civil id or passport). Check the layout with the client's bank."""
    rules, dp = india_compliance.rules_of(ent), gulf_payroll.money_dp(ent.currency)
    recs, missing, total = [], [], 0.0
    for r in rows:
        if not _person_ok("oman", r.stat):
            missing.append({"employee_id": r.employee.id, "name": r.employee.name})
            continue
        rec = r.record
        net = round(float(rec.net_salary or 0), dp)
        total += net
        extra = float(rec.gross_salary or 0) - float(rec.basic_salary or 0) - float(rec.overtime_pay or 0)
        recs.append(_csv(["C" if gulf_payroll.is_national(r.employee, ent.country) else "P", r.stat.wps_person_id,
                          r.employee.id,
                          r.employee.name, r.stat.bank_routing_code, r.stat.iban, "M",
                          int(round(float(rec.paid_days or 0))), _amt(net, dp), _amt(rec.basic_salary, dp),
                          round(float(rec.overtime_hours or 0), 2),
                          _amt(max(0.0, extra) + float(rec.overtime_pay or 0), dp),
                          _amt(float(rec.gross_salary or 0) - net - float(rec.social_employee or 0), dp),
                          _amt(rec.social_employee, dp), ""]))
    payer = rules.get("wps_payer_id") or ""
    lines = [_csv(["Employer CR-NO", "Payer CR-NO", "Payer Bank Short Name", "Payer Account Number", "Salary Year",
                   "Salary Month", "Total Salaries", "Number Of Records", "Payment Type"]),
             _csv([payer, payer, rules.get("wps_payer_bank") or "", rules.get("wps_payer_iban") or "", year,
                   f"{month:02d}", _amt(total, dp), len(recs), "Salary"]),
             _csv(["Employee ID Type", "Employee ID", "Reference Number", "Employee Name", "Employee BIC Code",
                   "Employee Account", "Salary Frequency", "Number Of Working days", "Net Salary", "Basic Salary",
                   "Extra Hours", "Extra Income", "Deductions", "Social Security Deductions", "Notes / Comments"]),
             *recs]
    name = f"SIF_{(payer or 'EMPLOYER')[:17]}_{(rules.get('wps_payer_bank') or 'BANK')[:4]}_{now:%Y%m%d}_{seq:03d}.csv"
    return name, "\n".join(lines) + "\n", missing


def salary_list_text(ent: LegalEntity, rows, year: int, month: int) -> tuple[str, str, list]:
    """A plain salary transfer list for the bank (Kuwait, Bahrain; works for any Gulf company)."""
    dp = gulf_payroll.money_dp(ent.currency)
    lines = [_csv(["Employee ID (Civil ID / CPR / residence no.)", "Name", "IBAN", "Bank code", "Net salary",
                   "Currency", "Month"])]
    total, missing = 0.0, []
    for r in rows:
        if not (r.stat and r.stat.wps_person_id and r.stat.iban):
            missing.append({"employee_id": r.employee.id, "name": r.employee.name})
            continue
        total += round(float(r.record.net_salary or 0), dp)
        lines.append(_csv([r.stat.wps_person_id, r.employee.name, r.stat.iban, r.stat.bank_routing_code or "",
                           _amt(r.record.net_salary, dp), ent.currency, f"{year}-{month:02d}"]))
    lines.append(_csv(["TOTAL", "", "", "", _amt(total, dp), ent.currency, f"{year}-{month:02d}"]))
    return f"Salaries_{ent.country}_{year}_{month:02d}.csv", "\n".join(lines) + "\n", missing


# ─────────────────────────────────────────────────────────────── a batch's file

def batch_file(db: Session, ent: LegalEntity, rows: list, year: int, month: int, now: datetime,
               value_date: date) -> tuple[str, bytes, str]:
    """The company's file for these payslip rows (a batch's ready lines). A person the file can't carry stops it."""
    fmt = file_format(db, ent)
    if fmt == "sif":
        build = {"uae": sif_text, "qatar": qatar_sif_text, "oman": oman_sif_text}[ent.payroll_pack]
        name, text, missing = build(ent, rows, year, month, now)
        data, media = text.encode("utf-8"), ("text/plain" if name.endswith(".SIF") else "text/csv")
    elif fmt == "list":
        name, text, missing = salary_list_text(ent, rows, year, month)
        data, media = text.encode("utf-8"), "text/csv"
    else:
        from app.services import payouts
        bank_files.ensure_presets(db)
        layout = layout_for(db, ent)
        acct = payouts.account_for(db, ent.id)
        s = _all(db).get(str(ent.id)) or {}
        missing = [{"employee_id": r.employee.id, "name": r.employee.name} for r in rows
                   if person_problem(r.stat, ent, "layout")]
        employer = mol_id(ent, s)
        ctx = {"dp": gulf_payroll.money_dp(ent.currency), "now": now, "employer_id": employer,
               "bank_customer_id": s.get("bank_customer_id") or "", "currency": ent.currency,
               "file_ref": f"{ent.id}{now:%y%m%d%H%M%S}"[:16], "salary_month": f"{month:02d}{year}",
               "company_name": (ent.legal_name or ent.name)[:35]}
        data, ext = bank_files.render(layout, layout_rows(ent, rows, year, month) if not missing else [],
                                      (acct.account_number if acct is not None else None), None, value_date, ctx)
        if (layout.codes or {}).get("sif_name"):
            digits = re.sub(r"\D", "", employer)
            name = f"{digits.zfill(13) if digits else 'EMPLOYER'}{now:%y%m%d%H%M%S}.SIF"
        else:
            name = f"Salaries_{layout.preset or 'custom'}_{ent.country}_{year}_{month:02d}.{ext}"
        media = {"xlsx": excel.XLSX, "csv": "text/csv"}.get(ext, "text/plain")
    if missing:
        raise AppError(409, "The file can't carry " + ", ".join(m["name"] for m in missing[:10])
                       + ": their ID, IBAN or bank code changed. Cancel this batch and prepare a new one",
                       code="line_without_account")
    return name, data, media
