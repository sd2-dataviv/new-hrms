"""
§78 B: bank statements of a company's paying account, read and matched to the payment batches (pay HR).

  upload(db, hr, entity_id, file_name, data)  read it (bank_statement_parsers); the same file twice, a statement of
                                              another account or in another currency is refused; the file is kept
                                              encrypted; entries an earlier statement had are skipped (fingerprint);
                                              the new ones are matched
  the rules (first hit wins)                  our reference HRMS<line id> or the line's UTR -> that line; one debit
                                              equal to a batch's file total near its pay date -> the batch; the amount
                                              with the payee's name or account end, when exactly one line fits -> that
                                              line. A batch still approved is sent; a processing line is paid on the
                                              statement's day (payouts.statement_debit). A credit that fits a line paid
                                              in the 45 days before is a possible return: flagged, nothing changes
  match / unmatch / ignore / confirm_return   pay HR by hand, with a note; audited
  rematch(db, hr, entity_id)                  the rules again over the entries still open
  debited(db, batch_ids)                      {batch id: {amount, entries, last}}: the debits the statements show
  columns_of / save_columns                   the company's column map for a bank export the app can't read itself
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.app_setting import AppSetting
from app.models.bank_statement import DIRECTIONS, BankStatement, BankStatementEntry
from app.models.employee import Employee
from app.models.payout import PayoutBatch, PayoutLine
from app.services import bank_statement_parsers as parsers
from app.services import payouts

KEY = "bank_statement_columns"
MAX_FILE = 10 * 1024 * 1024
BEFORE, AFTER = 3, 10                  # days around a batch's pay date its debit may show
RETURN_DAYS = 45
OPEN_BATCH = ("approved", "sent", "failures", "done")
OPEN_LINE = ("ready", "processing", "paid")
STATES = {"unmatched": ("none",), "matched": ("line", "batch"), "returns": ("return",), "ignored": ("ignored",)}
RULES = {"reference": "Our reference", "utr": "UTR", "total": "Batch total", "name": "Amount and name", "hand": "By hand"}


def _err(loc: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", loc], "msg": msg, "type": "value_error"}])


def _log(db: Session, action: str, by: int | None, details: dict, request=None, rtype="bank_statement", rid=None):
    from app.services.audit_service import log_action
    log_action(db, action, by, details, request=request, resource_type=rtype, resource_id=rid)


def company(db: Session, entity_id: int | None):
    """(company id or None, the company): none given is the default company, as for the paying account."""
    ent = payouts._company(db, entity_id)
    if entity_id and ent is None:
        raise HTTPException(404, "Company not found")
    return (ent.id if ent is not None else None), ent


def _currency(ent) -> str:
    return ((getattr(ent, "currency", None) if ent is not None else None) or "INR").upper()


def _same(col, ent_id):
    return col.is_(None) if ent_id is None else col == ent_id


def _q(x, currency: str | None) -> Decimal:
    return parsers.quantize(Decimal(str(x)), currency)


def _money(x) -> float | None:
    return float(x) if x is not None else None


def _note(note: str | None, need: bool = True) -> str | None:
    text = " ".join((note or "").split())[:300]
    if need and len(text) < 3:
        raise _err("note", "A note (at least 3 characters)")
    return text or None


def same_account(named: str, ours: str | None) -> bool:
    """The account a statement names is the paying account: equal, one ending the other (a bank or branch code in
    front, an IBAN around the account number), or the visible end of a masked number."""
    a = re.sub(r"[^A-Z0-9*]", "", (named or "").upper())
    b = re.sub(r"[^A-Z0-9]", "", (ours or "").upper())
    if not a or not b:
        return False
    if re.search(r"[X*]{2,}", a):
        tail = re.search(r"(\d{3,})$", a)
        return bool(tail) and b.endswith(tail.group(1))
    return a == b or (len(a) >= 8 and len(b) >= 8 and (a.endswith(b) or b.endswith(a)))


def _key_text(x) -> str:
    return " ".join(re.findall(r"[A-Z0-9]+", (x.reference or x.narration or "").upper()))[:200]


# ─────────────────────────────────────────────────────────────── the rules

def _text(e) -> str:
    return f"{e.reference or ''} {e.narration or ''}".upper()


def _compact(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text)


def name_in(name: str | None, text: str) -> bool:
    words = [w for w in re.findall(r"[A-Z]+", (name or "").upper()) if len(w) >= 2]
    if not words:
        return False
    flat = " ".join(re.findall(r"[A-Z0-9]+", text))
    if " ".join(words) in flat:
        return True
    long = [w for w in words if len(w) >= 3]
    return len(long) >= 2 and all(re.search(rf"\b{w}\b", flat) for w in long)


def account_end_in(masked: str | None, text: str) -> bool:
    digits = re.sub(r"\D", "", masked or "")[-4:]
    return len(digits) == 4 and bool(re.search(rf"(?:^|[^A-WYZ]){digits}(?!\d)", text))


def _anchor(b: PayoutBatch) -> date:
    return b.pay_date or (b.approved_at or b.created_at or datetime.utcnow()).date()


def _near(b: PayoutBatch, day: date) -> bool:
    a = _anchor(b)
    return a - timedelta(days=BEFORE) <= day <= a + timedelta(days=AFTER)


def _batches(db: Session, ent_id: int | None):
    """The company's bank-file batches whose file was made (a batch with no company is the default company's)."""
    from app.services import org_scope
    q = db.query(PayoutBatch).filter(PayoutBatch.mode == "file", PayoutBatch.file_sha256.isnot(None),
                                     PayoutBatch.status.notin_(("draft", "cancelled")))
    d = org_scope.default_entity(db)
    if ent_id is not None and d is not None and d.id == ent_id:
        return q.filter(or_(PayoutBatch.entity_id == ent_id, PayoutBatch.entity_id.is_(None)))
    return q.filter(_same(PayoutBatch.entity_id, ent_id))


class _Run:
    """One matching run: the company's batches and lines, and what other entries already hold."""

    def __init__(self, db: Session, ent_id: int | None, currency: str, by: int | None = None):
        self.db, self.cur, self.by = db, currency, by
        self.batches = {b.id: b for b in _batches(db, ent_id)}
        self.lines = {ln.id: ln for ln in db.query(PayoutLine).filter(
            PayoutLine.batch_id.in_(list(self.batches) or [-1]))}
        held = (db.query(BankStatementEntry.payout_line_id, BankStatementEntry.batch_id, BankStatementEntry.match_kind)
                .filter(BankStatementEntry.match_kind.in_(("line", "batch", "return")),
                        BankStatementEntry.batch_id.in_(list(self.batches) or [-1])).all())
        self.taken = {lid for lid, _, k in held if k == "line" and lid}
        self.whole = {bid for _, bid, k in held if k == "batch"}
        self.debited = {bid for _, bid, k in held if k in ("line", "batch")}
        self.returned = {lid for lid, _, k in held if k == "return" and lid}
        self.by_amount: dict[Decimal, list[PayoutLine]] = defaultdict(list)
        self.by_utr: dict[str, list[PayoutLine]] = defaultdict(list)
        for ln in self.lines.values():
            self.by_amount[self.amount(ln)].append(ln)
            if ln.utr and len(_compact(ln.utr.upper())) >= 6:
                self.by_utr[_compact(ln.utr.upper())].append(ln)
        self.before: dict[int, tuple] = {}
        self.sent: list[PayoutBatch] = []

    def amount(self, ln: PayoutLine) -> Decimal:
        b = self.batches.get(ln.batch_id)
        return _q(ln.amount, b.currency if b is not None else self.cur)

    def open_line(self, ln: PayoutLine) -> bool:
        b = self.batches.get(ln.batch_id)
        return (b is not None and b.status in OPEN_BATCH and ln.status in OPEN_LINE and ln.id not in self.taken
                and b.id not in self.whole)

    def fits(self, ln: PayoutLine, e: BankStatementEntry) -> bool:
        return self.open_line(ln) and self.amount(ln) == e.amount

    def by_reference(self, e):
        text = _text(e)
        for m in re.finditer(r"HRMS(\d{1,9})(?!\d)", text):
            ln = self.lines.get(int(m.group(1)))
            if ln is not None and self.fits(ln, e):
                return ln, "reference"
        compact = _compact(text)
        found = {ln.id: ln for utr, lns in self.by_utr.items() if utr in compact for ln in lns if self.fits(ln, e)}
        return (next(iter(found.values())), "utr") if len(found) == 1 else None

    def by_total(self, e):
        found = [b for b in self.batches.values() if b.status in OPEN_BATCH and b.id not in self.debited
                 and b.file_total is not None and _q(b.file_total, b.currency) == e.amount and _near(b, e.value_date)]
        return (found[0], "total") if len(found) == 1 else None

    def by_name(self, e):
        text = _text(e)
        found = [ln for ln in self.by_amount.get(e.amount, []) if self.fits(ln, e)
                 and _near(self.batches[ln.batch_id], e.value_date)
                 and (name_in(ln.name, text) or account_end_in(ln.account_masked, text))]
        return (found[0], "name") if len(found) == 1 else None

    def as_return(self, e) -> PayoutLine | None:
        text = _text(e)
        compact = _compact(text)
        found = []
        for ln in self.by_amount.get(e.amount, []):
            if ln.status != "paid" or ln.id in self.returned or ln.paid_at is None:
                continue
            if not ln.paid_at.date() <= e.value_date <= ln.paid_at.date() + timedelta(days=RETURN_DAYS):
                continue
            if (re.search(rf"HRMS{ln.id}(?!\d)", text) or (ln.utr and len(_compact(ln.utr.upper())) >= 6
                                                           and _compact(ln.utr.upper()) in compact)
                    or name_in(ln.name, text) or account_end_in(ln.account_masked, text)):
                found.append(ln)
        return found[0] if len(found) == 1 else None

    def touch(self, b: PayoutBatch) -> None:
        if b.id not in self.before:
            self.before[b.id] = (b, b.status, payouts._failed(b))

    def take(self, e: BankStatementEntry, hit, rule: str) -> None:
        ln = hit if isinstance(hit, PayoutLine) else None
        b = self.batches[ln.batch_id] if ln is not None else hit
        e.match_kind = "line" if ln is not None else "batch"
        e.payout_line_id, e.batch_id, e.match_rule = (ln.id if ln is not None else None), b.id, rule
        e.matched_by, e.matched_at = self.by, datetime.utcnow()
        if ln is not None:
            self.taken.add(ln.id)
        else:
            self.whole.add(b.id)
        self.debited.add(b.id)
        self.touch(b)
        e.changes = payouts.statement_debit(self.db, b, ln, e.reference, e.value_date) or None
        if "sent" in (e.changes or []):
            self.sent.append(b)

    def run(self, entries: list[BankStatementEntry]) -> dict:
        counts = {"lines": 0, "batches": 0, "paid": 0, "sent": 0, "returns": 0}
        debits = [e for e in entries if e.direction == "debit" and e.match_kind == "none"]
        for rule in (self.by_reference, self.by_total, self.by_name):
            for e in debits:
                if e.match_kind != "none":
                    continue
                hit = rule(e)
                if hit:
                    self.take(e, *hit)
                    counts["lines" if e.match_kind == "line" else "batches"] += 1
                    counts["paid"] += int("paid" in (e.changes or []))
                    counts["sent"] += int("sent" in (e.changes or []))
        for e in entries:
            if e.direction == "credit" and e.match_kind == "none":
                ln = self.as_return(e)
                if ln is not None:
                    e.match_kind, e.payout_line_id, e.batch_id, e.match_rule = "return", ln.id, ln.batch_id, "name"
                    e.matched_at = datetime.utcnow()
                    self.returned.add(ln.id)
                    counts["returns"] += 1
        return counts

    def after(self, request=None, statement_id: int | None = None) -> None:
        """After the commit: how each batch was sent (audited) and the batches' webhooks, as after a response file."""
        for b in self.sent:
            payouts._log(self.db, None if self.by is None else self.db.get(Employee, self.by), "payout_batch_sent", b,
                         {"how": "statement", "statement_id": statement_id}, request)
        for b, status, failed in self.before.values():
            payouts.batch_hooks(self.db, b, status, failed)


