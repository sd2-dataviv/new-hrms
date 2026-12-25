"""
Roadmap 28 H: contractors and freelancers: payees, their bills and TDS on them (Income-tax Act 2025, section 393(1);
the Form 140 section codes 1023 / 1024 contract work, 1026 technical, 1027 professional).

  ensure_rates / rate_for / compute_tds       the rate, thresholds (one bill / the year, with the catch-up when the
                                              year crosses), no-PAN 20 %, a section 395 certificate within its limit
  save_payee / agency_payee / add_certificate
  save_bill / approve / cancel / agency_check / ledger
  dues_for_month / return_rows / cross_checks   for 26 B's register and the Form 140 file
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.payee import CATEGORIES, PAYEE_TYPES, LowerDeductionCertificate, Payee, PayeeBill, TdsRate

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
PAN_TYPE = {"P": "individual", "H": "huf", "F": "firm", "C": "company"}
# 2026-27, as carried over from 194C / 194J ("same rates"); data, an advisor confirms
SEED = [
    ("contractor", "individual", 1.0, 30_000.0, 100_000.0, "1023"),
    ("contractor", "huf", 1.0, 30_000.0, 100_000.0, "1023"),
    ("contractor", "firm", 2.0, 30_000.0, 100_000.0, "1024"),
    ("contractor", "company", 2.0, 30_000.0, 100_000.0, "1024"),
    ("contractor", "other", 2.0, 30_000.0, 100_000.0, "1024"),
    ("professional", "any", 10.0, None, 50_000.0, "1027"),
    ("technical", "any", 2.0, None, 50_000.0, "1026"),
]
LIVE = ("approved", "paid")


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def tax_year_of(d: date) -> int:
    return d.year if d.month >= 4 else d.year - 1


def ensure_rates(db: Session, tax_year: int) -> None:
    if db.query(TdsRate.id).filter(TdsRate.tax_year == tax_year).first() is not None:
        return
    base = db.query(TdsRate).filter(TdsRate.tax_year < tax_year).order_by(TdsRate.tax_year.desc()).all()
    if base:                                              # a new year: last year's rows carried forward
        y = base[0].tax_year
        for r in [r for r in base if r.tax_year == y]:
            db.add(TdsRate(tax_year=tax_year, category=r.category, payee_type=r.payee_type, rate=r.rate,
                           single_limit=r.single_limit, yearly_limit=r.yearly_limit, no_pan_rate=r.no_pan_rate,
                           section_code=r.section_code, note=f"Carried from {y}; an advisor confirms"))
    else:
        for cat, typ, rate, single, yearly, code in SEED:
            db.add(TdsRate(tax_year=tax_year, category=cat, payee_type=typ, rate=rate, single_limit=single,
                           yearly_limit=yearly, no_pan_rate=20.0, section_code=code,
                           note="Seeded 2026-27 (194C / 194J carried into section 393); an advisor confirms"))
    db.commit()


def rate_for(db: Session, tax_year: int, category: str, payee_type: str) -> TdsRate:
    ensure_rates(db, tax_year)
    rows = db.query(TdsRate).filter(TdsRate.tax_year == tax_year, TdsRate.category == category).all()
    r = next((x for x in rows if x.payee_type == payee_type), None) or next((x for x in rows if x.payee_type == "any"), None)
    if r is None:
        raise _err(["category"], "No TDS rate for this category and payee type: add one (TDS rates)")
    return r


# ─────────────────────────────────────────────────────────────── payees

def _pan(v: str | None) -> str | None:
    from app.services.field_security import mask             # §66 phase 6: masked on screens; Show is audited
    return mask("pan", v)


def payee_view(p: Payee, db: Session | None = None, viewer=None) -> dict:
    warn = []
    if p.pan and PAN_TYPE.get(p.pan[3]) and PAN_TYPE[p.pan[3]] != p.payee_type:
        warn.append(f"The PAN's 4th letter ({p.pan[3]}) says {PAYEE_TYPES[PAN_TYPE[p.pan[3]]].lower()}, "
                    f"not {PAYEE_TYPES.get(p.payee_type, p.payee_type).lower()}")
    if not p.pan:
        warn.append("No PAN: TDS is 20 %")
    if db is not None and p.pan:
        if db.query(Payee.id).filter(Payee.pan == p.pan, Payee.id != p.id).first():
            warn.append("Another payee has the same PAN")
    if db is not None and p.bank_account:
        if db.query(Payee.id).filter(Payee.bank_account == p.bank_account, Payee.id != p.id).first():
            warn.append("Another payee has the same bank account")
    t = date.today()
    return {"id": p.id, "kind": p.kind, "agency_id": p.agency_id, "entity_id": p.entity_id, "name": p.name,
            "pan": _pan(p.pan), "payee_type": p.payee_type, "category": p.category, "email": p.email, "phone": p.phone,
            "gstin": p.gstin, "bank_name": p.bank_name,
            "bank_account": f"••••{p.bank_account[-4:]}" if p.bank_account else None, "bank_ifsc": p.bank_ifsc,
            "is_active": p.is_active, "notes": p.notes, "warnings": warn,
            "can_reveal": bool(p.pan and viewer is not None and _may_reveal(db, viewer)),
            "certificates": [{"id": c.id, "number": c.number, "rate": c.rate, "limit": c.limit,
                              "valid_from": c.valid_from.isoformat(), "valid_to": c.valid_to.isoformat(),
                              "current": c.valid_from <= t <= c.valid_to} for c in p.certificates]}


def _may_reveal(db, viewer) -> bool:
    from app.services.field_security import may_reveal
    return may_reveal(db, viewer, "pan")


def save_payee(db: Session, hr: Employee, data: dict, p: Payee | None = None, request=None) -> Payee:
    from app.services.field_security import looks_masked
    if looks_masked(data.get("pan")):
        data = {k: v for k, v in data.items() if k != "pan"}    # sent back masked: unchanged
    new = p is None
    p = p or Payee(kind="freelancer", created_by=hr.id)
    if new or "name" in data:
        name = str(data.get("name") or "").strip()[:120]
        if len(name) < 2:
            raise _err(["name"], "The payee's name (as on their PAN)")
        p.name = name
    if "pan" in data:
        pan = re.sub(r"\s", "", str(data.get("pan") or "")).upper()
        if pan and not PAN_RE.match(pan):
            raise _err(["pan"], "A PAN such as ABCPS1234K (or blank: TDS is then 20 %)")
        p.pan = pan or None
    if "payee_type" in data or new:
        t = data.get("payee_type") or (PAN_TYPE.get(p.pan[3]) if p.pan else None) or "individual"
        if t not in PAYEE_TYPES:
            raise _err(["payee_type"], "Individual, HUF, firm, company or other")
        p.payee_type = t
    if "category" in data or new:
        c = data.get("category") or "contractor"
        if c not in CATEGORIES:
            raise _err(["category"], "Contract work, professional or technical fees")
        p.category = c
    if data.get("gstin"):
        from app.routers.agencies import GSTIN
        data = {**data, "gstin": str(data["gstin"]).strip().upper()}
        if not GSTIN.match(data["gstin"]):
            raise _err(["gstin"], "GSTIN must be 15 characters, e.g. 27AAPFU0939F1ZV")
    from app.schemas.employee import _validate_email, _validate_phone
    for k, check in (("email", _validate_email), ("phone", _validate_phone)):
        if data.get(k):
            try:
                data = {**data, k: check(str(data[k]))}
            except ValueError as e:
                raise _err([k], str(e))
    for k in ("email", "phone", "gstin", "bank_name", "notes"):
        if k in data:
            setattr(p, k, (str(data[k] or "").strip()[:120]) or None)
    if "bank_account" in data or "bank_ifsc" in data:
        acct = re.sub(r"\s", "", str(data.get("bank_account", p.bank_account) or ""))
        ifsc = str(data.get("bank_ifsc", p.bank_ifsc) or "").strip().upper()
        if acct and not re.fullmatch(r"[A-Za-z0-9]{5,35}", acct):
            raise _err(["bank_account"], "5 to 35 letters or digits")
        if ifsc and not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ifsc):
            raise _err(["bank_ifsc"], "An IFSC such as HDFC0001234")
        if (acct or None, ifsc or None) != (p.bank_account, p.bank_ifsc):
            if p.bank_account:                                   # a first account is not a change
                p.bank_changed_at = datetime.utcnow()
            p.bank_account, p.bank_ifsc = acct or None, ifsc or None
            p.rzp_fund_account_id = p.bank_hash = None          # a new fund account at the next payout
    if "entity_id" in data:
        p.entity_id = data["entity_id"] or None
    if "is_active" in data and data["is_active"] is not None:
        p.is_active = bool(data["is_active"])
    if new:
        db.add(p)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "payee_saved", hr.id, {"payee_id": p.id, "name": p.name, "new": new}, request=request,
               resource_type="payee", resource_id=p.id)
    return p


def agency_payee(db: Session, hr: Employee, agency) -> Payee:
    p = db.query(Payee).filter(Payee.agency_id == agency.id).first()
    if p is None:
        p = Payee(kind="agency", agency_id=agency.id, name=agency.name, gstin=agency.gstin, email=agency.email,
                  phone=agency.phone, payee_type="firm", category="contractor", created_by=hr.id)
        db.add(p)
        db.commit()
    return p


def add_certificate(db: Session, hr: Employee, p: Payee, data: dict) -> dict:
    number = str(data.get("number") or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{10}|[A-Z0-9]{15}", number):
        raise _err(["number"], "The certificate's 10 or 15 character number")
    try:
        rate, limit = float(data.get("rate")), float(data.get("limit"))
        vf, vt = date.fromisoformat(str(data.get("valid_from"))), date.fromisoformat(str(data.get("valid_to")))
    except (TypeError, ValueError):
        raise _err(["rate"], "The rate, the amount it covers and its dates") from None
    if not math.isfinite(rate) or not math.isfinite(limit) or not 0 <= rate <= 30 or not 0 < limit <= 1_000_000_000 or vt < vf:
        raise _err(["rate"], "A rate 0-30 %, an amount over 0, and an end on or after the start")
    if any(c.number == number for c in p.certificates or []):
        raise _err(["number"], "This certificate is already added")
    db.add(LowerDeductionCertificate(payee_id=p.id, number=number, rate=rate, limit=limit, valid_from=vf, valid_to=vt))
    db.commit()
    db.refresh(p)
    from app.services.audit_service import log_action
    log_action(db, "payee_certificate_added", hr.id, {"payee_id": p.id, "number": number, "rate": rate, "limit": limit,
                                                      "valid_from": vf.isoformat(), "valid_to": vt.isoformat()},
               resource_type="payee", resource_id=p.id)
    return payee_view(p, db)


# ─────────────────────────────────────────────────────────────── TDS

def _year_bills(db: Session, payee_id: int, tax_year: int, exclude_id: int | None) -> list[PayeeBill]:
    first, last = date(tax_year, 4, 1), date(tax_year + 1, 3, 31)
    rows = (db.query(PayeeBill).filter(PayeeBill.payee_id == payee_id, PayeeBill.status.in_(("draft", *LIVE)),
                                       PayeeBill.bill_date >= first, PayeeBill.bill_date <= last).all())
    return [b for b in rows if b.id != exclude_id]


def compute_tds(db: Session, p: Payee, category: str, amount: float, bill_date: date,
                exclude_id: int | None = None) -> dict:
    """{rate, tds, base, text, section_code, remark ("", "A", "C", "Y"), certificate}."""
    ty = tax_year_of(bill_date)
    r = rate_for(db, ty, category, p.payee_type)
    earlier = _year_bills(db, p.id, ty, exclude_id)
    year_before = round(sum(b.amount for b in earlier if b.category == category), 2)
    untaxed = round(sum(b.amount for b in earlier if b.category == category and not b.tds and b.status in LIVE), 2)
    over_single = r.single_limit is not None and amount > r.single_limit
    crosses = r.yearly_limit is not None and year_before + amount > r.yearly_limit
    if not (over_single or crosses):
        return {"rate": 0.0, "tds": 0.0, "base": 0.0, "section_code": r.section_code, "remark": "Y",
                "certificate": None,
                "text": f"No TDS: below the threshold (this bill {amount:,.0f}; the year so far {year_before:,.0f}"
                        + (f"; limits {r.single_limit:,.0f} a bill / {r.yearly_limit:,.0f} a year)"
                           if r.single_limit else f"; limit {r.yearly_limit:,.0f} a year)")}
    base = amount
    catch = crosses and year_before <= (r.yearly_limit or 0) and untaxed > 0
    if catch:                                             # the year crossed now: the earlier untaxed bills too
        base = round(amount + untaxed, 2)
    rate, remark, cert = r.rate, "", None
    why = f"{r.rate:g} % ({CATEGORIES[category].lower()}, {PAYEE_TYPES.get(p.payee_type, p.payee_type).lower()})"
    if not (p.pan and PAN_RE.match(p.pan)):
        rate, remark, why = r.no_pan_rate, "C", f"{r.no_pan_rate:g} %: no valid PAN"
    else:
        for c in p.certificates:
            if c.valid_from <= bill_date <= c.valid_to:
                used = sum(b.amount for b in db.query(PayeeBill).filter(PayeeBill.payee_id == p.id,
                                                                        PayeeBill.status.in_(LIVE))
                           if b.id != exclude_id and (b.tds_working or {}).get("certificate") == c.number)
                if used + amount <= c.limit + 0.004:
                    rate, remark, cert = c.rate, "A", c.number
                    why = f"{c.rate:g} %: lower-deduction certificate {c.number} (section 395)"
                break
    tds = round(base * rate / 100, 2)
    text = why + (f"; the year crossed {r.yearly_limit:,.0f}, so {untaxed:,.0f} of earlier bills is included"
                  if catch else "") + (f"; one bill over {r.single_limit:,.0f}" if over_single and not catch else "")
    return {"rate": rate, "tds": tds, "base": base, "section_code": r.section_code, "remark": remark,
            "certificate": cert, "text": text}


# ─────────────────────────────────────────────────────────────── bills

def bill_view(b: PayeeBill) -> dict:
    return {"id": b.id, "payee_id": b.payee_id, "payee": b.payee.name if b.payee else None,
            "pan": _pan(b.payee.pan) if b.payee else None, "number": b.number, "bill_date": b.bill_date.isoformat(),
            "category": b.category, "amount": b.amount, "gst": b.gst, "tds_rate": b.tds_rate, "tds": b.tds,
            "tds_working": b.tds_working or {}, "override_reason": b.override_reason, "net": b.net,
            "department": b.department, "location_id": b.location_id, "agency_check": b.agency_check,
            "compliance_override": b.compliance_override,
            "has_file": bool(b.file_path), "file_name": b.file_name, "status": b.status, "note": b.note,
            "created_by": b.created_by, "approved_by": b.approved_by,
            "approved_at": b.approved_at.isoformat() if b.approved_at else None,
            "paid_at": b.paid_at.isoformat() if b.paid_at else None, "payment_ref": b.payment_ref}


def _money(v, field: str, allow_zero: bool = False) -> float:
    try:
        x = round(float(v), 2)
    except (TypeError, ValueError):
        raise _err([field], "An amount") from None
    if not math.isfinite(x) or x < 0 or (x == 0 and not allow_zero) or x > 1_000_000_000:
        raise _err([field], "An amount more than 0" if not allow_zero else "0 or more")
    return x


def save_bill(db: Session, hr: Employee, data: dict, b: PayeeBill | None = None, request=None) -> PayeeBill:
    new = b is None
    if not new and b.status != "draft":
        raise HTTPException(409, "Only a draft bill changes (cancel it and enter it again)")
    b = b or PayeeBill(created_by=hr.id, status="draft")
    p = db.get(Payee, int(data.get("payee_id") or b.payee_id or 0))
    if p is None or not p.is_active:
        raise _err(["payee_id"], "The payee")
    b.payee_id = p.id
    b.number = (str(data.get("number", b.number) or "").strip()[:40]) or None
    if not b.number:
        raise _err(["number"], "The bill / invoice number")
    raw_date = data.get("bill_date", b.bill_date)
    try:
        b.bill_date = raw_date if isinstance(raw_date, date) else date.fromisoformat(str(raw_date))
    except ValueError:
        raise _err(["bill_date"], "The bill's date") from None
    if b.bill_date > date.today():
        raise _err(["bill_date"], "Not a day in the future")
    from app.services.location_service import utc_now
    if tax_year_of(b.bill_date) < tax_year_of(utc_now().date()) - 1:
        raise _err(["bill_date"], "Before last tax year: check the date")
    b.category = data.get("category") or b.category or p.category
    if b.category not in CATEGORIES:
        raise _err(["category"], "Contract work, professional or technical fees")
    b.amount = _money(data.get("amount", b.amount), "amount")
    b.gst = _money(data.get("gst", b.gst) or 0, "gst", allow_zero=True)        # decision 6: TDS before GST
    b.entity_id = data.get("entity_id", b.entity_id) or p.entity_id
    from app.services.org_scope import visible_entity_ids
    ids = visible_entity_ids(db)
    if ids is not None and b.entity_id is not None and int(b.entity_id) not in ids:
        raise _err(["entity_id"], "That company was not found")
    b.department = (str(data.get("department", b.department) or "").strip()[:100]) or None
    b.location_id = data.get("location_id", b.location_id) or None
    b.note = (str(data.get("note", b.note) or "").strip()[:300]) or None
    dup = (db.query(PayeeBill.id).filter(PayeeBill.payee_id == p.id, PayeeBill.number == b.number,
                                         PayeeBill.status != "cancelled", PayeeBill.id != (b.id or -1)).first())
    if dup:
        raise _err(["number"], "This payee's bill with that number is already entered")
    w = compute_tds(db, p, b.category, b.amount, b.bill_date, b.id)
    override = data.get("tds_override")
    if override not in (None, ""):
        reason = str(data.get("override_reason") or "").strip()
        if len(reason) < 5:
            raise _err(["override_reason"], "Why the TDS differs from the worked-out amount")
        b.tds = _money(override, "tds_override", allow_zero=True)
        if b.tds > round(b.amount + b.gst, 2):
            raise _err(["tds_override"], f"At most the bill's amount with GST ({b.amount + b.gst:,.2f})")
        b.override_reason = reason[:300]
        w["text"] = f"Set by HR: {reason[:120]} (worked out: {w['tds']:,.2f})"
    else:
        b.tds, b.override_reason = w["tds"], None
    b.tds_rate, b.tds_working = w["rate"], w
    b.net = round(b.amount + b.gst - b.tds, 2)
    if p.kind == "agency" and b.category == "contractor" and data.get("check_month"):
        b.agency_check = agency_check(db, p, str(data["check_month"]), b.amount)
    if new:
        db.add(b)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "payee_bill_saved", hr.id, {"bill_id": b.id, "payee_id": p.id, "amount": b.amount, "tds": b.tds,
                                                "override": b.override_reason}, request=request,
               resource_type="payee_bill", resource_id=b.id)
    return b


AGENCY_PF_ADMIN = 0.01        # EPF admin 0.5 % + EDLI 0.5 % on top of the employer's 12 %


def agency_check(db: Session, p: Payee, month: str, amount: float) -> dict:
    """The agency's staff that month priced from our attendance (Agencies → summary) against the bill."""
    from app.routers.agencies import _summary
    y, m = (int(x) for x in month.split("-")[:2])
    s = _summary(db, p.agency, y, m)
    # stage 7: the bill carries the employer PF / ESI the agency pays and its service charge, not wages only
    from app.services import india_compliance, org_scope, salary_structure
    rules = india_compliance.rules_of(org_scope.default_entity(db))
    esi_limit = float(rules.get("esi_wage_limit") or 21000)
    pf = esi = 0.0
    for r in s.get("rows") or []:
        w = float(r.get("amount") or 0)
        pf += india_compliance.capped_wage(rules, w, y, m) * (salary_structure.PF_RATE + AGENCY_PF_ADMIN)
        esi += w * salary_structure.ESI_EMPLOYER if 0 < w <= esi_limit else 0.0
    fee_pct = float(p.agency.service_charge_pct or 0)
    fee = s["total"] * fee_pct / 100
    expected = round(s["total"] + pf + esi + fee, 2)
    diff = round(amount - expected, 2)
    pct = round(diff / expected * 100, 1) if expected else None
    return {"year": y, "month": m, "ours": s["total"], "wages": s["total"], "employer_pf": round(pf, 2),
            "employer_esi": round(esi, 2), "service_charge": round(fee, 2), "service_charge_pct": fee_pct,
            "expected": expected, "difference": diff, "percent": pct,
            "flag": bool(expected) and abs(diff) > max(1000.0, 0.05 * expected)}


