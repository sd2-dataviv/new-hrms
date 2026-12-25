# Plan: Onboarding hand-offs, checklists and eligibility rules (Phase 5)

- **Date:** 2026-12-25
- **Status:** Built and checked on branch `feat/onboarding-handoffs` (OK 2026-12-25), on Phase 3's commit `ff578a5`;
  not committed yet; the roadmap section is written at merge (see Progress)
- **Related:** `docs/requirements/onboarding-handoffs.md` (acceptance criteria 1-10),
  `docs/plans/2026-12-24-sop-gap-analysis.md` (section 2, ONB-02 to ONB-09, Phase 5),
  `docs/plans/2026-12-25-p3-offboarding-playbooks.md` (in the main folder, not committed yet: Security owner, step
  filter by exit kind)
- **Branch:** `feat/onboarding-handoffs` in the worktree `../new-hrms-p5`, from `8995282`

## Context
The client's Onboarding SOP routes work to many teams (Payroll, HelpDesk, Security, Facilities, Finance, outside
vendors, the landlord) with rules by seniority, and collects a company-specific document set with due dates.
new-hrms starts onboarding on offer acceptance and runs journeys (ONB-01 and ONB-10 are built). Checked in the code
at `8995282`:

| Req | Today | Evidence |
|---|---|---|
| ONB-02 documents | One list per region (India / Gulf) that HR edits in Pre-boarding settings, no due dates; every required document blocks Ready to Join; the join link closes at hire, so nothing is collected after Day 1 | `REQUIRED_DOCS`, `DEFAULTS` `backend/app/services/preboarding.py:42-44`, `settings_of` / `save_settings` :52-80, `required_docs` :100-101, `upload_state` :304-317, `readiness` :699-716; `DOC_KINDS`, `CandidateFile.kind` (20 characters) `backend/app/models/preboarding.py:22-23`, :56; link closed `backend/app/routers/preboarding.py:143-145` |
| Where it starts | Offer acceptance runs `preboarding.start` (link + journey); a joiner added by hand gets only the link (HR's Send Link, no journey); `journeys.start` also runs inside other transactions without committing; a moved joining day reschedules journeys only | `backend/app/routers/candidates.py:667`; `hr_send_link` `backend/app/routers/preboarding.py:295-302`; `start(..., commit=False)` `backend/app/services/exits.py:303`, `backend/app/services/workflow.py:230`; `backend/app/services/hiring.py:247-250`, :632 |
| ONB-03 forms | e-sign `{{fields}}` are typed by HR before sending; the signer only signs; a joiner's signed copy is not filed after hire | `fill` `backend/app/services/esign.py:284-310`, `SignRequest.fields` `backend/app/models/esign.py:55`, `_deliver` `esign.py:1103-1126` (documents only for employee signers) |
| ONB-04 sensitivity | Any HR user opens every vault and pre-boarding file, by several routes; the built-in HR roles see every sensitive field | `vault.can_see` `backend/app/services/vault.py:97-99`; vault routes `backend/app/routers/vault.py:92-102`, :133-152; the same documents at `backend/app/routers/org.py:861`, :907, :921; `hr_file` `backend/app/routers/preboarding.py:329-338`; e-sign files `backend/app/routers/esign.py:410`, :418; `field_security.can_see` `backend/app/services/field_security.py:69-75`; `SWITCHES` `backend/app/core/access_areas.py:72-80` |
| ONB-05 owners | Owners are hr, it, admin, stores, finance, manager, buddy, employee, candidate; a site's owner must be an employee | `OWNERS`, `ROLE_OWNERS` `backend/app/models/journey.py:22-23`; `JourneyOwner.person_id` NOT NULL :66; `resolve` `backend/app/services/journeys.py:172-188`; `OwnerIn` `backend/app/routers/journeys.py:149-152` |
| ONB-05, ONB-08 eligibility | Every step of the chosen template becomes a task; grade is not a fact; grades have no order; joiners have no grade and hire sets none | `start` `journeys.py:193-219`, `facts` :115-127, `CONDITION_KEYS` :28; `PayGrade` `backend/app/models/job.py:36-47`; `Candidate` `backend/app/models/candidate.py:31-65`; selection `backend/app/services/recruit_interviews.py:1404-1416` ignores `Vacancy.grade_id` (`backend/app/models/recruit.py:136`); `hire` `hiring.py:229-360` |
| Step settings | The step editor empties `config` for checklist, upload and the other plain types, so a rule stored there is lost | `StepIn.by_type` `backend/app/routers/journeys.py:107-108` |
| ONB-06 Payroll | `hire` writes PAN, UAN and bank to the employee and payroll uses them at once. Employees are also made by Add Employee, import, SSO sign-in, self sign-up, platform SSO, the System Console, SCIM and camera auto-create | `_row` `hiring.py:141-156`, structure from the offer :311-320; `EmployeeStatutory` `backend/app/models/compliance.py:65-90`; `backend/app/routers/employees.py:417`, `backend/app/services/bulk_import.py:946`, `backend/app/routers/auth.py:365`, :674, `backend/app/routers/platform_sso.py:153`, `backend/app/routers/system.py:545`, `backend/app/services/scim.py:516`, `backend/app/services/face_events.py:110` |
| Pay paths | Held pay is the payslip's `payment_status` "held": bank, cash and WPS files and payouts leave it out; releasing a hold needs the approve switch; the off-cycle file and advances do not look at holds | `payment_status_for` `backend/app/services/salary_holds.py:96-100`, set at `backend/app/services/payroll_service.py:736`; `to_pay` `backend/app/services/statutory_files.py:214-217`; `backend/app/services/payouts.py:462`; `_APPROVE` `backend/app/core/access_areas.py:83-87`; `_held_records` (regular runs only) `salary_holds.py:118-120`; `bank_rows` `backend/app/services/offcycle.py:331-347`; advances `backend/app/services/salary_advances.py:134` |
| ONB-07 HelpDesk | A ticket needs an employee as requester and takes the requester's site; `create` commits and notifies | `HelpTicket.employee_id` `backend/app/models/helpdesk.py:51`; `create` `backend/app/services/helpdesk.py:423-461` (`_number` :397, `_set_sla` :410) |
| ONB-09 orientation | Training sessions belong to a course and list employees only | `TrainingSession`, `SessionAttendee` `backend/app/models/learning.py:147-180` |
| AC 10 welcome | The Day-1 job posts a welcome for the person's site and department; announcements go in the app and by WhatsApp, never by e-mail | `run_daily` `backend/app/services/feed.py:751-787` (welcome :785, once per key `_post_once` :728-733); `announce` `feed.py:297-324` |
| Company scope | Every table with an `employee_id` column is filtered to the HR's people; joiners (no employee yet) are filtered by site | `backend/app/services/org_scope.py:135-144`, :176-177, :202-209 |
| Joiner view | The joiner sees every task title of their journey (notes and evidence hidden); any journey owner sees every task's evidence | `get_journey` `backend/app/routers/journeys.py:584-592`; `_sees_evidence` :247-251 |

Reused, not rebuilt: the held payment status and the released-salaries file (`salary_holds.py:96-100`, :238);
the payout maker-checker rule (`payouts.py:590-591`); `require_pay_hr` (`require_hr_area`,
`backend/app/core/dependencies.py:277-286`); template fit (`fits`, `specificity`, `journeys.py:130-142`); e-sign
links, codes and the final PDF re-rendered from HTML (`_final_bytes` `esign.py:1069-1083`);
`messaging.notify_email` (`backend/app/services/messaging.py:1298`) and the announcement e-mail thread
(`_email_later` `backend/app/routers/notifications.py:134-144`); the owners form, which lists whatever `role_owners`
the API returns (`frontend/src/pages/Journeys.jsx:391-421`).

**Built on Phase 3, not duplicated.** Phase 3 is coded, not committed, in the main folder (roadmap §69). In its
`backend/app/services/journeys.py`: `fits_exit` (:193-196), the shared task maker `_task` (:199-203),
`add_steps(j, keep, exit_kind)` (:206-219) and `start(..., exit_kind, keep)` (:221-240); the step validator keeps
`exit_kinds` after the type branches (`backend/app/routers/journeys.py:70`, :112); `security` is in `OWNERS`;
`exits.hidden_journey_ids` (`backend/app/services/exits.py:183-187`) lists unreleased confidential exits;
`calendar_feeds._exit_meetings` (:179). This phase grows `fits_exit` into one step test with the grade, uses
`_task` and `add_steps` for refits, adds only `facilities`, `payroll` and `vendor`, and never sends outside e-mail
for a hidden journey. So the journey work starts once this branch sits on Phase 3's commit (Tasks).

## Owner decisions (2026-12-25)
- **Payroll check:** every new employee waits; pay is computed but held (the held payment status), and leaves in the
  bank, cash and WPS files only after a pay HR person who did not enter or check the data approves. A per-company
  switch, **off by default** (a company with one pay HR person could never approve).
- **Grade rules:** HR **ticks grades from a list** on a step ("M3 and above" = M3, M4, M5), as benefit plans do
  (`backend/app/services/benefits.py:295`); grades get no level number.
- **Outside vendor tasks:** the vendor gets the task by **e-mail with a secure link** and marks it done with a note; no
  login.
- **Scope:** **all ten acceptance criteria in one block**, tested together at the end (Parts A and B below are only
  groupings of the work).

## Scope
**In:** acceptance criteria 1-10, built as one block and tested together. The work falls in two groups:
- **Part A, hand-offs and controls:** grade rules (AC 3), new owners (AC 4), Payroll check of new-hire data (AC 5),
  HelpDesk ticket before Day 1 (AC 6), restricted documents (AC 9); plus the joiner view and evidence fixes above.
- **Part B, the joiner's side:** document sets with due dates and waivers (AC 1, 2), forms to fill and sign (AC 8),
  orientation schedule (AC 7), all-staff welcome notice (AC 10).

**Out:** background-check vendor APIs; outside ITSM tools (in-house HelpDesk only); Payroll approval of changes after
joining (today's bank-change flag stays, `bank_changed_at` `backend/app/models/compliance.py:83`); the client's real
document list and grade rules (HR enters them); signage and printed notices; a login for vendors; HelpDesk steps in
exit journeys (a requester could see a confidential termination); making the background-check report restricted (it
keeps today's HR access; a small follow-up if the client asks).

## Assumptions & open questions
Defaults (HR can change them, or they follow the requirement):
- The Payroll check's makers are whoever verified the joiner's bank or ID section, pressed Hire, added the employee or
  ran the import. The approver is a pay HR person with the approve right (full or Payroll role, or a custom role with
  Payroll: Change and the approve switch) who is none of them and not the employee. A person caught only at the
  payroll run (SSO, self sign-up, SCIM, camera) has no makers: anyone with that right except the employee approves.
- While the switch is on, hire, Add Employee and import open a check for every record they make. The payroll-run
  catch-all looks only at people who joined on or after the day the switch was turned on (employees carry no creation
  date, only `join_date`, `backend/app/models/employee.py:40`), so existing staff are never caught.
- Restricted documents: full HR sees them; the assistant, payroll and auditor roles do not; a custom role through a new
  switch "See restricted documents"; the person always sees their own.
- Due dates are days from the joining date (negative = before). A document due after Day 1 is sent in the app
  (My Documents), because the join link closes at hire.
- An onboarding template's document set, when it has items, replaces the Pre-boarding settings' country list for the
  joiners it fits; a template with no items keeps that list, so nothing changes until HR sets a set up.
- The joiner sees only their own steps and their orientation meetings ("cannot see internal tasks").
- Starter templates get no grade rules or document sets.

Open with the client (added to the discovery checklist): the final document set and which items are required; the
grade rules for card, vehicle, tracking, business cards and building pass; whether Payroll approves later changes too.

## User flows
1. **Grade rule:** HR edits the onboarding template, ticks Only For Grades M3, M4, M5 on "Company card" (owner
   Finance) → a joiner selected for an M2 vacancy gets no card task; an M3 joiner gets it, assigned to the site's
   Finance owner → HR changes the joiner's grade to M3 before joining → the card task is added; back to M2 → the open
   task is skipped with "No longer applies (grade changed)".
2. **New owners:** HR sets Facilities, Payroll and an Outside Vendor contact (name, e-mail) per site under Journeys →
   Owners → their steps go to them with the usual due-day reminder and overdue escalation; within the hour the vendor
   gets an e-mail with a link, opens it, sees the step and the joiner's name, designation, site and joining date, and
   marks it done with a note.
3. **Payroll check:** a joiner is hired in a company where the check is on → the profile shows Pending Payroll
   Approval and their payslips are computed but held → a pay HR person who did not verify or hire opens Payroll →
   New Hires, checks pay, bank and IDs, presses Approve → the held payslips are released and the next files pay them.
   Return with a reason → HR sees it; the employee is asked to check their details; HR fixes and sends again.
4. **HelpDesk ticket:** onboarding starts with a HelpDesk step → within the hour an IT ticket opens for the joiner
   (requester: their manager), listing systems, devices and "Needed by" → IT resolves it → the step is done and the
   joiner's checklist shows the ticket number and status.
5. **Restricted document:** a police record is uploaded as a restricted item → an HR assistant sees "Restricted" in the
   list with no file and no edit; opening the file by its address returns 404 and is audited; full HR opens it.
6. **Document set:** HR adds documents to the "Company A, Sales" onboarding template (PAN, Aadhaar, police record due
   +42 days, related-party disclosure form) → a joiner for Company A, Sales sees exactly those, each with its due
   date, whether the offer was accepted or HR added them by hand → items due by Day 1 block Ready to Join until
   verified; the police record is sent later from My Documents.
7. **Overdue document:** a required item passes its due date → the joiner and HR are reminded (every 3 days at most);
   before Day 1 the joiner is not Ready to Join any more → HR waives it with a reason, or the joiner sends it.
8. **Form to fill and sign:** the disclosure form is in the set → the joiner gets the sign link, fills the questions,
   signs → the signed PDF (with the template version) is stored, and filed in their vault after hire.
9. **Orientation:** the template has Meeting steps (Day 1 with the head of HR, Day 30 with the chairman) → the joiner
   sees "Your First Days" (who, where, when) → the host or HR marks Attended or Not Attended, or moves it.
10. **Welcome notice:** once the joiner is Ready to Join or hired, HR presses Send Welcome Notice, edits the drafted
    text and sends it to the company by feed and e-mail (once per joiner; the Day-1 site welcome then stays off).

Error states: no other pay HR person ("Another pay HR person approves this new hire"); turning the check on with fewer
than two pay HR people for that company ("Needs two pay HR people for {company}"); a vendor link that expired or was
used ("This link has expired. Please contact {company} HR."); waiving without a reason (422); an unknown grade (422).

## API contract
All paths under `/api`; existing error shapes; new error codes `maker_cannot_approve`, `restricted_document`,
`payroll_check_needs_two`.

| Method | Path | Who | Request | Response | Errors |
|---|---|---|---|---|---|
| GET, PUT | `/journeys/owners` (changed) | HR | rows may be `facilities`, `payroll`, `vendor`; a vendor row has `contact_name`, `contact_email`, no `person_id` | as today | 422 vendor without e-mail |
| POST, PUT | `/journeys/templates` (changed) | HR | any step: `config.grade_ids`; vendor steps: optional `config.contact`; new step types `helpdesk` (onboarding only), `meeting`; template `documents` | as today | 422 unknown grade, bad time, unknown sign template, helpdesk on a non-onboarding template |
| GET | `/public/task/{token}` | vendor link | — | step title and help, joiner name, designation, site, joining date, status | 404, 410 expired, revoked or done |
| POST | `/public/task/{token}/done` | vendor link | `{note}` 3-500 | `{status}` | 409 done, 410, 429 |
| POST | `/journeys/tasks/{id}/vendor-link` | HR | — | `{sent}` (a new link; the old one is revoked) | 409 not a vendor task |
| PUT | `/candidates/{cid}` (changed) | HR | + `grade_id` | + `grade` | 422 grade not active or of another company |
| GET | `/payroll/new-hires` | pay HR | `?status=pending\|returned\|approved` | rows: person, company, joining date, source, makers, pay, bank and IDs (masked by field security), status | — |
| POST | `/payroll/new-hires/{id}/approve` | pay HR + approve right | `{note?}` | row | 403 `maker_cannot_approve`, 403 own record, 409 not pending |
| POST | `/payroll/new-hires/{id}/return` | pay HR | `{reason}` 3-500 | row | same |
| POST | `/payroll/new-hires/{id}/resubmit` | HR | — | row | 409 not returned |
| POST | `/payroll/new-hires/approve-many` | pay HR + approve right | `{ids}` (max 500) | `{approved, refused: [{id, why}]}` | — |
| GET, PUT | `/payroll/new-hires/settings` | pay HR (PUT full HR) | `{entity_ids}` | `{entities: {id: on_date}}` | 409 `payroll_check_needs_two`, 403 company outside scope |
| PUT | `/vault/documents/{id}/restricted` | HR who sees restricted | `{restricted}` | document | 404 |
| GET | `/vault/employees/{id}`, `/vault/queue`, `/org/employees/{id}/documents` (changed) | HR | — | restricted rows keep `restricted: true` with no number and no file for HR without the switch | — |
| GET, PUT, DELETE | `/vault/documents/{id}/file`, `/org/documents/{id}`, `/candidates/{cid}/files/{fid}`, `/agreements/{rid}/document`, `/agreements/{rid}/final` (changed) | — | — | — | 404 `restricted_document` + audit |
| GET | `/help/tickets/{id}` (changed) | handlers | — | + `joiner` {name, designation, site, joining_date, needed_by} | — |
| GET | `/public/join/{token}/form` (changed) | joiner | — | + `documents` [{key, label, required, due_date, status, overdue, sign_link}], `schedule` | — |
| POST | `/public/join/{token}/files` (changed) | joiner | `kind` may be a set item's key | as today | 422 unknown item |
| GET | `/candidates/{cid}/preboarding` (changed) | HR | — | + `documents`: rows with status, due date, overdue, file, restricted | — |
| POST | `/candidates/{cid}/documents/{key}/waive` | HR | `{reason}` 3-300 | row | 409 not open |
| GET | `/vault/me` (changed) | employee | — | + `to_send` (open items after Day 1) | — |
| POST | `/vault/me/documents` (changed) | employee | + `item_key` | as today | 422 unknown or closed item |
| POST | `/journeys/tasks/{id}/done` (changed) | host or HR | meeting: `values.attended` | as today | 422 |
| POST | `/journeys/tasks/{id}/move` | host or HR | `{due_date}` (meeting only) | task | 409 not a meeting |
| PUT | `/agreements/templates/{id}` (changed) | HR | + `signer_fields` [{key, label, kind, required}] | template | 422 field not in the text |
| POST | `/public/sign/{token}/sign` (changed) | signer | + `answers` | as today | 422 a required answer |
| GET, POST | `/candidates/{cid}/welcome` | HR | POST `{title?, text, email, whatsapp}` | GET the draft; POST `{post_id, reached, emailing}` | 409 sent already, 409 not ready or hired |

The new HR routes sit under prefixes that already have an area (`/api/payroll`, `/api/candidates`, `/api/vault`,
`/api/journeys`). `_APPROVE` in `backend/app/core/access_areas.py` gains `payroll/new-hires/[^/]+/approve$` and
`payroll/new-hires/approve-many$`: releasing held pay needs the approve switch, as hold release does today.

## Data model & migration
One migration. At `8995282` the head is `d5f7a9c1e3b6`; when this branch is moved onto Phase 3 (Tasks), it starts
from Phase 3's head (`f3a5c7e9b1d4`, after Phase 2's `e1a3c5e7b9d2`). Phase 4 adds one too: **the branch merged later
re-points its `down_revision` at the head it lands on**, then runs upgrade / downgrade / upgrade on Postgres and
`compare_metadata` again.
- `candidates.grade_id` FK `pay_grades` (SET NULL).
- `journey_owners.person_id` nullable; `contact_name` (120), `contact_email` (120); a vendor row has an e-mail and no
  person, the others a person (checked in the service; a CHECK constraint on Postgres).
- `task_links`: id, task_id FK `journey_tasks` (CASCADE), token_sha256 (unique), email, expires_at, opened_at,
  used_at, revoked_at, created_at.
- `payroll_checks`: id, employee_id FK (CASCADE, index), candidate_id FK (SET NULL), entity_id, source
  (hire / add / import / payroll), status (pending / returned / approved, index), makers JSON, snapshot JSON (pay
  basis and amount, a hash of bank account / IBAN, last 4 of PAN and UAN), note, decided_by, decided_at, created_at,
  updated_at. No hold row: the open check itself marks pay held.
- `help_tickets.candidate_id` FK `candidates` (SET NULL): the joiner a ticket is for.
- `employee_id_documents.restricted`, `candidate_files.restricted`, `sign_requests.restricted`: boolean, default false.
- `journey_templates.documents` JSON, default empty list: the template's document set.
- `joiner_documents`: id, candidate_id FK (CASCADE), employee_id FK (SET NULL), key (20, like `CandidateFile.kind`),
  label (120), required, due_date, restricted, status (missing / uploaded / verified / returned / waived),
  candidate_file_id, vault_document_id, sign_request_id (FKs SET NULL), waive_reason, waived_by, waived_at,
  reminded_at, created_at, updated_at; unique (candidate_id, key).
- `sign_templates.signer_fields` JSON, `sign_signers.answers` JSON, both nullable.
- Settings without a migration: `AppSetting "payroll_check"` {entities: {entity_id: on_date}}; grade rules in the
  step's `config`.
- Scope: `JoinerDocument` joins the exclusions in `org_scope._employee_tables` (:141-142) and is filtered by the
  joiner's site, as `Journey` is (:202-209); `payroll_checks` is scoped by its `employee_id` like other tables.
- All additive; existing rows get defaults; no backfill.

## Backend changes
**A1. Grades and the step rule (AC 3, edge "grade changed")**
- `recruit_interviews` selection (:1404-1416) copies `grade_id` from the request or the vacancy; the joiner form
  accepts it (`CandidateUpdate`, `_check_refs` in `backend/app/routers/candidates.py`); not an offer term.
- `hiring.hire` sets the employee's `grade_id` from the joiner.
- `journeys.facts` adds `grade_id`; `CONDITION_KEYS` adds it, so templates can also be per grade.
- Phase 3's `fits_exit(step, exit_kind)` becomes `fits_step(step, exit_kind=None, grade_id=None)`: false when
  `config.grade_ids` is set and the grade is not in it; `start` and `add_steps` call it.
- The step validator keeps `grade_ids` next to Phase 3's `exit_kinds`, and a vendor step's `contact`, for every type.
- `refit(db, j)` = `add_steps(j)` with the current grade, plus open tasks whose step no longer fits skipped with "No
  longer applies (grade changed)"; done tasks stay; audited `journey_refit`. Called after a joiner's grade changes and
  after a `grade_change` job change during an active onboarding journey.

**A2. New owners (AC 4)**
- `backend/app/models/journey.py`: `facilities`, `payroll`, `vendor` in `OWNERS` and `ROLE_OWNERS`; labels in
  `backend/app/routers/journeys.py`.
- Vendor: `resolve()` returns None (HR's queue is the back-up). The hourly `journeys.run_daily`, after the journey is
  committed, e-mails each open vendor task's contact (the step's own `config.contact`, else the site's, else
  everywhere's) a link once (`task_links`, 32-byte token stored as SHA-256, expires 14 days after the due date); never
  for a journey in `exits.hidden_journey_ids`. The due-day reminder also goes by e-mail; the escalation goes to HR.
  `backend/app/routers/public_tasks.py` (new, registered in `backend/app/main.py`): view and done; done once,
  `done_by` empty, evidence `{by_vendor: email, note}`, audited `journey_task_done_by_vendor`.

**A3. Payroll check (AC 5)**
- New `backend/app/services/payroll_checks.py`:
  - `open_for(db, emp, source, makers, candidate=None)` when the employee's company has the switch on: one
    `payroll_checks` row; regular payslips already computed from the joining month are
    marked held (as a hold does, `salary_holds.py:187-189`). Audited `payroll_check_opened`.
  - `ensure(db, emp)`: the same with source `payroll` for someone with no check who joined on or after the switch
    date; the catch-all for people made by SSO, self sign-up, platform SSO, the System Console, SCIM or a camera.
  - `blocks_pay(db, employee_id)`: true while a check is pending or returned.
- Callers, each after the record is complete: `hiring.hire` after the offer's salary structure (:311-320; new and
  rejoining people, not a converted intern), `bulk_import.apply` (:877) for created rows, `create_employee`
  (`backend/app/routers/employees.py:388`), and `ensure` in payroll compute just before `payment_status` is set
  (`payroll_service.py:736`).
- `salary_holds.payment_status_for` (:96-100) also answers "held" while `blocks_pay`; `release` (:196-215) keeps such
  payslips held; the run's warning names the check ("Waiting for Payroll's new-hire check (Payroll → New Hires)").
- Other ways money leaves use `blocks_pay`: the off-cycle bank file (`offcycle.py:331-347`), payouts for salary,
  off-cycle and claims (`payouts.py:451-470`, `_prepare_claims`), and salary advances (`salary_advances.py:134`).
- `approve`: pay HR with the approve right, not a maker, not the employee, status pending → snapshot; held payslips
  that no open hold covers become released (paid by the released-salaries file, `salary_holds.py:238`); makers told;
  audited `payroll_check_approved`.
- `return_`: reason required; makers told with the reason; the employee gets an in-app notice to check their bank or
  ID details in My Profile (the existing profile change request); `resubmit` puts it back to pending.
- Settings: turning a company on needs two active pay HR people covering it (409 `payroll_check_needs_two`) and
  stores the date.
- The profile and the Payroll run show "Pending Payroll Approval"; pay HR get Inbox items
  (`backend/app/services/inbox.py`, like `_journey_tasks` :291-317).

**A4. HelpDesk ticket before Day 1 (AC 6)**
- New step type `helpdesk` (onboarding templates only; default owner `it`), config: category (default the seeded IT
  category), systems and devices (lists of short texts), note.
- `helpdesk.create` is split into a shared `_open(...)` (number, SLA, first contacts) used by `create` and the new
  `open_for_joiner(db, task)`; no copied numbering or SLA code.
- The hourly `journeys.run_daily` opens the ticket for each open `helpdesk` task that has none, right after the
  journey starts (never inside `start`, which runs inside other transactions): requester = the joiner's manager, else
  the journey's creator, else the offer's maker, else an HR head; site = the joiner's site; `candidate_id` set;
  subject "Access and devices for {name}, joining {date}"; "Needed by" = the task's due date; text from the config,
  designation, department and manager; no documents or IDs; the 20-open-tickets limit does not apply.
- The task stays open until the ticket is resolved or closed (then done by the system, evidence the ticket number);
  reopened → task reopened; joining day moved → a note on the ticket; joiner dropped → ticket closed with a note.

**A5. Restricted documents (AC 9)**
- `SWITCHES` + `sens_restricted` "See restricted documents"; the `full` template gets it
  (`backend/app/core/access_areas.py:72-80`, :137-150).
- `field_security.sees_restricted(user)`: full HR true; assistant, payroll, auditor false; a custom role by the switch.
- Applied on every route to these documents: `vault.can_see` and the vault routes (`routers/vault.py:92-102`,
  :133-152), the org document routes (`routers/org.py:861` list, :907 edit, :921 delete), the pre-boarding file
  (`routers/preboarding.py:329-338`) and joiner page, and the e-sign HR files of a restricted request
  (`routers/esign.py:410`, :418). Lists keep the row as "Restricted" with no number or file; a blocked open, edit or
  delete → 404 and audit `restricted_document_blocked` {kind, employee_id or candidate_id}; a restricted document
  cannot be shared with a manager (409). The person always sees their own.

**A6. Joiner view and evidence**
- `get_journey`: the joiner's own view lists only steps owned by the employee or candidate, and meetings.
- `_sees_evidence`: HR, the assignee, or an owner of that task's role for that site (not every journey owner).

**B1. Document sets with due dates (AC 1, 2, edges)**
- Template `documents` items: key (20 characters: a `DOC_KIND` or a new short key), label, required, due_days (-60 to
  365), restricted, form template (B2), grade_ids (tested by `fits_step`).
- New `backend/app/services/joiner_documents.py`: `build(db, c)` at the first `preboarding.send_link` (reached both
  by `preboarding.start` and by HR's Send Link), from the onboarding template that fits (`pick_template`) even when no
  journey runs: one row per item that fits (due = joining date + due_days); no items → the settings list, due on the
  joining day, required. `refit(db, c)` runs next to every journey reschedule (`hiring.py:250`, :632) and after a
  grade change: open rows get new due dates, new rows are added, rows not uploaded are dropped.
- `preboarding.required_docs` returns the required keys due by the joining day; `upload_state` and `add_file` follow
  the rows (one file per key, as today); section verify marks uploaded rows verified; send back marks them returned.
- `readiness`: also "Overdue: {label}" for a required row past its due date and not verified or waived.
- `waive(db, hr, row, reason)`: audited `joiner_document_waived`.
- At hire the open rows get the employee; My Documents shows them under Documents to Send; an upload makes a pending
  `EmployeeIdDocument` of the item's vault kind (else `other`, label in the notes; `restricted` copied) linked to the
  row; vault verify or reject updates the row.
- `run_daily` (called from `_journeys_job`, `backend/app/scheduler.py:453-496`): overdue rows remind the joiner
  (WhatsApp, SMS or e-mail before Day 1 as journeys do, in-app after) and the HR covering the site, every 3 days at
  most; a ready joiner with a newly overdue required row goes back to pre-boarding (`check_ready`), which also stops
  the Day-1 hire (`hiring.due` :643-648).

**B2. Forms to fill and sign (AC 8)**
- `signer_fields` on a template: placeholders the signer fills (text, long text, yes/no, date; required or not).
- `esign.fill` uses the signer's answers for those keys; the send check skips them; `sign` takes `answers`, checks
  them, stores them on the signer; the final PDF, re-rendered at completion, carries them; the record lists them.
- A set item with a form template: at `build`, a sign request for the joiner (candidate party) is made and sent, with
  the item's `restricted`; completed → the row is uploaded, then verified by HR with the documents. The request keeps
  `template_version` (`esign.py:476`). At hire, and at completion for a hired joiner, the signed PDF is filed into the
  person's vault (restricted as the item), not into Documents.

**B3. Orientation schedule (AC 7)**
- New step type `meeting`: config host (an owner role or a named person), place, time (HH:MM), minutes (15-480); the
  due date is the meeting day; the assignee is the host.
- Seen by the joiner (My Journey; before Day 1 the join link's "Your First Days", read-only), the host and HR; in the
  host's and the joiner's calendar feed "mine" through the same event builder as Phase 3's `_exit_meetings`.
- Done with `values.attended` true or false and a note; `move` sets a new date and reopens it.

**B4. Welcome notice (AC 10)**
- `feed.announce` gains `email`: after the answer, each person in the audience with an e-mail gets it through the
  announcement e-mail thread, moved from `routers/notifications.py:134-144` into `messaging` so both use one helper.
- `welcome_notice(db, hr, c, data)`: a drafted text (name, designation, department, site, joining date) to the
  joiner's company; once per joiner (`FeedPost.dedupe_key` `welcome_notice:{candidate_id}`); audited. The Day-1 job
  skips its site welcome for a person who has such a post (`feed.py:785`).

## Frontend changes
- `frontend/src/pages/Journeys.jsx` (HR, English): Owners lists the new roles; vendor rows take Contact Name and
  E-mail. Step editor: Only For Grades on every step; HelpDesk Ticket and Meeting types; a vendor step's own contact;
  Documents section on onboarding templates (document, label, required, due days, restricted, form, grades). Task
  cards: ticket number and status; Attended / Not Attended / Move on meetings; Send Link Again on vendor tasks.
- `frontend/src/pages/VendorTask.jsx` (new public route `/task/:token`): the step, the joiner's name, designation,
  site and date, a note and Mark Done; messages in 10 languages (`frontend/src/i18n/messages/vendortask.js`, new).
- `frontend/src/pages/Payroll.jsx`: tab New Hires (Pending, Returned, Approved; Approve, Return with a reason,
  Approve Selected; Check New Hires For: companies, with the date each was turned on).
- `frontend/src/pages/Joiners.jsx`, `frontend/src/components/preboardingHr.jsx`: grade; documents with due dates,
  Overdue badge, Waive (reason), Restricted badge; HelpDesk ticket status; Send Welcome Notice dialog; Payroll check
  status after hire.
- `frontend/src/pages/JoinLink.jsx` (10 languages, `frontend/src/i18n/messages/join.js`): documents with due
  dates ("Due {date}", "Overdue", "Send after you join"), forms to sign, Your First Days.
- `frontend/src/pages/SignLink.jsx` (10 languages, `frontend/src/i18n/messages/sign.js`): the signer's questions
  before signing.
- `frontend/src/pages/MyDocuments.jsx` (10 languages, `frontend/src/i18n/messages/documents.js`): Documents to
  Send with due dates.
- Vault views for HR and the employee profile's documents: Restricted badge, no file or edit without the switch, Mark
  Restricted. Helpdesk ticket page: For Joiner box. Agreements template editor: Filled by the Signer. My Journey: the
  joiner's own steps and meetings.
- App notes and map (`backend/app/ai/app_notes.json`, `backend/app/ai/app_map.json`); no Sidebar change expected.
- Shared parts only (Modal, ConfirmDialog, Tabs, badges); checks per `.claude/skills/frontend-ui/SKILL.md`.

## Security considerations
- Vendor link → random token stored hashed, one task, expiry, revocable, done once, rate-limited like the join and
  sign links; shows only the step, the joiner's name, designation, site and joining date; audited; never sent for an
  unreleased confidential exit.
- Payroll self-approval → refused in the service (makers and the employee); approval needs the approve switch
  (`_APPROVE`); a pending check holds pay on every path money leaves (payslips, off-cycle, payouts, claims,
  advances); people made outside the three main paths are caught at the payroll run; every approval and return
  audited with a snapshot.
- Restricted files → checked on every route that lists, opens, edits or deletes them, not only hidden in lists;
  blocked attempts audited; no sharing; signed restricted forms go to the vault, not to Documents.
- Joiner documents → filtered by the joiner's site for company-scoped HR (not left out, not shown to other companies).
- HelpDesk ticket for a joiner → onboarding only; no documents, IDs or pay in it; handlers see the joiner box only.
- Signer answers → escaped like HR fields (`fill`), length-limited, kept with the request and its template version.
- Joiner view → internal step titles hidden; evidence limited to the task's own owners.
- No AI or camera data in any of these decisions.

## Observability
Audit actions: `journey_refit`, `journey_task_done_by_vendor`, `payroll_check_opened`, `payroll_check_approved`,
`payroll_check_returned`, `restricted_document_blocked`, `vault_document_restricted`, `joiner_document_waived`,
`helpdesk_ticket_for_joiner`, `welcome_notice_sent`. The hourly job logs vendor e-mails sent, tickets opened,
document reminders sent and joiners moved back from Ready to Join.

## Tasks
The journey work (2, 3, 5, 9) needs this branch on Phase 3's commit. Phase 2 and Phase 3 are committed first; the
branch then moves onto Phase 3 (the owner's step; no Phase 5 commit exists yet, so it is a plain move). Tasks 4, 6, 7
and 8 do not touch the journeys files and can start before.
- [x] 1. Migration and models; up / down / up on Postgres; `compare_metadata` clean; scope rule for `JoinerDocument`.
- [x] 2. A1 grades, `fits_step`, refit — unit tests.
- [x] 3. A2 owners, vendor e-mail link, public route — unit tests.
- [x] 4. A3 Payroll check: callers, catch-all, held status, every pay path, `_APPROVE`, settings, Inbox — unit tests.
- [x] 5. A4 HelpDesk step, shared `_open`, ticket from the hourly job, sync — unit tests.
- [x] 6. A5 restricted switch on every route; A6 joiner view and evidence — unit tests.
- [x] 7. B1 document sets, rows, readiness, waive, My Documents, daily reminders — unit tests.
- [x] 8. B2 signer fields and forms in the set — unit tests.
- [x] 9. B3 meetings and calendar; B4 welcome notice with e-mail — unit tests.
- [x] 10. Frontend, all screens (Journeys, Payroll New Hires, joiner page, vault and profile documents, ticket page,
  VendorTask, JoinLink, SignLink, MyDocuments, template editors); employee and joiner texts in 10 languages;
  `vite build`, `check-i18n.mjs`, `check-contrast.mjs`.
- [x] 11. Whole-phase checks together (owner: one block, tested at the end): full backend unit suite; Playwright on
  5205 (5215 was in use by another session), one worker: grade rule, vendor link, Payroll check, restricted file,
  document set with an overdue item and a waiver, form signing, orientation; every changed page in Chromium, phone
  and desktop (see Progress).
- [ ] 12. Roadmap "as built" (section number given at merge), tester notes in `AGENTS.md`, discovery questions.

## Test plan
| Behaviour | Level | Cases |
|---|---|---|
| AC 3 grade rule | unit | M2 → no card task; M3 → task for the site's Finance owner; no grade → steps with a rule skipped; rule kept on a checklist step after saving the template; grade changed before joining → task added, then skipped; done task stays; template condition by grade; exit kinds still filter exit steps |
| AC 4 owners | unit | facilities / payroll owner resolved per site, then everywhere, then HR queue; vendor: e-mail sent once by the hourly job; none for an unreleased confidential exit; link shows only the allowed fields; done once (second → 409); expired or revoked → 410; wrong token → 404; due-day e-mail reminder; escalation to HR; Send Link Again revokes the old link |
| AC 5 Payroll check | unit | company on: hire (after the structure), Add Employee and import each open one check; an SSO-made employee gets one at the payroll run; existing staff (joined before the switch date) → none at the run; company off → none; payslip computed and held; payout batch, statutory bank file, off-cycle file, claims payout and advance leave them out; maker approves → 403; employee approves own → 403; custom role without the approve switch → 403; another pay HR approves → held payslips released, snapshot kept; releasing another hold keeps them held while the check is pending; return → reason to makers, notice to the employee; resubmit; turning on with one pay HR → 409; approve-many reports refusals |
| AC 6 HelpDesk | unit | the hourly job opens the ticket before the employee exists (not `start`), requester the manager, site the joiner's, "Needed by" the due date; no IDs in the text; a workflow automation that starts a journey with `commit=False` opens nothing half-done; resolved → task done; reopened → task open; postpone → note; dropped → closed; helpdesk step refused on an exit template; ticket view shows the joiner box to handlers only |
| AC 9 restricted | unit | assistant: vault list, profile list and joiner page show "Restricted" with no number or file; file, org edit, org delete, pre-boarding file and e-sign files → 404 and audit; full HR → allowed; custom role with and without the switch; employee sees own; share → 409 |
| Scope and joiner view | unit | HR scoped to one company sees joiner documents of its sites only, including before hire; the joiner sees own steps and meetings only; a buddy does not see another task's evidence; a site owner sees only their role's evidence at their site |
| AC 1 document set | unit | set for Company A, Sales → exactly its items with due dates; another department → another set; no items → the settings list; a joiner added by hand gets the set at Send Link; postpone moves the due dates |
| AC 2 overdue | unit | overdue required → reminder to joiner and HR, not again within 3 days; Ready to Join blocked with "Overdue: …"; waive with reason → unblocked and audited; waive without reason → 422; optional overdue → reminder only; ready joiner flips back and the Day-1 job does not hire; item due after Day 1 → in My Documents after hire; upload → pending vault document; verify → row verified |
| AC 8 forms | unit | signer fields left for the signer at send; missing required answer → 422; answers in the final PDF and the record; template version kept; filed into the vault at hire, restricted when the item is |
| AC 7 orientation | unit | meeting tasks with host, place, time; joiner, host and HR see them; calendar feed has them next to exit meetings; attended / not attended; move reopens with a new date |
| AC 10 welcome | unit | draft text; feed post to the company; the answer returns before the e-mails go (test provider logs them); second send → 409; not ready → 409; the Day-1 site welcome skipped for that person |
| UI | Playwright | task 11 journeys on desktop and phone, axe |

Checks: backend unit suite to a log file (not `tail`), `vite build`, `check-i18n.mjs`, `check-contrast.mjs`; every
changed page looked at in Chrome on 5215.

## Risks & rollout
- **Phase 3 first:** the journey work waits for Phase 3's commit; if Phase 3 changes before it is committed, A1, A2,
  A4 and B3 follow its final helper names. Phase 3's test file (`backend/tests/test_offboarding_69.py`) runs with ours.
- **Merge with Phase 2** (`backend/app/core/access_areas.py` switches and `_APPROVE`, `backend/app/scheduler.py`,
  `backend/app/models/__init__.py`, `backend/app/main.py`, app notes and map, `AGENTS.md`): already underneath once
  the branch sits on Phase 3. **Phase 4** (`backend/app/services/recruit_interviews.py` selection,
  `backend/app/routers/candidates.py`, `backend/app/services/candidates.py`): small, additive hunks; the branch merged
  later re-points its migration.
- **Payroll check in a company with one pay HR person** → the switch refuses; off by default.
- **Pay of someone made by SSO or a camera** is held from their first payroll run until approved → in the tester notes.
- **Joiners see fewer step titles** than today (internal steps hidden) → in the tester notes.
- **Existing journeys** keep their tasks; grade rules and document sets apply to journeys started after the change
  (or after a refit).
- Rollout: 5215 → 5205 suites → 5195 (on its machine); 5185 on the owner's go; the Payroll check stays off until HR
  turns it on. Rollback: revert the commit; the migration's downgrade drops only the new columns and tables.

## ADRs needed
None: the work stays inside journeys, pre-boarding, vault, e-sign, helpdesk and payroll, using their existing
patterns (the vendor link follows the join and sign links; the held payment status is today's hold mechanism). The
architecture review (claude-framework `architecture-reviewer`, 2026-12-25) approved with changes, all folded in above.

## Progress (2026-12-25)
- **Owner OK to build the non-journey tasks** (2026-12-25). The branch was fast-forwarded onto Phase 2 (`4b03e60`,
  owner's OK), so the migration follows `e1a3c5e7b9d2`.
- **Built, backend (tasks 1 in part, 4, 6 in part, 7 in part, 8, 9 in part):**
  - Migration `b8d0f2a4c6e8`: `payroll_checks`, `joiner_documents`, `restricted` on `candidate_files`,
    `employee_id_documents`, `sign_requests`; `journey_templates.documents`; `signer_fields` on `sign_templates` and
    `sign_requests` (the request keeps the template's as sent); `sign_signers.answers`. Up / down / up on Postgres 16
    passed; `compare_metadata` shows no difference on these tables and columns.
  - A3 Payroll check as planned (no hold row: an open check makes `payment_status_for` answer "held"); A5 restricted
    documents on every listed route; B1 rows, due dates, readiness, waiver, reminders, after-Day-1 uploads; B2 signer
    fields and joiner forms; B4 the welcome notice (routes `GET/POST /candidates/{cid}/welcome` in the pre-boarding
    router, so Phase 4's candidates router is not touched; the announcement e-mail thread moved into
    `messaging.email_many_later`, used by notifications and the feed).
  - Differences from the plan: the joiner's documents come with the existing pre-boarding view
    (`GET /candidates/{cid}/preboarding` and the join form, key `documents`), not a separate GET; `joiner_documents`
    has a `vault_kind` column (the vault kind used after Day 1); a signed joiner form counts as done (no HR check);
    a required form due by Day 1 blocks Ready to Join until signed ("Sign: …"); a form in a set must need nothing
    typed by HR and have one signature spot (`joiner_documents.check_forms`, for the set editor); the documents report
    dataset keeps restricted documents' kind and expiry (the number is masked by the existing field rules).
  - Tests: `test_payroll_checks_p5.py` (12), `test_restricted_docs_p5.py` (5), `test_joiner_documents_p5.py` (9),
    `test_signer_forms_p5.py` (4), `test_welcome_notice_p5.py` (3); the related suites pass.
  - Also: owed uploads after Day 1 replace only their own earlier copy (PAN and Aadhaar share the vault kind
    `national_id`); the request's full view returns `signer_fields` (the draft wizard uses it).
- **Built, frontend (task 10 in part):** Payroll → New Hires (`components/PayrollChecks.jsx`: filter, approve,
  return, send again, approve selected, the company switch); the profile's Pending Payroll Approval / Returned by
  Payroll badge with Send to Payroll Again; Restricted badges and Mark / Remove Restricted (`components/RestrictToggle.jsx`)
  on the profile's ID documents and Check Documents; the joiner page's Documents Owed (due dates, Overdue,
  Restricted, Waive, Open Form) and Send Welcome Notice; Filled by the Signer in the template editor and the
  wizard; the join link's owed documents with due dates and Fill In and Sign; the signer's questions on the sign
  link and in-app (`components/SignerFields.jsx`); My Documents → Documents to Send. New texts for joiners and
  employees in 10 languages (`join.js`, `sign.js`, `documents.js`); AI app notes for the changed pages.
- **Checks so far:** backend unit suite 2856 passed, 0 failed after the journey work (in the worktree, with test-only
  settings; `test_sweep_leaves.py::test_l33_a_stale_edit_gets_412` failed once and passed on every re-run: two edits
  in one Windows clock tick share a version, not this phase); Postgres up / down / up passed again on Phase 3's head;
  `vite build`, `check-contrast.mjs`, `check-i18n.mjs` (from a copy in a path without spaces) and
  `build-app-map.mjs --check` pass. **Not yet looked at in a browser:** this session has no browser tools, the root
  `.env` blocks `docker compose` until the owner fixes its first line, and 5215 is in use by another session; the
  Chrome look and Playwright run with the whole phase (task 11).
- **Journey work (owner: "start the journey work", 2026-12-25).** With the owner's OK the uncommitted part 1 was
  stashed, the branch fast-forwarded to Phase 3's `ff578a5` and the work restored; one conflict
  (`backend/app/scheduler.py`: both daily jobs kept). The migration now follows Phase 3's `f3a5c7e9b1d4` (§70's `a7c2e4f6b8d1` since the merge into main).
  - Built as planned: A1 (`fits_step` grew out of Phase 3's `fits_exit`; `refit` = `add_steps` plus skips; the
    joiner's grade from the vacancy, editable on the joiner, copied at hire; a `grade_change` job change refits),
    A2 (Facilities, Payroll, Outside vendor; `task_links` with a sealed token so the due-day reminder resends the
    same link; never sent for an unreleased confidential exit), A4 (helpdesk `create` split into a shared `_open`;
    tickets opened by the hourly job; the step follows the ticket), A6, B3 (one meeting builder shared with Phase 3's
    exit meeting in the calendar feed; the join link's schedule), the template's document set in the template API.
  - Differences: grade names come with `GET /api/journeys/meta` for HR (`/api/pay-grades` needs pay access);
    a vendor's step must be a tick-box step; the joiner's own journey also counts only what they see (list and
    detail); the template preview marks steps a grade rule leaves out (`applies`); the vendor page returns
    `done_at`; a dropped joiner's or a cancelled journey's tickets are closed with a note.
  - Tests: `test_journey_handoffs_p5.py` (15) and the related suites (journeys, helpdesk, calendar, exits,
    candidates, job changes, hiring, recruitment) pass.
  - Frontend: Journeys (owners, step editor with grades, HelpDesk and Meeting steps, the document set, task cards,
    the employee's meetings in 10 languages), the joiner's Grade, the ticket's For Joiner box, the vendor's page
    `/task/:token` (10 languages, `vendortask.js`) and the join link's Your First Days; the crawler knows the route.
  - Docs: tester notes in `AGENTS.md`, AI app notes, the requirement's status and new client questions. The roadmap
    section is written at merge (§71).
- **Whole-phase checks (owner: "browser check and Playwright run", 2026-12-25).**
  - Stack: 5205 (`hrms-runs`) with images built from this branch (`hr-backend:p5`, `hr-frontend:p5`), a fresh demo
    company and messaging in test mode; one API worker, at most two stacks running (5215 belonged to another session
    and was not touched). Compose ran from the worktree, which has no root `.env`. The stack and its volumes (made for
    this run) were removed afterwards.
  - New spec `frontend/e2e/onboarding_handoffs_p5.spec.js`, 9 tests, all pass: the template editor's grade rule,
    vendor step and document set, and the preview leaving the card out; the vendor's e-mailed link on a phone (a note
    is needed; the used link still shows Done; no phone number in the e-mail); the grade change adding and then
    skipping the card for the site's Finance owner; the joiner's HelpDesk ticket and its For Joiner box; the join
    link's Your First Days and documents with due dates, the form filled in and signed, HR's waiver of an overdue
    item; moving and marking the orientation meeting; Payroll → New Hires (the maker cannot approve, another pay HR
    person approves); a restricted document for an HR assistant (no number, no file, 404); the welcome notice.
    axe (serious and critical) is clean on the template editor, the vendor page, the join documents and New Hires.
  - Every changed page was looked at in Chromium on a desktop (1280) and a phone (390), with full-page pictures, no
    sideways scroll: Journeys (templates, owners, a journey), the vendor page, the ticket, the join link and sign
    link, the joiner page, New Hires (pending and returned), the profile (Pending Payroll Approval, Returned by
    Payroll, ID documents for full HR and an assistant), Check Documents, Agreements templates (Filled by the
    Signer), My Documents → To Sign, the joiner form's Grade, the Inbox and the welcome dialog.
  - Found and fixed on the way: a joiner form's sign request ran out after the e-sign default of 14 days, so a form
    due later could not be signed and the sign page gave an earlier day than the due date (now it lasts to the end
    of the due day at the site, `signer_forms.sign_by`, and moves with the joining day, `signer_forms.extend`); a
    moved meeting kept its template offset (shown as D0, and a later joining-day change put it back), and an attended
    meeting could be moved, wiping the attendance (now `move` sets the offset and refuses an attended meeting until it
    is reopened; the button is hidden); the document set's hints said "due by Day 1, holds up Ready to Join" for
    items due after Day 1; a signed form showed "Checked" on the joiner page; the joiner's documents line said
    "Needed for India" for a template's set; the Inbox showed the raw kind `payroll_check`; "joined no joining day"
    in the new-hire subtitle; a stray "·" on a hidden ID document; "1 running journey keep their own steps". Tests
    added for the first two.
  - Related older specs on the same stack: journeys, joiners, pre-boarding, e-sign, HelpDesk, Day 1, exits,
    offboarding (§69), holds and file links pass (35 tests). The e-sign NDA test first stopped at "Fill in before
    sending: Company address": the fresh demo company has no address (the kept copy has one); with an address it
    passes.
  - Frontend checks after the fixes: `vite build`, `check-contrast.mjs`, `build-app-map.mjs --check` and
    `check-i18n.mjs` pass. Backend unit suite after the fixes: 2857 passed, 0 failed. Last run of the spec on the final
    code with a fresh database: 9 passed.