# ─────────────────────────────────────────────────────────────── reading a statement

def upload(db: Session, hr: Employee, entity_id: int | None, file_name: str, data: bytes,
           request=None) -> tuple[BankStatement, dict]:
    from app.services import filestore
    ent_id, ent = company(db, entity_id)
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > MAX_FILE:
        raise HTTPException(413, "The file is larger than 10 MB")
    sha = hashlib.sha256(data).hexdigest()
    same = (db.query(BankStatement).filter(_same(BankStatement.entity_id, ent_id), BankStatement.sha256 == sha)
            .first())
    if same is not None:
        raise AppError(409, f"This statement was read on {same.uploaded_at:%d %b %Y} (statement #{same.id}): the "
                            "same file is read once", code="statement_duplicate")
    try:
        p = parsers.parse(file_name, data, columns_of(db, ent_id) or None)
    except parsers.StatementError as e:
        detail = {"message": str(e), "headers": e.headers} if e.headers is not None else str(e)
        raise AppError(422, detail, code=e.code) from None
    cur = _currency(ent)
    if p.currency and p.currency != cur:
        raise AppError(422, f"This statement is in {p.currency}; the company pays in {cur}", code="statement_currency")
    acct = payouts.account_for(db, ent_id)
    ours = acct.account_number if acct is not None else None
    if p.account and not ours:
        raise AppError(409, "Save the company's paying account first (Payouts → Settings; a Gulf company: Compliance → "
                            "Gulf → Bank File Settings): the statement names an account to check",
                       code="no_paying_account")
    if p.account and not same_account(p.account, ours):
        raise AppError(422, f"This statement is for account {payouts.mask(p.account)}, not the company's paying "
                            f"account ({payouts.mask(ours)})", code="statement_account")
    now = datetime.utcnow()
    s = BankStatement(entity_id=ent_id, file_name=(file_name or "")[:200] or None, format=p.format, sha256=sha,
                      account_masked=payouts.mask(p.account) if p.account else None, currency=cur,
                      period_from=p.period_from, period_to=p.period_to,
                      opening_balance=_q(p.opening, cur) if p.opening is not None else None,
                      closing_balance=_q(p.closing, cur) if p.closing is not None else None,
                      rows=len(p.entries), uploaded_by=hr.id, uploaded_at=now)
    db.add(s)
    db.flush()
    nth: dict[tuple, int] = defaultdict(int)
    rows = []
    for x in p.entries:
        amount = parsers.quantize(x.amount, cur)
        if amount <= 0:
            continue
        k = (x.value_date, x.direction, amount, _key_text(x))
        nth[k] += 1
        fp = hashlib.sha256(f"{ent_id or 0}|{k[0].isoformat()}|{k[1]}|{amount}|{k[3]}|{nth[k]}".encode()).hexdigest()
        rows.append((fp, x, amount))
    known: set[str] = set()
    fps = [r[0] for r in rows]
    for i in range(0, len(fps), 500):
        known |= {f for (f,) in db.query(BankStatementEntry.fingerprint).filter(
            BankStatementEntry.fingerprint.in_(fps[i:i + 500]))}
    fresh = []
    for fp, x, amount in rows:
        if fp in known:
            continue
        known.add(fp)
        e = BankStatementEntry(statement_id=s.id, entity_id=ent_id, value_date=x.value_date, direction=x.direction,
                               amount=amount, currency=cur, reference=(x.reference or "")[:120] or None,
                               narration=(x.narration or "")[:500] or None,
                               balance=_q(x.balance, cur) if x.balance is not None else None, fingerprint=fp,
                               match_kind="none", created_at=now)
        db.add(e)
        fresh.append(e)
    s.added, s.duplicates = len(fresh), len(rows) - len(fresh)
    ext = (os.path.splitext(file_name or "")[1].lower()[:6] or ".txt")
    path = os.path.join(payouts.FILES_DIR, f"statement_{ent_id or 0}_{sha[:16]}{ext}")
    filestore.write(path, data)
    s.file_path = path
    db.flush()
    run = _Run(db, ent_id, cur)
    counts = run.run(fresh)
    s.matched = counts["lines"] + counts["batches"]
    db.commit()
    run.after(request, s.id)
    _log(db, "bank_statement_uploaded", hr.id, {"statement_id": s.id, "entity_id": ent_id, "format": p.format,
                                                "sha256": sha, "rows": s.rows, "added": s.added,
                                                "duplicates": s.duplicates, **counts}, request, rid=s.id)
    return s, counts


