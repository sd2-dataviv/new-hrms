# 0016. Internal applicants: an employee applies through the normal pipeline

- **Status:** Accepted
- **Date:** 2026-12-26
- **Deciders:** HRMS owner (§66 phase 11); architecture review

## Context
The client's Recruitment SOP lets employees apply for open jobs. new-hrms lists open jobs to employees under Jobs &
Referrals, but an employee could only refer someone else (`referrals.refer` refuses a self-referral). Hiring data is
kept apart from employee data on purpose: recruit tables have no `employee_id` column, because `org_scope` would
then filter them as employee records, and an applicant's record is kept and deleted under hiring retention rules.

## Options considered
1. **A separate internal-move request** (like a job change) outside the hiring pipeline — simple, but the job's
   recruiter, interviews, scorecards and offer would not see the internal applicant beside the others.
2. **The employee becomes an applicant** of the job with channel `internal`, linked back by a column with another
   name — one pipeline, one set of interviews and offers.

## Decision
Option 2. `applicants.internal_employee_id` (not `employee_id`) names the employee; the application's source is
`internal`. An active employee who is not on notice applies from Jobs & Referrals with a note and an optional resume;
one application per job (409 `already_applied`); someone leaving gets 409 `on_notice`. The applicant record is reused
for their next internal application. The recruiter is told; the employee's manager only when Hiring Settings say
"Tell an Internal Applicant's Manager" (off by default: the employee decides when their manager hears). HR sees
"Internal Applicant" with their current job and manager. Selection uses the existing paths for an employee (a job
change, or `mark_ready_without_preboarding` when an offer is accepted). The employee follows their applications in
stage words and can withdraw before a decision.

## Consequences
- Positive: internal and outside applicants are compared in one place; nothing new for interviewers.
- Negative / trade-offs accepted: an internal applicant's record follows hiring retention, not employee retention;
  the manager may hear only at the interview stage.
- Follow-up actions: the client confirms whether the manager must be told on application (the setting).

## References
- `backend/app/services/internal_applications.py`, `backend/app/routers/recruit_channels.py`,
  `backend/app/models/recruit.py` (`Applicant.internal_employee_id`), `docs/requirements/sop-leftovers-p11.md` (R2)
