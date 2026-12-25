# Requirement: Onboarding hand-offs, checklists and eligibility rules

- **Status:** Built with defaults (Phase 5, branch `feat/onboarding-handoffs`; roadmap section given at merge); the
  open questions below are still for the client
- **Owner:** HRMS owner (to confirm with the client's HR, Payroll and IT)
- **Priority / target:** Phase 5 of `docs/plans/2026-12-24-sop-gap-analysis.md`

## Problem
The client's Onboarding SOP routes work to many teams (Payroll, HelpDesk, Security, Facilities, Finance, outside
vendors, the building's landlord) with rules by seniority, and collects a company-specific document set with due
dates. new-hrms starts onboarding on offer acceptance and runs journeys, but the document list is fixed per country,
task owners are a fixed list, there are no eligibility rules by grade, new-hire data goes live without a Payroll
check, and IT access is not a HelpDesk ticket (gap report sections 2 and 3).

## Goal & success metrics
- Goal: every joiner gets the right checklist for their company and role, and every hand-off has an owner, a due
  date and a recorded completion.
- Metric: 95 % of onboarding tasks closed by their due date; zero employee records used by payroll before a
  Payroll approval.

## Users & permissions
| Role | Can | Cannot |
|---|---|---|
| HR | Configure checklists, document sets, eligibility rules and task owners; run onboarding | Approve their own Payroll hand-off |
| Payroll | Approve or return new-hire master data (pay, bank, statutory IDs) | Edit the candidate's documents |
| Task owner (IT, Security, Facilities, Finance, vendor contact) | See and close their own tasks | See documents beyond what the task needs |
| Joiner | Upload documents, fill and sign forms, see their orientation schedule | See internal tasks |

## User stories
- As HR, I want document sets per company and role with due dates, so that each joiner sees only what applies.
- As HR, I want tasks like "company card" or "vehicle" created only for eligible grades.
- As Payroll, I want to approve a new hire's pay, bank and IDs before payroll uses them.
- As IT, I want a HelpDesk ticket for access and devices for each joiner, before their first day.
- As a joiner, I want my orientation schedule (who, where, when) and to fill disclosure forms online.

## Acceptance criteria
1. **Given** a document set for "Company A, Sales", **when** a joiner for that company and department starts pre-boarding, **then** they see exactly that set, each with its due date (relative to the joining date).
2. **Given** a document is overdue, **then** the joiner and HR are reminded; an overdue required document blocks "Ready to Join" unless HR waives it with a reason.
3. **Given** an eligibility rule "grade ≥ M3 → company card task", **when** a joiner with grade M2 is onboarded, **then** no company-card task is created; for M3 it is created for the Finance owner.
4. **Given** a task owner type "security", "facilities", "payroll" or an outside vendor contact, **when** the journey runs, **then** the task goes to that owner by site, with reminders and escalation as for existing owners.
5. **Given** a joiner is hired, **when** the employee record is created, **then** pay, bank and statutory fields are "Pending Payroll Approval" and payroll runs skip them until a Payroll user other than the maker approves.
6. **Given** a joiner with an IT task, **when** onboarding starts, **then** a HelpDesk ticket is opened (before the employee exists) and its status shows on the joiner's checklist.
7. **Given** an orientation template, **when** a joiner is onboarded, **then** a schedule of sessions (title, person, place, date) is created and attendance can be marked.
8. **Given** a form template (e.g. related-party disclosure), **when** it is in the joiner's set, **then** the joiner fills and signs it online and the signed version is stored with the template version.
9. **Given** a document marked "restricted", **when** an HR user without the restricted switch opens the vault, **then** the file is hidden and the attempt is audited.
10. **Given** a new joiner, **when** onboarding is approved, **then** an all-staff welcome notice can be sent by e-mail and the feed.

## Edge cases & error states
- Joiner added by hand (no offer): checklists still apply; the requisition link stays empty.
- Grade changed before joining: eligibility tasks are added or cancelled.
- Payroll returns data: HR sees the reason and the joiner is asked to correct it.

## Non-functional requirements
- Security & privacy: document access by sensitivity; all approvals audited.
- Accessibility and 10 languages for joiner-facing screens.

## Out of scope
- Background-check vendor APIs (existing manual flow stays).
- Outside ITSM tools (a connector can come later; the in-house HelpDesk first).

## Open questions
- [ ] Final document set and which items are required vs optional (client HR).
- [ ] Grade rules for card, vehicle, tracking, business cards, building pass (client HR / Finance).
- [ ] Does Payroll approval apply to every change after joining too, or only to new hires? (client Payroll)
- [ ] The outside contacts per site (landlord, card printer, building pass desk) and their e-mail addresses (client
  Facilities / Admin).
- [ ] Which orientation meetings each joiner has (who, where, which day) and which forms they sign (related-party,
  connected-party, ID signature sheet) with their exact questions (client HR).
