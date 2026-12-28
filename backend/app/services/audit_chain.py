"""
§78 H (ADR 0019): the audit log's row hash chain. Each row is chained when written (models/audit_log.py); here it is
checked, kept whole across retention's trim, checked each night and shown on Security Controls.

    verify_chain(db, after_id, prev)   OK, or the first bad row: changed, missing, fork or unchained
    head(db)                           the newest chained row: id, time, hash
    record_trim(db, before, keep)      before retention removes old rows: the anchor that keeps the chain whole
    check(db, full=False)              verify since the last check (or every row); kept for the page and the mail
    status(db)                         the chain card: head, start, last check, trims
"""
from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.audit_log import GENESIS, AuditChainAnchor, AuditLog, chain_hash

CHECK_KEY = "audit_chain_check"
REASONS = {"changed": "The row was changed after it was written",
           "missing": "A row before it is missing, or was changed",
           "fork": "Two rows follow the same row",
           "unchained": "Written without the chain (the chain lock was busy, or a direct insert)"}
_COLS = (AuditLog.id, AuditLog.prev_hash, AuditLog.row_hash, AuditLog.timestamp, AuditLog.performed_by,
         AuditLog.system_user_id, AuditLog.action, AuditLog.details, AuditLog.ip_address, AuditLog.user_agent,
         AuditLog.status, AuditLog.resource_type, AuditLog.resource_id)


def _iso(d) -> str | None:
    return d.isoformat() + "Z" if d else None


def _rows(db: Session, model):
    return db.query(model).execution_options(skip_scope=True)


def _accepted(db: Session) -> set[tuple[int, str]]:
    """The links retention's trims broke on purpose: (kept row id, the hash of the row before it that went)."""
    return {(int(i), str(p)) for (links,) in _rows(db, AuditChainAnchor).with_entities(AuditChainAnchor.links)
            for i, p in (links or [])}


def _bad(r, reason: str) -> dict:
    return {"id": r.id, "at": _iso(r.timestamp), "action": r.action, "reason": reason, "text": REASONS[reason]}


def _pos(r) -> dict | None:
    return {"id": r.id, "hash": r.row_hash, "at": _iso(r.timestamp)} if r is not None else None


def verify_chain(db: Session, after_id: int | None = None, prev: str | None = None, known=frozenset(),
                 mark: int | None = None) -> dict:
    """Walk the chained rows in order: each row's own hash, and each prev_hash equal to the hash of the chained row
    before it (or a link a trim recorded). Rows before the chain began stay unchained: the daily seals cover them.
    `after_id` and `prev`: start after a row already checked, whose hash is `prev`. `known`: unchained rows already
    reported (passed over). `marked`: the last good row at or before row `mark` (None: the last good row)."""
    accepted = _accepted(db)
    expected = prev if after_id is not None else None
    started, last_prev, checked, first, good, marked = after_id is not None, None, 0, None, None, None

    def out(ok, bad=None):
        return {"ok": ok, "checked": checked, "from_id": first, "bad": bad, "last": _pos(good), "marked": _pos(marked)}
    q = _rows(db, AuditLog).with_entities(*_COLS)
    if after_id is not None:
        q = q.filter(AuditLog.id > after_id)
    for r in q.order_by(AuditLog.id).yield_per(2000):
        if r.row_hash is None or r.prev_hash is None:
            if started and r.id not in known:
                return out(False, _bad(r, "unchained"))
            continue
        first = first or r.id
        if chain_hash(r.prev_hash, r) != r.row_hash:
            return out(False, _bad(r, "changed"))
        linked = r.prev_hash == (expected if expected is not None else GENESIS)
        if not linked and (r.id, r.prev_hash) not in accepted:
            fork = expected is not None and r.prev_hash == last_prev
            return out(False, _bad(r, "fork" if fork else "missing"))
        expected, last_prev, started = r.row_hash, r.prev_hash, True
        checked, good = checked + 1, r
        if mark is None or r.id <= mark:
            marked = r
    return out(True)


def head(db: Session) -> dict | None:
    r = (_rows(db, AuditLog).with_entities(AuditLog.id, AuditLog.row_hash, AuditLog.timestamp)
         .filter(AuditLog.row_hash.isnot(None)).order_by(AuditLog.id.desc()).first())
    return {"id": r.id, "hash": r.row_hash, "at": _iso(r.timestamp)} if r else None


