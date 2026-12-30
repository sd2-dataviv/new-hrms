"""
Roadmap 26 A: paying the salaries through approved payment batches.

  sources     a month's final regular payslips (held / released / cash / no bank left out), a final off-cycle run,
              or salaries released in a date range; a payslip is in one live batch at most
  prepare     pay HR makes a draft batch (lines, flags: bank changed, over the limit, an account shared)
  approve     ANOTHER pay HR person, with their 2-step code (app or a code by email / phone), within the limits;
              a payout batch also within the RazorpayX balance; then it is sent in the background
  file mode   the bank file in the company's layout -> "sent to bank" -> "paid" (failed lines picked)
  payouts     RazorpayX: a contact and a fund account per person (again when the bank changes), one payout per line
              with an idempotency key per attempt; statuses from the signed webhook and a 10-minute check
  retry / write_off / cancel / reconciliation / the reopen guard
Phase 7 (§66): Gulf companies (the WPS / bank file, in the company's currency), a pay date (the file's value date),
the batch checked against the payroll register before approval, the file made once and stored encrypted with its
SHA-256 (downloads give the same bytes), the bank's response file, a whole file rejected by the bank, reconciliation
of month, off-cycle and Gulf pay per currency.
§78 B: how a batch was sent (by hand once its file is made, the bank's response, the bank statement); a statement's
debit marks a line paid, a confirmed return reverses it (services/bank_statements.py).
"""
from __future__ import annotations

import calendar
import hashlib
import logging
import os
import threading
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError

from app.models.compliance import EmployeeStatutory
from app.models.employee import Employee
from app.models.payout import CompanyBankAccount, PayoutBatch, PayoutLine, PayoutResponse
from app.models.payroll import OffCycleRun, PayrollRecord
from app.services import payroll_checks, secretbox

log = logging.getLogger(__name__)
LIVE = ("ready", "processing", "paid", "failed", "reversed", "outside")      # a payslip in one of these is taken
REPAYABLE = ("failed", "reversed")      # a bank-file line in one of these is paid again in a new batch
LINK_COLS = ("record_id", "bill_id", "advance_id", "claim_id", "trip_id")
FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "payouts")
# (per person, per batch) when a company has set none: India's, the Gulf's in AED / SAR / QAR, or in dinars and rials
LIMITS = {"INR": (500_000.0, 10_000_000.0), "KWD": (5_000.0, 200_000.0), "BHD": (5_000.0, 200_000.0),
          "OMR": (5_000.0, 200_000.0), "JMD": (5_000_000.0, 500_000_000.0)}
GULF_LIMITS = (50_000.0, 2_000_000.0)


def live_lines(db: Session, col, ids):
    """Lines that hold their item (payslip, bill, advance, claim, trip) in col: a failed bank-file line does not."""
    from sqlalchemy import and_, not_
    return (db.query(PayoutLine).join(PayoutBatch, PayoutLine.batch_id == PayoutBatch.id)
            .filter(col.in_(list(ids) or [-1]), PayoutLine.status.in_(LIVE),
                    not_(and_(PayoutLine.status.in_(REPAYABLE), PayoutBatch.mode == "file"))))


def _supersede(db: Session, b: PayoutBatch) -> None:
    """A new batch pays items again whose bank-file line failed: those old lines are 'moved' to it."""
    moved = set()
    for col_name in LINK_COLS:
        col = getattr(PayoutLine, col_name)
        ids = {getattr(ln, col_name) for ln in b.lines if getattr(ln, col_name)}
        if not ids:
            continue
        for old in (db.query(PayoutLine).join(PayoutBatch, PayoutLine.batch_id == PayoutBatch.id)
                    .filter(col.in_(ids), PayoutLine.batch_id != b.id, PayoutLine.status.in_(REPAYABLE),
                            PayoutBatch.mode == "file")):
            old.status, old.note = "moved", f"Paid again in batch #{b.id}"
            moved.add(old.batch)
    for ob in moved:
        _settle(ob)
DONE = ("paid", "outside", "cancelled")
POLL_AFTER = timedelta(minutes=10)
_client_factory = None                       # tests: a function returning an httpx.Client (the fake RazorpayX)


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def account_key(account: str | None, ifsc: str | None) -> str | None:
    return f"{account.strip()}|{(ifsc or '').strip().upper()}" if account else None


def _hash(account: str | None, ifsc: str | None, key: bytes | None = None) -> str | None:
    from app.core.fieldcrypt import lookup_hash          # §66 phase 6: keyed, not a plain SHA-256
    return lookup_hash(account_key(account, ifsc), key)


def mask(account: str | None) -> str | None:
    return f"••••{account.strip()[-4:]}" if account else None


def gulf_account_key(iban: str | None, code: str | None, person_id: str | None) -> str | None:
    return f"{iban.strip().upper()}|{(code or '').strip().upper()}|{(person_id or '').strip()}" if iban else None


def _ghash(iban: str | None, code: str | None, person_id: str | None, key: bytes | None = None) -> str | None:
    """A Gulf line's account fingerprint: the IBAN, the bank code and the WPS person ID (keyed, as India's)."""
    from app.core.fieldcrypt import lookup_hash
    return lookup_hash(gulf_account_key(iban, code, person_id), key)


def default_limits(currency: str | None) -> tuple[float, float]:
    return LIMITS.get((currency or "INR").upper(), GULF_LIMITS)


def limits_of(acct: CompanyBankAccount | None, currency: str | None) -> tuple[float, float]:
    if acct is None:
        return default_limits(currency)
    return float(acct.per_person_limit), float(acct.per_batch_limit)


def moved_to_batches() -> AppError:
    """Phase 7: the old direct salary-file downloads."""
    return AppError(410, "Salary files now come from an approved payment batch (Payroll → Payouts)",
                    code="moved_to_batches")


def _company(db: Session, entity_id):
    from app.models.org import LegalEntity
    from app.services import org_scope
    return db.get(LegalEntity, int(entity_id)) if entity_id else org_scope.default_entity(db)


def _is_gulf(ent) -> bool:
    from app.services import gulf_payroll
    return gulf_payroll.is_gulf(ent)


def _is_jamaica(ent) -> bool:
    """§79: a Jamaican company pays by the bank's layout file (account and bank / branch code, no IFSC)."""
    from app.services import jamaica_payroll
    return jamaica_payroll.is_jamaica(ent)


def _branch(st, ent) -> str | None:
    """The branch an employee's account is hashed and paid with: Jamaica's bank / branch code, else the IFSC."""
    return st.bank_routing_code if _is_jamaica(ent) else st.bank_ifsc


def _bank_ok(st, ent) -> bool:
    """Paid to a bank: an account, and an IFSC in India (a Jamaican branch code is optional, as for salaries)."""
    return bool(st and st.payment_mode != "cash" and st.bank_account and (_is_jamaica(ent) or st.bank_ifsc))


def _only_company(db: Session):
    """The one active company when there is only one (a batch for "Everyone" is then that company's)."""
    from app.models.org import LegalEntity
    ents = db.query(LegalEntity).filter(LegalEntity.is_active == True).limit(2).all()  # noqa: E712
    return ents[0] if len(ents) == 1 else None


def _own_company(entity_id, ents: dict) -> tuple[int | None, str]:
    """(company, currency) of a claims / advances batch: a Jamaican company's own, so its file is its layout in JMD."""
    one = next(iter(ents.values())) if len(ents) == 1 else None
    if _is_jamaica(one):
        return entity_id or one.id, (one.currency or "JMD").upper()
    return entity_id, "INR"


def _today(ent) -> date:
    """Today where the company is (a pay date is past by its own calendar)."""
    from app.services import location_service
    return location_service.now_in((getattr(ent, "timezone", None) or location_service.FALLBACK_TIMEZONE)).date()


def _pay_date(db: Session, data: dict, ent, run=None) -> date:
    """The batch's pay date (the file's value date): as given (not past), else the off-cycle run's or the company's
    usual pay day, never before today."""
    from app.services import payroll_controls
    raw, today = data.get("pay_date"), _today(ent)
    if raw:
        try:
            d = raw if isinstance(raw, date) else date.fromisoformat(str(raw))
        except ValueError:
            raise _err(["pay_date"], "A date") from None
        if d < today:
            raise _err(["pay_date"], f"The pay date has passed (today is {today:%d %b %Y})")
    elif run is not None:
        d = run.pay_date
    elif data.get("source") == "month" and data.get("year") and data.get("month"):
        d = payroll_controls.usual_pay_date(ent, int(data["year"]), int(data["month"]))
    else:
        d = today
    d = max(d, today)
    if d > today + timedelta(days=366):
        raise _err(["pay_date"], "Within a year")
    return d


def _log(db, user: Employee | None, action: str, b: PayoutBatch, extra: dict | None = None, request=None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, user.id if user else None, {"batch_id": b.id, "source": b.source, "mode": b.mode,
                                                       "count": b.count, "total": b.total, **(extra or {})},
               request=request, resource_type="payout_batch", resource_id=b.id)


# ─────────────────────────────────────────────────────────────── the company's account

def account_for(db: Session, entity_id: int | None) -> CompanyBankAccount | None:
    if entity_id is None:
        from app.services import org_scope
        ent = org_scope.default_entity(db)
        entity_id = ent.id if ent else None
    return db.query(CompanyBankAccount).filter(CompanyBankAccount.entity_id.is_(entity_id) if entity_id is None
                                               else CompanyBankAccount.entity_id == entity_id).first()


def account_view(a: CompanyBankAccount | None, entity_id: int | None = None, currency: str | None = None) -> dict:
    if a is None:
        person, batch = default_limits(currency)               # in the company's currency (JMD's are larger)
        return {"entity_id": entity_id, "account_number": None, "ifsc": None, "bank_name": None, "layout_id": None,
                "provider": "none", "rzp_mode": "test", "rzp_key_id": None, "has_key_secret": False,
                "has_webhook_secret": False, "rzp_account_number": None, "per_person_limit": person,
                "per_batch_limit": batch, "verify_accounts": False}
    # §66 phase 6: the account numbers masked; POST /payouts/accounts/reveal shows them (audited)
    return {"entity_id": a.entity_id, "account_number": mask(a.account_number), "ifsc": a.ifsc,
            "bank_name": a.bank_name,
            "layout_id": a.layout_id, "provider": a.provider, "rzp_mode": a.rzp_mode, "rzp_key_id": a.rzp_key_id,
            "has_key_secret": bool(a.rzp_key_secret), "has_webhook_secret": bool(a.rzp_webhook_secret),
            "rzp_account_number": mask(a.rzp_account_number), "per_person_limit": a.per_person_limit,
            "per_batch_limit": a.per_batch_limit, "verify_accounts": a.verify_accounts}


