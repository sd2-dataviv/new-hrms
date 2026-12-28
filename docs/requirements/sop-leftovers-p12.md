# Requirement: Phase 12, the buildable leftovers after phase 11

- **Status:** Built 2026-12-28 on `feat/sop-leftovers-p12` (not merged yet)
- **Owner:** HRMS owner (asked 2026-12-28: "yes and start building")
- **Priority / target:** P2, one block tested at the end (roadmap §78)

## Problem

The SOP gap analysis (`docs/plans/2026-12-24-sop-gap-analysis.md`) still lists items that need no client answer:
each module codes its own approval steps; any HR person in scope sees every sensitive case; performance reviews
have fixed stages and drafts are overwritten; audit rows are sealed daily but not chained; a bank statement is
never read and a person marks a batch sent; reports have no movements dataset or headcount trend; hiring has no
campaign record; live video from face attendance cameras passes through the HRMS.

## Goal & success metrics

- Goal: close these items without changing what happens for a company that does not use them.
- Metric: every acceptance criterion below has a passing unit or e2e test; the existing suites still pass.

## Users & permissions

| Role | Can | Cannot |
|---|---|---|
| HR (Workflow area) | Design approval routes, preview them | Change a request already on its way |
| Approver at a step | Approve or reject when the step is theirs | Decide a step that is not theirs, or their own request |
| HR covering the person | Step in on the current step of a routed request | Skip the remaining steps at once |
| Named HR on a restricted case | See and work it, change the list | Remove the parties by role |
| Other HR | Nothing on a restricted case (404) | See its details in audit views |
| Pay HR | Upload statements, match by hand | Change a statement entry |
| Group HR | Choose the live video mode, gateway settings | Read the gateway secret back |
| Auditor | Verify the audit chain | Edit anything |

## Acceptance criteria

### A. Approval routes
1. **Given** no route for a kind, **when** a request is sent, **then** today's steps apply unchanged.
2. **Given** a leave route "more than 3 days: Reporting Manager → Department Head → HR", **when** an employee sends
   5 days of leave, **then** the manager is told first; after the manager approves, the department head; after the
   head, HR; after HR approves, the leave is approved and the balance used as today.
3. **Given** a routed request, **when** someone who is not an approver of the current step (or the requester) tries
   to approve or reject it by any way in (web, bulk, Inbox, WhatsApp, AI tool), **then** it is refused and nothing
   changes; HR covering the person can step in on the current step and the history says so.
4. **When** any step rejects, **then** the request is rejected with the note, the employee is told and no later step
   is asked.
5. **Given** a route is changed or switched off, **then** requests already on their way keep the steps they started
   with.
6. **Given** a step finds nobody (no manager, no department head) or only the requester, **then** it goes to HR
   covering the person.
7. **Then** the Inbox shows a routed request only to the current step's approvers (and stand-ins of a manager
   step), with Approve and Reject; reminders and escalation follow each step's waiting time.
8. **When** HR tries a request (employee + facts) in the designer, **then** it shows the route that applies and the
   people at each step, or "built-in steps" when none applies.
9. Wired kinds: leave (with WFH and short leave), overtime, attendance corrections, expense claims. The employee
   sees "Step N of M: <step>" on their own leave and claim, in their language.
10. **When** HR saves Approval Reminders for expense, travel or the other kinds, **then** they are kept (bug fix).

### C. Per-case access
11. **Given** a discipline case, grievance or confidential exit, **when** an HR person who can see it restricts it
    to named HR people (themselves and at least one HR Head) with a reason, **then** other HR get 404 and do not
    see it in lists, exports, files, Inbox, calendar or the person's case history.
12. The subject, inquiry officer, appeal authority, raiser and the person leaving keep their access by role;
    notifications and approvals about the case go only to the named people.
13. Audit rows and evidence-pack rows about a restricted case show their details only to the named people.
14. Only a named person changes or lifts the restriction; each change is audited with a reason.
15. **Given** none of the named people is still active, **then** HR Heads covering the person see the case again.