# ─────────────────────────────────────────────────────────────── what it shows

def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    return {e.id: e.name for e in db.query(Employee).execution_options(skip_scope=True)
            .filter(Employee.id.in_(ids or [-1]))}


def statement_view(db: Session, s: BankStatement, names: dict | None = None) -> dict:
    names = names if names is not None else _names(db, [s.uploaded_by])
    counts: dict[str, int] = defaultdict(int)
    for kind, way, n in (db.query(BankStatementEntry.match_kind, BankStatementEntry.direction,
                                  func.count(BankStatementEntry.id))
                         .filter(BankStatementEntry.statement_id == s.id)
                         .group_by(BankStatementEntry.match_kind, BankStatementEntry.direction)):
        counts[kind] += n
        if kind == "none" and way == "debit":
            counts["open_debits"] += n
    return {"id": s.id, "entity_id": s.entity_id, "file_name": s.file_name, "format": s.format, "sha256": s.sha256,
            "account": s.account_masked, "currency": s.currency,
            "period_from": s.period_from.isoformat() if s.period_from else None,
            "period_to": s.period_to.isoformat() if s.period_to else None,
            "opening_balance": _money(s.opening_balance), "closing_balance": _money(s.closing_balance),
            "rows": s.rows, "added": s.added, "duplicates": s.duplicates, "matched": s.matched,
            "now": {"matched": counts["line"] + counts["batch"], "open_debits": counts["open_debits"],
                    "returns": counts["return"], "ignored": counts["ignored"]},
            "uploaded_by": names.get(s.uploaded_by), "uploaded_at": s.uploaded_at.isoformat() if s.uploaded_at else None}


