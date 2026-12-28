# Plan: Phase 12, the buildable leftovers after phase 11

## Context

After phase 11 (§77, branch `feat/sop-leftovers-p11`, handed over unmerged) the gap analysis
(`docs/plans/2026-12-24-sop-gap-analysis.md`) still lists items that need no client answer. The owner asked on
2026-12-28 to plan and build them ("yes and start building"), as one block tested at the end. Requirement and
acceptance criteria: `docs/requirements/sop-leftovers-p12.md`.

Reserved numbers (memory note on parallel phases): roadmap **§78**, ADRs **0017-0020**, alembic revision
**`f9e35230ae45`** with down_revision **`752eb7d96f80`** (main's head; re-pointed to `1a9a4798ecac` when phase 11
is merged first). Worktree `../new-hrms-p12`, branch **`feat/sop-leftovers-p12`** from `main` 0f64bac.

Not in this phase: phase 11's four small UI follow-ups (built on phase 11's own branch, which is not committed yet);
everything that waits for the client or a vendor (CCTV detection model, ISO 20022 / host-to-host, 99.9 %,
connectors, SV University enrolment and sign-in); the virus scanner setting (`CLAMAV_HOST` is configuration).

Corrections found while planning (the gap table was older than §70 and §73): run dates per channel post, posts
closed at `closes_on` / `runs_to` and the vacancy's extension history already exist (§70); reconciliation already
covers off-cycle and Gulf pay (§73); the Report Builder already draws bar, line, pie and number charts.

Defaults keep today's behaviour: no approval route means today's built-in steps; no restricted cases; templates
without approval stages; live video through the HRMS ("relay") until HR picks the gateway. The audit chain and the
statement import are on for everyone (they change nothing a person does).

## A. Approval-route designer (ADR 0017)

Today each module codes its own steps (research 2026-12-28): leave is manager then HR when `leave_policy.needs_hr`
says so; overtime and corrections one manager step (`timesheet_service.ensure_can_decide`); expense claims manager
then HR/Finance (`expenses.manager_decide` / `hr_decide`). Headcount plans (`services/manpower.py`) already copy
configurable levels onto the plan at submit (`approval={levels, step, history, since}`, editor in
`pages/Manpower.jsx` ~346-396): the pattern to reuse.

- **Tables.** `approval_routes` (id, kind, entity_id null = every company, name, conditions JSON
  `[{field, op, value}]`, steps JSON `[{name, who, people}]` 1-5 steps, priority, active, created/updated by/at) and
  `approval_flows` (id, kind, item_id, employee_id, route_id, route_name, steps JSON copied at submit, step, history
  JSON `[{step, by, as, action, note, at}]`, since, status open / approved / rejected / cancelled; unique
  (kind, item_id)). `employee_id` lets `org_scope` filter flows like any other table.
- **Kinds wired:** `leave` (with WFH and short leave, which are leave types), `overtime`, `correction`, `expense`
  (claims). Conditions per kind come from a code list of facts (e.g. leave: days, leave type, paid; overtime: hours;
  expense: amount, category); operators eq, ne, in, gt, gte, lt, lte reuse `workflow.matches`.
- **Who:** `manager` (reporting manager and their stand-ins), `skip_manager`, `department_head`
  (`Department.head_id`), `hr` (HR covering the person with the module's area, `org_scope.hr_covering`),
  `finance` (HR with the pay area covering the person), `people` (named managers or HR: the endpoints need the
  manager or HR role). A step that finds nobody, or only the requester, goes to HR covering the person.
- **Flow.** At submit the first matching active route (company first, then all companies; by priority) is copied
  into a flow; no match keeps today's code path untouched. Only the current step's approvers decide; HR covering
  the person may step in on the current step (history says "stepped in"), never on the whole route at once. Approve
  moves to the next step and tells its approvers; the last approval runs the module's own final approval (balance,
  notifications, webhooks as today); a reject at any step runs the module's reject. Withdrawing the request cancels
  the flow. The request keeps its status values (`pending`, `pending_hr`, `submitted`; 27 files read them); a
  routed request is `pending_hr` only while an HR or Finance step is current.
- **Every way in** goes through the same check: web approve/reject, bulk approve, the Inbox, WhatsApp approval
  (`wa_selfservice` → `approve_leave`) and AI tools.