def save_account(db: Session, hr: Employee, entity_id: int | None, data: dict, request=None) -> dict:
    import re
    from app.models.org import LegalEntity
    if entity_id is None:
        from app.services import org_scope
        ent = org_scope.default_entity(db)                # none set up: the one Indian company
    else:
        ent = db.get(LegalEntity, entity_id)
        if ent is None:
            raise HTTPException(404, "Company not found")
    if ent is not None and _is_gulf(ent):
        raise _err(["entity_id"], "A Gulf company's paying IBAN, layout and limits are set on Compliance → Gulf → "
                                  "Bank File Settings")
    if ent is not None and ent.payroll_pack not in ("india", "jamaica"):
        raise _err(["entity_id"], "Payment batches are for Indian, Jamaican and Gulf companies")
    ent_id = ent.id if ent is not None else None
    a = account_for(db, ent_id)
    if a is None:                                             # a new account: the currency's default limits
        person, batch = default_limits(ent.currency if ent is not None else None)
        a = CompanyBankAccount(entity_id=ent_id, per_person_limit=person, per_batch_limit=batch)
    from app.services.field_security import looks_masked
    data = {k: v for k, v in data.items() if not (k in ("account_number", "rzp_account_number") and looks_masked(v))}
    if "account_number" in data:
        v = re.sub(r"\s", "", str(data["account_number"] or ""))
        if v and not re.fullmatch(r"[A-Za-z0-9]{5,35}", v):
            raise _err(["account_number"], "5 to 35 letters or digits")
        a.account_number = v or None
    if "ifsc" in data:
        v = str(data["ifsc"] or "").strip().upper()
        if v and _is_jamaica(ent):                            # §79: the bank and branch code, e.g. 077035
            v = re.sub(r"[\s|/-]", "", v)
            if not re.fullmatch(r"[A-Z0-9]{3,11}", v):
                raise _err(["ifsc"], "The bank and branch code: 3 to 11 letters or digits, e.g. 077035")
        elif v and not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", v):
            raise _err(["ifsc"], "An IFSC such as HDFC0001234")
        a.ifsc = v or None
    for k in ("bank_name", "rzp_key_id", "rzp_account_number"):
        if k in data:
            setattr(a, k, (str(data[k] or "").strip()[:100]) or None)
    if "layout_id" in data:
        a.layout_id = int(data["layout_id"]) if data["layout_id"] else None
        if a.layout_id:                                   # 34 G: Gulf layouts are for Gulf companies' files
            from app.models.payout import BankFileLayout
            from app.services import bank_files
            picked = db.get(BankFileLayout, a.layout_id)
            if picked is not None and bank_files.region(picked) == "gulf":
                raise _err(["layout_id"], "A Gulf layout: use it for the Gulf company (Compliance → Gulf)")
    if "provider" in data:
        if data["provider"] not in ("none", "razorpayx"):
            raise _err(["provider"], "None (bank files only) or RazorpayX")
        a.provider = data["provider"]
    if "rzp_mode" in data:
        if data["rzp_mode"] not in ("test", "live"):
            raise _err(["rzp_mode"], "test or live")
        a.rzp_mode = data["rzp_mode"]
    for k in ("rzp_key_secret", "rzp_webhook_secret"):        # blank keeps the saved one
        if data.get(k):
            setattr(a, k, secretbox.seal(str(data[k]).strip()))
    for k in ("per_person_limit", "per_batch_limit"):
        if data.get(k) is not None:
            try:
                v = float(data[k])
            except (TypeError, ValueError):
                raise _err([k], "A number") from None
            if v <= 0:
                raise _err([k], "More than 0")
            setattr(a, k, v)
    if "verify_accounts" in data:
        a.verify_accounts = bool(data["verify_accounts"])
    if a.provider == "razorpayx" and _is_jamaica(ent):
        raise _err(["provider"], "RazorpayX is for Indian companies: a Jamaican company pays by bank file")
    if a.provider == "razorpayx" and not (a.rzp_key_id and a.rzp_key_secret and a.rzp_account_number):
        raise _err(["rzp_key_id"], "RazorpayX needs the key id, the key secret and the account number to pay from")
    a.updated_by = hr.id
    if a.id is None:
        db.add(a)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "payout_account_saved", hr.id, {"entity_id": ent_id, "provider": a.provider, "mode": a.rzp_mode,
                                                   "secrets_changed": [k for k in ("rzp_key_secret", "rzp_webhook_secret")
                                                                       if data.get(k)]},
               request=request, resource_type="company", resource_id=ent_id)
    return account_view(a)


def provider(a: CompanyBankAccount | None):
    if a is None or a.provider != "razorpayx":
        return None
    from app.services.razorpayx import RazorpayX
    client = _client_factory() if _client_factory else None
    return RazorpayX(a.rzp_key_id or "", secretbox.open_(a.rzp_key_secret) or "", a.rzp_account_number or "", client)


def test_connection(db: Session, entity_id: int | None) -> dict:
    from app.services.razorpayx import RazorpayXError
    x = provider(account_for(db, entity_id))
    if x is None:
        raise HTTPException(409, "RazorpayX is not set up for this company")
    try:
        return {"ok": True, "balance": x.balance()}
    except RazorpayXError as e:
        return {"ok": False, "error": str(e)}


# ─────────────────────────────────────────────────────────────── sources

def _taken(db: Session, record_ids: list[int]) -> dict[int, int]:
    return {ln.record_id: ln.batch_id for ln in live_lines(db, PayoutLine.record_id, record_ids)}


def _candidates(db: Session, data: dict) -> tuple[list[PayrollRecord], str, int | None]:
    """(final payslips of the source, the batch label, the company). Phase 7: a Gulf company's too."""
    from app.services import statutory_files
    source = data.get("source")
    entity_id = data.get("entity_id") or None
    if not entity_id and source in ("month", "released"):     # "Everyone" in one company that is not Indian
        only = _only_company(db)
        if only is not None and only.payroll_pack != "india":
            entity_id = only.id
    gulf = _is_gulf(_company(db, entity_id)) if entity_id else False
    gulf = gulf or (_is_jamaica(_company(db, entity_id)) if entity_id else False)   # §79: not India-only either
    if source == "month":
        y, m = int(data.get("year") or 0), int(data.get("month") or 0)
        if not (2000 <= y <= 2100 and 1 <= m <= 12):
            raise _err(["month"], "The month")
        rows = statutory_files.month_rows(db, y, m, india_only=not gulf, entity_id=entity_id)
        loc = data.get("location_id")
        if loc:
            from app.services import location_service
            keep = []
            for r in rows:
                site = location_service.location_for(db, r.employee)
                if site is not None and site.id == int(loc):
                    keep.append(r)
            rows = keep
        recs = [r.record for r in rows if getattr(r.record, "run_kind", "regular") == "regular"
                and not (gulf and r.record.is_contractor)]
        return recs, f"Salaries {calendar.month_abbr[m]} {y}", entity_id
    if source == "offcycle":
        run = db.get(OffCycleRun, int(data.get("offcycle_id") or 0))
        if run is None:
            raise _err(["offcycle_id"], "That off-cycle run was not found")
        if run.status != "final":
            raise _err(["offcycle_id"], "Finalise the off-cycle run first")
        recs = db.query(PayrollRecord).filter(PayrollRecord.offcycle_id == run.id, PayrollRecord.status == "final").all()
        return recs, run.label, run.entity_id
    if source == "released":
        try:
            start = date.fromisoformat(str(data.get("released_from")))
            end = date.fromisoformat(str(data.get("released_to")))
        except ValueError:
            raise _err(["released_from"], "The dates the salaries were released between") from None
        recs = (db.query(PayrollRecord).filter(PayrollRecord.payment_status == "released", PayrollRecord.status == "final",
                                               PayrollRecord.released_at >= datetime.combine(start, datetime.min.time()),
                                               PayrollRecord.released_at < datetime.combine(end + timedelta(days=1),
                                                                                             datetime.min.time())).all())
        from app.services import india_compliance, org_scope
        keep = []
        for r in recs:                                       # like the month source: this company (India or Gulf)
            ent = org_scope.entity_of(db, r.employee) if r.employee is not None else None
            if ent is None and r.employee is None:
                continue
            if gulf:
                if ent is None or ent.id != int(entity_id) or r.is_contractor:
                    continue
            elif not india_compliance.is_indian(ent) or (entity_id and (ent is None or ent.id != int(entity_id))):
                continue
            keep.append(r)
        return keep, f"Released salaries {start:%d %b} – {end:%d %b %Y}", entity_id
    raise _err(["source"], "A month's salaries, an off-cycle run, released salaries or bills")


def _prepare_bills(db: Session, hr: Employee, data: dict, mode: str, request=None) -> PayoutBatch:
    """28 H: approved contractor / freelancer bills not paid yet (net of TDS), to the payee's bank account."""
    from app.models.payee import Payee, PayeeBill
    entity_id = data.get("entity_id") or None
    acct = account_for(db, entity_id)
    if mode == "payout" and (acct is None or acct.provider != "razorpayx"):
        raise _err(["mode"], "Set up RazorpayX for this company first (Payroll → Payouts → Settings)")
    q = db.query(PayeeBill).filter(PayeeBill.status == "approved")
    if data.get("bill_ids"):
        q = q.filter(PayeeBill.id.in_([int(i) for i in data["bill_ids"]]))
    bills = [b for b in q.order_by(PayeeBill.id).all() if not entity_id or b.entity_id == int(entity_id)]
    taken = {ln.bill_id for ln in live_lines(db, PayoutLine.bill_id, [b.id for b in bills])}
    limit = float(acct.per_person_limit if acct else 500_000.0)
    lines, left = [], []
    for b in bills:
        p = db.get(Payee, b.payee_id)
        if b.id in taken:
            left.append({"payee_id": p.id, "name": f"{p.name} ({b.number})", "why": "Already in a payment batch"})
            continue
        if not (p.bank_account and p.bank_ifsc):
            left.append({"payee_id": p.id, "name": f"{p.name} ({b.number})", "why": "No bank account on file"})
            continue
        flags = []
        if p.bank_changed_at and p.bank_changed_at >= datetime.utcnow() - timedelta(days=45):
            flags.append("bank_changed")
        if b.net is None or b.net <= 0:
            left.append({"payee_id": p.id, "name": f"{p.name} ({b.number})", "why": "Nothing to pay (net 0 or less)"})
            continue
        if b.net > limit + 0.004:
            flags.append("over_limit")
        lines.append(PayoutLine(bill_id=b.id, payee_id=p.id, employee_id=None, name=f"{p.name} · {b.number}"[:120],
                                amount=round(float(b.net), 2), account_masked=mask(p.bank_account),
                                account_hash=_hash(p.bank_account, p.bank_ifsc), ifsc=p.bank_ifsc, flags=flags or None,
                                status="ready"))
    if not lines:
        raise HTTPException(409, "No approved bills to pay" + (f": {left[0]['why'].lower()}" if left else ""))
    b = PayoutBatch(source="bills", entity_id=entity_id, mode=mode, status="draft",
                    label=f"Contractor and freelancer bills {date.today():%d %b %Y}", count=len(lines),
                    total=round(sum(l.amount for l in lines), 2), left_out=left or None, created_by=hr.id,
                    note=(str(data.get("note") or "").strip()[:300]) or None)
    b.lines = lines
    db.add(b)
    db.flush()
    _supersede(db, b)
    db.commit()
    _log(db, hr, "payout_batch_prepared", b, request=request)
    return b


