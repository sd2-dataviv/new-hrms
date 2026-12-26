# Requirement: Learning nudges and an external LMS

- **Status:** Draft
- **Owner:** HRMS owner (to confirm with the client's learning owner and IT)
- **Priority / target:** Phase 1 (link auto-pass fix) and Phase 9 (the rest) of
  `docs/plans/2026-12-24-sop-gap-analysis.md`

## Problem
The client wants their LMS ("SV University") to recommend courses and remind staff by e-mail to lift completion.
new-hrms has its own LMS with fixed reminders (3 days before, due day, weekly overdue) by app, push and WhatsApp,
no e-mail, no HR-set rules, no recommendations and no outside LMS link. A course without a quiz is passed once
every item is opened, so a link to an outside course counts as done on click (gap report section 7).

## Goal & success metrics
- Goal: courses from the outside LMS are assigned, reminded and tracked in the HRMS, with completion coming only
  from the LMS.
- Metric: completion rate of assigned courses up by the client's target; zero completions recorded from a click alone.

## Users & permissions
| Role | Can | Cannot |
|---|---|---|
| Learning admin (HR) | Map outside courses, set reminder rules, see reports | Mark outside courses complete by hand without a reason |
| Manager | See their team's progress, get escalations | Change rules |
| Employee | See recommended and assigned courses, open them in the LMS, opt out of non-mandatory nudges | Opt out of mandatory ones |

## User stories
- As HR, I want to sync the LMS catalogue and completions, so that the HRMS shows real progress.
- As HR, I want reminder rules per course (when, how often, which channels including e-mail, escalation to whom).
- As an employee, I want course suggestions for my role and my review's development goals.

## Acceptance criteria
1. **Given** a course item that is an outside link, **when** the employee opens it, **then** the course is not passed; it passes only on a completion from the LMS, a quiz, or a trainer's mark.
2. **Given** an LMS connector is set up, **when** the sync runs, **then** catalogue changes and completions since the last sync are imported and each completion records its source.
3. **Given** a reminder rule "7 days before, then every 3 days overdue, e-mail and app, escalate to HR after 2 overdue reminders", **then** reminders and escalation follow it, each sent once per step.
4. **Given** a non-mandatory course, **when** the employee opts out, **then** no further nudges are sent for it.
5. **Given** an employee's role and open development goals, **then** up to 5 recommended courses are shown with the reason.
6. **Given** the reminder delivery report, **then** HR sees sent, delivered, failed and opened (where known) per course and channel.

## Edge cases & error states
- LMS unreachable: sync retries; HR sees the last good sync time; no data is lost.
- Employee without e-mail: other channels are used.

## Non-functional requirements
- Connector credentials in central settings, never shown; sync audited.

## Out of scope
- SCORM/xAPI hosting inside the HRMS.

## Open questions
- [ ] What API, SSO or export does SV University offer? (client learning owner / IT). Built meanwhile (roadmap
  section 75): a general REST connector whose paths and field names the system admin sets, and a CSV / Excel import.
- [ ] Is the in-house LMS used at all by the client, or only the outside one? (client)
- [ ] Does SV University need people enrolled before they can open a course (an enrolment call from the HRMS)?
  (client IT)
- [ ] How does SV University identify people (e-mail or employee code) and courses (an id we can map)? (client IT)