def _visible(db: Session, q, col):
    from app.services import org_scope
    seen = org_scope.visible_entity_ids(db)
    return q if seen is None else q.filter(col.in_(list(seen) or [-1]))


def listing(db: Session, entity_id: int | None) -> list[dict]:
    ent_id, _ = company(db, entity_id)
    rows = (_visible(db, db.query(BankStatement), BankStatement.entity_id)
            .filter(_same(BankStatement.entity_id, ent_id)).order_by(BankStatement.id.desc()).limit(200).all())
    names = _names(db, [s.uploaded_by for s in rows])
    return [statement_view(db, s, names) for s in rows]


def statement_for(db: Session, sid: int) -> BankStatement:
    s = _visible(db, db.query(BankStatement), BankStatement.entity_id).filter(BankStatement.id == sid).first()
    if s is None:
        raise HTTPException(404, "Bank statement not found")
    return s


def entry_for(db: Session, eid: int) -> BankStatementEntry:
    e = (_visible(db, db.query(BankStatementEntry), BankStatementEntry.entity_id)
         .filter(BankStatementEntry.id == eid).first())
    if e is None:
        raise HTTPException(404, "Statement entry not found")
    return e


def _line_brief(ln: PayoutLine | None) -> dict | None:
    if ln is None:
        return None
    return {"id": ln.id, "name": ln.name, "amount": ln.amount, "status": ln.status, "account": ln.account_masked,
            "batch_id": ln.batch_id, "paid_at": ln.paid_at.isoformat() if ln.paid_at else None}


