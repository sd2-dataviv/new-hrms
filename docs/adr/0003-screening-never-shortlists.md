# 0003. Let automatic screening mark applicants Screened; a person shortlists

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** HRMS owner (plan OK and Q3, 2026-12-25); architecture review (claude-framework `architecture-reviewer`)

## Context
Since roadmap 29 D, an applicant whose answers pass the automatic screening (knock-outs, required answers, pay and
notice inside the band) moved straight to `shortlisted`, and Meera offered interview times in the same chat
(`careers.screen`, `meera.finish`). The client's Recruitment SOP and its requirement REC-05 / criterion 12 say no
applicant becomes "Shortlisted" without a person's decision: HR screens, may phone the applicant, and the hiring
manager returns the shortlist. The same code serves every customer, and high-volume factory hiring relies on the
instant booking.

## Options considered
1. **Keep instant shortlisting** — fails the client's requirement.
2. **Never shortlist automatically, for everyone** — meets the requirement but removes a working feature from
   factories hiring dozens of operators a week.
3. **Screened by default, instant booking per vacancy** — a pass goes to `hr_review` with `screening = "passed"`
   (shown as "Screened"); a vacancy with `instant_booking` keeps today's behaviour.

## Decision
Option 3. No new stage: "Screened" is `hr_review` + `passed`, so reports, the careers status words and the AI tools
keep working. The switch is per vacancy and off by default, so new and existing jobs follow the client's SOP until
HR turns it on for a job.

## Consequences
- Positive: no applicant is shortlisted by software unless HR chose that for the job; the manager's shortlist
  (shortlist requests, ADR 0004) starts from a clear "Screened" column.
- Negative / trade-offs accepted: existing customers' open jobs stop offering interview times after screening until
  HR turns the switch on (in the tester notes); HR has one more step on high-volume jobs without the switch.
- Follow-up actions: tell the 5195 testers; consider a company-wide default for the switch if customers ask.

## References
- `docs/plans/2026-12-25-p4-recruitment-manager-panel.md`, `docs/requirements/recruitment-manager-and-panel.md`
- `backend/app/services/careers.py` `screen`, `backend/app/services/meera.py` `finish`
