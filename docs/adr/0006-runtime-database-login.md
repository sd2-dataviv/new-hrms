# 0006. The running app uses its own database login, which can't change the audit log

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** HRMS owner (§66 phase 6 decision 3)

## Context
The app connected as `hr_user`, the database superuser (production and test stacks), or as `hrms_app`, the owner of
every table (5185, cloud clients). Either can change or delete audit rows; the daily digest chain (roadmap 35 B)
only shows a change later, and whoever can change `audit_logs` can rewrite `audit_digests` too.

## Options considered
1. **A trigger only** — stops mistakes; the owner or a superuser can switch it off.
2. **A runtime login that owns nothing** — `hrms_runtime`: SELECT / INSERT / UPDATE / DELETE on the tables, only
   SELECT / INSERT on `audit_logs` and `audit_digests`; old audit rows only through a SECURITY DEFINER function with
   a 7-year floor; the owner keeps the migrations.

## Decision
Option 2 plus the trigger as a second guard. `python -m app.db_roles setup` (as the owner, at the backend's start)
makes the login and its rights; `python -m app.db_roles exec -- CMD` starts uvicorn and the scheduler with it,
leaving the owner's password out of their environment. `RUNTIME_DB_PASSWORD` empty = as before (System health warns).
Where the owner can't make logins, `deploy/db/runtime-role.sh` makes it once as the superuser.

## Consequences
- Positive: SQL injection or a code mistake can't change or delete audit rows; the database says so, not the app.
- Negative / trade-offs accepted: two logins to keep; a restore with `--no-acl` needs the backend's start (it grants
  again); someone with shell access to the backend container or the server can still read the owner's password.
- Follow-up actions: the control plane's client template could set `RUNTIME_DB_PASSWORD` for new cloud clients.

## References
- `backend/app/db_roles.py`, the migration `c4e6a8b0d2f4`, `docs/RUNBOOK.md` §11a