def record_trim(db: Session, before: datetime, keep_resource_ids) -> AuditChainAnchor | None:
    """Before retention removes the audit rows older than `before` (rows about held people stay: the same rule as
    hrms_audit_trim): the chained rows that stay although the chained row before them goes. No commit."""
    from sqlalchemy import func, or_
    keep = {str(k) for k in keep_resource_ids or []}

    def goes(r) -> bool:
        return r.timestamp is not None and r.timestamp < before and not (
            r.resource_type == "employee" and r.resource_id in keep)
    cond = [AuditLog.timestamp < before]
    if keep:
        cond.append(or_(AuditLog.resource_type.is_(None), AuditLog.resource_type != "employee",
                        AuditLog.resource_id.is_(None), ~AuditLog.resource_id.in_(keep)))
    n = _rows(db, AuditLog).with_entities(func.count(AuditLog.id)).filter(*cond).scalar() or 0
    if not n:
        return None
    lo, hi = (_rows(db, AuditLog).with_entities(func.min(AuditLog.id), func.max(AuditLog.id))
              .filter(*cond, AuditLog.row_hash.isnot(None)).one())
    links, prev_goes = [], False
    q = (_rows(db, AuditLog).with_entities(AuditLog.id, AuditLog.prev_hash, AuditLog.timestamp, AuditLog.resource_type,
                                           AuditLog.resource_id)
         .filter(AuditLog.id >= (lo or 0), AuditLog.row_hash.isnot(None)).order_by(AuditLog.id))
    for r in (q.yield_per(2000) if lo is not None else ()):         # none when only rows from before the chain go
        now_goes = goes(r)
        if prev_goes and not now_goes:
            links.append([r.id, r.prev_hash])
        prev_goes = now_goes
        if r.id > hi and not now_goes:
            break
    anchor = AuditChainAnchor(trimmed_before=before, rows=n, links=links)
    db.add(anchor)
    return anchor


def last_check(db: Session) -> dict | None:
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, CHECK_KEY)
    try:
        return json.loads(row.value) if row and row.value else None
    except ValueError:
        return None


def _sealed_upto(db: Session) -> int:
    """The last row the daily seals cover (0 before the first seal)."""
    from sqlalchemy import func

    from app.models.security_controls import AuditDigest
    return _rows(db, AuditDigest).with_entities(func.max(AuditDigest.last_id)).scalar() or 0


def check(db: Session, full: bool = False) -> dict:
    """Verify since the last check (every row when `full`, or before any check) to the newest row and keep the
    result. The next check starts after the last good row its day's seal covers, so each row is checked again once
    sealed; a changed, missing or forked row is found again next time; an unchained row is reported once, then
    listed and passed over."""
    from app.models.app_setting import AppSetting
    saved = last_check(db) or {}
    known = list(saved.get("unchained") or [])
    pos = None if full else saved.get("position")
    r = verify_chain(db, pos["id"] if pos else None, pos["hash"] if pos else None, set(known), _sealed_upto(db))
    if r["bad"] and r["bad"]["reason"] == "unchained":
        known = (known + [r["bad"]["id"]])[-50:]
    out = {"ok": r["ok"], "checked": r["checked"], "bad": r["bad"], "full": pos is None,
           "checked_at": _iso(datetime.utcnow()), "position": r["marked"] or pos, "head": head(db),
           "unchained": known}
    try:
        row = db.get(AppSetting, CHECK_KEY)
        if row is None:
            db.add(AppSetting(key=CHECK_KEY, value=json.dumps(out)))
        else:
            row.value = json.dumps(out)
        db.commit()
    except Exception:  # noqa: BLE001  (keeping the result never breaks the check)
        db.rollback()
    return out


def status(db: Session) -> dict:
    """The chain card: its head, where it began, the last check, the trims recorded."""
    start = (_rows(db, AuditLog).with_entities(AuditLog.id, AuditLog.timestamp)
             .filter(AuditLog.prev_hash == GENESIS).first())
    trims = _rows(db, AuditChainAnchor).order_by(AuditChainAnchor.id.desc()).all()
    return {"head": head(db), "started": {"id": start.id, "at": _iso(start.timestamp)} if start else None,
            "last_check": last_check(db),
            "trims": [{"before": _iso(a.trimmed_before), "rows": a.rows, "at": _iso(a.created_at)} for a in trims[:5]],
            "trim_count": len(trims)}
