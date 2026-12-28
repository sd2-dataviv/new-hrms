# 0018. Per-case access: a restriction narrows HR to named people, never widens it

- **Status:** Accepted
- **Date:** 2026-12-28
- **Deciders:** HRMS owner (§78, phase 12); architecture review

## Context
Discipline cases, grievances and confidential exits are seen by every HR person whose scope covers the employee
(`org_scope`, the "relations" area, the grievance committee). The client's platform requirements ask for per-case
scope: a sensitive case (for example one about an HR colleague's relative) should be open only to the people
handling it.

## Options considered
1. **A new HR area per sensitive kind** — coarse; it still opens every case of that kind to the same people.
2. **A per-case list of named HR people** kept beside the case, checked by one shared service from every place the
   case is read or announced.
3. **Row-level security in the database** — strong, but the cases are also read by background jobs without a user,
   and discipline queries already opt out of the scope filter.

## Decision
Option 2. `case_restrictions` holds, per case (discipline, grievance, exit), the named HR people and the reason.
`services/case_access.py` is the single check used by the case's own access rule, its lists, exports, files,
Inbox, calendar, notifications, approvers, the person's case history, the audit views and the evidence pack; an
exit's letters and F&F follow their exit (`exit_extras.hidden_letters` / `hidden_settlements`). A
restriction only removes HR people: the parties by role (subject, inquiry officer, appeal authority, raiser, the
person leaving) keep their access. The list must name the person restricting and at least one HR Head; only a named
person changes it; every change is audited. When no named person is active any more, HR Heads covering the person
see the case again, so it is never orphaned.

## Consequences
- Positive: one rule, one place to check; nothing changes for cases nobody restricts.
- Negative / trade-offs accepted: every new reader of these cases must call the shared check (a code review rule);
  audit rows about a restricted case are listed but their details hidden from others.
- Follow-up actions: add new sensitive case kinds (an investigation or whistleblower record, if one is built) to the
  same service.

## References
- `backend/app/services/case_access.py`, `backend/app/models/case_access.py`, `docs/requirements/sop-leftovers-p12.md` (C)