def approve(db: Session, hr: Employee, b: PayeeBill, request=None, compliance_reason: str | None = None) -> PayeeBill:
    if b.status != "draft":
        raise HTTPException(409, f"This bill is {b.status}")
    if b.created_by == hr.id:
        raise HTTPException(403, "Another person approves a bill (not who entered it)")
    from app.services import contract_wages                 # 36 C: warn only; the HR Head approves anyway, logged
    override = contract_wages.approve_override(db, hr, b, compliance_reason)
    w = compute_tds(db, b.payee, b.category, b.amount, b.bill_date, b.id)     # the year may have moved on
    if not b.override_reason and abs(w["tds"] - b.tds) > 0.004:
        b.tds, b.tds_rate, b.tds_working = w["tds"], w["rate"], w
        b.net = round(b.amount + b.gst - b.tds, 2)
    b.status, b.approved_by, b.approved_at = "approved", hr.id, datetime.utcnow()
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "payee_bill_approved", hr.id, {"bill_id": b.id, "tds": b.tds, "net": b.net}, request=request,
               resource_type="payee_bill", resource_id=b.id)
    if override:
        log_action(db, "payee_bill_compliance_override", hr.id,
                   {"bill_id": b.id, "missing": override["missing"], "reason": override["reason"],
                    "year": override["year"], "month": override["month"]},
                   request=request, resource_type="payee_bill", resource_id=b.id)
    bill_hook(db, "bill.approved", b)
    return b