def _prepare_advances(db: Session, hr: Employee, data: dict, mode: str, request=None) -> PayoutBatch:
    """28 I: approved salary advances not paid yet, to the person's salary account (cash-paid: left out)."""
    from app.models.advance import SalaryAdvance
    from app.services import org_scope
    entity_id = data.get("entity_id") or None
    acct = account_for(db, entity_id)
    if mode == "payout" and (acct is None or acct.provider != "razorpayx"):
        raise _err(["mode"], "Set up RazorpayX for this company first (Payroll → Payouts → Settings)")
    q = db.query(SalaryAdvance).filter(SalaryAdvance.status == "approved")
    if data.get("advance_ids"):
        q = q.filter(SalaryAdvance.id.in_([int(i) for i in data["advance_ids"]]))
    advs = [a for a in q.order_by(SalaryAdvance.id).all() if a.employee is not None
            and (not entity_id or a.entity_id == int(entity_id))]
    taken = {ln.advance_id for ln in live_lines(db, PayoutLine.advance_id, [a.id for a in advs])}
    stats = {st.employee_id: st for st in db.query(EmployeeStatutory).filter(
        EmployeeStatutory.employee_id.in_([a.employee_id for a in advs] or [-1]))}
    lines, left, ents = [], [], {}
    for a in advs:
        e, st = a.employee, stats.get(a.employee_id)
        ent = _company(db, a.entity_id) if a.entity_id else org_scope.entity_of(db, e)
        why = None
        if a.id in taken:
            why = "Already in a payment batch"
        elif not _bank_ok(st, ent):
            why = "Paid in cash, or no bank account on file: mark it paid outside (Payroll → Advances)"
        if why:
            left.append({"employee_id": e.id, "name": e.name, "why": why})
            continue
        flags = []
        if st.bank_changed_at and st.bank_changed_at >= datetime.utcnow() - timedelta(days=45):
            flags.append("bank_changed")
        amount = float(a.approved_amount if a.approved_amount is not None else a.amount)
        branch = _branch(st, ent)
        ents[ent.id if ent else None] = ent
        lines.append(PayoutLine(advance_id=a.id, employee_id=e.id, name=e.name, amount=round(amount, 2),
                                account_masked=mask(st.bank_account), account_hash=_hash(st.bank_account, branch),
                                ifsc=branch, flags=flags or None, status="ready"))
    if not lines:
        raise HTTPException(409, "No approved advances to pay" + (f": {left[0]['why'].lower()}" if left else ""))
    if len({a.entity_id for a in advs if a.id in {ln.advance_id for ln in lines}}) > 1:
        raise _err(["entity_id"], "Advances of more than one company: choose the company (one batch, one currency)")
    entity_id, currency = _own_company(entity_id, ents)
    b = PayoutBatch(source="advances", entity_id=entity_id, mode=mode, status="draft",
                    label=f"Salary advances {date.today():%d %b %Y}", count=len(lines),
                    total=round(sum(l.amount for l in lines), 2), left_out=left or None, created_by=hr.id,
                    note=(str(data.get("note") or "").strip()[:300]) or None, currency=currency)
    b.lines = lines
    db.add(b)
    db.flush()
    _supersede(db, b)
    db.commit()
    _log(db, hr, "payout_batch_prepared", b, request=request)
    return b


def _prepare_claims(db: Session, hr: Employee, data: dict, mode: str, request=None) -> PayoutBatch:
    """28 N: approved expense claims marked "pay now" and approved travel advances not paid yet, to the person's
    salary account (cash-paid people left out). One batch, one company."""
    from app.models.expense import ExpenseClaim, TravelRequest
    from app.services import expenses, org_scope
    entity_id = data.get("entity_id") or None
    acct = account_for(db, entity_id)
    if mode == "payout" and (acct is None or acct.provider != "razorpayx"):
        raise _err(["mode"], "Set up RazorpayX for this company first (Payroll → Payouts → Settings)")
    claims = [c for c in db.query(ExpenseClaim).filter(ExpenseClaim.status == "approved", ExpenseClaim.pay_now == True,  # noqa: E712
                                                        ExpenseClaim.payroll_year.is_(None),
                                                        ExpenseClaim.offcycle_record_id.is_(None))
              .order_by(ExpenseClaim.id) if c.employee is not None and (c.payable or 0) > 0]
    if data.get("claim_ids"):
        keep = {int(i) for i in data["claim_ids"]}
        claims = [c for c in claims if c.id in keep]
    trips = [t for t in db.query(TravelRequest).filter(TravelRequest.status == "approved", TravelRequest.advance_amount > 0,
                                                      TravelRequest.advance_paid <= 0).order_by(TravelRequest.id)
             if t.employee is not None] if data.get("trips", True) else []
    batched = expenses.in_batch(db, [c.id for c in claims])
    live_trips = {ln.trip_id for ln in live_lines(db, PayoutLine.trip_id, [t.id for t in trips])}
    people = {c.employee_id for c in claims} | {t.employee_id for t in trips}
    stats = {st.employee_id: st for st in db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id.in_(people or [-1]))}
    lines, left, ents = [], [], {}

    def add(e, amount, name, **ids):
        st = stats.get(e.id)
        ent = org_scope.entity_of(db, e)
        if entity_id and (ent is None or ent.id != int(entity_id)):
            return
        if payroll_checks.blocks_pay(db, e.id):                       # Phase 5: not to a bank Payroll has not checked
            left.append({"employee_id": e.id, "name": name, "why": payroll_checks.WAITING})
            return
        if not _bank_ok(st, ent):
            left.append({"employee_id": e.id, "name": name, "why": "Paid in cash, or no bank account on file: "
                                                                   "untick \"pay now\" to pay it with the salary"})
            return
        flags = []
        if st.bank_changed_at and st.bank_changed_at >= datetime.utcnow() - timedelta(days=45):
            flags.append("bank_changed")
        ents[ent.id if ent else None] = ent
        branch = _branch(st, ent)
        lines.append(PayoutLine(employee_id=e.id, name=name[:120], amount=round(float(amount), 2),
                                account_masked=mask(st.bank_account), account_hash=_hash(st.bank_account, branch),
                                ifsc=branch, flags=flags or None, status="ready", **ids))
    in_fnf = {}
    for c in claims:
        if c.id in batched:
            left.append({"employee_id": c.employee_id, "name": c.employee.name, "why": "Already in a payment batch"})
            continue
        fnf = in_fnf.setdefault(c.employee_id, expenses._in_settlement(db, c.employee_id))
        if c.id in fnf:
            left.append({"employee_id": c.employee_id, "name": c.employee.name, "why": "In the final settlement"})
            continue
        add(c.employee, c.payable, f"{c.employee.name} · claim #{c.id}", claim_id=c.id)
    for t in trips:
        if t.id in live_trips:
            continue
        add(t.employee, t.advance_amount, f"{t.employee.name} · travel advance #{t.id}", trip_id=t.id)
    if not lines:
        raise HTTPException(409, "No claims or travel advances to pay now" + (f": {left[0]['why'].lower()}" if left else ""))
    if len(ents) > 1:
        raise _err(["entity_id"], "Claims of more than one company: choose the company (one batch, one currency)")
    entity_id, currency = _own_company(entity_id, ents)
    b = PayoutBatch(source="claims", entity_id=entity_id, mode=mode, status="draft",
                    label=f"Expense claims {date.today():%d %b %Y}", count=len(lines),
                    total=round(sum(l.amount for l in lines), 2), left_out=left or None, created_by=hr.id,
                    note=(str(data.get("note") or "").strip()[:300]) or None, currency=currency)
    b.lines = lines
    db.add(b)
    db.flush()
    _supersede(db, b)
    db.commit()
    _log(db, hr, "payout_batch_prepared", b, request=request)
    return b


def prepare(db: Session, hr: Employee, data: dict, request=None) -> PayoutBatch:
    from app.services import org_scope
    mode = data.get("mode") or "file"
    if mode not in ("file", "payout"):
        raise _err(["mode"], "A bank file or RazorpayX payouts")
    others = {"bills": _prepare_bills, "advances": _prepare_advances, "claims": _prepare_claims}
    if data.get("source") in others:
        pay_date = _pay_date(db, data, _company(db, data.get("entity_id")))
        b = others[data["source"]](db, hr, data, mode, request)
        b.pay_date = pay_date
        db.commit()
        return b
    recs, label, entity_id = _candidates(db, data)
    ent = _company(db, entity_id)
    gulf = _is_gulf(ent)
    currency = ((ent.currency if ent is not None else None) or "INR").upper()
    from app.services.gulf_payroll import money_dp
    dp = money_dp(currency)
    if gulf and mode == "payout":
        raise _err(["mode"], "A Gulf company pays by its WPS or bank file (RazorpayX is for India)")
    jm = _is_jamaica(ent)
    if jm and mode == "payout":
        raise _err(["mode"], "A Jamaican company pays by bank file (RazorpayX is for India)")
    acct = account_for(db, entity_id)
    if mode == "payout" and (acct is None or acct.provider != "razorpayx"):
        raise _err(["mode"], "Set up RazorpayX for this company first (Payroll → Payouts → Settings)")
    run = db.get(OffCycleRun, int(data["offcycle_id"])) if data.get("source") == "offcycle" else None
    pay_date = _pay_date(db, data, ent, run)
    fmt = None
    if gulf:
        from app.services import gulf_bank_files
        fmt = gulf_bank_files.file_format(db, ent)
        if fmt == "layout":
            gulf_bank_files.layout_for(db, ent)               # the bank's layout first, before anyone approves
    stats = {s.employee_id: s for s in db.query(EmployeeStatutory).filter(
        EmployeeStatutory.employee_id.in_([r.employee_id for r in recs] or [-1]))}
    taken = _taken(db, [r.id for r in recs])
    limit = limits_of(acct, currency)[0]
    lines, left = [], []
    for r in recs:
        e = r.employee
        if e is None:
            continue
        e_ent = org_scope.entity_of(db, e)
        if entity_id and (e_ent is None or e_ent.id != int(entity_id)):
            continue
        s = stats.get(r.employee_id)
        why = None
        if r.id in taken:
            why = f"Already in payment batch #{taken[r.id]}"
        elif payroll_checks.blocks_pay(db, r.employee_id):          # Phase 5: off-cycle lines too
            why = payroll_checks.WAITING
        elif r.payment_status == "held":
            why = "Salary on hold"
        elif (r.net_salary or 0) <= 0:
            why = "Nothing to pay (net 0)"
        elif gulf:
            why = gulf_bank_files.person_problem(s, ent, fmt)
        elif jm:
            if not (s and s.payment_mode != "cash" and s.bank_account):
                why = "Paid in cash, or no bank account on file"
        elif not (s and s.payment_mode != "cash" and s.bank_account and s.bank_ifsc):
            why = "Paid in cash, or no bank account on file"
        if why:
            left.append({"employee_id": e.id, "name": e.name, "why": why})
            continue
        flags = []
        if s.bank_changed_at and s.bank_changed_at >= datetime.utcnow() - timedelta(days=45):
            flags.append("bank_changed")
        amount = round(float(r.net_salary), dp)
        if amount > limit + 0.004:
            flags.append("over_limit")
        if gulf:
            iban = (s.iban or "").replace(" ", "").upper()
            code = gulf_bank_files.bank_code(s, gulf_bank_files.COUNTRY_OF_PACK.get(ent.payroll_pack))
            lines.append(PayoutLine(record_id=r.id, employee_id=e.id, name=e.name, amount=amount,
                                    account_masked=mask(iban), account_hash=_ghash(iban, code, s.wps_person_id),
                                    bank_code=code or None, flags=flags or None, status="ready"))
            continue
        if acct is not None and acct.verify_accounts and s.bank_verified_at is None:
            flags.append("not_verified")
        branch = s.bank_routing_code if jm else s.bank_ifsc         # §79: the bank and branch code
        lines.append(PayoutLine(record_id=r.id, employee_id=e.id, name=e.name, amount=amount,
                                account_masked=mask(s.bank_account), account_hash=_hash(s.bank_account, branch),
                                ifsc=branch, flags=flags or None, status="ready"))
    seen: dict[str, int] = {}
    for ln in lines:
        seen[ln.account_hash] = seen.get(ln.account_hash, 0) + 1
    for ln in lines:
        if seen.get(ln.account_hash, 0) > 1:
            ln.flags = (ln.flags or []) + ["same_account"]
    if not lines:
        dup = sorted({taken[r.id] for r in recs if r.id in taken})
        if dup and all(x["why"].startswith("Already in payment batch") for x in left):
            raise AppError(409, "These payslips are already in payment batch " + ", ".join(f"#{i}" for i in dup)
                                + ": a payslip is paid by one batch. Cancel that batch first to pay them in a new one",
                           code="duplicate_batch")
        why = left[0]["why"] if left else ""
        raise HTTPException(409, "Nothing to pay in this batch" + (f": {why[:1].lower() + why[1:] if why[1:2].islower() else why}"
                                                                    if why else ""))
    b = PayoutBatch(source=data["source"], year=data.get("year"), month=data.get("month"), entity_id=entity_id,
                    location_id=data.get("location_id") or None, offcycle_id=data.get("offcycle_id") or None,
                    released_from=date.fromisoformat(str(data["released_from"])) if data.get("released_from") else None,
                    released_to=date.fromisoformat(str(data["released_to"])) if data.get("released_to") else None,
                    mode=mode, status="draft", label=label[:160], count=len(lines),
                    total=round(sum(l.amount for l in lines), dp), left_out=left or None, created_by=hr.id,
                    note=(str(data.get("note") or "").strip()[:300]) or None, currency=currency, pay_date=pay_date)
    b.lines = lines
    db.add(b)
    db.flush()
    _supersede(db, b)
    db.commit()
    _log(db, hr, "payout_batch_prepared", b, {"currency": currency, "pay_date": pay_date.isoformat()},
         request=request)
    return b