- **Inbox and reminders.** One Inbox contributor lists routed requests for the current step's approvers (with the
  module's own approve/reject actions); the built-in team lists skip requests that have an open flow. SLA reminders
  and escalation work per step (`ApprovalReminder.level = step * 10 + 1 / + 2`, no schema change). Bug fixed on the
  way: `SlaIn` (`routers/workflow.py`) accepted only leave, overtime and correction, so HR's settings for the other
  kinds were silently dropped.
- **UI.** Workflow page, new HR tab "Approval Routes": list by kind, editor (name, company, conditions, steps with a
  shared steps editor taken out of Manpower's level editor so both use one component), switch on/off, priority, and
  "Try a Request" (an employee and the facts → the route and the people at each step). Request detail for managers
  and HR shows the steps (done, current, next). The employee sees "Step 2 of 3: Department Head" on their own
  leave and expense claim (10 languages).

## C. Per-case HR access (ADR 0018)

Sensitive cases today: discipline cases (`services/discipline.py` `role_of`, handlers = `hr_covering(emp,
"relations")`), grievances (helpdesk tickets in a confidential category; `helpdesk.grievance_ids` / `is_handler` /
`can_see`) and confidential exits (§69, `routers/exits.py` `_may_see` lets any HR admin see them). There is no
POSH, whistleblower or investigation model.

- **Table** `case_restrictions` (id, kind discipline / grievance / exit, case_id, people JSON of employee ids,
  reason, created/updated by/at; unique (kind, case_id)). One shared service `services/case_access.py`:
  `restriction(kind, id)`, `may_see(db, kind, id, user)`, `hidden_ids(db, kind, user)`, `named(db, kind, id)`.
- **Rules.** An HR person who can see the case restricts it to named HR people, with a reason; the list must hold
  themselves and at least one HR Head (approvals by an HR Head still work). Others in HR then get 404 and do not see
  it in lists, exports, files, Inbox, calendar, or in the person's case history. Parties by role keep access
  (subject, inquiry officer, appeal authority, raiser, the person leaving). Notifications and approvers come only
  from the named people. Only a named person changes or lifts it; every change is audited. If no named person is
  still active, HR Heads covering the person see it again (never orphaned).
- **Leaks closed too:** `discipline.history()` inside each case view; audit views (`routers/audit.py`
  `masked_details`) and the evidence pack hide the details of rows about a restricted case from people not named;
  confidential exits' recipients (`exits._hr()`).
- **UI.** A "Restrict Access" card on the discipline case, the grievance ticket and the exit detail (HR, English):
  on/off, people picker, reason; a "Restricted" chip in lists for the named people.

## V. Performance approval stages and versions

- **Stages.** `review_templates.stages` JSON: up to 3 approval stages between the manager's review and "ready"
  (`[{key, name, who skip_manager / department_head / hr / people, people}]`; the shared steps editor). Empty = today.
  `review_forms.approval_step` and `approval_history`; a new form status `approval`. The manager's submit goes to
  the first stage; approve moves on (the last one makes the form `ready`); return sends it back to the manager with
  a comment and the stages start again on the next submit. HR may step in. Inbox items for approvers. Calibration,
  release and the counts treat `approval` like an unfinished form.
- **Versions.** `review_form_versions` (form_id, part self / manager, number, data JSON, action draft / submitted /
  returned, by, at): written on every save and submit; a draft by the same person within 10 minutes replaces their
  last draft version. HR sees the history and compares two versions; each author sees their own part's history.
  The self submit is audited (it was not).

## H. Audit hash chain (ADR 0019)

- `audit_logs.prev_hash`, `row_hash` (64 hex, nullable; adding them is a catalogue change on Postgres, the
  append-only trigger is not touched) and a partial unique index on `prev_hash` (a fork fails). Rows already there
  stay unchained: the daily seals cover them. The first chained row's `prev_hash` is 64 zeros (only one can exist).
- Chained when written, in a `before_insert` event on `AuditLog` (so `log_action` and any direct insert are
  covered): on Postgres take `pg_try_advisory_xact_lock` in a short bounded retry (about 2 s; never a blocking
  wait: `performed_by` is a foreign key, so a blocking lock could deadlock with a caller holding that employee's
  row), read the newest `row_hash`, compute `sha256(prev_hash | canonical row)`, keep the running head in the
  session for several rows in one flush. If the lock is not had in time the row is written unchained, never lost,
  and the verifier reports it. SQLite needs no lock.
- Canonical row: timestamp (set in the event), performed_by, system_user_id, action, details as stored
  (normalised JSON), ip, user agent (cut to its 400 characters: a longer one failed the insert on Postgres and lost
  the caller's work, a bug fixed here), status, resource type and id.
- `verify_chain(from_id)`: each row's own hash, and each `prev_hash` equal to the previous chained row's hash;
  reports OK or the first bad row (changed, missing, fork, unchained). Retention's trim (after 7 years, legal hold
  kept) records an anchor row in a new append-only table `audit_chain_anchors` so a trimmed start is not a break.
  The nightly seal job verifies since the last check and its mail includes the chain head. Controls page: chain
  status and "Verify Now"; the evidence pack carries the hashes.

## B. Bank statements and automatic "sent" (payroll to bank)

- **Tables.** `bank_statements` (entity_id, account masked, file name, format csv / xlsx / mt940 / camt053, sha256
  unique per company, period, opening and closing balance, stored file encrypted, counts, uploaded by/at) and
  `bank_statement_entries` (statement_id, value date, amount, debit or credit, reference, narration, a unique key
  per company so overlapping statements add nothing twice, match kind line / batch / return / none / ignored,
  payout_line_id, batch_id, matched by (null = automatic), at, note).
- **Formats.** Bank CSV / XLSX through `bulk_import.read_rows` with common Indian bank headers found by themselves
  (date, narration, reference / UTR, debit / withdrawal, credit / deposit) and a saved column map per company when
  they are not; MT940 (`:25:` account, `:61:`, `:86:`, balances); camt.053 with `defusedxml`. The statement's
  account must be the company's paying account when the file names one.
- **Matching** (on upload, and again on request), first hit wins: `HRMS{line id}` or the UTR in the reference →
  that line; one debit equal to a batch's file total (to the currency's decimals) near its pay date → the batch;
  amount plus the payee's name or account's last 4 digits, only when exactly one line fits → that line. A matched
  line in a sent batch becomes paid with the statement's date and reference (the batch moves on as today); a batch
  still `approved` becomes sent. Credits that fit a paid line (amount, name / reference, within 45 days) are flagged
  as a possible return for a person to check; nothing changes by itself. Unmatched debits wait: pay HR matches by
  hand, unmatches, or marks "not payroll", with a note; all audited.
