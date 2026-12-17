"""
Phase 14 E: India income tax declarations (regime, 80C / 80D / NPS / home loan, HRA, previous employer),
proofs, and what they mean for TDS.

  applies(db, emp)                    India only (Gulf companies: no personal income tax)
  dates(db, fy)                       the regime lock date and the proof window
  save / submit                       the person's declaration for a financial year
  add_proof / review_proof            a receipt per item; HR accepts all, part or none
  deductions(...)                     what counts (old regime): HRA exemption, 80C with PF, 80D, 80CCD(1B),
                                      24(b), professional tax; before the proof window ends as declared,
                                      after it only what HR accepted (from the next payroll; nothing backdated)
  tds_inputs(...)                     for payroll: regime, deductions, previous employer's income and TDS
  computation(db, emp, fy)            the year under both regimes, for the person to compare
  statement / quarter_rows            year end: the Form 16 Part B figures, Form 12BB data, 24Q salary TDS
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.payroll import PayrollRecord
from app.models.tax import ITEMS, TaxDeclaration, TaxProof
from app.services import income_tax

SETTINGS_KEY = "tax_declarations"
DEFAULT_SETTINGS = {"lock": "04-30", "proof_start": "01-01", "proof_end": "02-15"}
FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "tax")
MAX_FILE = 8 * 1024 * 1024
TYPES = {"application/pdf": (b"%PDF",), "image/jpeg": (b"\xff\xd8",), "image/png": (b"\x89PNG",), "image/webp": (b"RIFF",)}
PAN = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
LABELS = {"80c_ppf": "PPF", "80c_elss": "ELSS mutual funds", "80c_lic": "Life insurance premium",
          "80c_tuition": "Children's tuition fees", "80c_home_principal": "Home loan principal", "80c_nsc": "NSC",
          "80c_other": "Other 80C (Sukanya, tax-saver FD, ...)", "80d_self": "Health insurance: self and family",
          "80d_parents": "Health insurance: parents", "80ccd1b": "NPS (own contribution, 80CCD(1B))",
          "24b": "Home loan interest (24(b))", "rent": "Rent paid (HRA)", "prev_employer": "Previous employer (Form 12B)"}
AMOUNT_ITEMS = tuple(i for i in ITEMS if i not in ("rent", "prev_employer"))


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _rupees(x: float) -> str:
    return f"₹{x:,.0f}"


def applies(db: Session, emp: Employee) -> bool:
    from app.services import india_compliance, org_scope
    return india_compliance.is_indian(org_scope.entity_of(db, emp))


def today_for(db: Session, emp: Employee) -> date:
    from app.services import location_service
    return location_service.now_in(location_service.timezone_for(db, emp)).date()


# ─────────────────────────────────────────────────────────────── settings and dates

def settings(db: Session) -> dict:
    row = db.get(AppSetting, SETTINGS_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    return {**DEFAULT_SETTINGS, **{k: v for k, v in saved.items() if k in DEFAULT_SETTINGS}}


def _md(s: str, field: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d{2})-(\d{2})", str(s or ""))
    if not m:
        raise _err(field, "As MM-DD, e.g. 04-30")
    mo, d = int(m.group(1)), int(m.group(2))
    try:
        date(2027, mo, d)                     # not a leap year: no 29 Feb
    except ValueError:
        raise _err(field, "Not a real date") from None
    return mo, d


def save_settings(db: Session, values: dict) -> dict:
    cur = settings(db)
    for k in DEFAULT_SETTINGS:
        if values.get(k) is not None:
            _md(values[k], k)
            cur[k] = values[k]
    ps, pe = _md(cur["proof_start"], "proof_start"), _md(cur["proof_end"], "proof_end")
    if not (1 <= ps[0] <= 3 and 1 <= pe[0] <= 3 and pe > ps):
        raise _err("proof_end", "The proof window is in January to March, and ends after it starts")
    if not (4 <= _md(cur["lock"], "lock")[0] <= 12):
        raise _err("lock", "The regime locks between April and December")
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    return cur


def _start(fy: str) -> int:
    if not re.fullmatch(r"\d{4}-\d{2}", fy or "") or int(fy[5:]) != (int(fy[:4]) + 1) % 100:
        raise _err("fy", "A financial year like 2026-27")
    return int(fy[:4])


def dates(db: Session, fy: str) -> dict:
    y = _start(fy)
    st = settings(db)
    lm, ld = _md(st["lock"], "lock")
    psm, psd = _md(st["proof_start"], "proof_start")
    pem, ped = _md(st["proof_end"], "proof_end")
    return {"start": date(y, 4, 1), "end": date(y + 1, 3, 31), "lock": date(y, lm, ld),
            "proof_start": date(y + 1, psm, psd), "proof_end": date(y + 1, pem, ped)}


def proven_only(db: Session, fy: str, today: date) -> bool:
    """After the proof window, only what HR accepted counts."""
    return today > dates(db, fy)["proof_end"]


# ─────────────────────────────────────────────────────────────── the declaration

def get(db: Session, emp: Employee, fy: str, create: bool = False) -> TaxDeclaration | None:
    d = db.query(TaxDeclaration).filter(TaxDeclaration.employee_id == emp.id, TaxDeclaration.fy == fy).first()
    if d is None and create:
        d = TaxDeclaration(employee_id=emp.id, fy=fy, regime="new", items={}, status="draft")
        db.add(d)
        db.flush()
    return d


def lock_for(db: Session, fy: str, emp: Employee | None) -> date:
    """45 E: the regime lock, at least 30 days after the company's go-live (a company joining mid-year)."""
    lock = dates(db, fy)["lock"]
    if emp is not None:
        from datetime import timedelta
        from app.services import office_mode
        gl = office_mode.for_employee(db, emp)[1]
        if gl and dates(db, fy)["start"] <= gl <= dates(db, fy)["end"]:
            lock = max(lock, gl + timedelta(days=30))
    return lock