def bill_hook(db: Session, event: str, b: PayeeBill, **extra) -> None:
    """28 P: the bill's webhook."""
    from app.services import webhooks
    webhooks.emit(db, event, {"bill_id": b.id, "payee_id": b.payee_id, "payee": b.payee.name if b.payee else None,
                              "number": b.number, "bill_date": b.bill_date.isoformat(), "amount": b.amount,
                              "gst": b.gst, "tds": b.tds, "net": b.net, "status": b.status,
                              "payment_ref": b.payment_ref, **extra})


def cancel(db: Session, hr: Employee, b: PayeeBill, reason: str | None, request=None) -> PayeeBill:
    from app.models.payout import PayoutLine
    if b.status == "paid":
        raise HTTPException(409, "A paid bill can't be cancelled")
    if b.status == "cancelled":
        raise HTTPException(409, "This bill is already cancelled")
    live = db.query(PayoutLine.id).filter(PayoutLine.bill_id == b.id,
                                          PayoutLine.status.in_(("ready", "processing", "paid", "outside"))).first()
    if live:
        raise HTTPException(409, "This bill is in a payment batch: cancel that line first")
    b.status, b.note = "cancelled", ((reason or "").strip()[:300] or b.note)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "payee_bill_cancelled", hr.id, {"bill_id": b.id, "reason": reason}, request=request,
               resource_type="payee_bill", resource_id=b.id)
    return b