- **Sent.** `payout_batches.sent_how` (manual / response / statement). Mark Sent by hand needs the bank file to have
  been made (`file_sha256`); a bank response file uploaded while the batch is `approved` first marks it sent.
- **UI.** Payroll → Payouts: a "Bank Statements" view (upload, list, entries with match state, match by hand) and on
  each batch "Debited per statement". Reconciliation shows statement totals against file totals.

## R. Reports: movements and trend

- A **movements** dataset in `report_datasets.py` over `EmploymentEvent` (live rows only, `replaced_by_id` null),
  outer-joined to `JobChange` through `ref_type` / `ref_id`: movement joiner / rejoiner / leaver / promotion /
  transfer (department, site or company changed) / other change; the date (a leaver counts on the day before, as in
  §74); from/to department and site; designation; source. Person columns stay today's values (owner's decision in
  §74). Registered like the other extra datasets (area, the dataset tests); library entries Movements by Month,
  Transfers, Promotions.
- **Months without rows** show as 0 when a report is grouped by month inside a date filter (`report_engine`).
- **Headcount trend:** `workforce_reports.trend(from, to)` (opening, joiners, leavers, closing per month; events
  loaded once), `GET /analytics/workforce/trend`, a Trend tab on Workforce Reports with a chart (the existing
  `ReportChart`) and a table, downloadable.

## K. Recruitment campaigns

- `recruit_campaigns` (entity_id, name, purpose, starts_on, ends_on, budget and budget per channel JSON, currency,
  status planned / running / ended / cancelled, owner, close posts at the end (default yes), date_changes JSON,
  created/updated by/at), `recruit_campaign_vacancies` (campaign, vacancy; unique pair) and
  `applications.campaign_id` (set when an application comes in for a vacancy in a running campaign; the latest
  started one wins).