def regime_locked(db: Session, d: TaxDeclaration | None, fy: str, today: date, emp: Employee | None = None) -> bool:
    return today > lock_for(db, fy, emp) and not (d is not None and d.regime_unlocked)


def _amount(v, field: str, hi: float = 10_000_000) -> float:
    if v in (None, ""):
        return 0.0
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise _err(field, "Enter an amount in rupees") from None
    if not math.isfinite(x) or x < 0 or x > hi:
        raise _err(field, f"Between 0 and {hi:,.0f}")
    return round(x, 2)


def save(db: Session, emp: Employee, fy: str, data: dict, today: date | None = None) -> TaxDeclaration:
    if not applies(db, emp):
        raise HTTPException(409, "Income tax declarations are for India only")
    today = today or today_for(db, emp)
    dt = dates(db, fy)
    if today > dt["proof_end"]:
        raise HTTPException(409, f"The declarations for {fy} closed on {dt['proof_end']:%d %b %Y}")
    d = get(db, emp, fy, create=True)
    lim = income_tax.limits_for(db, fy)
    if "regime" in data and data["regime"] is not None:
        if data["regime"] not in ("new", "old"):
            raise _err("regime", "New or old")
        if data["regime"] != d.regime:
            if regime_locked(db, d, fy, today, emp):
                raise _err("regime", f"The choice was locked on {lock_for(db, fy, emp):%d %b %Y}: ask HR to unlock it")
            d.regime = data["regime"]
            d.regime_unlocked = False                # an unlock is for one change
    if "items" in data and data["items"] is not None:
        items = {}
        if not isinstance(data["items"], dict):
            raise _err("items", "The amounts declared")
        for k, v in (data["items"] or {}).items():
            if k not in AMOUNT_ITEMS:
                raise _err(f"items.{k}", "Not something that can be declared")
            amt = _amount(v, f"items.{k}")
            if amt:
                items[k] = amt
        d.items = items
    for f in ("senior_self", "senior_parents"):
        if f in data and data[f] is not None:
            setattr(d, f, bool(data[f]))
    if "rent" in data:
        r = data["rent"]
        if r and not isinstance(r, dict):
            raise _err("rent", "The rent details")
        if not r or not _amount(r.get("monthly"), "rent.monthly", 1_000_000):
            d.rent = None
        else:
            monthly = _amount(r.get("monthly"), "rent.monthly", 1_000_000)
            try:
                months = int(r.get("months") or 12)
            except (TypeError, ValueError):
                raise _err("rent.months", "1 to 12") from None
            if not 1 <= months <= 12:
                raise _err("rent.months", "1 to 12")
            name = str(r.get("landlord_name") or "").strip()
            if len(name) < 2:
                raise _err("rent.landlord_name", "The landlord's name, as on the rent receipts")
            pan = str(r.get("landlord_pan") or "").strip().upper()
            if pan and not PAN.match(pan):
                raise _err("rent.landlord_pan", "A PAN is 10 characters, like ABCDE1234F")
            if monthly * months > float(lim["landlord_pan_above"]) and not pan:
                raise _err("rent.landlord_pan", f"The landlord's PAN is needed: the rent is over "
                                                f"{_rupees(float(lim['landlord_pan_above']))} a year")
            d.rent = {"monthly": monthly, "months": months, "metro": bool(r.get("metro")), "landlord_name": name[:100],
                      "landlord_pan": pan or None, "address": str(r.get("address") or "").strip()[:200] or None}
    if "prev_employer" in data:
        p = data["prev_employer"]
        if p and not isinstance(p, dict):
            raise _err("prev_employer", "The previous employer's details")
        if not p or not _amount(p.get("income"), "prev_employer.income"):
            d.prev_employer = None
        else:
            name = str(p.get("name") or "").strip()
            if len(name) < 2:
                raise _err("prev_employer.name", "The previous employer's name")
            income = _amount(p.get("income"), "prev_employer.income")
            tds = _amount(p.get("tds"), "prev_employer.tds")
            if tds > income:
                raise _err("prev_employer.tds", "The TDS can't be more than the salary")
            d.prev_employer = {"name": name[:120], "tan": str(p.get("tan") or "").strip().upper()[:10] or None,
                               "income": income, "tds": tds, "pf": _amount(p.get("pf"), "prev_employer.pf"),
                               "pt": _amount(p.get("pt"), "prev_employer.pt", 2_500)}
    db.commit()
    return d


