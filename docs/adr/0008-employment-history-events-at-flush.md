# 0008. Employment history as dated events caught at flush time

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** HRMS owner (§66 phase 8, plan `docs/plans/2026-12-25-p8-succession-workforce-reports.md`)

## Context
The client needs reports "as of" a past date and a staff movement report that balances. Only job changes kept a
history (`job_changes`, 9 job and pay fields); employment type, status and being on the rolls were overwritten in
place by a dozen writers (profile edit, exits, probation, internships, hire, import, SCIM, System Console). Some
changes have a real effective date of their own (a back-dated job change, the day after a last working day, a
confirmation day); others only have the day they were written.

## Options considered
1. **A history column per field, written by each writer** — every writer edited (and every new one must remember
   to), and the merge of phases built in parallel touches all of them.
2. **Daily snapshots of every employee** — simple to read, but a change between snapshots is dated wrong, a
   back-dated change cannot be placed, and the table grows with every day.
3. **Dated events caught at flush time** — one SQLAlchemy `before_flush` listener sees every change to the kept
   fields, whoever writes it, and writes one `employment_events` row per person and transaction; the state on a day
   is the events up to that day, folded.

## Decision
Option 3. The listener is installed from `main.py` (the API and the scheduler process both import it), with
`active_history` on the kept attributes so an unloaded value is still known. The effective date comes from a hint
(`employment_history.dated`, one line in `job_changes.apply`), else from rules: leaving = the day after the last day
(last working day, else the end of an ended internship, else today), hire and rejoining = the joining day,
confirmation = its day, anything written within 24 hours of a live hire = the joining day, else the day written in
the person's site's time zone. Within a transaction a person's changes make one event, and everything written in
the transaction that made the person is part of their hire. Events fold in the order written, so a back-dated change
wins from its date on; a correction (HR, audited) replaces an event and keeps its place; nothing deletes an event.
A daily check (02:30) records any difference between an employee row and the history as a `reconcile` event, so a
write that bypasses the ORM cannot leave the history wrong for more than a day. The migration rebuilt the history
before go-live from job changes, confirmations, exits and internships.

## Consequences
- Positive: no writer was edited; new writers are covered; reports for any past date and a movement report that
  balances by construction; corrections are kept and audited.
- Negative / trade-offs accepted: the listener runs on every flush (it returns at once when no kept field changed);
  history before go-live is rebuilt, not recorded (employment type changes before it are unknown; rehires done
  through Hiring before it lost their first stint); bulk SQL updates are only caught by the daily check.
- Follow-up actions: the Report Builder's person columns could read the history "as of" a date later (owner's
  decision 6: not now).

## References
- `backend/app/services/employment_history.py`, `backend/app/models/workforce.py`,
  `backend/app/services/workforce_reports.py`, `backend/alembic/versions/9f6c59c97811_succession_workforce_p8.py`
- `backend/tests/test_workforce_history.py`, `backend/tests/test_workforce_reports.py`,
  `backend/tests/test_pg_workforce_p8.py`
