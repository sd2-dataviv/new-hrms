"""
34 G: a Gulf company's salary file in its bank's layout (the bank-file layout builder's Gulf presets or a copy).

  settings_of / save_settings   per company, in app_settings "gulf_bank_files": the layout, the account paid from
                                (IBAN), the employer's ID at the bank and the MOL / establishment ID
  people(db, ent, year, month)  the month's final pay as layout rows, and who is left out (no ID, bad IBAN, ...)
  build(...)                    (file name, bytes, media type, left out)
"""
from __future__ import annotations

import calendar
import json
import re
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.org import LegalEntity
from app.models.payout import BankFileLayout
from app.services import bank_files, gulf_payroll, india_compliance, statutory_files

KEY = "gulf_bank_files"
COUNTRY_OF_PACK = {"uae": "AE", "ksa": "SA", "qatar": "QA", "kuwait": "KW", "oman": "OM", "bahrain": "BH"}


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


def settings_of(db: Session, ent: LegalEntity) -> dict:
    s = _all(db).get(str(ent.id)) or {}
    return {"entity_id": ent.id, "layout_id": s.get("layout_id"), "debit_iban": s.get("debit_iban") or "",
            "bank_customer_id": s.get("bank_customer_id") or "", "mol_id": s.get("mol_id") or "",
            "mol_id_used": mol_id(ent, s), "country": COUNTRY_OF_PACK.get(ent.payroll_pack)}


def save_settings(db: Session, ent: LegalEntity, data: dict) -> dict:
    country = COUNTRY_OF_PACK.get(ent.payroll_pack)
    s = dict(_all(db).get(str(ent.id)) or {})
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
        s["layout_id"] = lid
    if "debit_iban" in data:
        v = re.sub(r"\s", "", str(data["debit_iban"] or "")).upper()
        if v:
            why = bank_files.iban_problem(v, country)
            if why:
                raise _err("debit_iban", why)
        s["debit_iban"] = v or None
    for k, size in (("bank_customer_id", 20), ("mol_id", 20)):
        if k in data:
            v = str(data[k] or "").strip()
            if v and not re.fullmatch(r"[A-Za-z0-9 ./-]{1,%d}" % size, v):
                raise _err(k, f"Letters, digits, '.', '/' or '-', at most {size}")
            s[k] = v or None
    every = _all(db)
    every[str(ent.id)] = s
    row = db.get(AppSetting, KEY)
    if row is None:
        db.add(AppSetting(key=KEY, value=json.dumps(every)))
    else:
        row.value = json.dumps(every)
    db.commit()
    return settings_of(db, ent)


def bank_code(st, country: str | None) -> str:
    """The person's bank code: as saved (routing code / SARIE id / SWIFT), else from a Saudi IBAN."""
    if st is not None and st.bank_routing_code:
        return st.bank_routing_code
    iban = re.sub(r"\s", "", (st.iban if st is not None else "") or "").upper()
    if iban[:2] == "SA":
        return bank_files.SA_IBAN_BANKS.get(iban[4:6], "")
    return ""


def people(db: Session, ent: LegalEntity, year: int, month: int) -> tuple[list[dict], list[dict]]:
    """(rows for the layout, left out [{employee_id, name, why}]) from the month's final pay (held salaries and
    contractors left out, as in the other Gulf files)."""
    country = COUNTRY_OF_PACK.get(ent.payroll_pack)
    dp = gulf_payroll.money_dp(ent.currency)
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    label = f"Salary {calendar.month_abbr[month]} {year}"
    rows, left = [], []
    for r in statutory_files.month_rows(db, year, month, india_only=False, entity_id=ent.id):
        if r.record.is_contractor or not statutory_files.to_pay(r):
            continue
        st, e, rec = r.stat, r.employee, r.record
        if st is not None and getattr(st, "payment_mode", None) == "cash":
            left.append({"employee_id": e.id, "name": e.name, "why": "Paid in cash"})
            continue
        iban = re.sub(r"\s", "", (st.iban if st is not None else "") or "").upper()
        why = None if (st is not None and st.wps_person_id) else "No Iqama / national ID (WPS person ID)"
        why = why or bank_files.iban_problem(iban, country)
        if why:
            left.append({"employee_id": e.id, "name": e.name, "why": why})
            continue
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
        rows.append({"name": e.name, "account": iban, "iban": iban, "ifsc": "", "amount": net,
                     "national_id": st.wps_person_id, "bank_code": bank_code(st, country), "basic": basic,
                     "housing": housing, "other_allowances": other, "deductions": deductions,
                     "fixed_pay": fixed, "variable_pay": variable, "overtime": ot,
                     "other_variable": round(variable - ot, dp), "period_start": first, "period_end": last,
                     "days": str(rec.days_in_month or (last - first).days + 1),
                     "leave_days": str(int(round(float(rec.lop_days or 0)))), "narration": label,
                     "code": e.employee_code or str(e.id), "email": e.email or "", "phone": getattr(e, "phone", "") or "",
                     "bank_name": getattr(st, "bank_name", "") or "", "ref": f"SAL{year}{month:02d}{e.id}",
                     "bene_code": e.employee_code or str(e.id), "currency": ent.currency})
    return rows, left


def layout_for(db: Session, ent: LegalEntity, layout_id: int | None = None) -> BankFileLayout:
    lid = layout_id or settings_of(db, ent)["layout_id"]
    if not lid:
        raise HTTPException(409, "Pick the bank's layout first (Compliance → Gulf → bank file settings)")
    layout = db.get(BankFileLayout, int(lid))
    if layout is None or bank_files.region(layout) != "gulf":
        raise HTTPException(409, "Pick a Gulf bank layout (IBAN) for this company")
    return layout


def build(db: Session, ent: LegalEntity, year: int, month: int, layout_id: int | None = None,
          value_date: date | None = None, now: datetime | None = None) -> tuple[str, bytes, str, list]:
    bank_files.ensure_presets(db)
    layout = layout_for(db, ent, layout_id)
    s = settings_of(db, ent)
    rows, left = people(db, ent, year, month)
    if not rows:
        raise HTTPException(409, "Nobody to pay in this file: finalise the month's payroll, and add each person's "
                                 "ID and IBAN" + (f" ({left[0]['name']}: {left[0]['why']})" if left else ""))
    now = now or datetime.now()
    employer = s["mol_id_used"]
    codes = layout.codes or {}
    ctx = {"dp": gulf_payroll.money_dp(ent.currency), "now": now, "employer_id": employer,
           "bank_customer_id": s["bank_customer_id"], "currency": ent.currency,
           "file_ref": f"{ent.id}{now:%y%m%d%H%M%S}"[:16], "salary_month": f"{month:02d}{year}",
           "company_name": (ent.legal_name or ent.name)[:35]}
    data, ext = bank_files.render(layout, rows, s["debit_iban"] or None, None, value_date or date.today(), ctx)
    if codes.get("sif_name"):
        digits = re.sub(r"\D", "", employer)
        name = f"{digits.zfill(13) if digits else 'EMPLOYER'}{now:%y%m%d%H%M%S}.SIF"
    else:
        name = f"Salaries_{layout.preset or 'custom'}_{ent.country}_{year}_{month:02d}.{ext}"
    media = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "csv": "text/csv"}
    return name, data, media.get(ext, "text/plain"), left
