# 0019. The audit hash chain is written with each row, under a short database lock

- **Status:** Accepted
- **Date:** 2026-12-28
- **Deciders:** HRMS owner (§78, phase 12); architecture review

## Context
Since §72 audit rows are append-only on PostgreSQL (a trigger; deletes only through the 7-year trim function) and a
digest of each day is sealed and mailed every night. The client's platform requirements ask for a row hash chain, so
that a changed or missing row is found at once, not only at the next day's seal. Several processes write audit rows
at the same time (two API workers, the scheduler; two API containers on some stacks), so the order must be decided in
the database.

## Options considered
1. **Chain on write**: each new row stores the previous row's hash and its own, under a PostgreSQL advisory lock.
2. **A background sealer** chaining rows into a separate table every minute — no change on the write path, but rows
   are unprotected for that minute and the table doubles.
3. **Keep the daily seal only** — no new work, but a change is found a day late.

## Decision
Option 1. `audit_logs.prev_hash` and `row_hash` are filled in a `before_insert` event, so every insert is covered.
On PostgreSQL the event takes `pg_try_advisory_xact_lock` in a short bounded retry, never a blocking wait (a caller
may hold a lock on the employee row the audit row points to, and a blocking wait could deadlock); if the lock is not
had in time the row is written unchained, never lost, and the verifier reports it. A partial unique index on
`prev_hash` makes a fork fail. The hash is SHA-256 over the previous hash and the row's content; the nightly seal
mail carries the chain head, so a rebuilt chain would not match copies kept outside. Rows written before this change
stay unchained and covered by the daily seals; the first chained row starts from 64 zeros. Retention's trim records
an anchor (append-only) so a trimmed start is not a break.

## Consequences
- Positive: a changed, missing or forked row is found by a verify run at any time; nothing changes for users.
- Negative / trade-offs accepted: audit writes queue on one lock for a few milliseconds; a row written while the
  lock is busy for about 2 seconds is unchained (reported, not lost).
- Follow-up actions: keep the seal mails outside the system (the chain head is in them).

## References
- `backend/app/models/audit_log.py` (the event), `backend/app/services/audit_chain.py` (verify, trim anchors,
  nightly check), `backend/app/services/controls.py`, `docs/requirements/sop-leftovers-p12.md` (H)