def _batch_brief(b: PayoutBatch | None) -> dict | None:
    if b is None:
        return None
    return {"id": b.id, "label": b.label, "status": b.status, "total": b.total, "file_total": b.file_total,
            "currency": b.currency or "INR", "pay_date": b.pay_date.isoformat() if b.pay_date else None,
            "sent_how": b.sent_how}


def entry_views(db: Session, rows: list[BankStatementEntry]) -> list[dict]:
    lines = {ln.id: ln for ln in db.query(PayoutLine).filter(
        PayoutLine.id.in_([e.payout_line_id for e in rows if e.payout_line_id] or [-1]))}
    batches = {b.id: b for b in db.query(PayoutBatch).filter(
        PayoutBatch.id.in_([e.batch_id for e in rows if e.batch_id] or [-1]))}
    names = _names(db, [e.matched_by for e in rows])
    return [{"id": e.id, "statement_id": e.statement_id, "value_date": e.value_date.isoformat(),
             "direction": e.direction, "amount": float(e.amount), "currency": e.currency, "reference": e.reference,
             "narration": e.narration, "balance": _money(e.balance), "match_kind": e.match_kind,
             "match_rule": e.match_rule, "rule_label": RULES.get(e.match_rule or ""), "changes": e.changes or [],
             "line": _line_brief(lines.get(e.payout_line_id)), "batch": _batch_brief(batches.get(e.batch_id)),
             "matched_by": names.get(e.matched_by), "matched_at": e.matched_at.isoformat() if e.matched_at else None,
             "note": e.note} for e in rows]


