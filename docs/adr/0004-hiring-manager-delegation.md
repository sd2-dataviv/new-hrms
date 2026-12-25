# 0004. Let approval delegation cover the hiring manager's hiring duties

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** HRMS owner (plan OK, 2026-12-25); architecture review (claude-framework `architecture-reviewer`)

## Context
Phase 4 gives the vacancy's hiring manager real decisions: approve the advert, return the shortlist within N working
days. The requirement's edge case says that when the manager is on leave the reminder goes to their delegate
(`backend/app/services/workflow.py`). Delegation (`ApprovalDelegation`, Phase 10 C) so far covered team approvals
(leave, overtime, corrections, expenses): a manager names a stand-in for dates.

## Options considered
1. **A separate hiring delegate per vacancy** — a new field and screen; HR must keep it current.
2. **HR decides when the manager is away** — HR can already move applicants, but the decision is then not the
   department's, and nobody is reminded.
3. **Reuse approval delegation** — the person standing in for the manager today acts on the manager's vacancies.

## Decision
Option 3, scoped: `recruit_applicants.acting_manager_ids(user)` = the person plus the managers they stand in for
today (`workflow.delegators_for`). A delegate sees and acts only on vacancies whose hiring manager is one of those
managers, only on the delegation's dates; a delegate without the Hiring pages works from My Hiring Tasks
(`/my-hiring`) and the panel's own interview routes. Every decision records who acted and for whom (`details.for`
in the audit log).

## Consequences
- Positive: no new setting; the manager's existing stand-in also covers hiring; reminders reach someone present.
- Negative / trade-offs accepted: a delegate sees the applicants of the manager's vacancies (resumes, answers, the
  pay they expect) for the delegation's dates; managers should know this when they name a stand-in.
- Follow-up actions: mention it on the delegation screen if the client asks; the delegation's company scope follows
  the manager's vacancies, not a company filter of its own.

## References
- `docs/plans/2026-12-25-p4-recruitment-manager-panel.md`
- `backend/app/services/recruit_applicants.py` `acting_manager_ids`, `backend/app/services/recruit_shortlist.py`
