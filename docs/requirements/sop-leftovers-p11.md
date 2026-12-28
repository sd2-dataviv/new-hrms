# Requirement: SOP leftovers after phases 1–10

- **Status:** Built with defaults (roadmap §77); the open questions below are for the client
- **Owner:** HRMS owner (to confirm with the client's HR, Payroll, IT and the Data Protection Officer)
- **Priority / target:** Phase 11 of `docs/plans/2026-12-24-sop-gap-analysis.md` ("Status after phases 1–10")

## Problem
After phases 1–10 the gap analysis still lists smaller SOP items no phase built: a signed resignation letter is not
kept, four exit letters are written by hand, some exit steps are missing, a death in service has no welfare line,
joiners first read company policies after Day 1, the probation reminder comes too late, documents have no review
date, JD templates have no history and managers cannot propose changes, employees cannot apply for internal jobs, a
failed knock-out answer rejects an applicant with no person involved, two-step sign-in covers HR only, photo views
leave no trace, the face match bar is fixed in code, and privacy requests are tracked in e-mail.

## Goal & success metrics
- Goal: each item runs inside the HRMS with its own record, reminder and audit trail.
- Metric: no SOP step in the list above is done outside the HRMS; every privacy request closes by its due day.

## Users & permissions
| Role | Can | Cannot |
|---|---|---|
| Employee | Add their resignation letter; accept policies on the join link; apply for internal jobs; file privacy requests | See another person's letter, application or request |
| Manager | Propose JD template changes; see their own proposals | Change a template; decide a proposal; see a resignation letter |
| HR | Make the new letters; decide proposals; set thresholds, review dates and two-step levels; work privacy requests | Decide their own proposal; make pay letters without the pay area; work privacy requests without the privacy area |

## Acceptance criteria
**Offboarding**
1. **Given** a resignation, **when** the person adds a PDF or photo (8 MB at most) while it is requested or
   acknowledged, **then** it is kept encrypted, a new one replaces the old one (deleted), HR and the person can open
   it, the manager cannot, and HR's views are audited.
2. **Given** an approved termination or not-confirmed exit, **when** HR makes the Termination Letter, **then** it lists
   the last day, notice pay in lieu, items to return and open loans; while the exit is confidential it is refused.
3. **Given** a redundancy, **when** HR makes the Notice to the Labour Office, **then** it is kept as HR's draft (never
   published to the person), also while the exit is confidential.
4. **Given** a retirement with its F&F made, **when** HR makes the Retirement Benefits Statement, **then** it lists the
   F&F lines and total, UAN and PF number and the health cover end; without the F&F it is refused.
5. **Given** an Indian company, **when** HR makes the Leaving Tax Statement, **then** it shows the tax year to the last
   day and the approved F&F lines, and says Form 16 follows; for a Gulf company it is refused. Both pay letters need
   the pay area.
6. **Given** existing exit templates, **when** the update runs, **then** they get "Transfer or close the company phone
   number", "Fixed-asset transfer notice to Finance" and (redundancy) "Share counselling and support information";
   the pension and insurer notice also covers resignation, termination, redundancy and end of contract where HR had
   not changed its kinds.
7. **Given** a welfare amount for a company (0 = off), **when** a death exit's F&F is made, **then** it has a
   "Funeral and welfare support" line; other exits never do.

**Onboarding and records**
8. **Given** published policies that ask for an acknowledgement and fit the joiner (company, site, department),
   **when** the joiner opens the join link, **then** they can read each (PDF through the link session) and accept it;
   HR sees "2 of 3 accepted"; it never stops Ready to Join; on Day 1 each acceptance of the current version becomes
   the employee's acknowledgement with its time. HR can switch this off.
9. **Given** a probation policy with an early reminder of N days (0 = off), **when** a decision is N days away, **then**
   the manager (or HR when there is none) is told once.
10. **Given** a document with a review date (1 year back to 10 years ahead), **then** HR is told 30 days before and on
    the day, each once, and the document shows Review Due / Review Overdue.
11. **Given** category settings, **when** a document of that category is added, **then** "restricted by default"
    restricts it and "review every N months" (0–120) fills its review date unless HR gave one.

**Hiring**
12. **Given** a JD template, **when** HR saves a change, **then** a new version keeps the fields, the JD PDF, who, when
    and a note; HR can restore an old version (as a new one); a template saved before keeps its text as version 1.
13. **Given** a manager, **when** they propose changes to the description, skills, questions, experience or education
    with a note, **then** HR is told and sees it in the Inbox; HR approves (a new version) or returns it with a
    comment; a proposal HR overtook is refused (409 `template_changed`); nobody decides their own.
14. **Given** an open job, **when** an active employee not on notice applies, **then** an applicant of channel
    `internal` is made (one per job), the recruiter is told, the manager only when Hiring Settings say so; HR sees
    "Internal Applicant" with the current job and manager; the employee sees and can withdraw it.
15. **Given** a new install, **when** an applicant fails a knock-out answer, **then** the application goes to HR review
    (`knockout_review`); an install that already hired keeps automatic rejection (ADR 0015).

**Platform**
16. **Given** the two-step level HR only / HR and managers / everyone, **then** the people covered set up two-step
    sign-in within the grace period; HR cannot sign in by code; others still can (a code proves the phone).
17. **Given** a punch photo, unmatched face, camera snapshot or visitor photo, **when** someone other than its owner
    opens it, **then** the view is audited at most once per viewer and photo in 10 minutes.
18. **Given** a match threshold (0.30–0.90, default 0.45) and an optional camera threshold, **then** a camera match,
    face check-in and kiosk below it is not a punch.
19. **Given** a privacy request (access, correction, deletion, objection, other) filed by an employee or recorded by
    HR, **then** it is due after the set days (30 by default), HR starts, notes, extends (with a reason), closes or
    refuses it with an outcome, the employee is told, reminders come 5 days before and when overdue; an access
    request gets the My Data ZIP; a deletion request anonymises a former employee not on legal hold.

## Edge cases & error states
- A second open request of the same kind: 409 `request_open`. A letter for the wrong kind of exit: 409.
- A proposal with nothing new: 422 `no_change`. Applying twice: 409 `already_applied`.
- A deletion request about someone still employed, on legal hold or already anonymised: refused with the reason.

## Non-functional requirements
- Security & privacy: files encrypted at rest; letters, views, decisions and every privacy step audited; closed
  privacy requests kept 7 years.
- Accessibility: WCAG 2.2 AA; employee screens in 10 languages (My Privacy stays English, like the rest of it).

## Out of scope
- Approval-route designer, per-case HR access, review stages, audit hash chain, bank statement matching and the other
  items the gap analysis keeps for a later phase or the client.

## Open questions
- [ ] Welfare support amount per company, and whether it needs an approval beyond the F&F's — client HR
- [ ] Should the manager hear of an internal application at once? (default: no) — client HR
- [ ] Privacy request due days (default 30) and who may anonymise — Data Protection Officer
- [ ] Two-step level for the go-live (default HR only) — client IT