# ─────────────────────────────────────────────────────────────── views

def batch_view(db: Session, b: PayoutBatch, viewer: Employee | None = None, full: bool = True) -> dict:
    ids = {i for i in (b.created_by, b.approved_by, b.file_generated_by) if i}
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(ids or [-1]))}
    counts: dict[str, int] = {}
    for ln in b.lines:
        counts[ln.status] = counts.get(ln.status, 0) + 1
    paid = round(sum(ln.amount for ln in b.lines if ln.status in ("paid", "outside")), 2)
    mine = viewer is not None and any(ln.employee_id == viewer.id and ln.status == "ready" for ln in b.lines)
    only_mine = mine and all(ln.employee_id == viewer.id for ln in b.lines if ln.status == "ready")
    note = None
    if viewer is not None and b.status == "draft":
        if viewer.id == b.created_by:
            note = "You prepared this batch: another pay HR person approves it"
        elif only_mine:
            note = "Only your own salary is in this batch: another pay HR person approves it"
        elif mine:
            note = "Your own salary is held back when you approve: another pay HR person approves it in a new batch"
    out = {"id": b.id, "source": b.source, "label": b.label, "mode": b.mode, "status": b.status,
           "year": b.year, "month": b.month, "entity_id": b.entity_id, "offcycle_id": b.offcycle_id,
           "count": b.count, "total": b.total, "paid_total": paid, "counts": counts, "left_out": b.left_out or [],
           "created_by": names.get(b.created_by), "created_at": b.created_at.isoformat() if b.created_at else None,
           "approved_by": names.get(b.approved_by), "approved_at": b.approved_at.isoformat() if b.approved_at else None,
           "approved_method": b.approved_method, "sent_at": b.sent_at.isoformat() if b.sent_at else None,
           "note": b.note, "file_name": b.file_name,
           "can_approve": (viewer is not None and b.status == "draft" and viewer.id != b.created_by and not only_mine),
           "can_edit": viewer is not None and b.status == "draft" and viewer.id == b.created_by,
           "approve_note": note,
           # Phase 7: currency, pay date, the file's evidence, the bank's answer
           "currency": b.currency or "INR", "pay_date": b.pay_date.isoformat() if b.pay_date else None,
           "file": ({"sha256": b.file_sha256, "size": b.file_size, "rows": b.file_rows, "total": b.file_total,
                     "generated_at": b.file_generated_at.isoformat() if b.file_generated_at else None,
                     "generated_by": names.get(b.file_generated_by)} if b.file_sha256 else None),
           "rejected_at": b.rejected_at.isoformat() if b.rejected_at else None, "rejected_reason": b.rejected_reason,
           "responses": len(b.responses)}
    out["sent_how"] = b.sent_how                             # §78 B: manual / response / statement
    if not full:
        return out
    from app.services import bank_statements
    out["statement"] = bank_statements.debited(db, [b.id]).get(b.id)       # §78 B: what the statements show
    ent = _company(db, b.entity_id)
    out["region"] = "gulf" if _is_gulf(ent) else "jamaica" if b.entity_id and _is_jamaica(ent) else "india"
    if out["region"] == "gulf":
        from app.services import gulf_bank_files
        out["file_format"] = gulf_bank_files.file_format(db, ent)
    if b.status == "draft":
        out["register"] = register_check(db, b)
    out["lines"] = [{"id": ln.id, "record_id": ln.record_id, "employee_id": ln.employee_id, "payee_id": ln.payee_id,
                     "bill_id": ln.bill_id, "advance_id": ln.advance_id, "claim_id": ln.claim_id, "trip_id": ln.trip_id,
                     "name": ln.name, "amount": ln.amount, "account": ln.account_masked, "ifsc": ln.ifsc,
                     "bank_code": ln.bank_code, "pay_mode": ln.pay_mode, "flags": ln.flags or [], "status": ln.status,
                     "utr": ln.utr, "failure_reason": ln.failure_reason, "attempt": ln.attempt,
                     "paid_at": ln.paid_at.isoformat() if ln.paid_at else None, "note": ln.note} for ln in b.lines]
    return out


def register_check(db: Session, b: PayoutBatch, exclude: set | None = None) -> dict:
    """Phase 7: the batch against the payroll register. Each ready payslip line is its final payslip's net in the
    batch's currency, and the lines add up to the batch total."""
    from app.services.gulf_payroll import money_dp
    dp = money_dp(b.currency)
    half = 10 ** -dp / 2
    exclude = exclude or set()
    ready = [ln for ln in b.lines if ln.status == "ready" and ln.id not in exclude]
    recs = {r.id: r for r in db.query(PayrollRecord).filter(
        PayrollRecord.id.in_([ln.record_id for ln in ready if ln.record_id] or [-1]))}
    bad, register = [], 0.0
    for ln in ready:
        if not ln.record_id:                                   # a bill, an advance, a claim: its own amount
            register += ln.amount
            continue
        r = recs.get(ln.record_id)
        net = round(float(r.net_salary or 0), dp) if r is not None else None
        register += net or 0.0
        why = ("The payslip is gone" if r is None else "The payslip is not final" if r.status != "final"
               else f"Paid in {r.currency}" if (r.currency or "INR").upper() != (b.currency or "INR").upper()
               else f"The payslip's net is now {net:,.{dp}f}" if abs(net - ln.amount) > half else None)
        if why:
            bad.append({"line_id": ln.id, "name": ln.name, "amount": ln.amount, "register": net, "why": why})
    lines_total = round(sum(ln.amount for ln in ready), dp)
    batch_total = round(b.total - sum(ln.amount for ln in b.lines if ln.id in exclude and ln.status == "ready"), dp)
    register = round(register, dp)
    diff = round(lines_total - register, dp)
    ok = not bad and abs(lines_total - batch_total) <= half and abs(diff) <= half
    return {"batch_total": batch_total, "lines_total": lines_total, "register_total": register, "difference": diff,
            "ok": ok, "lines": bad[:50]}


def update_batch(db: Session, hr: Employee, b: PayoutBatch, data: dict, request=None) -> PayoutBatch:
    """A draft's pay date or note, by who prepared it (an approver who changed it would approve their own change)."""
    if b.status != "draft":
        raise HTTPException(409, "Only a draft batch changes")
    if hr.id != b.created_by:
        raise HTTPException(403, "Who prepared the batch changes it")
    before = {"pay_date": b.pay_date.isoformat() if b.pay_date else None, "note": b.note}
    if data.get("pay_date"):
        b.pay_date = _pay_date(db, {"pay_date": data["pay_date"]}, _company(db, b.entity_id))
    if "note" in data:
        b.note = (str(data["note"] or "").strip()[:300]) or None
    db.commit()
    _log(db, hr, "payout_batch_changed", b, {"before": before, "after": {
        "pay_date": b.pay_date.isoformat() if b.pay_date else None, "note": b.note}}, request)
    return b


def listing(db: Session, status: str | None = None) -> list[dict]:
    q = db.query(PayoutBatch)
    if status:
        q = q.filter(PayoutBatch.status == status)
    return [batch_view(db, b, full=False) for b in q.order_by(PayoutBatch.id.desc()).limit(200)]


# ─────────────────────────────────────────────────────────────── approving

NEEDS_2STEP = "Set up 2-step sign-in on your Sign-in security page first: approving a payment needs it"
OWN_HELD = "Your own salary: held back from your approval. Another pay HR person approves it in a new batch"


def send_code(db: Session, hr: Employee, request=None) -> dict:
    from app.services import login_codes, mfa
    if not mfa.is_enabled(db, hr):
        raise HTTPException(409, NEEDS_2STEP)
    if not mfa.has_code(db, hr):
        raise HTTPException(409, "Your 2-step sign-in is by the authenticator app: type its code")
    return login_codes.send_person(db, hr, "mfa", request)