- The campaign page: spend (its vacancies' channel posts and agency fees in its dates) against budget per channel,
  applications by source, shortlisted, hired, cost per hire. A later end date needs a reason (history kept, like a
  vacancy's). The recruitment job (every 10 minutes) starts and ends campaigns by date; at the end the live posts
  of its vacancies close unless the vacancy is in another running campaign or the campaign says not to; the owner
  is told. Hiring tab "Campaigns" (HR); vacancy page shows its campaigns; Hiring Reports gets "By Campaign".

## L. Live video kept out of the HRMS (ADR 0020)

Today `/face/stream` relays the model's frames (base64 JPEG in JSON over a WebSocket) through the HRMS, and the
Devices page polls a snapshot through the HRMS every second. There is no media gateway.

- Setting `face_live.mode`: `relay` (today, default) / `gateway` / `off` (Group HR, audited). `face_servers.gateway_url`
  and a sealed `gateway_secret` (a WHEP server at the site, e.g. MediaMTX on the face box; the secret is never
  returned), `cameras.live_path` (the stream name on the gateway).
- **Gateway:** the browser makes a WebRTC offer and sends it to `POST /api/face/live/{camera_id}/whep`; the HRMS
  checks the viewer's rights (as for snapshots today), audits the view (once per viewer, camera and 10 minutes),
  forwards the offer to `{gateway_url}/{live_path}/whep` with the credential and returns the answer and a signed
  session handle (for the hang-up). The video itself goes from the gateway to the browser; the HRMS carries only
  the connection text. No new browser origin, so the page's content policy does not change.
- With `gateway` or `off`, `/face/stream` refuses and the pages stop polling snapshots every second; one picture
  for enrolment still works. A sample gateway config and setup notes go in `deploy/` and the runbook.

## Migration `f9e35230ae45` (one, additive, reversible)

Tables: `approval_routes`, `approval_flows`, `case_restrictions`, `review_form_versions`, `audit_chain_anchors`,
`bank_statements`, `bank_statement_entries`, `recruit_campaigns`, `recruit_campaign_vacancies`. Columns:
`review_templates.stages`, `review_forms.approval_step`, `review_forms.approval_history`, `audit_logs.prev_hash`,
`audit_logs.row_hash` (+ partial unique index), `payout_batches.sent_how`, `applications.campaign_id`,
`face_servers.gateway_url`, `face_servers.gateway_secret_enc`, `cameras.live_path`. `audit_chain_anchors` joins the
append-only tables (trigger, runtime login rights in `db_roles.AUDIT_TABLES`). Settings that are JSON need none.

## Build split

Five build agents in the worktree, one per area, each owning its files and writing its own tests and e2e spec:
A; C + H; V + R; B + K; L. Claude writes the migration, the PostgreSQL test, the docs (requirement, ADRs, roadmap
§78, AGENTS.md, app notes, gap status) and runs the checks at the end.

Shared files (`models/__init__.py`, `services/inbox.py`, `pages/Inbox.jsx`, `i18n/messages/inbox.js`, `main.py`,
`App.jsx`, `HiringLayout.jsx`, `report_datasets.py`, `scheduler.py`): read again just before editing, add a new
line next to the related entries, never reformat or reorder existing lines.

## Verification

- Backend: a test file per area (`test_p12_approval_routes.py`, `test_p12_case_access.py`, `test_p12_audit_chain.py`,
  `test_p12_performance.py`, `test_p12_reports.py`, `test_p12_bank_statements.py`, `test_p12_campaigns.py`,
  `test_p12_live_video.py`); a PostgreSQL test (`test_p12_pg.py`: model/migration match, up and down, the chain under
  two concurrent writers, the append-only trigger on the anchors); then the full unit suite (log to a file).
- Frontend: `vite build`, `check-i18n` (copy outside the spaced path), `check-contrast`, `build-app-map --check`.
- E2E: one spec per area (`p12_*.spec.js`) plus the related older specs (leave, overtime, corrections, expenses,
  workflow, manpower, discipline, helpdesk, exits, performance, report builder, workforce reports, payouts,
  hiring, devices, face) on a fresh 5205 stack with one worker, desktop and `@mobile`; `down -v` after.
- Screens looked at in Chrome at 1440 and 390 px (screenshots).
- Handover: staged on the branch with the commit command; the owner commits, pushes and merges (phase 11 first).

## As built (2026-12-28)

Built as planned by five agents (A; C + H; V + R; B + K; L), integrated by Claude. Decisions made while building:
- **Approval routes:** routed Inbox items reuse the kinds leave, overtime, correction and expense (subtitle "step 2 of
  3: Department Head"); a routed leave is not decided on WhatsApp's list (decided in the app); a leave with an open
  eligibility warning keeps the built-in steps; a route for every company is Group HR's; stand-ins count for the
  skip-level step too; an expense route may end at a manager step (HR's approval code runs at the last step); a claim
  sent again starts its flow over; the requester never decides, except a company's only HR person (audited).
- **Per-case access:** only confidential exits and confidential grievances can be restricted, plus any discipline
  case; a grievance's named people may include committee members who are not HR; an assignee left off the list is
  unassigned with an internal note; exit journey tasks stay with their task owners (they need them); the exits
  report hides a restricted exit from viewers not named (the report context now knows its viewer).
- **Audit chain:** the nightly check never moves past the newest sealed row, so a row changed after a check is found
  again; an unchained row is alerted once, then passed over by later nightly checks (`verify_chain` still reports it).
- **Performance:** a small Review Templates panel on Performance → Cycles (there was no template editor in the UI);
  stages may change on a template in use (each review takes them when its manager sends it); a person's own
  self-review versions are in My Data, not the manager's drafts.
- **Bank statements:** `bulk_import.sheet_rows` reads a sheet without looking for headers (a bank table can sit under
  a preamble); entries also keep the company, the rule that matched and what the match changed (an unmatch puts a
  paid line back); Confirm Return (a person's choice) moves a returned line to a new batch; a camt.053 entry that
  bundles many payments matches a batch by its total.
- **Campaigns:** a post's cost counts when its start falls in the campaign's dates; costs in another currency are not
  added; Google job posts are not closed at the end (they follow the careers page); the vacancy's date history code is
  shared (`keep_date_changes`).
- **Live video:** the gateway sign-in is sealed with `secretbox` like the face model's other secrets; the hang-up
  handle is an HMAC-signed token (12 h, for its viewer only) and goes only to the gateway's own address; gateway
  errors come back as 502 / 504 (never 401, which would sign the browser out); the gateway fields are on HR's Face
  Models tab; the live mode radio keeps the choice at once and goes back on an error.
- **Shared files:** new lines only. In `app_notes.json` the `/hiring` and `/exits` words were left alone because §77
  changes those lines; add "campaign" to `/hiring` after the merge.

Checks:
- **Backend unit tests:** new `test_p12_approval_routes.py` (18), `test_p12_case_access.py` (8),
  `test_p12_audit_chain.py` (10), `test_p12_performance.py` (11), `test_p12_reports.py` (11),
  `test_p12_bank_statements.py` (14), `test_p12_campaigns.py` (6), `test_p12_live_video.py` (33). Changed older tests:
  `test_bank_controls_p7.py` and `test_sweep_money.py` (Mark Sent needs the file), `test_recruit_fg.py`,
  `test_report_datasets.py`, and `test_offboarding_69.py` (its abandonment test failed on Mondays). Full unit suite:
  3187 passed, 25 skipped (the PostgreSQL ones, run below).
- **PostgreSQL 16:** `test_p12_pg.py` (7): no model differences; the anchors append-only; a fork refused; four writers
  at once make one unbroken chain of 100 rows; a writer that cannot get the lock in about 2 s writes its row unchained;
  the login check covers the anchors; down and up. The 18 older PostgreSQL tests pass on the new chain. The migration
  was written from alembic's comparison against `752eb7d96f80`.
- **Frontend:** `vite build` passes, main script 1,032,829 bytes (as before; new screens are lazy); `check-i18n`,
  `check-contrast` and `build-app-map --check` (94 pages) pass.
- **Playwright on a fresh 5205 stack** (images of this branch, one worker): the five p12 specs 22 desktop tests and 3
  phone tests pass; 27 related older specs 110 passed. The 2 failures are not from this phase: `manpower` needs the
  Production and Quality departments (passed, 4 of 4, once they were added) and `leave_types_38`'s cancel test picks
  today's date in the last week of December (`nextMonday` steps back into the year). `page_scroll` and `a11y` pass.
- **Looked at in Chrome** at 1440 and 390 px, no page errors or sideways scroll: Approval Routes (list, editor, phone),
  Audit Row Chain, Review Templates, Headcount Trend (desktop, phone), Bank Statements, Campaigns and a campaign
  (desktop, phone), Live Video and the Video Gateway form, the case register with the Restricted chip.

Not done here: the commit, push and merge (the owner's; §77 first, then re-point `down_revision` to `1a9a4798ecac`
and the PostgreSQL test's `DOWN`), the 5215 update and the 5195 deploy (on the owner's go).