def submit(db: Session, d: TaxDeclaration) -> TaxDeclaration:
    d.status, d.submitted_at = "submitted", datetime.utcnow()
    db.commit()
    from app.services.notification_service import notify
    from app.services.org_scope import hr_covering
    for hid in hr_covering(db, d.employee, "pay"):           # only pay HR of the person's company
        notify(db, hid, title="Tax declaration sent", message=f"{d.employee.name}: {d.fy}, {d.regime} regime.",
               category="approval", link=f"/tax/declarations/{d.id}", commit=False)
    db.commit()
    return d


def unlock(db: Session, d: TaxDeclaration) -> TaxDeclaration:
    d.regime_unlocked = True
    db.commit()
    return d


# ─────────────────────────────────────────────────────────────── proofs

def _sniff(data: bytes) -> str | None:
    for ctype, magics in TYPES.items():
        if any(data.startswith(m) for m in magics):
            return ctype
    return None


def add_proof(db: Session, emp: Employee, fy: str, item: str, amount, filename: str, data: bytes,
              today: date | None = None) -> TaxProof:
    if not applies(db, emp):
        raise HTTPException(409, "Income tax declarations are for India only")
    today = today or today_for(db, emp)
    dt = dates(db, fy)
    if today > dt["proof_end"]:
        raise HTTPException(409, f"Proofs for {fy} closed on {dt['proof_end']:%d %b %Y}")
    if item not in ITEMS:
        raise _err("item", "Choose what this proof is for")
    amt = _amount(amount, "amount")
    if amt <= 0:
        raise _err("amount", "The amount this proof shows")
    if not data:
        raise _err("file", "The file is empty")
    if len(data) > MAX_FILE:
        raise HTTPException(413, "The file is over 8 MB. Take the photo again, or send a smaller PDF.")
    ctype = _sniff(data)
    if ctype is None:
        raise HTTPException(415, "A photo (JPG, PNG, WebP) or a PDF, please")
    d = get(db, emp, fy, create=True)
    if len(d.proofs) >= 60:
        raise HTTPException(409, "At most 60 proofs a year")
    os.makedirs(FILES_DIR, exist_ok=True)
    ext = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[ctype]
    stored = f"{d.id}-{item}-{secrets.token_hex(8)}{ext}"
    from app.services import filestore            # 28 O: encrypted at rest
    filestore.write(os.path.join(FILES_DIR, stored), data)
    p = TaxProof(declaration_id=d.id, item=item, amount=amt, status="pending", stored=stored,
                 name=(filename or stored)[:120], content_type=ctype, size=len(data), sha256=hashlib.sha256(data).hexdigest())
    db.add(p)
    db.commit()
    return p


