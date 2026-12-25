"""
Roadmap 48 A2: is the encryption key the one this database was sealed with?

  run(db)      at the start of every process: looks at the key ids of the sealed values and a kept check value;
               a wrong key stops new sealed writes, alerts HR / IT once a day and shows on System health
  rotate(db)   after a new FILES_KEY (the old one in FILES_KEY_OLD): every value and file sealed again
  accept(db)   the old key is lost for good: keep the current one (the old values stay unreadable)

    python -m app.services.key_check [rotate | accept]

status: ok / old_key_missing (some older values can't be read) / wrong_key (nothing sealed can be read; writes stop)
/ secret_key (SECRET_KEY changed: saved passwords and API keys can't be read) / unknown (not checked)
"""
from __future__ import annotations

import json
import logging
import re

from sqlalchemy import String, Text, inspect, text

from app.core import fieldcrypt
from app.services import secretbox

log = logging.getLogger(__name__)
KEY, KEY_ALERT = "security.key_check", "security.key_alert"
CHECK = "hrms-key-check"
MESSAGES = {
    "wrong_key": "Protected details (bank accounts, ID numbers, signed files) can't be opened: FILES_KEY is not the key "
                 "this database was saved with. Put the right FILES_KEY back in the server's .env and restart. Until "
                 "then, new protected details are not saved.",
    "old_key_missing": "Some older protected details can't be opened: the key they were saved with is missing. Add it "
                       "to FILES_KEY_OLD in the server's .env and restart.",
    "secret_key": "Saved passwords and API keys (messaging, cameras, payouts, 2-step) can't be opened: SECRET_KEY was "
                  "changed. Put the old SECRET_KEY back in the server's .env and restart.",
}
_state = {"status": "unknown", "unreadable": 0, "tables": []}


def state() -> dict:
    """The last check in this process, with the text for HR / IT (never a key)."""
    return {**_state, "message": MESSAGES.get(_state["status"])}


def _sealed_columns(json_type: bool):
    from app.core.database import Base
    kind = fieldcrypt.SealedJSON if json_type else fieldcrypt.SealedString
    for t in Base.metadata.tables.values():
        for c in t.columns:
            if isinstance(c.type, kind):
                yield t, c


def _kid_counts(db) -> dict[str, dict[str, int]]:
    """{key id: {table: sealed values}}, read from the stored text without opening anything."""
    out: dict[str, dict[str, int]] = {}
    have = set(inspect(db.connection()).get_table_names())
    for is_json in (False, True):
        for t, c in _sealed_columns(is_json):
            if t.name not in have:
                continue
            col = f'CAST("{c.name}" AS TEXT)'
            like = '%"_enc"%' if is_json else fieldcrypt.PREFIX + "%"
            rows = db.execute(text(f'SELECT substr({col}, 1, 40), count(*) FROM "{t.name}" WHERE {col} LIKE :p '
                                   "GROUP BY 1"), {"p": like})
            for head, n in rows:
                m = re.search(r'"_enc"\s*:\s*"([0-9a-f]{6}):' if is_json else r"^enc1:([0-9a-f]{6}):", head or "")
                if m:
                    by = out.setdefault(m.group(1), {})
                    by[t.name] = by.get(t.name, 0) + n
    return out


def plain_counts(db) -> dict[str, int]:
    """{table.column: values not sealed} for the sealed text columns (§66 phase 6: should be none)."""
    out: dict[str, int] = {}
    have = set(inspect(db.connection()).get_table_names())
    for t, c in _sealed_columns(False):
        if t.name in have:
            n = db.execute(text(f'SELECT count(*) FROM "{t.name}" WHERE "{c.name}" IS NOT NULL AND "{c.name}" <> \'\' '
                                f'AND "{c.name}" NOT LIKE :p'), {"p": fieldcrypt.PREFIX + "%"}).scalar()
            if n:
                out[f"{t.name}.{c.name}"] = int(n)
    return out


