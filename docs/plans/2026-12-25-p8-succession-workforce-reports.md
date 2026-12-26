# Plan: Succession planning and workforce reports (Phase 8)

- **Date:** 2026-12-25
- **Status:** Built (owner's OK, 2026-12-25); see "As built" at the end and roadmap §74. Branch `feat/succession-reports` (worktree
  `../new-hrms-p8`, from `fbe9ebc`: phases 4-7 merged, alembic head `c4e6a8b0d2f4`)
- **Related:** `docs/requirements/succession-and-workforce-reports.md` (criteria S1-S6 below),
  `docs/plans/2026-12-24-sop-gap-analysis.md` (sections 3 and 9, Phase 8)
- **Reserved for this phase:** roadmap §74, ADRs 0008-0009, alembic revision `9f6c59c97811` (down `c4e6a8b0d2f4`)

Criteria, numbered as in the requirement: **S1** succession view (role, holder, successors, readiness, gaps),
**S2** talent review shows the latest released 9-box as input only, **S3** movement report balances per department,
**S4** every stage change kept and average days per stage, **S5** type and status as effective-dated history and the
headcount "as of" a past date, **S6** a manager of another department gets 403. Edge cases **E1** a successor leaves,
**E2** a back-dated job change. Non-functional **N1** restricted, own access, views audited, **N2** readiness never
inferred from age, gender or other sensitive data.

## Context
Checked in the code at `fbe9ebc`.

**History of a person's job and status**
- `JobChange` keeps an effective date with the values before and after, for 9 job and pay fields only
  (`backend/app/models/job.py:24-25`, :50-77). HR's direct edits become kind `edit` only when HR edits on the
  employee page (`backend/app/routers/employees.py:626`, :671; `backend/app/services/job_changes.py:480-491`).
- Not kept anywhere: `employment_type` (`backend/app/models/employee.py:42`), `employment_status` (:89),
  `is_active` (:37). Their writers are spread over the code: exits (`backend/app/services/exits.py:380` notice, :846-847
  exited at the end of access, :1022 cancelled, :1111-1118 rehire), probation (`backend/app/services/probation.py:97`
  start, :316 confirmed, :336 not confirmed), internships (`backend/app/services/internship.py:112`, :319, :571),
  the hire (`backend/app/services/hiring.py:273-280`), the employee edit (`routers/employees.py:662-664`), the System
  Console (`backend/app/routers/system.py:616`, :627), access requests (`backend/app/routers/access_requests.py:57`),
  imports and SCIM.
- Only two SQL bulk updates touch employees: deleting a person detaches their reports just before the delete
  (`routers/employees.py:757-759`), and a department rename rewrites the copied name, not the id
  (`backend/app/services/department_service.py:104`).
- Every report reads today's rows: the headcount (`backend/app/routers/analytics_org.py:80-157`), the report builder's
  person columns (`backend/app/services/report_builder.py:204-220`), the library's "employed now" reports
  (`backend/app/services/report_library.py:74-91`). Nothing can say who was where on a past date.

**Recruitment stages**
- An application keeps only its current stage and when it got there (`backend/app/models/recruit.py:267`, :292).
  One function moves it (`backend/app/services/recruit_core.py:348-379`), plus the data-erase path (:661). Every move
  is in the audit log as `application_stage` with from / to (:367-369): history can be rebuilt from it.
- The hiring reports are a registry (`backend/app/services/recruit_reports.py:323-324`) that the router turns into
  routes (`backend/app/routers/recruit_reports.py:50-51`); `time_to_hire` measures applying → selected → joined only
  (`recruit_reports.py:135-156`). After selection: the candidate's `created_at`, the offer's `sent_at` / `decided_at`
  (`backend/app/models/candidate.py:88-91`), `joining_date` when hired.

**Succession**
- No position or critical-role model (the manpower plan is department × site × designation counts,
  `backend/app/models/manpower.py:52`).
- The 9-box lives in calibration: potential (low / medium / high) × the band of the rating
  (`backend/app/services/performance.py:964-1009`); cycles end `released` / `closed`
  (`backend/app/models/performance.py:30`). Library report `high_potential` (`report_library.py:557`).