def remove_proof(db: Session, p: TaxProof) -> None:
    if p.status != "pending":
        raise HTTPException(409, "HR has checked this proof: it can't be removed")
    try:
        os.remove(proof_path(p))
    except OSError:
        pass
    db.delete(p)
    db.commit()


def proof_path(p: TaxProof) -> str:
    return os.path.join(FILES_DIR, os.path.basename(p.stored))


def review_proof(db: Session, p: TaxProof, hr: Employee, status: str, accepted_amount, note: str | None) -> TaxProof:
    if hr.id == p.declaration.employee_id:
        raise HTTPException(403, "Another HR person checks your own proofs")
    note = (note or "").strip()
    if status == "rejected":
        if len(note) < 3:
            raise _err("note", "Say why, so they can send a better proof")
        p.accepted_amount = 0.0
    elif status == "accepted":
        amt = _amount(accepted_amount if accepted_amount not in (None, "") else p.amount, "accepted_amount", p.amount)
        if amt <= 0:
            raise _err("accepted_amount", "More than 0 (or reject it)")
        if amt < p.amount - 0.004 and len(note) < 3:
            raise _err("note", "Say why only part is accepted")
        p.accepted_amount = amt
    else:
        raise _err("status", "Accept or reject")
    p.status, p.note, p.reviewed_by, p.reviewed_at = status, note[:300] or None, hr.id, datetime.utcnow()
    db.commit()
    from app.services.notification_service import notify
    notify(db, p.declaration.employee_id, title="Tax proof checked",
           message=f"{LABELS.get(p.item, p.item)}: " + (f"{_rupees(p.accepted_amount)} accepted" if status == "accepted"
                                                       else "not accepted") + (f" ({note})" if note else "") + ".",
           category="approval", link="/tax", created_by=hr.id)
    return p


# ─────────────────────────────────────────────────────────────── the year's figures

def _fy_keys(year: int, month: int) -> tuple[list[tuple[int, int]], int]:
    months = income_tax.fy_months(year, month)
    return months, months.index((year, month))


def _estimate(db: Session, emp: Employee) -> dict:
    """A full month's pay from the salary (monthly), else the last payroll record."""
    last = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id, PayrollRecord.run_kind == "regular")
            .order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc()).first())
    basis = getattr(emp, "pay_basis", None) or "monthly"
    from app.services import salary_structure            # 26 D: the structure's own month
    got = salary_structure.breakup_of(db, emp) if basis == "monthly" else None
    if got is not None:
        br = got[0]
        pt = float(last.professional_tax or 0) if last is not None else 0.0
        return {"gross": br.gross, "basic": br.wages, "hra": br.hra, "pf": br.employee_pf, "pt": pt}
    if basis in ("monthly", "stipend") and float(emp.monthly_salary or 0) > 0:
        basic = float(emp.monthly_salary)
        hra = round(basic * 0.40, 2) if basis == "monthly" else 0.0
        gross = basic + hra
        if last is not None:
            pf, pt = float(last.employee_pf or 0), float(last.professional_tax or 0)
        else:
            from app.services import india_compliance, org_scope
            rules = india_compliance.rules_of(org_scope.entity_of(db, emp))
            t = date.today()
            pf = round(india_compliance.capped_wage(rules, basic, t.year, t.month) * 0.12, 2)
            pt = 0.0
        return {"gross": gross, "basic": basic, "hra": hra, "pf": pf, "pt": pt}
    if last is not None:
        return {"gross": float(last.gross_salary or 0), "basic": float(last.basic_salary or 0),
                "hra": float(last.hra or 0), "pf": float(last.employee_pf or 0), "pt": float(last.professional_tax or 0)}
    return {"gross": 0.0, "basic": 0.0, "hra": 0.0, "pf": 0.0, "pt": 0.0}


