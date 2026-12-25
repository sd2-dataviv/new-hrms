# Requirement: Recruitment: manager steps, interview panel and offer fallbacks

- **Status:** Built (roadmap §70, branch `feat/recruit-panel`, plan `docs/plans/2026-12-25-p4-recruitment-manager-panel.md`)
- **Owner:** HRMS owner (to confirm with the client's HR)
- **Priority / target:** Phase 4 of `docs/plans/2026-12-24-sop-gap-analysis.md`; the two candidate-message fixes
  are in Phase 1

## Problem
The client's Recruitment SOP gives the department manager real decisions (approve the job advert, return a
shortlist within two days, sit on the panel and sign one joint rating sheet) and expects backups when an offer is
declined. new-hrms runs hiring end to end, but managers can only view the pipeline, the panel never gets a pack, a
declined offer stops the process, and candidates without a phone number receive no messages (gap report section 1).

## Goal & success metrics
- Goal: a vacancy moves from requisition to accepted offer with the manager's approvals, a 2-day shortlist SLA and
  a signed panel sheet recorded in the HRMS, without e-mail side channels.
- Metric: 90 % of manager shortlists returned within the configured SLA; zero candidates left without a message
  on any stage change.

## Users & permissions
| Role | Can | Cannot |
|---|---|---|
| Department manager (hiring manager) | Raise a requisition, review/revise its JD, approve the advert, shortlist or reject screened applicants of own vacancies, join panels, sign the rating sheet | See other departments' applicants; change pay bands; send offers |
| Recruiter / HR | All of the above for vacancies in scope, publish, schedule, send offers and regret letters | Publish an advert the manager has not approved (when approval is switched on) |
| Panel member | See the candidate pack for own interviews, rate, sign | See pay expectations unless HR allows |
| Head of HR / signatory | Approve offers above band, sign offers | — |
| Candidate | Receive messages by WhatsApp, SMS or e-mail; confirm attendance; fill the application form | — |

## User stories
- As a department manager, I want to approve the advert before it goes out, so that the job is described correctly.
- As a department manager, I want screened applicants in my queue with a due date, so that I return my shortlist on time.
- As HR, I want the panel and reception to receive the schedule, resumes and rating sheet automatically.
- As a panel, we want one shared rating sheet per candidate with a total and band, signed by each of us.
- As HR, I want ranked 2nd and 3rd choices, so that a declined offer goes to the next candidate in one click.
- As a candidate without WhatsApp, I want the same messages by e-mail, including a regret letter.

## Acceptance criteria
1. **Given** a requisition for a new position, **when** the manager submits it without a JD, **then** it is refused with "Add a job description for a new position."
2. **Given** advert approval is on for the company, **when** HR tries to publish an advert the manager has not approved, **then** publishing is refused and the manager gets an approval task.
3. **Given** HR sends screened applicants to the manager, **when** the shortlist SLA (default 2 working days) passes without a decision, **then** the manager is reminded and HR is told on the next day.
4. **Given** a manager of another department, **when** they open or move an applicant of this vacancy, **then** they are refused (404: the record is not shown; 403 in the interview routes) and nothing changes.
5. **Given** a minimum notice of 2 days is set, **when** a candidate tries to book a slot sooner, **then** the slot is not offered.
6. **Given** an interview is booked, **when** the panel and reception are saved on it, **then** each receives the schedule, the resume and the rating sheet, and the candidate receives the application form link and an attendance confirmation request.
7. **Given** a joint rating sheet with 12 traits rated 1-5, **when** the panel saves it, **then** the total (out of 60) and band are shown and the sheet is final only after every panel member signs.
8. **Given** the offered pay is above the vacancy's band, **when** HR sends the offer, **then** it is held for approval by the approver set for the company (the warning text and the behaviour match).
9. **Given** a selection with a ranked 2nd choice, **when** the 1st candidate declines, **then** HR is offered "Offer to the next candidate"; with no ranked choice left the vacancy goes back to shortlisting.
10. **Given** an offer is sent, **then** the approved JD is attached and the reply deadline counts working days (default 3).
11. **Given** a candidate with an e-mail and no phone, **when** HR sends any message or rejects them, **then** an e-mail is sent and logged; a rejection attaches the regret letter and needs a coded reason.
12. **Given** automatic screening passes an applicant, **then** the applicant is marked "Screened" for a person to shortlist; no applicant becomes "Shortlisted" without a person's decision.

## Edge cases & error states
- Manager on leave: the SLA reminder goes to their delegate (`backend/app/services/workflow.py` delegation).
- Panel member removed after signing: the sheet re-opens for the new panel.
- Candidate has neither phone nor e-mail: HR sees "No way to reach this candidate".
- Vacancy closed with open applicants: the regret letter goes once, never twice.

## Non-functional requirements
- Security & privacy: managers see only their vacancies; every approval, signature and message is audited.
- Accessibility: WCAG 2.1 AA; all new screens in the 10 app languages.
- Messages respect the company's channels and quiet hours.

## Out of scope
- §65 items A-E (discussion step, portal accounts, website embed, pool suggestions, meeting links).
- eRecruiter integration (open question: keep or replace).

## Open questions
- [ ] Is advert approval needed for every vacancy or only for some grades? (client HR)
- [ ] Rating sheet traits and bands: use the SOP's 12 traits / 60 points as the default template? (client HR)
- [ ] Who approves offers above band: Head of HR only, or a chain? (client HR)
- [ ] Microsoft 365 / Outlook meeting invites (Graph API) or keep the ICS feed? (client IT)