def ledger(db: Session, tax_year: int) -> list[dict]:
    first, last = date(tax_year, 4, 1), date(tax_year + 1, 3, 31)
    out: dict[int, dict] = {}
    for b in db.query(PayeeBill).filter(PayeeBill.status.in_(LIVE), PayeeBill.bill_date >= first,
                                        PayeeBill.bill_date <= last):
        x = out.setdefault(b.payee_id, {"payee_id": b.payee_id, "payee": b.payee.name, "pan": _pan(b.payee.pan),
                                        "bills": 0, "amount": 0.0, "gst": 0.0, "tds": 0.0, "paid": 0.0})
        x["bills"] += 1
        x["amount"] = round(x["amount"] + b.amount, 2)
        x["gst"] = round(x["gst"] + b.gst, 2)
        x["tds"] = round(x["tds"] + b.tds, 2)
        x["paid"] = round(x["paid"] + (b.net if b.status == "paid" else 0), 2)
    return sorted(out.values(), key=lambda r: r["payee"].lower())


# ─────────────────────────────────────────────────────────────── dues, the quarter, checks

def month_tds(db: Session, year: int, month: int) -> dict:
    """{entity_id: (TDS, payees)} on bills dated in the month (approved / paid): the "TDS non-salary" due."""
    from calendar import monthrange
    first, last = date(year, month, 1), date(year, month, monthrange(year, month)[1])
    out: dict = {}
    for b in db.query(PayeeBill).filter(PayeeBill.status.in_(LIVE), PayeeBill.bill_date >= first,
                                        PayeeBill.bill_date <= last, PayeeBill.tds > 0):
        k = b.entity_id
        x = out.setdefault(k, [0.0, set()])
        x[0] += float(b.tds)
        x[1].add(b.payee_id)
    return {k: (round(v[0], 2), len(v[1])) for k, v in out.items()}