def paid_basis(db: Session, emp: Employee, months: list[tuple[int, int]], rows) -> dict:
    """Paid in `months` (payslips in `rows` + the old payroll's months): the monthly TDS's and the statement's basis."""
    from app.services import salary_structure
    ytd = income_tax.ytd_before(db, emp.id, months, rows)
    out = {"basic": sum(salary_structure.record_wages(r) for r in rows) + sum(float(y.basic or 0) for y in ytd)}
    for k, col in (("hra", "hra"), ("pf", "employee_pf"), ("pt", "professional_tax"), ("gross", "gross_salary"), ("tds", "tds")):
        out[k] = sum(float(getattr(r, col) or 0) for r in rows) + sum(float(getattr(y, k) or 0) for y in ytd)
    out["ytd"] = ytd
    return out


def premium(db: Session, emp: Employee, fy_start: int) -> dict:
    """28 M: the group health premium the person pays in the year (80D, old regime)."""
    from app.services import benefits
    ins = benefits.fy_premium(db, emp, fy_start)
    return {"insurance_self": ins["self"], "insurance_parents": ins["parents"]}


def annual(db: Session, emp: Employee, year: int, month: int, current: dict | None = None) -> dict:
    """The financial year's basic, HRA, PF and PT: paid before this month + this month + the months after."""
    months, idx = _fy_keys(year, month)
    keys = [y * 100 + m for y, m in months[:idx]]
    rows = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id,
                                           (PayrollRecord.year * 100 + PayrollRecord.month).in_(keys)).all()
            if keys else [])
    est = _estimate(db, emp)
    if current is None:
        rec = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id, PayrollRecord.year == year,
                                              PayrollRecord.month == month, PayrollRecord.run_kind == "regular").first())
        from app.services import salary_structure
        current = ({"gross": rec.gross_salary, "basic": salary_structure.record_wages(rec), "hra": rec.hra,
                    "pf": rec.employee_pf, "pt": rec.professional_tax} if rec is not None else est)
    later = len(months) - idx - 1
    before = paid_basis(db, emp, months[:idx], rows)
    out = {k: round(before[k] + float(current.get(k) or 0) + float(est[k]) * later, 2) for k in ("basic", "hra", "pf", "pt")}
    out["current_gross"] = float(current.get("gross") if current.get("gross") is not None else est["gross"])
    out["full_gross"] = float(est["gross"])
    out.update(premium(db, emp, months[0][0]))
    return out


def _accepted(d: TaxDeclaration, item: str) -> float:
    return round(sum(float(p.accepted_amount or 0) for p in d.proofs if p.item == item and p.status == "accepted"), 2)


def _counted(d: TaxDeclaration, item: str, proven: bool) -> float:
    if proven:
        return _accepted(d, item)
    return float((d.items or {}).get(item) or 0)


def deductions(db: Session, d: TaxDeclaration | None, fy: str, ann: dict, regime: str, proven: bool) -> dict:
    """{total, lines: [{code, label, declared, counted, limit}], other_income, prior_tds}"""
    lim = income_tax.limits_for(db, fy)
    lines, total = [], 0.0
    prev = (d.prev_employer if d is not None else None) or {}
    other_income = float(prev.get("income") or 0)
    prior_tds = float(prev.get("tds") or 0)
    if proven and d is not None and prev:
        prior_tds = min(prior_tds, _accepted(d, "prev_employer"))   # TDS credit only with Form 12B accepted
    if regime != "old":
        return {"total": 0.0, "lines": lines, "other_income": other_income, "prior_tds": prior_tds}

    def add(code, label, declared, counted, limit=None):
        nonlocal total
        c = round(max(0.0, min(counted, limit) if limit is not None else counted), 2)
        lines.append({"code": code, "label": label, "declared": round(declared, 2), "counted": c, "limit": limit})
        total += c

    # HRA: the least of the HRA received, rent - 10% of basic, 50% (metro) / 40% of basic
    rent = (d.rent if d is not None else None) or {}
    if rent and ann.get("hra"):
        declared_rent = float(rent.get("monthly") or 0) * int(rent.get("months") or 12)
        paid = _accepted(d, "rent") if proven else declared_rent
        share = float(lim["hra_metro"] if rent.get("metro") else lim["hra_other"])
        exempt = max(0.0, min(ann["hra"], paid - float(lim["hra_rent_over_basic"]) * ann["basic"], share * ann["basic"]))
        add("hra", "HRA exemption", declared_rent, exempt)
    # 80C with the PF deducted here and at the previous employer
    pf = ann.get("pf", 0.0) + float(prev.get("pf") or 0)
    c80 = sum(_counted(d, k, proven) for k in AMOUNT_ITEMS if k.startswith("80c_")) if d is not None else 0.0
    declared80 = sum(float((d.items or {}).get(k) or 0) for k in AMOUNT_ITEMS if k.startswith("80c_")) if d else 0.0
    add("80c", "80C (with your PF)", declared80 + pf, c80 + pf, float(lim["80c"]))
    ins = {"80d_self": float(ann.get("insurance_self") or 0), "80d_parents": float(ann.get("insurance_parents") or 0)}
    if d is not None or any(ins.values()):
        self_lim = float(lim["80d_self_senior" if d is not None and d.senior_self else "80d_self"])
        par_lim = float(lim["80d_parents_senior" if d is not None and d.senior_parents else "80d_parents"])
        for code, label, cap in (("80d_self", "80D health insurance: self", self_lim),
                                 ("80d_parents", "80D health insurance: parents", par_lim),
                                 ("80ccd1b", "80CCD(1B) NPS", float(lim["80ccd1b"])),
                                 ("24b", "24(b) home loan interest", float(lim["24b"]))):
            declared = float((d.items or {}).get(code) or 0) if d is not None else 0.0
            group = ins.get(code, 0.0)                     # 28 M: the group premium deducted here
            if declared or group or (d is not None and _accepted(d, code)):
                counted = (_counted(d, code, proven) if d is not None else 0.0) + group
                add(code, label + (" (with the group premium)" if group else ""), declared + group, counted, cap)
    pt = ann.get("pt", 0.0) + float(prev.get("pt") or 0)
    if pt:
        add("pt", "Professional tax", pt, pt, float(lim["pt"]))
    return {"total": round(total, 2), "lines": lines, "other_income": other_income, "prior_tds": prior_tds}