### V. Performance
16. **Given** a template with approval stages, **when** the manager submits, **then** the review goes to the first
    stage's approver; each approval moves it on; the last makes it ready for calibration.
17. **When** an approver returns it with a comment, **then** it goes back to the manager, and the stages start
    again on the next submit.
18. Templates without stages work as today.
19. Every save and submit of self answers and the manager's review is kept as a version (a draft by the same
    person within 10 minutes replaces their last draft); HR sees and compares versions; each author sees their own
    part's history. The self submit is audited.

### H. Audit chain
20. Every new audit row stores the previous row's hash and its own; older rows stay covered by the daily seals.
21. Verify reports OK, or the first bad row: changed content, a missing row, a fork or an unchained row.
22. Two writers at once (API workers, scheduler) still make one unbroken chain (PostgreSQL test).
23. The nightly seal job verifies the chain since its last check and its mail carries the chain head.
24. Retention's trim after 7 years leaves a chain that verifies (an anchor records the trim).
25. A user agent longer than 400 characters no longer loses the audit row and the caller's work.

### B. Bank statements
26. Pay HR uploads a statement (bank CSV or XLSX, MT940, camt.053) for a company's paying account; the same file
    twice is refused; overlapping statements add no entry twice; a statement for another account is refused.
27. Debits are matched to payment lines (HRMS reference, UTR, unique amount with name or account end) or to a whole
    batch (one debit = the file total); matched lines in a sent batch become paid with the statement's date and
    reference; a batch still approved becomes sent.
28. A bank response file uploaded while the batch is approved marks it sent first; Mark Sent by hand needs the bank
    file to have been made; the batch shows how it was sent.
29. Credits that look like a returned salary are flagged for a person; nothing changes by itself.
30. Pay HR matches, unmatches or marks an entry "not payroll" with a note; audited.
31. Reconciliation shows each batch's debited amount per statement against its file total.

### R. Reports
32. A Movements dataset lists joiners, rejoiners, leavers, promotions, transfers and other changes with dates and
    from/to department and site.
33. A report grouped by month inside a date filter shows every month, 0 for months without rows.
34. Workforce Reports has a Trend tab: opening, joiners, leavers and closing headcount per month, chart and table,
    downloadable.

### K. Campaigns
35. HR creates a campaign: name, purpose, dates, budget per channel, vacancies, owner.
36. Applications to its vacancies while it runs count for it.
37. The campaign shows spend against budget per channel, applications by source, shortlisted, hired, cost per hire.
38. A later end date needs a reason and keeps the history.
39. When it ends, the live posts of its vacancies close (unless another running campaign has the vacancy or the
    campaign says not to) and the owner is told.

### L. Live video
40. Group HR picks how live video reaches the browser: through the HRMS (today), from the site gateway, or none.
41. With the gateway, the browser gets the video straight from the gateway; the HRMS only answers the connection
    request after checking rights, and audits the view.
42. With the gateway or none, `/face/stream` refuses and pictures are no longer polled every second; one picture for
    enrolment still works.
43. The gateway secret is stored sealed and never returned.

## Edge cases & error states

- A route whose people have left: the step goes to HR covering the person.
- An approver who is also the requester's stand-in: never decides their own request.
- A restricted case whose named people all left (criterion 15).
- An audit insert that cannot get the chain lock in time: written unchained, reported by verify.
- A statement with entries already seen: skipped by the unique key; a statement in another currency: refused.
- A campaign with no vacancies: allowed, shows zeros.
- A gateway that does not answer: the player shows the error and a retry.

## Non-functional requirements

- Security & privacy: every new decision, restriction, match and setting change is audited; secrets sealed.
- Accessibility: WCAG 2.1 AA (axe on the new screens).
- Localisation: employee-facing text in the 10 languages; HR screens in English, as elsewhere.

## Out of scope

- Phase 11's UI follow-ups (on phase 11's branch); host-to-host bank links; LMS enrolment; the virus scanner setting.
- Routes for kinds other than the four above (comp-off, travel, requisitions keep their own steps).

## Open questions

- [ ] The client confirms the default route shapes they want (none are created by default).