def entries(db: Session, entity_id: int | None = None, statement_id: int | None = None, state: str | None = None,
            direction: str | None = None, q: str | None = None, limit: int = 500) -> list[dict]:
    qy = _visible(db, db.query(BankStatementEntry), BankStatementEntry.entity_id)
    if statement_id:
        qy = qy.filter(BankStatementEntry.statement_id == statement_id)
    else:
        ent_id, _ = company(db, entity_id)
        qy = qy.filter(_same(BankStatementEntry.entity_id, ent_id))
    if state in STATES:
        qy = qy.filter(BankStatementEntry.match_kind.in_(STATES[state]))
    if direction in DIRECTIONS:
        qy = qy.filter(BankStatementEntry.direction == direction)
    if q and q.strip():
        like = f"%{q.strip()[:60]}%"
        qy = qy.filter(or_(BankStatementEntry.narration.ilike(like), BankStatementEntry.reference.ilike(like)))
    rows = qy.order_by(BankStatementEntry.value_date.desc(), BankStatementEntry.id.desc()).limit(limit).all()
    return entry_views(db, rows)


def debited(db: Session, batch_ids) -> dict[int, dict]:
    """What the statements show for each batch: the debits matched to it (in all or line by line) and the possible
    returns flagged against its lines."""
    ids = [i for i in batch_ids if i]
    if not ids:
        return {}
    out: dict[int, dict] = {}
    for bid, total, n, last in (db.query(BankStatementEntry.batch_id, func.sum(BankStatementEntry.amount),
                                         func.count(BankStatementEntry.id), func.max(BankStatementEntry.value_date))
                                .filter(BankStatementEntry.batch_id.in_(ids), BankStatementEntry.direction == "debit",
                                        BankStatementEntry.match_kind.in_(("line", "batch")))
                                .group_by(BankStatementEntry.batch_id)):
        out[bid] = {"amount": round(float(total or 0), 3), "entries": n, "returns": 0,
                    "last": last.isoformat() if isinstance(last, date) else (str(last)[:10] if last else None)}
    for bid, n in (db.query(BankStatementEntry.batch_id, func.count(BankStatementEntry.id))
                   .filter(BankStatementEntry.batch_id.in_(ids), BankStatementEntry.match_kind == "return")
                   .group_by(BankStatementEntry.batch_id)):
        out.setdefault(bid, {"amount": 0.0, "entries": 0, "last": None})["returns"] = n
    return out


def candidates(db: Session, e: BankStatementEntry, q: str | None = None) -> dict:
    """What a person may match this entry to: lines (the same amount first) and, for a debit, whole batches."""
    run = _Run(db, e.entity_id, e.currency or "INR")
    if e.direction == "credit":
        lines = [ln for ln in run.lines.values() if ln.status == "paid" and ln.id not in run.returned]
        batches = []
    else:
        lines = [ln for ln in run.lines.values() if run.open_line(ln)]
        batches = [b for b in run.batches.values() if b.status in OPEN_BATCH and b.id not in run.debited]
    words = (q or "").strip().lower()[:60]
    if words:
        lines = [ln for ln in lines if words in (ln.name or "").lower() or words in str(ln.id)]
        batches = [b for b in batches if words in (b.label or "").lower() or words in str(b.id)]
    lines.sort(key=lambda ln: (run.amount(ln) != e.amount, -ln.batch_id, ln.name or ""))
    batches.sort(key=lambda b: (b.file_total is None or _q(b.file_total, b.currency) != e.amount, -b.id))
    out_lines = []
    for ln in lines[:50]:
        b = run.batches[ln.batch_id]
        out_lines.append({**_line_brief(ln), "batch_label": b.label, "pay_date": b.pay_date.isoformat() if b.pay_date
                          else None, "same_amount": run.amount(ln) == e.amount})
    return {"lines": out_lines,
            "batches": [{**_batch_brief(b), "same_amount": b.file_total is not None
                         and _q(b.file_total, b.currency) == e.amount} for b in batches[:20]]}