def tds_inputs(db: Session, emp: Employee, year: int, month: int, current: dict | None = None,
               today: date | None = None) -> dict:
    """For payroll's monthly TDS: the regime and the year's deductions (old regime), previous employer."""
    fy = income_tax.fy_of(year, month)
    d = get(db, emp, fy)
    regime = d.regime if d is not None else "new"
    if d is None:
        return {"regime": regime, "deductions": 0.0, "other_income": 0.0, "prior_tds": 0.0, "lines": []}
    today = today or today_for(db, emp)
    ann = annual(db, emp, year, month, current)
    ded = deductions(db, d, fy, ann, regime, proven_only(db, fy, today))
    return {"regime": regime, "deductions": ded["total"], "other_income": ded["other_income"],
            "prior_tds": ded["prior_tds"], "lines": ded["lines"]}


def _at_month(db: Session, fy: str, today: date) -> tuple[int, int]:
    dt = dates(db, fy)
    if today < dt["start"]:
        return dt["start"].year, 4
    if today > dt["end"]:
        return dt["end"].year, 3
    return today.year, today.month


def computation(db: Session, emp: Employee, fy: str, today: date | None = None) -> dict:
    """The year under both regimes: income, exemptions, deductions, taxable, tax, TDS so far, TDS a month."""
    today = today or today_for(db, emp)
    year, month = _at_month(db, fy, today)
    d = get(db, emp, fy)
    proven = proven_only(db, fy, today)
    ann = annual(db, emp, year, month)
    out = {"fy": fy, "as_of": f"{year}-{month:02d}", "proven_only": proven, "chosen": d.regime if d else "new",
           "regimes": {}}
    for regime in ("new", "old"):
        ded = deductions(db, d, fy, ann, regime, proven)
        tds, info = income_tax.monthly_tds(db, emp, year, month, ann["current_gross"], ann["full_gross"], regime=regime,
                                           other_income=ded["other_income"], deductions=ded["total"],
                                           prior_tds=ded["prior_tds"])
        out["regimes"][regime] = {**info, "monthly_tds": tds, "lines": ded["lines"], "deductions": ded["total"]}
    n, o = out["regimes"]["new"]["annual_tax"], out["regimes"]["old"]["annual_tax"]
    out["better"] = "new" if n <= o else "old"
    out["saving"] = round(abs(n - o), 2)
    return out


# ─────────────────────────────────────────────────────────────── views and year end