def _check_code(db: Session, hr: Employee, code: str | None, method: str | None, request=None) -> str:
    from app.services import login_codes, mfa
    if not mfa.is_enabled(db, hr):
        raise HTTPException(409, NEEDS_2STEP)
    code = (code or "").strip()
    if not code:
        raise _err(["code"], "Your 2-step code")
    method = method or mfa.default_method(db, hr)
    if method == "app" and mfa.has_app(db, hr):
        if mfa.check(db, hr, code) != "mfa":
            raise _err(["code"], "That code is not right (the authenticator app's current code)")
        return "app"
    if method == "code" and mfa.has_code(db, hr):
        login_codes.check_person(db, hr, "mfa", code, request)
        return "code"
    raise _err(["method"], "Your 2-step sign-in method")


def approve(db: Session, hr: Employee, b: PayoutBatch, code: str | None, method: str | None = None,
            request=None) -> PayoutBatch:
    if b.status != "draft":
        raise HTTPException(409, f"This batch is {b.status}")
    if hr.id == b.created_by:
        raise HTTPException(403, "Another pay HR person approves a batch (not who prepared it)")
    from app.services import mfa
    if not mfa.is_enabled(db, hr):
        raise HTTPException(409, NEEDS_2STEP)
    own = [ln for ln in b.lines if ln.employee_id == hr.id and ln.status == "ready"]
    rest = [ln for ln in b.lines if ln.status == "ready" and ln not in own]
    if own and not rest:
        raise HTTPException(403, "Only your own salary is in this batch: another pay HR person approves it")
    total = round(b.total - sum(ln.amount for ln in own), 2)          # the approver's own line is held back
    acct = account_for(db, b.entity_id)
    limit_person, limit_batch = limits_of(acct, b.currency)
    check = register_check(db, b, {ln.id for ln in own})               # Phase 7: before the code is used up
    if not check["ok"]:
        first = check["lines"][0] if check["lines"] else None
        raise AppError(409, f"The batch ({check['lines_total']:,.2f}) does not match the payroll register "
                            f"({check['register_total']:,.2f}): difference {check['difference']:,.2f}"
                            + (f"; {first['name']}: {first['why']}" if first else "")
                            + ". Cancel this batch and prepare a new one", code="control_total_mismatch")
    over = [ln for ln in rest if ln.amount > limit_person + 0.004]
    if over:
        raise HTTPException(409, f"{over[0].name}: {over[0].amount:,.2f} is over the per-person limit "
                                 f"({limit_person:,.0f}). Change the limit (Payroll → Payouts → Settings) or leave them out.")
    if total > limit_batch + 0.004:
        raise HTTPException(409, f"The batch ({total:,.2f}) is over the per-batch limit ({limit_batch:,.0f})")
    if b.mode == "payout":                                   # checked before the code is used up
        from app.services.razorpayx import RazorpayXError
        x = provider(acct)
        if x is None:
            raise HTTPException(409, "RazorpayX is not set up for this company")
        try:
            bal = x.balance()
        except RazorpayXError as e:
            raise HTTPException(409, f"Could not read the RazorpayX balance: {e}") from None
        if bal is not None and bal + 0.004 < total:                    # decision 2: refused, not queued
            raise HTTPException(409, f"The RazorpayX balance ({bal:,.2f}) is less than the batch ({total:,.2f}): "
                                     "add money first")
    used = _check_code(db, hr, code, method, request)
    for ln in own:                                           # its payslip is free for a new batch
        ln.status, ln.note = "cancelled", OWN_HELD
    if own:
        b.count, b.total = b.count - len(own), total
        b.left_out = (b.left_out or []) + [{"employee_id": ln.employee_id, "name": ln.name, "why": OWN_HELD}
                                           for ln in own]
    b.status, b.approved_by, b.approved_at, b.approved_method = "approved", hr.id, datetime.utcnow(), used
    db.commit()
    _log(db, hr, "payout_batch_approved", b, {"method": used, "held_back": [ln.id for ln in own]}, request)
    if b.mode == "payout":
        b.status = "sending"
        db.commit()
        start_sending(b.id)
    return b


def cancel(db: Session, hr: Employee, b: PayoutBatch, request=None) -> PayoutBatch:
    if b.status not in ("draft", "approved") or (b.mode == "payout" and b.status != "draft"):
        raise HTTPException(409, "Only a draft batch, or an approved bank-file batch not yet sent to the bank, "
                                 "can be cancelled")
    b.status, b.cancelled_at = "cancelled", datetime.utcnow()
    for ln in b.lines:
        ln.status = "cancelled"
    db.commit()
    _log(db, hr, "payout_batch_cancelled", b, request=request)
    return b


# ─────────────────────────────────────────────────────────────── the bank file

def _account_changed(db: Session, ln: PayoutLine, stats: dict | None = None) -> bool:
    """The line's bank account (payee or employee) is not the one hashed when the batch was made."""
    if ln.payee_id:
        from app.models.payee import Payee
        s = db.get(Payee, ln.payee_id)
    else:
        s = (stats or {}).get(ln.employee_id) or db.query(EmployeeStatutory).filter(
            EmployeeStatutory.employee_id == ln.employee_id).first()
    if s is not None and not ln.payee_id and ln.batch.entity_id and _is_jamaica(_company(db, ln.batch.entity_id)):
        return _hash(s.bank_account, s.bank_routing_code) != ln.account_hash          # §79: bank / branch code
    if s is not None and not ln.payee_id and (ln.batch.currency or "INR") != "INR":     # Phase 7: a Gulf line
        from app.services import gulf_bank_files
        return _ghash((s.iban or "").replace(" ", "").upper(), gulf_bank_files.bank_code(s, None),
                      s.wps_person_id) != ln.account_hash
    return s is None or _hash(s.bank_account, s.bank_ifsc) != ln.account_hash


def bank_file(db: Session, hr: Employee, b: PayoutBatch, request=None) -> tuple[bytes, str, str]:
    """(bytes, file name, SHA-256). Phase 7: made once, at the first download, and stored encrypted; every later
    download sends the same bytes. The value date is the batch's pay date."""
    from app.core.permissions import hr_role_of
    from app.models.payout import BankFileLayout
    from app.services import bank_files, filestore
    if hr_role_of(hr) == "auditor":
        raise HTTPException(403, "An auditor reads the batch and its file's hash; the file itself is for pay HR")
    if b.mode != "file":
        raise HTTPException(409, "This batch is paid by RazorpayX payouts")
    if b.status not in ("approved", "sent", "done", "failures", "rejected"):
        raise HTTPException(409, "The bank file comes after the batch is approved")
    stats = {s.employee_id: s for s in db.query(EmployeeStatutory).filter(
        EmployeeStatutory.employee_id.in_([ln.employee_id for ln in b.lines] or [-1]))}
    changed = [ln.name for ln in b.lines if ln.status in ("ready", "processing") and _account_changed(db, ln, stats)]
    if changed:
        raise HTTPException(409, "The bank account changed after approval for " + ", ".join(changed[:10])
                            + (f" and {len(changed) - 10} more" if len(changed) > 10 else "")
                            + ": cancel this batch and prepare a new one, so it is approved again")
    if b.file_sha256:                                         # made once: never again (retention may have removed it)
        try:
            data = filestore.read(b.file_path) if b.file_path else None
        except Exception:  # noqa: BLE001 - never made again: the stored one is the evidence
            data = None
        sha = hashlib.sha256(data).hexdigest() if data is not None else None
        if sha is None or sha != b.file_sha256:
            raise AppError(409, "This batch's stored file is missing or changed: it is never made again. Ask the "
                                "system admin to restore it from the backup", code="file_missing")
        _log(db, hr, "payout_file_downloaded", b, {"sha256": sha, "again": True}, request)
        return data, b.file_name, sha
    ent = _company(db, b.entity_id)
    if b.pay_date and b.pay_date < _today(ent):
        raise AppError(409, f"The pay date ({b.pay_date:%d %b %Y}) has passed: cancel this batch and prepare it again "
                            "with a new pay date", code="pay_date_passed")
    lines = [ln for ln in b.lines if ln.status in ("ready", "processing")]
    value_date = b.pay_date or _today(ent)
    from app.services import location_service
    now = location_service.now_in(getattr(ent, "timezone", None) or location_service.FALLBACK_TIMEZONE).replace(tzinfo=None)
    if _is_gulf(ent):
        from app.services import gulf_bank_files, statutory_files
        recs = {r.id: r for r in db.query(PayrollRecord).filter(
            PayrollRecord.id.in_([ln.record_id for ln in lines] or [-1]))}
        rows = [statutory_files.Row(recs[ln.record_id], recs[ln.record_id].employee, ent, stats.get(ln.employee_id))
                for ln in lines if ln.record_id in recs]
        if len(rows) != len(lines):
            raise AppError(409, "A payslip of this batch is gone: cancel it and prepare a new one",
                           code="line_without_account")
        y, m = _period(db, b, rows)
        name, data, _ = gulf_bank_files.batch_file(db, ent, rows, y, m, now, value_date)
    else:
        acct = account_for(db, b.entity_id)
        jm_file = _is_jamaica(ent)
        bank_files.ensure_presets(db)
        layout = (acct.layout if acct is not None and acct.layout is not None
                  else db.query(BankFileLayout).filter(BankFileLayout.preset == "generic").first())
        rows, missing = [], []
        text = b.label or "Salary"
        for ln in lines:
            if ln.payee_id:                                     # 28 H: a contractor / freelancer
                from app.models.payee import Payee
                s = db.get(Payee, ln.payee_id)
                e = None
                code = f"P{ln.payee_id}"
            else:
                e, s = db.get(Employee, ln.employee_id), stats.get(ln.employee_id)
                code = e.employee_code if e else ""
            if s is None or not s.bank_account:
                missing.append(ln.name)
                continue
            branch = getattr(s, "bank_routing_code", None) if jm_file else s.bank_ifsc     # §79
            rows.append({"name": ln.name if e or not s else s.name, "account": s.bank_account, "ifsc": branch,
                         "amount": ln.amount, "narration": text[:30], "code": code,
                         "email": (e.email if e else getattr(s, "email", "")) or "",
                         "phone": (e.phone if e else getattr(s, "phone", "")) or "", "bank_name": s.bank_name or "",
                         "ref": f"HRMS{ln.id}", "bene_code": code})
            kind = (("same_bank" if branch and acct and acct.ifsc and branch[:3] == acct.ifsc[:3] else "neft")
                    if jm_file else bank_files.pay_type(ln.amount, s.bank_ifsc, acct.ifsc if acct else None))
            ln.pay_mode = ln.pay_mode or ("IFT" if kind == "same_bank" else kind.upper())     # within the bank
        if missing:
            raise AppError(409, "No bank account on file for " + ", ".join(missing[:10]) + ": cancel this batch and "
                                "prepare a new one", code="line_without_account")
        data, ext = bank_files.render(layout, rows, acct.account_number if acct else None, acct.ifsc if acct else None,
                                      value_date)
        name = f"Payments_{b.id}_{layout.preset or 'custom'}.{ext}"
    sha = hashlib.sha256(data).hexdigest()
    path = os.path.join(FILES_DIR, f"batch_{b.id}_{sha[:16]}{os.path.splitext(name)[1]}")
    filestore.write(path, data, scan=False)
    b.file_path, b.file_sha256, b.file_size, b.file_rows = path, sha, len(data), len(lines)
    b.file_total = round(sum(ln.amount for ln in lines), 3)
    b.file_generated_at, b.file_generated_by, b.file_name = datetime.utcnow(), hr.id, name[:120]
    db.commit()
    _log(db, hr, "payout_file_generated", b, {"sha256": sha, "size": len(data), "rows": len(lines),
                                              "total": b.file_total, "value_date": value_date.isoformat()}, request)
    return data, b.file_name, sha