def _secretbox_readable(db) -> bool:
    """With no check value yet: can one of the saved passwords / keys be opened? (none saved: yes)"""
    from app.core.database import Base
    have = set(inspect(db.connection()).get_table_names())
    seen = False
    for t in Base.metadata.tables.values():
        for c in t.columns:
            if t.name not in have or not isinstance(c.type, (String, Text)) or isinstance(c.type, fieldcrypt.SealedString):
                continue
            if not (c.name.endswith(("_sealed", "_enc")) or c.name == "mfa_secret"):
                continue
            for (v,) in db.execute(text(f'SELECT "{c.name}" FROM "{t.name}" WHERE "{c.name}" LIKE :p LIMIT 3'),
                                   {"p": "gAAAA%"}):
                seen = True
                if secretbox.open_(v) is not None:
                    return True
    return not seen


def _row(db):
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, KEY)
    try:
        return row, json.loads(row.value) if row and row.value else {}
    except ValueError:
        return row, {}


def _keep(db, row) -> None:
    from app.models.app_setting import AppSetting
    value = json.dumps({"field": fieldcrypt.seal_str(CHECK), "box": secretbox.seal(CHECK)})
    if row is None:
        db.add(AppSetting(key=KEY, value=value))
    else:
        row.value = value
    db.commit()


def check(db) -> dict:
    """Looks, and keeps the check value when all is well. Sets this process's state; no alert."""
    keys = [fieldcrypt.kid(k) for k in fieldcrypt.base_keys()]
    counts = _kid_counts(db)
    row, kept = _row(db)
    kept_kid = (kept.get("field") or "").split(":")[1:2]
    for k in kept_kid:
        counts.setdefault(k, {})
    lost = {k: by for k, by in counts.items() if k not in keys}
    status = "ok"
    if lost:
        status = "old_key_missing" if keys[0] in counts else "wrong_key"
    elif (secretbox.open_(kept["box"]) is None) if kept.get("box") else not _secretbox_readable(db):
        status = "secret_key"
    _state.update(status=status, unreadable=sum(n for by in lost.values() for n in by.values()),
                  tables=sorted({t for by in lost.values() for t in by}))
    fieldcrypt.block_writes(status == "wrong_key")
    if status == "ok" and not kept:
        try:
            _keep(db, row)
        except Exception:  # noqa: BLE001  (another worker kept it first)
            db.rollback()
    return state()


def run() -> dict:
    """At the start of a process. Never raises: a failed check must not stop the app."""
    from app.services import monitoring
    try:
        db = monitoring._open()
        try:
            out = check(db)
            if out["status"] != "ok":
                log.critical("ENCRYPTION KEY: %s (%s values in %s)", out["message"], out["unreadable"],
                             ", ".join(out["tables"]) or "-")
                _alert(db, out)
            return out
        finally:
            db.close()
    except Exception as e:  # noqa: BLE001
        log.warning("Encryption key check failed: %s", type(e).__name__)
        return state()


def _alert(db, out: dict) -> None:
    from app.services import monitoring
    today = monitoring._now().date().isoformat()
    row, data = monitoring._load(db, KEY_ALERT, lock=True)
    if data.get("date") == today and data.get("status") == out["status"]:
        db.rollback()
        return
    monitoring._save(db, row, KEY_ALERT, {"date": today, "status": out["status"]})
    db.commit()
    monitoring.alert(db, "The server's encryption key is wrong", out["message"])