def proof_view(p: TaxProof) -> dict:
    return {"id": p.id, "item": p.item, "label": LABELS.get(p.item, p.item), "amount": p.amount, "status": p.status,
            "accepted_amount": p.accepted_amount, "note": p.note, "name": p.name, "type": p.content_type,
            "size": p.size, "url": f"/api/tax/proofs/{p.id}/file",
            "reviewed_at": p.reviewed_at.isoformat() + "Z" if p.reviewed_at else None,
            "created_at": p.created_at.isoformat() + "Z" if p.created_at else None}


def _earlier_missing(db: Session, emp: Employee, fy: str, today: date) -> list[str]:
    """45 E: months of this year before go-live whose old-payroll pay is not entered (YYYY-MM)."""
    from app.services import office_mode
    y = _start(fy)
    ref = min(max(today, date(y, 4, 1)), date(y + 1, 3, 31))
    gap = income_tax.ytd_missing(db, emp, ref.year, ref.month, office_mode.for_employee(db, emp)[1])
    return [f"{a}-{b:02d}" for a, b in gap]


def declaration_view(db: Session, emp: Employee, fy: str, d: TaxDeclaration | None, today: date | None = None,
                     with_computation: bool = True) -> dict:
    today = today or today_for(db, emp)
    dt = dates(db, fy)
    lim = income_tax.limits_for(db, fy)
    out = {"fy": fy, "applies": applies(db, emp),
           "employee": {"id": emp.id, "name": emp.name, "employee_code": emp.employee_code,
                        "department": emp.department, "designation": emp.designation},
           "id": d.id if d else None, "regime": d.regime if d else "new", "status": d.status if d else "draft",
           "items": (d.items or {}) if d else {}, "senior_self": bool(d and d.senior_self),
           "senior_parents": bool(d and d.senior_parents), "rent": d.rent if d else None,
           "prev_employer": d.prev_employer if d else None,
           "submitted_at": d.submitted_at.isoformat() + "Z" if d and d.submitted_at else None,
           "proofs": [proof_view(p) for p in d.proofs] if d else [],
           "dates": {**{k: v.isoformat() for k, v in dt.items()}, "lock": lock_for(db, fy, emp).isoformat()},
           "regime_locked": regime_locked(db, d, fy, today, emp), "regime_unlocked": bool(d and d.regime_unlocked),
           "editable": today <= dt["proof_end"], "proof_window_open": dt["proof_start"] <= today <= dt["proof_end"],
           "proven_only": today > dt["proof_end"], "limits": lim, "labels": LABELS,
           "to_confirm": bool(income_tax.rules_for(db, fy).get("to_confirm")),
           "earlier_pay_missing": _earlier_missing(db, emp, fy, today)}
    if with_computation and out["applies"]:
        out["computation"] = computation(db, emp, fy, today)
    return out


def hr_list(db: Session, fy: str) -> list[dict]:
    from sqlalchemy.orm import selectinload               # one query each for people and proofs, not one a row
    rows = (db.query(TaxDeclaration).options(selectinload(TaxDeclaration.employee), selectinload(TaxDeclaration.proofs))
            .filter(TaxDeclaration.fy == fy).all())
    out = []
    for d in rows:
        e = d.employee
        if e is None:
            continue
        declared = sum(float(v or 0) for v in (d.items or {}).values()) + (
            float(d.rent["monthly"]) * int(d.rent.get("months") or 12) if d.rent else 0.0)
        out.append({"id": d.id, "employee": {"id": e.id, "name": e.name, "employee_code": e.employee_code,
                                             "department": e.department},
                    "regime": d.regime, "status": d.status, "declared": round(declared, 2),
                    "accepted": round(sum(float(p.accepted_amount or 0) for p in d.proofs if p.status == "accepted"), 2),
                    "proofs": len(d.proofs), "proofs_pending": sum(1 for p in d.proofs if p.status == "pending"),
                    "regime_unlocked": d.regime_unlocked,
                    "submitted_at": d.submitted_at.isoformat() + "Z" if d.submitted_at else None})
    return sorted(out, key=lambda r: (-r["proofs_pending"], r["employee"]["name"]))