# ─────────────────────────────────────────────────────────────── by hand (pay HR), each audited

def _entry_log(db, action: str, hr: Employee, e: BankStatementEntry, details: dict, request=None) -> None:
    _log(db, action, hr.id, {"entry_id": e.id, "statement_id": e.statement_id, "amount": float(e.amount),
                             "direction": e.direction, "value_date": e.value_date.isoformat(), **details},
         request, rtype="bank_statement_entry", rid=e.id)


def match(db: Session, hr: Employee, e: BankStatementEntry, line_id: int | None = None, batch_id: int | None = None,
          note: str | None = None, request=None) -> BankStatementEntry:
    if (line_id is None) == (batch_id is None):
        raise _err("line_id", "Pick one payment line or one batch")
    if e.match_kind not in ("none", "ignored"):
        raise HTTPException(409, "This entry is already matched: unmatch it first")
    text = _note(note, need=False)
    run = _Run(db, e.entity_id, e.currency or "INR", by=hr.id)
    if e.direction == "credit":                               # a credit is matched as a line's return
        if batch_id is not None:
            raise _err("batch_id", "A credit comes back for one payment line")
        ln = run.lines.get(int(line_id))
        if ln is None:
            raise HTTPException(404, "Payment line not found")
        if ln.status != "paid" or ln.id in run.returned:
            raise HTTPException(409, f"{ln.name}: only a paid line not already returned can come back")
        if run.amount(ln) != e.amount:
            raise HTTPException(409, f"The amounts differ: {ln.name} was paid {ln.amount:,.2f}")
        e.match_kind, e.payout_line_id, e.batch_id, e.match_rule = "return", ln.id, ln.batch_id, "hand"
        e.matched_by, e.matched_at = hr.id, datetime.utcnow()
    elif line_id is not None:
        ln = run.lines.get(int(line_id))
        if ln is None:
            raise HTTPException(404, "Payment line not found")
        if not run.open_line(ln):
            raise HTTPException(409, f"{ln.name}: this line is {ln.status}, or another entry already shows its debit")
        if run.amount(ln) != e.amount:
            raise HTTPException(409, f"The amounts differ: {ln.name}'s line is {ln.amount:,.2f}")
        run.take(e, ln, "hand")
    else:
        b = run.batches.get(int(batch_id))
        if b is None:
            raise HTTPException(404, "Payment batch not found (a bank-file batch whose file was made)")
        if b.status not in OPEN_BATCH or b.id in run.debited:
            raise HTTPException(409, f"Batch #{b.id} is {b.status}, or another entry already shows its debit")
        run.take(e, b, "hand")
    e.note = text
    db.commit()
    run.after(request, e.statement_id)
    _entry_log(db, "bank_entry_matched", hr, e, {"kind": e.match_kind, "line_id": e.payout_line_id,
                                                 "batch_id": e.batch_id, "changes": e.changes or [], "note": text},
               request)
    return e


def unmatch(db: Session, hr: Employee, e: BankStatementEntry, note: str | None, request=None) -> BankStatementEntry:
    """Back to unmatched (the rules leave it alone after this); a line this entry marked paid waits again."""
    text = _note(note)
    if e.match_kind == "none":
        raise HTTPException(409, "This entry is not matched")
    if "returned" in (e.changes or []):
        raise HTTPException(409, "A confirmed return stays: its line was reversed to be paid again")
    was = {"kind": e.match_kind, "line_id": e.payout_line_id, "batch_id": e.batch_id, "rule": e.match_rule}
    reverted = False
    if "paid" in (e.changes or []) and e.payout_line_id:
        ln = db.get(PayoutLine, e.payout_line_id)
        if ln is not None:
            reverted = payouts.statement_unpaid(db, ln, e.reference, e.value_date)
    e.match_kind, e.payout_line_id, e.batch_id, e.changes = "none", None, None, None
    e.match_rule, e.matched_by, e.matched_at, e.note = "unmatched", None, None, text
    db.commit()
    _entry_log(db, "bank_entry_unmatched", hr, e, {"was": was, "line_unpaid": reverted, "note": text}, request)
    return e