def _period(db: Session, b: PayoutBatch, rows: list) -> tuple[int, int]:
    """The salary month a Gulf file names: the batch's month, the off-cycle run's, or the latest payslip's."""
    if b.year and b.month:
        return b.year, b.month
    if b.offcycle_id:
        run = db.get(OffCycleRun, b.offcycle_id)
        if run is not None:
            return run.year, run.month
    return max((r.record.year, r.record.month) for r in rows)


def _sent(b: PayoutBatch, how: str) -> None:
    """The bank has the file: its ready lines are processing. §78 B: how that is known (manual / response / statement)."""
    b.status, b.sent_at, b.sent_how = "sent", datetime.utcnow(), how
    for ln in b.lines:
        if ln.status == "ready":
            ln.status = "processing"


def mark_sent(db: Session, hr: Employee, b: PayoutBatch, request=None) -> PayoutBatch:
    if b.mode != "file" or b.status != "approved":
        raise HTTPException(409, "Only an approved bank-file batch is marked sent to the bank")
    if not b.file_sha256:                                    # §78 B: the bank got the file made here
        raise AppError(409, "Download the bank file first: the batch is sent with the file made here",
                       code="file_not_made")
    _sent(b, "manual")
    db.commit()
    _log(db, hr, "payout_batch_sent", b, {"how": "manual"}, request=request)
    return b


def reject(db: Session, hr: Employee, b: PayoutBatch, reason: str | None, request=None) -> PayoutBatch:
    """Phase 7: the bank rejected the whole file: every open line failed with the reason (paid again in a new
    batch); the batch stays "rejected"."""
    if b.mode != "file" or b.status not in ("approved", "sent", "failures") or not b.file_sha256:
        raise HTTPException(409, "Only a bank-file batch whose file was made and given to the bank")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise _err(["reason"], "The bank's reason (at least 3 characters)")
    before, failed_before = b.status, _failed(b)
    for ln in b.lines:
        if ln.status in ("ready", "processing"):
            ln.status, ln.failure_reason = "failed", f"Rejected by the bank: {reason}"[:300]
    b.status, b.rejected_at, b.rejected_reason = "rejected", datetime.utcnow(), reason[:300]
    db.commit()
    _log(db, hr, "payout_batch_rejected", b, {"reason": reason[:300]}, request)
    batch_hooks(db, b, before, failed_before)
    return b


def response_spec_of(db: Session, b: PayoutBatch) -> dict:
    """How the bank's response for this batch's file reads (the company's layout, or the Gulf WPS / list file)."""
    from app.models.payout import BankFileLayout
    from app.services import bank_files
    ent = _company(db, b.entity_id)
    acct = account_for(db, b.entity_id)
    fmt = None
    if _is_gulf(ent):
        from app.services import gulf_bank_files
        fmt = gulf_bank_files.file_format(db, ent)
    layout = acct.layout if acct is not None and acct.layout is not None else (
        None if fmt in ("sif", "list") else db.query(BankFileLayout).filter(BankFileLayout.preset == "generic").first())
    return bank_files.response_spec(layout, fmt)


def _keys(db: Session, b: PayoutBatch, match: str) -> dict[str, PayoutLine]:
    """The batch's lines by the field the bank echoes."""
    if match == "ref":
        return {f"HRMS{ln.id}": ln for ln in b.lines}
    ids = [ln.employee_id for ln in b.lines if ln.employee_id]
    if match == "national_id":
        pid = {s.employee_id: (s.wps_person_id or "").strip() for s in db.query(EmployeeStatutory).filter(
            EmployeeStatutory.employee_id.in_(ids or [-1]))}
        return {pid[ln.employee_id]: ln for ln in b.lines if pid.get(ln.employee_id)}
    codes = {e.id: (e.employee_code or "").strip() for e in db.query(Employee).filter(Employee.id.in_(ids or [-1]))}
    out = {codes[ln.employee_id]: ln for ln in b.lines if ln.employee_id and codes.get(ln.employee_id)}
    out.update({f"P{ln.payee_id}": ln for ln in b.lines if ln.payee_id})
    return out


def upload_response(db: Session, hr: Employee, b: PayoutBatch, file_name: str, data: bytes,
                    request=None) -> PayoutResponse:
    """Phase 7: the bank's response file. Each row matched to a line (the echoed field and the amount): paid with
    its UTR, or failed with the reason; rows not matched are listed (an ID number masked); lines already settled are
    counted and left as they are. The file is stored encrypted with its hash."""
    from app.services import bulk_import, field_security, filestore
    if b.mode != "file" or b.status not in ("approved", "sent", "failures", "done"):
        raise HTTPException(409, "Mark the batch sent to the bank first")
    if b.status == "approved" and not b.file_sha256:          # §78 B: the bank answers the file made here
        raise AppError(409, "Download the bank file first: the bank's response is for the file made here",
                       code="file_not_made")
    spec = response_spec_of(db, b)
    cols = spec["columns"]
    columns = [{"key": k, "label": cols[k], "required": k in ("match", "status"), "help": ""} for k in cols]
    try:
        rows = bulk_import.read_rows("payout_response", file_name, data, columns=columns)
    except bulk_import.ImportError_ as e:
        raise AppError(422, f"{e}: the response needs '{cols['match']}' and '{cols['status']}' columns (Payouts → "
                            "Layouts → Response Columns)", code="response_unreadable") from None
    by = _keys(db, b, spec["match"])
    paid_words, failed_words = set(spec["paid"]), set(spec["failed"])
    before, failed_before = b.status, _failed(b)
    sent_now = b.status == "approved"
    if sent_now:                                              # §78 B: the bank's answer shows it had the file
        _sent(b, "response")
    now = datetime.utcnow()
    paid = failed = settled = 0
    unmatched = []

    def shown(key: str) -> str:
        return field_security.mask("wps_person_id", key) if spec["match"] == "national_id" else key[:40]
    for n, r in rows:
        key = bulk_import._s(r.get("match"))
        word = bulk_import._s(r.get("status")).lower()
        try:
            amount = float(bulk_import._s(r.get("amount")).replace(",", "")) if bulk_import._s(r.get("amount")) else None
        except ValueError:
            amount = None
        ln = by.get(key)
        why = None
        if ln is None:
            why = "No line of this batch has this reference"
        elif amount is not None and abs(amount - ln.amount) > 0.01:
            why = f"The amount is not the line's ({ln.amount:,.2f})"
        elif word not in paid_words and word not in failed_words:
            why = f"Status '{word[:30]}' is neither paid nor failed (Response Columns)"
        if why:
            unmatched.append({"row": n, "ref": shown(key), "amount": amount, "why": why})
            continue
        if ln.status != "processing":
            settled += 1
            continue
        if word in paid_words:
            _paid(db, ln, bulk_import._s(r.get("utr"))[:40] or None, now)
            paid += 1
        else:
            ln.status, ln.failure_reason = "failed", (bulk_import._s(r.get("reason")) or f"Failed at the bank ({word})")[:300]
            failed += 1
    ext = os.path.splitext(file_name or "")[1].lower()[:6] or ".csv"
    sha = hashlib.sha256(data).hexdigest()
    path = os.path.join(FILES_DIR, f"response_{b.id}_{sha[:16]}{ext}")
    filestore.write(path, data)
    resp = PayoutResponse(batch_id=b.id, file_name=(file_name or "")[:200], file_path=path, file_sha256=sha,
                          rows=len(rows), paid=paid, failed=failed, settled=settled, unmatched=unmatched[:500] or None,
                          rejected_all=bool(failed and not paid and all(ln.status != "processing" for ln in b.lines)
                                            and all(ln.status in ("failed", "cancelled", "moved") for ln in b.lines)),
                          uploaded_by=hr.id, uploaded_at=now)
    db.add(resp)
    _settle(b)
    db.commit()
    if sent_now:
        _log(db, hr, "payout_batch_sent", b, {"how": "response", "response_id": resp.id}, request)
    _log(db, hr, "payout_response_uploaded", b, {"response_id": resp.id, "rows": len(rows), "paid": paid,
                                                 "failed": failed, "settled": settled, "unmatched": len(unmatched),
                                                 "sha256": sha}, request)
    batch_hooks(db, b, before, failed_before)
    return resp


def response_view(db: Session, r: PayoutResponse) -> dict:
    who = db.get(Employee, r.uploaded_by) if r.uploaded_by else None
    return {"id": r.id, "batch_id": r.batch_id, "file_name": r.file_name, "sha256": r.file_sha256, "rows": r.rows,
            "paid": r.paid, "failed": r.failed, "settled": r.settled, "unmatched": r.unmatched or [],
            "rejected_all": r.rejected_all, "uploaded_by": who.name if who else None,
            "uploaded_at": r.uploaded_at.isoformat() if r.uploaded_at else None}


def mark_paid(db: Session, hr: Employee, b: PayoutBatch, failed: list[dict] | None, request=None) -> PayoutBatch:
    """The bank paid the file: every processing line is paid, except those listed [{line_id, reason}]."""
    if b.mode != "file" or b.status not in ("sent", "failures"):
        raise HTTPException(409, "Mark the batch sent to the bank first")
    before, failed_before = b.status, _failed(b)
    bad = {}
    for i, f in enumerate(failed or []):
        try:
            lid = int(f.get("line_id")) if isinstance(f, dict) and not isinstance(f.get("line_id"), bool) else None
        except (TypeError, ValueError):
            lid = None
        if lid is None:
            raise _err(["failed", i, "line_id"], "The failed line's id")
        bad[lid] = str(f.get("reason") or "Failed at the bank")[:300]
    now = datetime.utcnow()
    for ln in b.lines:
        if ln.status != "processing":
            continue
        if ln.id in bad:
            ln.status, ln.failure_reason = "failed", bad[ln.id]
        else:
            _paid(db, ln, None, now)
    _settle(b)
    db.commit()
    _log(db, hr, "payout_batch_paid", b, {"failed": list(bad)}, request)
    batch_hooks(db, b, before, failed_before)
    return b


def _paid(db: Session, ln: PayoutLine, utr: str | None, when: datetime) -> None:
    first = ln.status != "paid"
    ln.status, ln.utr, ln.paid_at, ln.failure_reason = "paid", utr or ln.utr, when, None
    rec = db.get(PayrollRecord, ln.record_id) if ln.record_id else None
    if rec is not None:
        rec.paid_at, rec.payment_ref = when, utr or rec.payment_ref
    _bill_paid(db, ln, when, utr or f"Batch {ln.batch_id}")
    _advance_paid(db, ln, when, utr or f"Batch {ln.batch_id}")
    _claim_paid(db, ln, when, utr or f"Batch {ln.batch_id}")
    if first and not (ln.advance_id or ln.claim_id or ln.trip_id):   # these tell the person themselves
        _tell_paid(db, ln)