def statement(db: Session, emp: Employee, fy: str) -> dict:
    """The year's figures (Form 16 Part B), on the monthly TDS's basis: final payslips and the old payroll's months."""
    y = _start(fy)
    months = [(y, m) for m in range(4, 13)] + [(y + 1, m) for m in range(1, 4)]
    all_recs = db.query(PayrollRecord).filter(
        PayrollRecord.employee_id == emp.id, PayrollRecord.status == "final",
        (PayrollRecord.year * 100 + PayrollRecord.month).in_([a * 100 + b for a, b in months])).all()
    recs = {(r.year, r.month): r for r in all_recs}       # (the regular and any off-cycle: summed below, 26 E)
    basis = paid_basis(db, emp, months, all_recs)          # the monthly TDS's basis (F16)
    old = {(x.year, x.month): x for x in basis["ytd"]}     # 28 P: months the old payroll paid
    rows = [{"month": f"{a}-{b:02d}",
             "gross": round(sum(float(x.gross_salary or 0) for x in all_recs if (x.year, x.month) == (a, b)), 2),
             "tds": round(sum(float(x.tds or 0) for x in all_recs if (x.year, x.month) == (a, b)), 2)}
            if (a, b) in recs else
            {"month": f"{a}-{b:02d}", "gross": round(float(old[(a, b)].gross or 0), 2),
             "tds": round(float(old[(a, b)].tds or 0), 2), "previous_payroll": True}
            for a, b in months if (a, b) in recs or (a, b) in old]
    d = get(db, emp, fy)
    regime = d.regime if d else "new"
    r = income_tax.rules_for(db, fy, regime)
    gross = round(basis["gross"], 2)
    ann = {k: basis[k] for k in ("basic", "hra", "pf", "pt")}
    ann.update(premium(db, emp, y))
    ded = deductions(db, d, fy, ann, regime, proven=True)
    prev_income = ded["other_income"]
    taxable = max(0.0, gross + prev_income - float(r["standard_deduction"]) - ded["total"])
    tax = income_tax.annual_tax(taxable, r)
    tds = round(basis["tds"], 2)
    from app.models.compliance import EmployeeStatutory
    st = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == emp.id).first()
    return {"fy": fy, "regime": regime, "employee": {"name": emp.name, "employee_code": emp.employee_code,
                                                     "pan": getattr(st, "pan", None), "designation": emp.designation},
            "months": rows, "gross": gross, "previous_employer_income": prev_income,
            "standard_deduction": float(r["standard_deduction"]), "deductions": ded["lines"],
            "deductions_total": ded["total"], "taxable": round(taxable, 2), "tax": tax, "tds": tds,
            "previous_employer_tds": ded["prior_tds"], "balance": round(tax - tds - ded["prior_tds"], 2),
            "form_12bb": ({"rent": d.rent, "items": d.items, "prev_employer": d.prev_employer,
                           "proofs": [proof_view(p) for p in d.proofs]} if d else None)}


def quarter_rows(db: Session, fy: str, quarter: int) -> list[dict]:
    """Salary TDS for one quarter (24Q, annexure I style): per person per month, from finalised payslips."""
    if quarter not in (1, 2, 3, 4):
        raise _err("quarter", "1 to 4")
    y = _start(fy)
    months = {1: [(y, 4), (y, 5), (y, 6)], 2: [(y, 7), (y, 8), (y, 9)], 3: [(y, 10), (y, 11), (y, 12)],
              4: [(y + 1, 1), (y + 1, 2), (y + 1, 3)]}[quarter]
    from app.models.compliance import EmployeeStatutory
    pans = {s.employee_id: s.pan for s in db.query(EmployeeStatutory)}
    out = []
    recs = (db.query(PayrollRecord).filter(PayrollRecord.status == "final",
                                           (PayrollRecord.year * 100 + PayrollRecord.month).in_([a * 100 + b for a, b in months]))
            .order_by(PayrollRecord.year, PayrollRecord.month, PayrollRecord.employee_id).all())
    for r in recs:
        e = db.get(Employee, r.employee_id)
        if e is None or not applies(db, e) or r.is_contractor:
            continue
        out.append({"employee_code": e.employee_code or str(e.id), "name": e.name, "pan": pans.get(e.id) or "",
                    "month": f"{r.year}-{r.month:02d}", "amount_paid": round(float(r.gross_salary or 0), 2),
                    "tds": round(float(r.tds or 0), 2),
                    "finalised_on": r.finalized_at.date().isoformat() if r.finalized_at else ""})
    return out
