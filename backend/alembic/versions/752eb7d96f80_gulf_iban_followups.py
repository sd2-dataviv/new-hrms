"""Gulf IBAN follow-ups of the §70-§73 merge: the plain debit_iban copy out of the gulf_bank_files setting, the Gulf
payment-line fingerprints keyed as India's (§66 phase 6) (2026-12-25)

Revision ID: 752eb7d96f80
Revises: e4d9a8d35f23
"""
import hashlib
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '752eb7d96f80'
down_revision: Union[str, None] = 'e4d9a8d35f23'   # after §76 (merge into main)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

KEY = "gulf_bank_files"


def _key(iban, code, person_id):          # as app.services.payouts.gulf_account_key
    return f"{iban.strip().upper()}|{(code or '').strip().upper()}|{(person_id or '').strip()}"


def _plain(iban, code, person_id):
    return hashlib.sha256(_key(iban, code, person_id).encode()).hexdigest()


def _keyed(iban, code, person_id):
    from app.core.fieldcrypt import lookup_hash
    return lookup_hash(_key(iban, code, person_id))


def _rehash(conn, old, new) -> None:
    """The Gulf lines' fingerprints from the `old` scheme to the `new` one, from the person's IBAN and WPS ID and the
    line's bank code; a line that matches neither keeps its own (the account changed since)."""
    from app.core.fieldcrypt import open_str
    rows = conn.execute(sa.text(
        "SELECT l.id, l.account_hash, l.bank_code, s.iban, s.wps_person_id FROM payout_lines l "
        "JOIN payout_batches b ON b.id = l.batch_id LEFT JOIN employee_statutory s ON s.employee_id = l.employee_id "
        "WHERE l.account_hash IS NOT NULL AND l.payee_id IS NULL AND COALESCE(b.currency, 'INR') <> 'INR'")).fetchall()
    for rid, h, code, iban, pid in rows:
        iban, pid = (open_str(iban) or "").replace(" ", "").upper(), open_str(pid)
        if iban and old(iban, code, pid) == h:
            conn.execute(sa.text("UPDATE payout_lines SET account_hash = :h WHERE id = :i"),
                         {"h": new(iban, code, pid), "i": rid})


def _drop_plain_iban(conn) -> None:
    """§73 moved each paying IBAN into company_bank_accounts (sealed by §72) but left the plain copy in the setting.
    A company whose account has no IBAN gets the copy (sealed) first."""
    from app.core.fieldcrypt import seal_str
    row = conn.execute(sa.text("SELECT value FROM app_settings WHERE key = :k"), {"k": KEY}).first()
    try:
        saved = json.loads(row[0]) if row and row[0] else {}
    except ValueError:
        return
    if not isinstance(saved, dict):
        return
    changed = False
    for ent_id, s in saved.items():
        if not isinstance(s, dict) or "debit_iban" not in s:
            continue
        iban, changed = "".join(str(s.pop("debit_iban") or "").split()).upper(), True
        acct = conn.execute(sa.text("SELECT id, account_number FROM company_bank_accounts WHERE entity_id = :e"),
                            {"e": int(ent_id)}).first() if iban and str(ent_id).isdigit() else None
        if acct is not None and not acct[1]:
            conn.execute(sa.text("UPDATE company_bank_accounts SET account_number = :a WHERE id = :i"),
                         {"a": seal_str(iban), "i": acct[0]})
    if changed:
        conn.execute(sa.text("UPDATE app_settings SET value = :v WHERE key = :k"), {"v": json.dumps(saved), "k": KEY})


def upgrade() -> None:
    conn = op.get_bind()
    _drop_plain_iban(conn)
    _rehash(conn, _plain, _keyed)


def downgrade() -> None:
    # the plain copy is not put back: nothing from c4e6a8b0d2f4 on reads it
    _rehash(op.get_bind(), _keyed, _plain)