def _claim_paid(db: Session, ln: PayoutLine, when, ref: str | None) -> None:
    """28 N: the expense claim / travel advance a line pays: paid, or undone on a failure / reversal (when None)."""
    from app.models.expense import ExpenseClaim, TravelRequest
    from app.services import expenses
    if ln.claim_id:
        c = db.get(ExpenseClaim, ln.claim_id)
        if c is not None:
            expenses.paid_now(db, c, when, ref)
    if ln.trip_id:
        t = db.get(TravelRequest, ln.trip_id)
        if t is not None:
            expenses.trip_paid(db, t, ln.amount, when, ref, ln.batch.approved_by if ln.batch else None)


def _advance_paid(db: Session, ln: PayoutLine, when, ref: str | None) -> None:
    """28 I: the advance a line pays: paid (its loan made), or undone on a reversal (when None)."""
    if not ln.advance_id:
        return
    from app.models.advance import SalaryAdvance
    from app.services import salary_advances
    a = db.get(SalaryAdvance, ln.advance_id)
    if a is None:
        return
    if when is None:
        salary_advances.unpaid(db, a)
    else:
        salary_advances.paid(db, a, when, ref)


def _bill_paid(db: Session, ln: PayoutLine, when, ref: str | None) -> None:
    """28 H: the bill a line pays: paid (when given), or approved again (when None: a reversal)."""
    if not ln.bill_id:
        return
    from app.models.payee import PayeeBill
    bill = db.get(PayeeBill, ln.bill_id)
    if bill is None:
        return
    if when is None:
        bill.status, bill.paid_at, bill.payment_ref = "approved", None, None
    else:
        first = bill.status != "paid"
        bill.status, bill.paid_at, bill.payment_ref = "paid", when, (ref or bill.payment_ref or "")[:40] or None
        if first:
            from app.services import payee_tds
            payee_tds.bill_hook(db, "bill.paid", bill)


def _tell_paid(db: Session, ln: PayoutLine) -> None:
    """Decision 5: the worker is told (WhatsApp if they opted in, and the app)."""
    if not ln.employee_id:                                   # a payee has no login
        return
    try:
        from app.services import messaging
        from app.services.notification_service import notify
        from app.services import org_scope
        emp = db.get(Employee, ln.employee_id)
        ent = org_scope.entity_of(db, emp) if emp is not None else None
        amount = f"{getattr(ent, 'currency', None) or 'INR'} {ln.amount:,.2f}"
        when = (ln.paid_at or datetime.utcnow()).strftime("%d %b %Y")
        notify(db, ln.employee_id, title="Salary credited", message=f"{amount} was credited to your bank account on {when}"
               + (f" (UTR {ln.utr})." if ln.utr else "."), category="payroll", link="/payroll",
               event="salary_paid", params={"amount": amount, "date": when})
        messaging.notify_employee(db, emp, "salary_paid", name=(emp.name or "").split(" ")[0], amount=amount, date=when)
    except Exception as e:  # noqa: BLE001  (a message never undoes the payment)
        log.warning("salary paid message for line %s not sent: %s", ln.id, e)


def batch_hooks(db: Session, b: PayoutBatch, before: str | None, failed_before: set[int]) -> None:
    """28 P: a batch that finished (done / with failures) and its lines that failed, as webhooks (once each)."""
    from app.services import webhooks
    for ln in b.lines:
        if ln.status in ("failed", "reversed") and ln.id not in failed_before:
            webhooks.emit(db, "payout.line_failed", {"batch_id": b.id, "line_id": ln.id, "source": b.source,
                                                     "employee_id": ln.employee_id, "payee_id": ln.payee_id,
                                                     "name": ln.name, "amount": ln.amount, "status": ln.status,
                                                     "reason": ln.failure_reason})
    if b.status in ("done", "failures") and before not in ("done", "failures"):
        counts: dict[str, int] = {}
        for ln in b.lines:
            counts[ln.status] = counts.get(ln.status, 0) + 1
        webhooks.emit(db, "payout.batch_done", {"batch_id": b.id, "source": b.source, "mode": b.mode,
                                                "status": b.status, "label": b.label, "count": b.count,
                                                "total": b.total, "lines": counts})


def _failed(b: PayoutBatch) -> set[int]:
    return {ln.id for ln in b.lines if ln.status in ("failed", "reversed")}


def _settle(b: PayoutBatch) -> None:
    if b.status == "rejected":                                 # Phase 7: a rejected file stays rejected (its lines
        return                                                 # are paid again in a new batch)
    st = [ln.status for ln in b.lines]
    if any(s in ("ready", "processing") for s in st):
        b.status = "sending" if b.mode == "payout" else "sent"
    elif any(s in ("failed", "reversed") for s in st):
        b.status = "failures"
    else:
        b.status = "done"


# ─────────────────────────────────────────────────────────────── RazorpayX payouts

def start_sending(batch_id: int) -> None:
    def work():
        from app.core.database import SessionLocal
        db = SessionLocal()
        try:
            b = db.get(PayoutBatch, batch_id)
            if b is not None:
                send(db, b)
        finally:
            db.close()
    threading.Thread(target=work, daemon=True, name=f"payouts-{batch_id}").start()


def _ensure_fund_account(db: Session, x, emp: Employee, s: EmployeeStatutory) -> str:
    h = _hash(s.bank_account, s.bank_ifsc)
    if s.rzp_fund_account_id and s.bank_hash == h:
        return s.rzp_fund_account_id
    if not s.rzp_contact_id:
        payee = emp is s                                     # 28 H: a contractor / freelancer
        s.rzp_contact_id = x.contact(emp.name, emp.email, getattr(emp, "phone", None),
                                     f"hrms-{'payee' if payee else 'emp'}-{emp.id}", "vendor" if payee else "employee")
    s.rzp_fund_account_id = x.fund_account(s.rzp_contact_id, emp.name, s.bank_ifsc, s.bank_account)
    s.bank_hash = h
    db.commit()
    return s.rzp_fund_account_id


def send(db: Session, b: PayoutBatch) -> PayoutBatch:
    """Each ready line to RazorpayX, one by one. A line keeps its idempotency key until a definite failure,
    so a call with no answer is sent again with the same key (never paid twice)."""
    from app.services.razorpayx import RazorpayXError, line_status
    x = provider(account_for(db, b.entity_id))
    before, failed_before = b.status, _failed(b)
    for ln in [ln for ln in b.lines if ln.status == "ready"]:
        if ln.payee_id:                                     # 28 H: the payee holds its own bank and RazorpayX ids
            from app.models.payee import Payee
            emp = s = db.get(Payee, ln.payee_id)
        else:
            emp = db.get(Employee, ln.employee_id)
            s = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == ln.employee_id).first()
        if x is None or emp is None or s is None or not s.bank_account:
            ln.status, ln.failure_reason = "failed", "No bank account on file (or RazorpayX not set up)"
            db.commit()
            continue
        if _hash(s.bank_account, s.bank_ifsc) != ln.account_hash:
            ln.status, ln.failure_reason = "failed", "The bank account changed after approval: retry to pay the new one"
            db.commit()
            continue
        try:
            fa = _ensure_fund_account(db, x, emp, s)
            ln.pay_mode = "IMPS" if ln.amount <= 500_000 else "RTGS"          # decision 1
            if not ln.idempotency_key:
                ln.idempotency_key = f"hrms-{ln.id}-{ln.attempt}"
            db.commit()
            p = x.payout(fa, ln.amount, ln.pay_mode, f"hrms-line-{ln.id}-{ln.attempt}", b.label or "Salary",
                         ln.idempotency_key, purpose="vendor bill" if ln.payee_id else "salary")
        except RazorpayXError as e:
            if e.status is None:                                             # no answer: same key next time
                ln.failure_reason = f"{str(e)[:250]} (it will be sent again with the same key)"
                db.commit()
                continue
            ln.status, ln.failure_reason = "failed", str(e)[:300]
            db.commit()
            continue
        _apply(db, ln, p)
        db.commit()
    db.refresh(b)
    _settle(b)
    db.commit()
    batch_hooks(db, b, before, failed_before)
    return b


def _apply(db: Session, ln: PayoutLine, payout: dict) -> None:
    from app.services.razorpayx import line_status
    st, utr, reason = line_status(payout)
    ln.rzp_payout_id = payout.get("id") or ln.rzp_payout_id
    if st == "paid":
        _paid(db, ln, utr, datetime.utcnow())
    elif st in ("failed", "reversed"):
        was_paid = ln.status == "paid"
        ln.status, ln.failure_reason, ln.utr = st, reason or st, utr or ln.utr
        if was_paid:                                                # reversed after it was paid
            _unpay(db, ln)
    else:
        ln.status, ln.failure_reason = "processing", None


def _unpay(db: Session, ln: PayoutLine) -> None:
    """A line paid before is not any more: its payslip, bill, advance or claim is unpaid again."""
    rec = db.get(PayrollRecord, ln.record_id) if ln.record_id else None
    if rec is not None:
        rec.paid_at = rec.payment_ref = None
    _bill_paid(db, ln, None, None)
    _advance_paid(db, ln, None, None)
    _claim_paid(db, ln, None, None)


def webhook(db: Session, raw: bytes, signature: str | None) -> dict:
    """RazorpayX's event: the payout's line is found, the signature checked with that company's webhook secret,
    then its status applied (idempotent: the same event twice changes nothing)."""
    import json
    from app.services.razorpayx import verify_signature
    try:
        body = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise HTTPException(400, "Not JSON") from None
    def obj(v):                                            # each level must be an object
        return v if isinstance(v, dict) else {}
    payout = obj(obj(obj(obj(body).get("payload")).get("payout")).get("entity"))
    pid = payout.get("id")
    ok_id = isinstance(pid, str) and 0 < len(pid) <= 40
    ln = db.query(PayoutLine).filter(PayoutLine.rzp_payout_id == pid).first() if ok_id else None
    if ln is None:                                         # signed by one of our accounts, or refused (no probing)
        secrets_ = [secretbox.open_(a.rzp_webhook_secret) for a in db.query(CompanyBankAccount)
                    .filter(CompanyBankAccount.rzp_webhook_secret.isnot(None))]
        if not any(verify_signature(raw, signature, x) for x in secrets_ if x):
            raise HTTPException(401, "Bad signature")
        return {"ok": True, "matched": False}
    acct = account_for(db, ln.batch.entity_id)
    if not verify_signature(raw, signature, secretbox.open_(acct.rzp_webhook_secret) if acct else None):
        raise HTTPException(401, "Bad signature")
    before, failed_before = ln.batch.status, _failed(ln.batch)
    _apply(db, ln, payout)
    _settle(ln.batch)
    db.commit()
    batch_hooks(db, ln.batch, before, failed_before)
    return {"ok": True, "matched": True, "status": ln.status}