def return_rows(db: Session, fy_start: int, quarter: int) -> dict:
    from app.models.dues import StatutoryDue
    from app.services import statutory_dues
    months = statutory_dues.quarter_months(fy_start, quarter)
    challans = []
    for d in db.query(StatutoryDue).filter(StatutoryDue.kind == "tds_ns"):
        if (d.year, d.month) in months:
            for c in d.challans:
                challans.append({"due_id": d.id, "month": f"{d.year}-{d.month:02d}", "cin": c.reference,
                                 "bsr_code": c.bsr_code, "serial": c.serial, "paid_on": c.paid_on.isoformat(),
                                 "amount": c.amount})
    from calendar import monthrange
    first = date(*months[0], 1)
    last = date(*months[-1], monthrange(*months[-1])[1])
    bills = []
    for b in db.query(PayeeBill).filter(PayeeBill.status.in_(LIVE), PayeeBill.bill_date >= first,
                                        PayeeBill.bill_date <= last).order_by(PayeeBill.bill_date):
        w = b.tds_working or {}
        bills.append({"bill_id": b.id, "month": f"{b.bill_date.year}-{b.bill_date.month:02d}", "payee": b.payee.name,
                      "pan": (b.payee.pan or "").upper(), "amount": b.amount, "tds": b.tds, "rate": b.tds_rate,
                      "date": b.bill_date.isoformat(), "section_code": w.get("section_code") or "",
                      "remark": w.get("remark") or "", "certificate": w.get("certificate")})
    return {"fy": f"{fy_start}-{str(fy_start + 1)[-2:]}", "quarter": quarter, "challans": challans, "bills": bills,
            "tds_bills": round(sum(b["tds"] for b in bills), 2),
            "tds_challans": round(sum(c["amount"] for c in challans), 2)}


def cross_checks(db: Session, fy_start: int, quarter: int) -> dict:
    data = return_rows(db, fy_start, quarter)
    issues = []
    for b in data["bills"]:
        if b["tds"] and not PAN_RE.match(b["pan"] or ""):
            issues.append({"kind": "pan", "bill_id": b["bill_id"], "text": f"{b['payee']}: no valid PAN (20 %)"})
        if b["remark"] == "Y" and b["tds"] == 0:
            continue
    for b in db.query(PayeeBill).filter(PayeeBill.override_reason.isnot(None), PayeeBill.status.in_(LIVE)):
        if b.bill_date.year * 100 + b.bill_date.month in {int(m.replace("-", "")) for m in {x["month"] for x in data["bills"]}}:
            issues.append({"kind": "override", "bill_id": b.id,
                           "text": f"{b.payee.name} bill {b.number}: TDS set by hand ({b.override_reason})"})
    return {**{k: data[k] for k in ("fy", "quarter")}, "tds_deducted": data["tds_bills"],
            "tds_deposited": data["tds_challans"], "difference": round(data["tds_bills"] - data["tds_challans"], 2),
            "issues": issues}