def rotate(db) -> dict:
    """Every sealed value and stored file sealed again with the current key; FILES_KEY_OLD can go afterwards."""
    from app.services import filestore
    if check(db)["status"] in ("wrong_key", "old_key_missing"):
        raise RuntimeError(_message())
    current, done = fieldcrypt.kid(fieldcrypt.base_keys()[0]), 0
    for is_json in (False, True):
        for t, c in _sealed_columns(is_json):
            pk = list(t.primary_key.columns)[0]
            for i, v in db.query(pk, c).filter(c.isnot(None)).all():      # opened by the column type
                done += db.execute(t.update().where(pk == i).values({c.name: v})).rowcount
    hashes = rehash_accounts(db)
    row, _ = _row(db)
    _keep(db, row)
    files = filestore.encrypt_existing(rotate=True)
    left = {k: by for k, by in _kid_counts(db).items() if k != current}
    return {"values": done, "hashes": hashes, "files": files, "left_on_an_old_key": left}


def rehash_accounts(db, old=None) -> int:
    """The keyed account hashes again with the current key. `old`: functions giving a hash as it may have been
    made before (default: every key the server has); a hash that matches none is an account changed since."""
    from app.core.fieldcrypt import base_keys
    from app.models.compliance import EmployeeStatutory
    from app.models.payee import Payee
    from app.models.payout import PayoutBatch, PayoutLine
    from app.services.gulf_bank_files import bank_code
    from app.services.payouts import _ghash, _hash, account_key, gulf_account_key
    old = old or [lambda v, k=k: fieldcrypt.lookup_hash(v, k) for k in base_keys()]

    def renewed(stored, account, ifsc):
        v = account_key(account, ifsc)
        if not stored or not v:
            return stored
        return _hash(account, ifsc) if any(f(v) == stored for f in old) else None

    def gulf_renewed(stored, s):
        parts = ((s.iban or "").replace(" ", "").upper(), bank_code(s, None), s.wps_person_id) if s else (None,) * 3
        v = gulf_account_key(*parts)
        return _ghash(*parts) if v and any(f(v) == stored for f in old) else None

    done = 0
    banks = {}
    for model in (EmployeeStatutory, Payee):
        for o in db.query(model).execution_options(skip_scope=True).filter(model.bank_hash.isnot(None)):
            new = renewed(o.bank_hash, o.bank_account, o.bank_ifsc)
            if new != o.bank_hash:
                o.bank_hash = new
                if new is None:
                    o.rzp_fund_account_id = None              # a new fund account at the next payout
                done += 1
    stats = {}
    for s in db.query(EmployeeStatutory).execution_options(skip_scope=True):
        banks[("e", s.employee_id)] = (s.bank_account, s.bank_ifsc)
        stats[s.employee_id] = s
    for p in db.query(Payee).execution_options(skip_scope=True):
        banks[("p", p.id)] = (p.bank_account, p.bank_ifsc)
    lines = (db.query(PayoutLine, PayoutBatch.currency).join(PayoutBatch, PayoutLine.batch_id == PayoutBatch.id)
             .execution_options(skip_scope=True).filter(PayoutLine.account_hash.isnot(None)))
    for ln, currency in lines:
        if not ln.payee_id and (currency or "INR") != "INR":           # a Gulf line, as payouts._account_changed
            new = gulf_renewed(ln.account_hash, stats.get(ln.employee_id))
        else:
            acct, ifsc = banks.get(("p", ln.payee_id) if ln.payee_id else ("e", ln.employee_id), (None, None))
            new = renewed(ln.account_hash, acct, ifsc)
        if new is not None and new != ln.account_hash:
            ln.account_hash = new                           # unmatched lines keep theirs: the account changed
            done += 1
    db.commit()
    return done


def accept(db) -> dict:
    """Keep the current keys although older values can't be read."""
    fieldcrypt.block_writes(False)
    row, _ = _row(db)
    _keep(db, row)
    return check(db)


def _message() -> str:
    return state()["message"] or "Not checked"


if __name__ == "__main__":
    import sys

    import app.models  # noqa: F401
    from app.core.database import SessionLocal
    with SessionLocal() as s:
        print({"rotate": rotate, "accept": accept}.get((sys.argv[1:] or [""])[0], check)(s))