- A manager sees direct reports only, by policy (`backend/app/core/dependencies.py:438-446`); department heads come
  from `Department.head_id` (`backend/app/models/department.py:26`, `performance.headed_departments` :533).
- Access: custom HR roles are areas + switches (`backend/app/core/access_areas.py`); an HR route outside every area is
  closed to custom roles (`backend/tests/test_hr_access_roles.py:103`). The HR scope filters every table with an
  `employee_id` column (`backend/app/services/org_scope.py`, docstring).
- My Data export and retention list their tables by hand (`backend/app/services/privacy.py:475-625`,
  `backend/app/services/retention.py`): a new table is in neither until added.

## Owner decisions (2026-12-25)
Asked with AskUserQuestion; the owner took the recommended answer each time.
1. **Scope:** all six criteria **in one block**, tested at the end (parts A to F are only the build order).
2. **HR leadership:** **full HR, plus a custom HR role given the new Succession area** (View reads, Change manages).
   The HR assistant, payroll officer and auditor get none.
3. **Managers:** **department heads for the roles of their departments, line managers for roles their direct reports
   hold** (no skip-level, as the app's existing rule); every other manager gets 403.
4. **Readiness:** **Ready Now, 1-2 Years, 3+ Years** (the client's HR may confirm later).
5. **Counting a leaver:** **in the period of their last working day**; a period's closing leaves out people whose last
   day was its last day; "Headcount on a date" counts them on that day.
6. **"Any report as of a past date":** **the workforce reports** (Headcount On a Date, People on That Date, Staff
   Movement) read the history; the Report Builder's person columns stay today's values (later, if asked).
7. **Critical role:** **a post: company + job title + department (+ site)**, with its holder or vacant; the slate stays
   with the post when the holder changes.

## Architecture review (2026-12-25)
Verdict: approve with changes. Taken into this plan after checking each point in the code:
- **A joiner's details are part of the hire.** Import flushes the person before their manager, department and
  probation (`backend/app/services/bulk_import.py:984-1018`), Add Employee starts probation in a second transaction
  (`backend/app/routers/employees.py:446-451`), Hire sets manager and grade after the import
  (`backend/app/services/hiring.py:276-280`). Everything written in the transaction that made the person amends the
  hire entry; a change within 24 hours of a live hire counts from the joining day; a joining day corrected on the
  profile moves the hire entry (a replacement, kept).
- **On the rolls = active and not exited.** An ended internship sets "exited" and keeps the login 30 days
  (`backend/app/services/internship.py:317-319`, :571-573): the leaving is dated the day after the internship ends.
  The last day is the last working day, else the end of an ended internship, else today (a deactivation with no last
  day leaves from tomorrow). End Access Now already sets the last day to today (`backend/app/services/exits.py:488`).
- **Access is one check in the new service.** Built-in sub-roles are not shaped by the custom-role templates
  (`backend/app/core/permissions.py:137-143`), so leadership is "full HR, or a custom role with the Succession area"
  in `succession.lead_level`, used by routes, Inbox and notifications. The routes use `get_current_user` (a custom
  role without the area is narrowed to manager / employee by `narrow_for_role`); the Inbox kind gets its area line.
- **Nobody sees their own place.** A manager never sees a role they hold or whose slate they are on; nobody adds,
  accepts, changes or removes their own place (403 `own_place`). The retirement fact (from the date of birth) only
  for leadership who may see personal details. Audit lines carry ids only (no readiness, notes or person), because
  the auditor reads the audit log.
- **Scoped HR.** Event, job change and successor rows are filtered by today's scope (`org_scope.py`); the reports read
  the history without the scope and keep a person while their values that day pass the scope rows
  (`RowRule.takes`), so a move out of the scope is a transfer out. Slates are read without the scope (gaps count
  everyone) and show "Outside your scope" instead of a name.
- **The rebuild:** confidential exits count their notice from the release; access requests (pending or refused,
  `backend/app/routers/access_requests.py:66-70`) were never on the rolls; ended internships date a leaving; stage
  chains with a missing move are `partial`; the audit line's resource id is checked as digits. Rehires done through
  Hiring before go-live overwrote the joining day with no job change (`hiring.py:270-280`): their earlier stint
  cannot be rebuilt (known).
- **The stage listener** uses the application's `stage_at` only when it changed in the same flush (the data erase
  path keeps it), else the time of the change.
- **Menu:** a `succession.open` marker from `current_permissions` (`backend/app/core/dependencies.py`, new lines) for
  leadership and managers who lead a role; the Sidebar item uses it.
- **Merge:** new lines next to related entries (not at the ends of `models/__init__.py` or `Inbox.jsx`);
  `dependencies.py` and the regenerated `ai/app_map.json` added to the shared list.
- **Fold order:** events fold in the order written (a back-dated job change wins from its date on; a cancelled exit
  overrides a leaving dated ahead); a replacement keeps the place of the entry it replaced. Each person's rebuilt
  events are inserted in date order.

## Scope
In: S1-S6, E1, E2, N1, N2, in parts A to F below (one block unless the owner splits it).
Out: AI successor suggestions (requirement); report builder person columns "as of" a date (see question 6); pay in
the workforce history (pay history stays in job changes and payslips); a full position register (budgeted posts,
vacancies per post); development plans and courses for successors (a notes field only); any view for the employee.

## Assumptions
Defaults until the client answers (HR can change the data, not the rules):
- **Readiness:** Ready Now, 1-2 Years, 3+ Years (the requirement's user story).
- **Critical role:** company + job title + department (+ site), with its holder or vacant. Impact of loss and risk of
  loss are HR's judgement (High / Medium / Low, a reason for High). Beside the holder the screen shows facts HR
  already sees elsewhere: on notice, last working day, retirement due (Exit Settings, §69). Nothing scores them.
- **Gaps** (computed when read, never stored): no successor; no Ready Now successor; the holder leaving (notice, exit
  approved, retirement within 12 months); a successor who left, is on notice or inactive (E1); the same person on more
  than 3 slates; a slate not reviewed for 12 months.
- **Effective date of a change** that nobody dates: the change's day in the person's site time zone. Dated ones: a
  job change's effective date (E2), the joining day, the confirmation day, the day after the last working day
  (leaving), the rehire's joining day.
- **Counting a leaver:** in the period of their last working day; a period's closing headcount leaves out people
  whose last day was its last day. The headcount "as of" a day counts everyone on the rolls that day, their last day
  included. The report says so in one line.
- **Transfers** are moves between the rows of the chosen view (departments, sites or companies). A move on the
  joining day is part of joining. Promotions (approved job changes of kind promotion) are counted beside the balance.
- **Stage days** are calendar days with one decimal. A stage counts in the period in which the application left it;
  applications still in a stage are shown apart (days so far).
- **History before go-live** is rebuilt by the migration (part A): job fields from applied job changes, probation from
  the joining day to the confirmation day, notice from the exit's HR approval, leaving the day after the last working
  day, internship conversions from the internship records. Employment type before go-live is today's value. People
  who left with no known last day are listed for HR to date (History → Needs a Leaving Day).
Open with the client (not blocking): which roles are critical and who owns the talent review; the readiness scale.

## User flows
1. **Critical roles (HR leadership).** Succession → Critical Roles → Add Role: company, job title, department, site
   (optional), holder (optional: vacant), why critical, impact of loss, risk of loss with reason, review owner.
   Retire Role (reason) when it stops being critical; it stays in the history.
2. **Slate (S1, E1).** Open a role: holder with facts; successors in order with readiness, development needs, who
   proposed and when; the gaps. Add Successor (people search: name, code, job, department, site only), Change
   Readiness (note required), Move Up / Down, Remove (reason). A successor who left or is on notice is greyed with
   "Left on 3 Nov 2026" and counted as a gap until removed.
3. **Manager (S6).** Manage → Succession lists the roles they lead (see question 3). Propose Successor (readiness
   suggestion and a note) → HR leadership gets an Inbox item → Accept (readiness may change) or Decline (note). Any
   other role → 403 "This role is outside the teams you lead". Managers never see the 9-box input.
4. **Talent review (S2).** Succession → Talent Reviews → New Review: name, date, company, departments, roles (default:
   the critical roles in them), the review cycle used as input (default: the latest released or closed cycle). The
   session lists each role: holder and successors with "From <cycle>: high potential, high performance" marked Input
   Only; readiness and decisions start empty. HR leadership records decisions (readiness, add, remove, risk, note);
   each is applied to the slate and kept in the session. Close Review → read-only minutes, Download (xlsx).
5. **Staff movement (S3).** Reports → Workforce → Staff Movement: month, quarter, year or dates; by Department, Site
   or Company; one company or all. Columns: Opening, Joiners, Transfers In, Leavers, Transfers Out, Closing,
   Promotions, and a Balances tick; a total row. A number opens the people behind it. Download (xlsx).
6. **Headcount on a date (S5).** Reports → Workforce → Headcount On a Date: a past date, grouped by department, site,
   company, designation, grade, employment type, status or manager; People on That Date lists each person with
   their values that day (download).
7. **History and corrections (S5, E2).** Employee profile → Job → Employment History (HR): each period with dates and
   values, and where it came from (job change, exit, probation, edit, correction). Correct: a new date and / or values
   for one change, with a reason → the old entry stays, marked replaced; audited. A correction that would change
   today's values is refused ("Change the profile for today's value"). A back-dated job change (E2) is a new dated
   entry: every report of the periods after it changes on its next run, and the job change's audit line explains it.
8. **Time per stage (S4).** Hiring → Reports → Time per Stage: vacancy, company, from / to. Per stage in pipeline
   order (Applied, Screening, Screened, Shortlisted, Interview, On Hold): applications that left it, average and median
   days, the longest; then Selected → Offer Sent → Accepted → Joined. Rows per application; CSV.

Error states: 403 outside the roles a manager leads or without the Succession area; 409 already on this slate, the
holder as their own successor, an inactive person, a closed talent review, a correction that changes today; 422 a
future "as of" date, a period longer than 3 years, From after To.

## API contract
All under `/api`, existing error shapes. "Leadership" = who manages succession (question 2). "Lead" = a manager of
the role (question 3). The Succession area is new (part C).

| Method | Path | Who | What | Errors (new codes) |
|---|---|---|---|---|
| GET | `/succession/roles` | leadership (HR scope); a manager: roles they lead | roles with holder, counts, gaps | — |
| POST | `/succession/roles` | leadership | add a role | 422 |
| GET | `/succession/roles/{id}` | leadership; lead | the slate (audited view) | 403 `not_your_role`, 404 |
| PUT | `/succession/roles/{id}` | leadership | change the role | 422 |
| POST | `/succession/roles/{id}/retire` | leadership | not critical any more {reason} | 422 |
| POST | `/succession/roles/{id}/successors` | leadership (approved); lead (proposed) | {employee_id, readiness, note} | 409 `already_on_slate`, `holder_not_successor`, `not_active` |
| PUT | `/succession/successors/{id}` | leadership | readiness (with note), order, development needs | 422 |
| POST | `/succession/successors/{id}/accept`, `/decline` | leadership | a manager's proposal {readiness?, note} | 409 `not_proposed` |
| POST | `/succession/successors/{id}/remove` | leadership | {reason} | 409 |
| GET | `/succession/summary` | leadership | roles, with a successor, with Ready Now, gaps by kind | — |
| GET | `/succession/people?q=` | leadership; a manager who leads a role | active people: name, code, job, department, site | — |
| GET/POST | `/succession/reviews` | leadership | list / new session | 422 |
| GET | `/succession/reviews/{id}` | leadership | roles, slates, 9-box input (needs Performance view too) | 404 |
| POST | `/succession/reviews/{id}/decisions` | leadership | {role_id, kind, successor_id?, employee_id?, to?, note} | 409 `review_closed` |
| POST | `/succession/reviews/{id}/close` | leadership | close | 409 |
| GET | `/succession/reviews/{id}/minutes.xlsx` | leadership + download | the minutes | — |
| GET | `/analytics/workforce/movement?from&to&by&entity_id` | HR, Reports area | rows, totals, `balanced` | 422 |
| GET | `/analytics/workforce/movement/people?...&row&column` | HR, Reports area | the people behind one number | 422 |
| GET | `/analytics/workforce/headcount?as_of&by&entity_id` | HR, Reports area | counts on that day | 422 `future_date` |
| GET | `/analytics/workforce/people?as_of&entity_id` | HR, Reports area | people with their values that day | 422 |
| GET | `/analytics/workforce/{movement,people}.xlsx` | + download | the same as files | — |
| GET | `/job-changes/history/{employee_id}` | HR, Joining area | periods and entries | 404 |
| POST | `/job-changes/history/entries/{id}/correct` | HR, Joining change | {effective_date?, values?, reason} | 409 `changes_today`, 422 |
| GET | `/job-changes/history/needs-date` | HR, Joining area | leavers with no known last day | — |
| GET | `/recruit/reports/stage-times?vacancy_id&entity_id&from&to&format` | HR, Hiring area | stages, rows; CSV | 422 |

Workforce routes sit under `/api/analytics` (Reports area) and history under `/api/job-changes` (Joining area), so
no existing area line changes; only `/api/succession` needs the new area.

## Data model & migration
One migration `9f6c59c97811`, down `c4e6a8b0d2f4` (re-pointed to main's head before handover).
- New `employment_events`: id, employee_id (FK CASCADE), effective_date, kind (`hire` / `change` / `status` / `type`
  / `leave` / `rehire` / `correction`), `after` JSON (the keys it sets) and `before` JSON, source (`auto` /
  `job_change` / `exit` / `probation` / `hire` / `backfill` / `correction` / `reconcile`), ref_type, ref_id, note
  (the reason of a correction), recorded_by (FK SET NULL), recorded_at, replaced_by_id (FK self SET NULL),
  replaced_at.
  Index (employee_id, effective_date). Fields kept: entity_id, location_id, division_id, department_id, department
  (the name then), designation, grade_id, reporting_manager_id, employment_type, employment_status, employed.
- New `application_stage_events`: id, application_id (FK CASCADE), vacancy_id, entity_id, from_stage, to_stage, at,
  source (`live` / `backfill` / `partial`). Index (application_id, at). No column named employee_id.
- New `critical_roles`: id, entity_id (FK), title, department_id, location_id, holder_id (FK employees SET NULL; not
  named employee_id, so leadership scope is applied in the service), why, impact, risk, risk_note, owner_id, status
  (`active` / `retired`), retired_reason, reviewed_at, created_by, created_at, updated_at.
- New `successors`: id, role_id (FK CASCADE), employee_id (FK CASCADE), readiness (`ready_now` / `1_2_years` /
  `3_plus_years`), sort, development (1,000 characters), status (`proposed` / `approved` / `declined` / `removed`),
  proposed_by, proposed_at, decided_by, decided_at, decision_note, removed_reason, updated_at; one live row per
  (role, person) (partial unique index, as `uq_application_reserve`).
- New `talent_reviews`: id, name, entity_id, department_ids JSON, role_ids JSON, review_cycle_id (FK SET NULL),
  held_on, status (`open` / `closed`), owner_id, notes, created_by, created_at, closed_by, closed_at.
- New `talent_review_decisions`: id, review_id (FK CASCADE), role_id (FK CASCADE), successor_id (FK SET NULL),
  employee_id (FK SET NULL), kind (`readiness` / `added` / `removed` / `risk` / `note`), from_value, to_value, note,
  decided_by, decided_at.
- **Data steps** (plain SQL in the migration, as §73 did, with pure helpers a unit test imports): employment events
  for every employee (see Assumptions: history before go-live); stage events from the `application_stage` audit lines
  plus each application's `applied_at`; an application with moves older than its audit lines gets one `partial` event
  and is left out of the averages. Downgrade drops the six tables.

## Backend changes
**A. Employment history (S5, E2)**: new `backend/app/models/workforce.py` (the event models) and
`backend/app/services/employment_history.py`:
- One `before_flush` listener (installed from `main.py` next to `company_limits`, so the API and the scheduler
  process both have it) sees every change to the tracked fields of any `Employee`, whoever writes it (profile edit,
  job change, exits, probation, internships, hire, imports, SCIM, System Console), and writes one event per person
  and transaction (merged across flushes) with the before / after values and the company of the site. No writer is
  edited, except one new line in `job_changes.apply` that passes the job change's effective date and id (E2), and
  one in `get_current_user` that names who is signed in (the entry's `recorded_by`).
- `state_on(events, day)` and `state_at_end(events, day)` (a leaving event counts on the last working day): the fold
  every report uses, in the order written; replaced entries are skipped.
- `correct(...)`: HR's audited correction (the old entry kept as replaced; refused when today's values would change).
- A daily check at 02:30 (one new scheduler line) compares today's history with each employee row and records any
  difference as a `reconcile` event with a warning in the log, so a writer that bypasses the ORM cannot leave the
  history wrong for more than a day.
- My Data export gets the person's own employment history (new lines in `privacy.py`).

**B. Workforce reports (S3, S5)**: new `backend/app/services/workforce_reports.py`, new router
`backend/app/routers/analytics_workforce.py` (`/api/analytics/workforce`, needs `analytics.org.read`, audited
`workforce_report_viewed`). Events are read once per request in the viewer's HR scope and folded in Python. The
movement is built from each person's transitions, so it balances by construction; a unit test checks the identity on
random histories and the API returns `balanced` per row. A scoped HR sees their scope's rows. Library link entries
(new lines in `report_library.py`): Staff Movement, Headcount On a Date.

**C. Succession (S1, S2, S6, E1, N1, N2)**: new `backend/app/models/succession.py`,
`backend/app/services/succession.py`, `backend/app/routers/succession.py`.
- Access: a new area `succession` ("Succession": critical roles, successor slates, talent reviews) in `AREAS`, new
  lines only; View reads, Change manages. Built in: full HR only (assistant, payroll officer, auditor: none); new lines
  after `TEMPLATES` take the area out of the assistant, payroll and auditor templates. A custom role needs the area.
- Managers by question 3 (default: department heads for their departments, line managers for roles their direct
  reports hold); everyone else 403 `not_your_role` (S6). An employee route never returns succession data.
- Readiness is only ever set by a person's request: no code path derives or defaults it, the 9-box is returned in a
  separate `input` block, and the people search and slates never carry date of birth, age, gender, nationality or
  marital data (N2, a unit test checks the keys).
- Every open of the role list, a slate, the summary or a review writes `succession_viewed` (N1); changes write
  `critical_role_saved`, `critical_role_retired`, `successor_added`, `successor_proposed`, `successor_accepted`,
  `successor_declined`, `successor_readiness_changed`, `successor_removed`, `talent_review_saved`,
  `talent_review_decision`, `talent_review_closed`.
- Inbox: managers' proposals for leadership (new lines in `services/inbox.py`); a notification to leadership; never
  a message to a successor or holder. Retention: a person's successor rows are deleted when they are anonymised (new
  line in `retention.py`).

**D. Stage history (S4)**: new `backend/app/services/recruit_stage_history.py`: a `before_flush` listener on
`Application.stage` (new applications too) writes `application_stage_events`; `stage_times(...)` registered as
`REPORTS["stage-times"]` (one new line in `recruit_reports.py`), so the existing router serves it with the same
filters, HR scope and CSV.

**E. Wiring**: `main.py` includes the two new routers (new lines); `models/__init__.py` imports the new models;
app notes for the new pages (`what` ≤ 120 characters, ≤ 3 tasks).

**F. Docs**: roadmap §74 (as built), tester notes at the end of `AGENTS.md`, ADR 0008 (effective-dated employment
history as events caught at flush time), ADR 0009 (succession data: its own area, manager reach, never shown to the
person, the 9-box as input only).

## Frontend changes
HR and manager screens in English, like the other HR screens; the Inbox label in 10 languages.
- New `frontend/src/pages/Succession.jsx` (lazy): tabs Critical Roles, Talent Reviews, Summary (leadership); a
  manager sees My Roles only. Role page: holder card with facts, successors list (readiness chips with words, not
  colour alone), gaps panel, Add Successor / Propose Successor dialogs (shared `Modal`, `Field`, `ConfirmDialog` for
  Remove), talent review session page with the Input Only column. Phone: cards.
- New `frontend/src/pages/WorkforceReports.jsx` (lazy): Staff Movement and Headcount On a Date, period and grouping
  pickers, the balance tick, drill-down drawer, downloads.
- `frontend/src/pages/EmployeeDetail.jsx`: Employment History card in the Job tab (HR) with Correct (new lines).
- `frontend/src/pages/hiring/Reports.jsx`: Time per Stage section.
- `Sidebar.jsx` (Succession under Manage → People with the `succession.open` marker; Workforce Reports under
  Insights), `App.jsx` routes, `Inbox.jsx` kind, `i18n/messages/inbox.js` (10 languages): new lines only.
  `build-app-map --check` after the Sidebar change.

## Security considerations
- Succession is the most sensitive people data in the app: its own area, full HR only by default, manager reach
  limited and tested both ways (S6), every view audited (N1), no employee route, not in My Data or the AI tools.
- The talent review shows performance data only to leadership who may also see performance (custom roles need the
  Performance area too, else "Needs Performance access").
- History corrections only through one audited route; nothing deletes an event. The HR scope applies to every report
  and slate (scoped HR sees only their people).

## Observability
Audit: as listed in part C, plus `workforce_report_viewed` (report, dates, grouping), `employment_history_corrected`
(before / after, reason), `employment_history_reconciled` (count). Logs: the daily check's differences, backfill
counts in the migration output.

## Tasks
- [x] 1. Migration and models, with both data steps; up / down / up on a throwaway Postgres 16; `compare_metadata`
      clean; backfill helpers unit-tested.
- [x] 2. A: listener, dated hints, fold, corrections, daily check, My Data — unit tests (each writer listed in Context
      leaves the right event).
- [x] 3. B: movement, headcount and people on a date, drill-down, xlsx, scope — unit tests (balance on random
      histories; S5 dates).
- [x] 4. C: roles, slates, proposals, reviews, gaps, access area, manager reach, audit, Inbox, retention — unit tests.
- [x] 5. D: stage listener, backfill from the audit log, stage-times report — unit tests.
- [x] 6. Frontend: Succession, Workforce Reports, Employment History, Time per Stage, Inbox, Sidebar, routes; app
      notes and map; build, i18n and contrast checks.
- [x] 7. Playwright (one worker, 5205 on this branch's images): leadership role → successor → slate; manager propose
      → accept; other manager 403 (API); talent review with input only; movement balances; headcount on a date after a
      dated change; time per stage; desktop and phone; axe on four pages.
- [x] 8. Looked at in a browser (Playwright's Chromium: desktop, phone, Arabic and the Inbox chip; Claude in Chrome
      was not available in this session).
- [x] 9. Merge the latest main, re-point `down_revision`, full unit suite; roadmap §74, `AGENTS.md`, ADRs.

## Test plan
| Criterion | Level | Cases |
|---|---|---|
| S1 slate | unit + Playwright | role with holder and two successors: view lists role, holder, successors, readiness, gaps; vacant role; no Ready Now → gap |
| S2 input only | unit | review shows the latest released cycle's box per person; deciding readiness leaves the 9-box untouched and nothing copies it; a newer released cycle changes the input, not the decision; custom role without Performance gets no input |
| S3 movement | unit + Playwright | joiners, leavers (last day inside, on the last day, on the day before), transfers both ways, join and leave in one period, a rehire, a back-dated transfer: opening + joiners + in − leavers − out = closing per department and in total; random histories always balance |
| S4 stage times | unit | each move stored with its time (screen, Meera, manager shortlist, erase); averages per stage; partial backfill left out and counted; offer and join steps |
| S5 as of | unit + Playwright | type changed from 1 June: as of 31 May old type, as of 1 June new; status probation → confirmed → notice → exited by date; headcount on a date matches the people list of that date; future date 422 |
| S6 reach | unit | manager of another department: 403 on slate, propose, accept; department head and line manager allowed; an employee gets 403 on every succession route |
| E1 successor leaves | unit | successor exits: greyed with the date, gap counted, coverage drops |
| E2 back-dated | unit | job change dated two months back: the event carries that date, last month's movement changes, the job change's audit line names the date |
| N1 | unit | each view writes `succession_viewed`; assistant, payroll officer, auditor 403; custom role without the area 403, with View read-only |
| N2 | unit | no readiness without a request value; payloads carry no date of birth, age, gender, nationality |
| History | unit | every writer in Context makes the right event; correction keeps the old entry; a correction changing today refused; the daily check records a raw SQL change |
| UI | Playwright | the journeys in task 7 |

## Risks & rollout
- **The listener runs on every flush.** It returns at once when no `Employee` has a tracked field changed; payroll and
  attendance flushes are not affected. A unit test times a 500-person import with and without it.
- **History before go-live is rebuilt**, not recorded: employment type changes before it are unknown; the
  Needs a Leaving Day list lets HR fix the rest by correction.
- **Shared files** (new lines only): `models/__init__.py`, `main.py`, `core/access_areas.py`, `core/dependencies.py`,
  `services/inbox.py`, `services/job_changes.py`, `services/recruit_reports.py`, `services/privacy.py`,
  `services/retention.py`, `services/report_library.py`, `scheduler.py`, `ai/app_notes.json`, `ai/app_map.json`
  (regenerated: build it again after merging main), `App.jsx`, `Sidebar.jsx`, `pages/Inbox.jsx`,
  `pages/EmployeeDetail.jsx`, `pages/hiring/Reports.jsx`, `i18n/messages/inbox.js`; roadmap and `AGENTS.md` at the
  end. Nothing shared is renamed or deleted.
- **Merge order 8, 9, 10:** this branch merges first; phases 9 and 10 re-point their revisions at `9f6c59c97811`.
- **Rollout:** 5205 suites on this branch → 5215 for the tester → 5195; 5185 only on the owner's go. Rollback: code
  revert and downgrade (drops the six tables; nothing else changes).

## ADRs needed
- 0008: effective-dated employment history as events caught at flush time (not a column per field, not snapshots).
- 0009: succession data access: own area, manager reach, never shown to the person, the 9-box as input only.

## As built (2026-12-25)
Built as planned, with these changes found while building (each in the code and its tests):
- **The new-joiner rule** applies only when the joiner's joining day is within 31 days of the hire being recorded:
  an import of long-serving staff at go-live gets its later changes dated the day they are made.
- **Start-up check:** `seed.py` and scripts write employees without the app's listener, so the daily check also runs
  one minute after the scheduler starts (a fresh install's people get their first entry then).
- **`GET /api/succession/options`** gives the role and review forms their companies, departments, sites and released
  review cycles, so a custom role with only the Succession area needs no other area.
- **The Inbox item** for a manager's proposal only opens the role: accepting needs the readiness, declining a note.
- **Move Up / Down** swaps a successor with their neighbour on the server (`move: up | down`), numbering the slate 1..n.
- **Tests that needed a line each:** `test_hr_access_roles` counts 21 areas; the hiring reports' empty CSV header for
  `stage-times` lists the per-stage day columns.
- **Checked:** unit tests (`test_workforce_history.py`, `test_workforce_reports.py`, `test_succession.py`, and the
  full suite with `PORTAL_MODE=all_roles` as the main folder's `.env` has it); `test_pg_workforce_p8.py` and
  `test_pg_hardening_66_6.py` on PostgreSQL 16; vite build (main script +2 KB), i18n, contrast, app map; Playwright
  `succession_workforce_p8.spec.js` (6 tests, desktop with phone widths and axe) on 5205 with this branch's images,
  plus the Arabic layout and Inbox chip; Claude in Chrome was not available in this session, so the look was checked on
  Playwright's Chromium screenshots.