def ignore(db: Session, hr: Employee, e: BankStatementEntry, note: str | None, request=None) -> BankStatementEntry:
    """Not payroll (or not a return): set aside with a note."""
    text = _note(note)
    if e.match_kind not in ("none", "return") or "returned" in (e.changes or []):
        raise HTTPException(409, "Unmatch this entry first")
    was = e.match_kind
    e.match_kind, e.payout_line_id, e.batch_id, e.changes = "ignored", None, None, None
    e.match_rule, e.matched_by, e.matched_at, e.note = "hand", hr.id, datetime.utcnow(), text
    db.commit()
    _entry_log(db, "bank_entry_ignored", hr, e, {"was": was, "note": text}, request)
    return e


def confirm_return(db: Session, hr: Employee, e: BankStatementEntry, note: str | None,
                   request=None) -> BankStatementEntry:
    """A person checked a possible return: the line is reversed (paid again in a new batch)."""
    text = _note(note)
    if e.match_kind != "return" or not e.payout_line_id or "returned" in (e.changes or []):
        raise HTTPException(409, "Only a possible return not confirmed yet")
    ln = db.get(PayoutLine, e.payout_line_id)
    if ln is None:
        raise HTTPException(404, "Payment line not found")
    payouts.statement_return(db, hr, ln, f"Returned by the bank on {e.value_date:%d %b %Y}: {text}", request)
    e.changes, e.matched_by, e.matched_at, e.note = ["returned"], hr.id, datetime.utcnow(), text
    db.commit()
    _entry_log(db, "bank_entry_return_confirmed", hr, e, {"line_id": ln.id, "batch_id": ln.batch_id, "note": text},
               request)
    return e


def rematch(db: Session, hr: Employee, entity_id: int | None, request=None) -> dict:
    ent_id, ent = company(db, entity_id)
    rows = (_visible(db, db.query(BankStatementEntry), BankStatementEntry.entity_id)
            .filter(_same(BankStatementEntry.entity_id, ent_id), BankStatementEntry.match_kind == "none",
                    or_(BankStatementEntry.match_rule.is_(None), BankStatementEntry.match_rule != "unmatched"))
            .order_by(BankStatementEntry.value_date, BankStatementEntry.id).all())
    run = _Run(db, ent_id, _currency(ent))
    counts = run.run(rows)
    db.commit()
    run.after(request)
    _log(db, "bank_statement_rematched", hr.id, {"entity_id": ent_id, "checked": len(rows), **counts}, request)
    return {"checked": len(rows), **counts}


# ─────────────────────────────────────────────────────────────── the column map

def _maps(db: Session) -> dict:
    row = db.get(AppSetting, KEY)
    try:
        return json.loads(row.value) if row and row.value else {}
    except ValueError:
        return {}


def columns_of(db: Session, ent_id: int | None) -> dict:
    return dict(_maps(db).get(str(ent_id or 0)) or {})


def save_columns(db: Session, hr: Employee, entity_id: int | None, columns: dict | None, request=None) -> dict:
    ent_id, _ = company(db, entity_id)
    clean = {k: " ".join(str(v).split())[:80] for k, v in (columns or {}).items()
             if k in parsers.FIELDS and str(v or "").strip()}
    if clean and not ((clean.get("date") or clean.get("value_date"))
                      and ((clean.get("debit") and clean.get("credit")) or clean.get("amount"))):
        raise _err("columns", "The date column, and either the debit and credit columns or one amount column")
    every = _maps(db)
    if clean:
        every[str(ent_id or 0)] = clean
    else:
        every.pop(str(ent_id or 0), None)
    row = db.get(AppSetting, KEY)
    if row is None:
        db.add(AppSetting(key=KEY, value=json.dumps(every)))
    else:
        row.value = json.dumps(every)
    db.commit()
    _log(db, "bank_statement_columns_saved", hr.id, {"entity_id": ent_id, "columns": clean}, request)
    return {"entity_id": ent_id, "columns": clean, "fields": list(parsers.FIELDS)}