def poll(db: Session, now: datetime | None = None) -> int:
    """Lines still processing 10 minutes after their last change: asked again (a webhook may be missed)."""
    from app.services.razorpayx import RazorpayXError
    now = now or datetime.utcnow()
    rows = (db.query(PayoutLine).filter(PayoutLine.status == "processing", PayoutLine.rzp_payout_id.isnot(None),
                                        PayoutLine.updated_at <= now - POLL_AFTER).limit(200).all())
    n = 0
    for ln in rows:
        x = provider(account_for(db, ln.batch.entity_id))
        if x is None:
            continue
        try:
            _apply(db, ln, x.get_payout(ln.rzp_payout_id))
        except RazorpayXError as e:
            log.warning("payout %s not read: %s", ln.rzp_payout_id, e)
            continue
        ln.updated_at = now
        _settle(ln.batch)
        db.commit()
        n += 1
    return n


def retry_line(db: Session, hr: Employee, ln: PayoutLine, code: str | None = None, method: str | None = None,
               request=None) -> PayoutBatch:
    """Pay a failed line again: like approving, another pay HR person's 2-step code; same bank account only."""
    b = ln.batch
    if ln.status not in ("failed", "reversed"):
        raise HTTPException(409, "Only a failed or reversed line is retried")
    if b.mode != "payout":
        raise HTTPException(409, "A bank-file line: pay it again in a new batch or mark it paid outside")
    if hr.id == b.created_by:
        raise HTTPException(403, "Another pay HR person retries a payment (not who prepared the batch)")
    if ln.employee_id and ln.employee_id == hr.id:
        raise HTTPException(403, "Your own payment: another pay HR person retries it")
    if _account_changed(db, ln):
        raise HTTPException(409, f"{ln.name}: the bank account changed after approval. Cancel this line and pay it "
                                 "in a new batch, so it is approved again")
    used = _check_code(db, hr, code, method, request)
    ln.attempt += 1
    ln.status, ln.idempotency_key, ln.failure_reason, ln.rzp_payout_id = "ready", None, None, None
    db.commit()
    _log(db, hr, "payout_line_retried", b, {"line_id": ln.id, "attempt": ln.attempt, "method": used}, request)
    return send(db, b)


def write_off(db: Session, hr: Employee, ln: PayoutLine, note: str | None, request=None) -> PayoutBatch:
    """A failed line paid some other way (cash, a manual transfer): recorded as paid outside the app."""
    if ln.status not in ("failed", "reversed"):
        raise HTTPException(409, "Only a failed or reversed line")
    note = (note or "").strip()
    if len(note) < 3:
        raise _err(["note"], "How it was paid (e.g. Cash on 3 Dec)")
    now = datetime.utcnow()
    ln.status, ln.note, ln.paid_at = "outside", note[:300], now
    rec = db.get(PayrollRecord, ln.record_id) if ln.record_id else None
    if rec is not None:
        rec.paid_at, rec.payment_ref = now, "outside"
    _bill_paid(db, ln, now, "outside")
    _advance_paid(db, ln, now, "outside")
    _claim_paid(db, ln, now, "outside")
    _settle(ln.batch)
    db.commit()
    _log(db, hr, "payout_line_paid_outside", ln.batch, {"line_id": ln.id, "note": note[:300]}, request)
    return ln.batch


def cancel_line(db: Session, hr: Employee, ln: PayoutLine, request=None) -> PayoutBatch:
    """A failed line given up here, so its payslip can go into another batch."""
    if ln.status not in ("failed", "reversed"):
        raise HTTPException(409, "Only a failed or reversed line")
    ln.status = "cancelled"
    _settle(ln.batch)
    db.commit()
    _log(db, hr, "payout_line_cancelled", ln.batch, {"line_id": ln.id}, request)
    return ln.batch


# ─────────────────────────────────────────────────────────────── §78 B: what the bank statement shows

def statement_debit(db: Session, b: PayoutBatch, ln: PayoutLine | None, ref: str | None, day: date) -> list[str]:
    """A bank statement shows this batch's (or one line's) debit: a batch still approved is sent ("statement"); a
    processing line is paid on the statement's day with its reference. No commit; returns what changed."""
    changed = []
    if b.mode == "file" and b.status == "approved" and b.file_sha256:
        _sent(b, "statement")
        changed.append("sent")
    if ln is not None and ln.status == "processing":
        _paid(db, ln, None if ln.utr else ((ref or "").strip()[:40] or None), datetime.combine(day, datetime.min.time()))
        _settle(b)
        changed.append("paid")
    return changed


def statement_unpaid(db: Session, ln: PayoutLine, ref: str | None, day: date) -> bool:
    """A statement match undone: the line it marked paid waits again (only while it is still that payment)."""
    if ln.status != "paid" or ln.paid_at != datetime.combine(day, datetime.min.time()):
        return False
    ln.status, ln.paid_at = "processing", None
    if ref and ln.utr == ref.strip()[:40]:
        ln.utr = None
    _unpay(db, ln)
    _settle(ln.batch)
    return True


def statement_return(db: Session, hr: Employee, ln: PayoutLine, reason: str, request=None) -> PayoutBatch:
    """A person confirmed a statement credit as this paid line's money coming back: the line is reversed, so what it
    paid (payslip, bill, advance or claim) is paid again in a new batch."""
    b = ln.batch
    if b.mode != "file" or ln.status != "paid":
        raise HTTPException(409, "Only a paid bank-file line can come back")
    before, failed_before = b.status, _failed(b)
    ln.status, ln.failure_reason = "reversed", reason[:300]
    _unpay(db, ln)
    _settle(b)
    db.commit()
    _log(db, hr, "payout_line_returned", b, {"line_id": ln.id, "reason": reason[:300]}, request)
    batch_hooks(db, b, before, failed_before)
    return b


# ─────────────────────────────────────────────────────────────── reconciliation and the reopen guard

def reconciliation(db: Session, year: int, month: int, entity_id: int | None = None) -> dict:
    """The month's pay against the batches, per currency (Phase 7: off-cycle and Gulf pay too); the top-level counts
    are the rupee pay, as before."""
    from app.services import statutory_files
    rows = statutory_files.month_rows(db, year, month, india_only=False, entity_id=entity_id)
    recs = [x for r in rows for x in r.records if (x.net_salary or 0) > 0]
    live: dict[int, PayoutLine] = {}
    for ln in (db.query(PayoutLine).filter(PayoutLine.record_id.in_([r.id for r in recs] or [-1]),
                                           PayoutLine.status.notin_(("cancelled", "moved")))
               .order_by(PayoutLine.id)):
        live[ln.record_id] = ln                                # the latest line pays it
    by: dict[str, dict] = {}

    def add(cur, k, amt):
        out = by.setdefault(cur, {k2: [0, 0.0] for k2 in ("computed", "paid", "processing", "failed", "held",
                                                           "not_in_batch")})
        out[k][0] += 1
        out[k][1] = round(out[k][1] + float(amt or 0), 3)
    for r in recs:
        cur = (r.currency or "INR").upper()
        add(cur, "computed", r.net_salary)
        ln = live.get(r.id)
        if r.payment_status == "held":
            add(cur, "held", r.net_salary)
        elif ln is None:
            add(cur, "not_in_batch", r.net_salary)
        elif ln.status in ("paid", "outside"):
            add(cur, "paid", ln.amount)
        elif ln.status in ("failed", "reversed"):
            add(cur, "failed", ln.amount)
        else:
            add(cur, "processing", ln.amount)
    shape = {cur: {k: {"count": v[0], "amount": v[1]} for k, v in vals.items()} for cur, vals in by.items()}
    empty = {k: {"count": 0, "amount": 0.0} for k in ("computed", "paid", "processing", "failed", "held",
                                                     "not_in_batch")}
    run_ids = [i for (i,) in db.query(OffCycleRun.id).filter(OffCycleRun.year == year, OffCycleRun.month == month)]
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    from sqlalchemy import and_, or_
    q = db.query(PayoutBatch).filter(PayoutBatch.status != "cancelled", or_(
        and_(PayoutBatch.source == "month", PayoutBatch.year == year, PayoutBatch.month == month),
        PayoutBatch.offcycle_id.in_(run_ids or [-1]),
        and_(PayoutBatch.source == "released", PayoutBatch.released_from <= last, PayoutBatch.released_to >= first)))
    if entity_id:
        q = q.filter(PayoutBatch.entity_id == entity_id)
    batches = [{"id": b.id, "label": b.label, "source": b.source, "status": b.status, "currency": b.currency or "INR",
                "count": b.count, "total": b.total, "file_sha256": b.file_sha256, "responses": len(b.responses),
                "unmatched": sum(len(x.unmatched or []) for x in b.responses)}
               for b in q.order_by(PayoutBatch.id)]
    from app.services import bank_statements                  # §78 B: each file's total against the statements
    debited = bank_statements.debited(db, [x["id"] for x in batches])
    for x in batches:
        b = db.get(PayoutBatch, x["id"])
        x.update({"file_total": b.file_total, "sent_how": b.sent_how, "debited": (debited.get(b.id) or {}).get("amount"),
                  "debited_entries": (debited.get(b.id) or {}).get("entries", 0)})
    return {"year": year, "month": month, **shape.get("INR", empty),
            "currencies": [{"currency": cur, **vals} for cur, vals in sorted(shape.items())], "batches": batches}


def purge_files(db: Session, before: datetime) -> int:
    """Retention: stored bank files and responses made before this time are deleted; their hashes stay as the
    record of what was sent."""
    from app.services import retention
    n = 0
    for b in db.query(PayoutBatch).filter(PayoutBatch.file_path.isnot(None), PayoutBatch.file_generated_at < before):
        retention._remove(b.file_path)
        b.file_path = None
        n += 1
    for r in db.query(PayoutResponse).filter(PayoutResponse.file_path.isnot(None), PayoutResponse.uploaded_at < before):
        retention._remove(r.file_path)
        r.file_path = None
        n += 1
    from app.models.bank_statement import BankStatement      # §78 B: the statements read, the same way
    for s in db.query(BankStatement).filter(BankStatement.file_path.isnot(None), BankStatement.uploaded_at < before):
        retention._remove(s.file_path)
        s.file_path = None
        n += 1
    return n


def reopen_guard(db: Session, record: PayrollRecord) -> None:
    """A payslip being reopened: a line not sent yet is cancelled (its draft batch recounted); one sent or paid
    stops the reopen."""
    for ln in db.query(PayoutLine).filter(PayoutLine.record_id == record.id, PayoutLine.status.in_(LIVE)).all():
        if ln.status == "ready" and ln.batch.status == "draft":
            ln.status = "cancelled"
            b = ln.batch
            keep = [x for x in b.lines if x.status not in ("cancelled", "moved")]
            b.count, b.total = len(keep), round(sum(x.amount for x in keep), 3)
            continue
        raise HTTPException(409, f"This payslip is in payment batch #{ln.batch_id} ({ln.status}): "
                                 "reopening it could pay it twice. Cancel or settle that line first.")


