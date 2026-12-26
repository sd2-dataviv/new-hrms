# Plan: Learning nudges and an outside LMS (Phase 9)

- **Date:** 2026-12-25
- **Status:** Built (owner's OK, 2026-12-25); see "As built" at the end and roadmap §75. Branch `feat/learning-nudges` (worktree `../new-hrms-p9`, from `fbe9ebc`)
- **Related:** `docs/requirements/learning-nudges.md` (criteria L1-L6), `docs/plans/2026-12-24-sop-gap-analysis.md`
  (section 7, Phase 9), roadmap §67 (the outside-link fix: HR presses Mark Completed). Reserved numbers: roadmap §75,
  ADRs 0010-0011, alembic revision `85226480d5d7` (down `c4e6a8b0d2f4`).

## Context
The client wants their LMS ("SV University") to recommend courses and remind staff by e-mail, so that more people
finish. Checked in the code (base `fbe9ebc`):

**The in-house LMS**
- Courses, items, rules, assignments, quiz attempts and classroom sessions (`backend/app/models/learning.py`).
  Courses (and so any course setting) are shared by all companies of the install; tables with `employee_id` are
  scoped for HR heads by `backend/app/services/org_scope.py`, which also refuses a scoped HR's writes for people
  outside their companies (`_check_writes`, :379).
- A pass comes from four callers of `pass_assignment` (`services/learning.py:1219`), none recorded on the
  assignment: going through a course with no quiz (`mark_seen`, :1134), HR's Mark Completed with a note for a link
  course with no quiz (§67, `hr_marks` :1140, `mark_completed` :1158), the quiz (`submit_quiz`, :1207), a trainer's
  session mark (:1565). Sources of an assignment: `rule, hr, manager, journey, session, renewal`
  (`models/learning.py:32`). An employee can open only courses given to them (`may_open_course`, :671).
- No "mandatory" flag: only a category and `required_before_work`.

**Reminders today**
- Fixed: 3 days before, on the day, the day after the due date and then on due + 7, + 14 … while overdue, once each
  (`reminder_level` :1762 is `10 + days overdue // 7`; `run_daily` :1775; once-guard `_once` :1752 on
  `ApprovalReminder` kind "course"). With the first overdue reminder the manager hears once, in-app only (:1793). A
  link course whose items were all opened gets no more reminders (§67). Renewals 30 days before a certificate ends
  (:1797-1818, the "renew" message always goes).
- Channels: in-app (`notify` with event `training_due`, which also pushes to the phone, `services/push.py:43`) and
  WhatsApp / SMS for people who said yes (`messaging.notify_employee`, `services/messaging.py:1251`). No e-mail, no
  HR-set cadence, no opt-out, no escalation to HR. The text is fixed, in 10 languages (`MSG`, `learning.py:63`).
- `run_daily` runs inside the hourly journeys job (`backend/app/scheduler.py:507`, :860): the first run after
  midnight sends the day's reminders.
- The senders save and undo the caller's session: `notify_employee` commits (:1279) and rolls back on error (:1292),
  `notify_email` commits (:1349, :1358), `notify` rolls back on error (`services/notification_service.py:63-65`).

**Delivery data**
- WhatsApp / SMS / e-mail each write a `MessageLog` row (`models/messaging.py:14`; status `queued / sent / failed /
  test / skipped`, `delivered` from the Android phone and the Indian SMS aggregator). `notify_employee` returns
  None without saying why (no phone, no yes, event off, :1259-1269). E-mail goes through `messaging.notify_email`
  (:1338); with SMTP not set up it logs `failed` (:1355-1357); SMTP gives no delivery receipt.
- Meta's WhatsApp status webhook keeps only `failed` (`services/wa_selfservice.py:2690`); `delivered` and `read`
  are dropped. Twilio sends no status callback (no `StatusCallback`). In-app notifications have `is_read`; push has
  no per-message record.
- No report of reminders. `learning.report` (:1691) counts assignments, passes, overdue, expiring.

**Recommendations: what data exists**
- Designation (free text) and department on the employee; the employee's own goals with category `development` /
  `training` (`models/goal.py:9`); PIP goals (the employee does not see a PIP waiting for HR,
  `services/performance.py:1147`). The manager's rating per competency is never shown to the employee
  (`services/performance.py:1128-1130`), so it cannot be a reason shown to them.
- Courses carry nothing to match on except title, description, category and one skill.

**Outside systems and settings**
- No LMS connector. Central Settings (roadmap §57) hold the install's servers and keys for the system root, sealed
  with `secretbox`, never returned, checked before saving (`services/central_settings.py`,
  `routers/system_settings.py`, `frontend/src/pages/system/Settings.jsx`); HR sees "Set by your system admin".
- Patterns to reuse: the job-portal connectors' test-replaceable `client_factory` (`services/job_connectors/base.py`),
  `central_settings.check_host` (private servers allowed, link-local and metadata refused) and `scrub` (errors
  without the address), the claim-by-update lease (`services/webhooks.py:242`), the sheet reader
  `bulk_import.read_rows(columns=…)` (10 MB), `org_scope.hr_covering(db, emp, "learning")` for the HR who cover one
  person, `location_service.local_time` for site time, `messaging.mail_addresses` and `central_settings.email_ready`.

## Owner decisions (2026-12-25)
Asked with AskUserQuestion; the owner took the recommended answer each time.
1. **Scope:** all six criteria **in one block**, tested at the end (parts A to F are only the build order).
2. **LMS connector:** a **general REST connector with field mapping plus CSV / Excel import**; the file import works
   when the LMS has no API.
3. **Mandatory:** a **Mandatory switch per course**, on by default for safety, induction, compliance, POSH, conduct,
   privacy, security and "before work" courses.
4. **Opened:** **opened from the message's link** (app, e-mail, WhatsApp, SMS); no e-mail tracking pixel.
5. **Escalation timing** (asked after the review): "after N overdue reminders" goes **one interval after the Nth
   reminder** (in the example: reminders due + 1 and due + 4, HR on due + 7).
6. **Review results** (asked after the review): **not used** in recommendations (the employee never sees the
   manager's rating per competency).
7. **Go-ahead:** the plan with the review's changes, OK to build (2026-12-25).

## Architecture review (2026-12-25)
Verdict: approve with changes. Taken into this plan after checking each point in the code:
- **Once per step, for real:** claim first (insert the step's rows as `sending` and commit; a clash on the unique key
  means another run has it), then send, then save the result. The senders commit and roll back the session, so the
  claim must be committed before any send. A `sending` row left over an hour becomes `failed` and is never re-sent.
- **Company scope:** rules and courses are install-wide, so rules and the install-wide LMS actions (sync, map,
  import, pick a person) are for group HR. Run Now, Sync Now and Import run in a background thread on a fresh session
  (one at a time, a lease row), so a scoped HR's request never writes other companies' rows and a long e-mail run
  never holds the request; Run Now sends only for the asking HR's own people. The page polls the run's state.
- **The switch from the old reminders:** the migration copies the old "course" once-guard rows of open assignments
  into the new log (`legacy`, left out of the report), so nobody gets a step or a manager note twice. The engine
  never reads `ApprovalReminder`. Standard's weekly overdue days move by one day (written down below).
- **Catch-up:** a learner step counts as sent once any of its channels went, so a channel added to a rule starts at
  the next step; each escalation goes once per assignment whoever the recipient is then.
- **LMS cursor:** the LMS's updated-since filter when it has one, else the last good run's start minus 48 h, plus a
  daily re-read of 30 days; a page budget per run with saved progress; next-page links only on the same host; the
  address checked on every request (after DNS) and the bytes read capped. An older completion never passes an open
  renewal; completions older than 7 days send no "Training passed".
- **No review data the employee can't see:** the review-competency reason is dropped (decision 6); PIP goals only
  when the employee can see the PIP.
- **HR by hand needs a reason:** Pick a Person and HR's file of completions need a note (the file's SHA-256 in the
  audit), group HR only.
- **Self-start:** only a course the server recommends to that person now, never a mandatory one; when HR, a rule, a
  manager or a journey later gives the course, the open self-started assignment becomes the real one.
- **L1:** `mark_seen` also refuses a pass on an LMS course; mapping an LMS course adds its link item when missing; a
  catalogue URL change on another host waits for HR.
- **Opt-out per person and course** (it survives a renewal; an optional course's renewal notice respects it).
- **Reuse:** one `messaging.why_not` reason helper; e-mail skipped (not failed) when SMTP is not set up or the person
  has no real address; `bulk_import.read_rows` (its limits); `central_settings.scrub`; `location_service.local_time`.
- **Report:** escalation messages counted per message; message logs read by id outside the scope (an escalation's log
  belongs to the HR or manager who got it); Meta statuses ranked (`read` never goes back to `delivered`); Twilio
  delivery shown as not known.
- **Merge:** the root routes in a new router with their own setting row (not `central_settings.KEYS` or
  `system_settings.py`); shared lines placed next to the learning entries, not at the ends.
- Corrected: four callers of `pass_assignment`, not five; the old overdue days; FK deletes on the new tables.

## Scope
In: all six criteria of the requirement (L1-L6) and its edge cases, in parts A to F below.
Out: SCORM / xAPI hosting (requirement); single sign-on into the LMS (the LMS's own sign-in or SSO opens the link);
enrolling people in the LMS from the HRMS (one call to add when the client names the API); the in-house LMS's own
content changes; AI-ranked recommendations (the reasons must be explainable); a learner digest (one message per
course and step); Twilio delivery receipts.

## Assumptions
Defaults until the owner or client says otherwise (HR can change the rule values):
- **Steps:** "N days before" on due − N; "on the day"; overdue reminder k on due + 1 + (k − 1) × every (the first the
  day after the due date, then every N days). A step goes on its day, or on the first run after missed days; when
  several learner steps were missed only the latest goes. A learner step counts as sent once any of its channels
  went. Each step goes once per person per channel.
- **Standard rule:** the old reminders become a built-in "Standard" rule: 3 days before, on the day, overdue every 7
  days (due + 1, + 8, + 15 …; the old days were + 1, + 7, + 14), app (and phone) + WhatsApp, the manager told with
  the first overdue reminder. Every course without its own rule follows the default rule, which starts as Standard,
  so nothing else changes until HR edits a rule (for example to add e-mail). Rules are install-wide (all companies).
- **Escalation "after N overdue reminders"** (decision 5): goes on the day of overdue step N + 1, one
  interval after the Nth reminder; N = 0 means with the first overdue reminder. Each escalation goes once per
  assignment. To the manager, the HR who cover the person (`hr_covering`, Learning area), or a named person; by app
  and e-mail; one message per recipient per run listing everyone due.
- **Time of day:** from the scheduler, reminders go from 09:00 in the person's site time (per rule); Run Now sends at
  once.
- **Channels:** App (the phone notification follows when the person turned it on), WhatsApp / SMS (people who said
  yes; the messaging event "Training to finish"), E-mail (people with a real address, when e-mail is set up). A
  channel that cannot reach the person is recorded as skipped with the reason; a person reached by none of a rule's
  channels gets the app notification ("other channels are used").
- **Opt-out (L4):** per person and course, on a non-mandatory course; it stops their reminders, escalations and
  renewal notices for it; they can turn them back on.
- **Outside LMS courses:** an LMS course mapped to an HRMS course has a link item to the LMS. It passes only on a
  completion from the LMS, a quiz, a trainer's mark, or HR's Mark Completed with a note (§67). Opening the link does
  not pass it and does not stop its reminders (the §67 pause is for courses HR marks by hand).
- **Completions not assigned in the HRMS:** a completion from the LMS for a mapped course creates a passed assignment
  (source "Outside LMS"), so the record and the reports are complete.
- **Matching people:** by e-mail or employee code (the root picks which the LMS sends).
- **Recommendations (L5):** non-mandatory active courses only. An employee can start a recommended course (no due
  date, no reminders) or hide it ("Not Interested").
- One LMS per install (one client). Its display name (e.g. "SV University") is set by the root.

## User flows
**Root (System Console → Settings → Outside LMS)**
1. Fills in the LMS: display name, address, how to sign in (bearer token, API key header or user + password), the key
   (sealed, shown as "set …1234"), whether people are matched by e-mail or employee code, how often to sync (default
   every 6 hours), the first sync's start date (default 90 days back), and the API's paths and field names
   (defaults filled in; "Advanced").
2. Presses Check: the HRMS calls the catalogue path once; only a working connection is saved ("Nothing was saved."
   otherwise). Or picks "File Import Only" when the LMS has no API.

**Group HR (Learning Admin → Outside LMS)**; other HR see the state, the catalogue and their people's completions.
1. The state: connected or file only, last good sync, the last error and the next try, counts, a running sync.
2. Sync Now. The catalogue lists the LMS courses: new, changed, gone, mapped or not. Create Course (a new HRMS course
   with the LMS link, category and Mandatory) or Link to an existing course; Unlink; Apply Change (a title, or a
   link on another host).
3. Completions that could not be applied: no such person, course not mapped. Linking the course applies its waiting
   completions; Pick a Person (with a note) for one row. Nothing is thrown away.
4. Import a file (CSV / Excel, a template to download): completions or catalogue; Check shows what would happen, then
   Import with a note.

**HR (Learning Admin → Reminders)**
1. Rules (group HR edits, everyone reads): name, days before (up to 4), on the day, overdue every N days, at most M
   overdue reminders, channels (App, WhatsApp, E-mail), escalations (after N overdue reminders → manager / HR / a
   person, by app and e-mail), a note added to the message (optional), send hour. One rule is the default.
2. Course editor: Reminder Rule (default or a named one), Mandatory, Recommend For (designations, departments,
   keywords).
3. Delivery report: per course and channel: sent, delivered, failed, skipped, opened (where known); period, course and
   channel filters; reminders and escalations apart; the people behind a count; Excel. Send Due Reminders Now (for
   the HR's own people; the page shows the run until it ends).

**Employee (My Learning, 10 languages)**
1. "Recommended for You": up to 5 courses, each with its reason ("For your role: Machine Operator", "For your
   department: Quality", "For your goal: Better Excel", "Taken by 6 people in your role"). Start (or Open in SV
   University for an LMS course) or Not Interested.
2. A non-mandatory course: Stop Reminders / Restart Reminders (row and course page). A mandatory course shows
   "Reminders can't be turned off: this course is mandatory".
3. An LMS course: "This course is in SV University. It is marked done here when SV University reports it."
4. A reminder's link opens the course and counts as opened.

**Manager:** gets the escalations the rule names; sees the team's progress (as today).

## API contract
New routers `backend/app/routers/learning_nudges.py` (prefix `/learning`, so the Learning access area covers it) and
`backend/app/routers/system_lms.py` (prefix `/system/settings/lms`, root only).

| Method, path | Who | Does |
|---|---|---|
| GET `/learning/me/recommendations` | employee | up to 5 `{course_id, title, category, est_minutes, lms, reasons: [{kind, value}]}` |
| POST `/learning/me/recommendations/{course_id}/start` | employee | only a course recommended to them now: an assignment (source `self`, no due date); 409 otherwise |
| POST `/learning/me/recommendations/{course_id}/hide` | employee | Not Interested |
| PUT `/learning/courses/{course_id}/reminders` `{on}` | employee | opt out / back in for that course; 409 `mandatory_course` |
| POST `/learning/nudges/opened` `{token}` | the recipient | marks that message opened (once; another person's token 404) |
| GET `/learning/admin/nudge-rules`; POST, PUT/DELETE `.../{id}` | HR reads; group HR writes | rules; a rule used by courses cannot be deleted (409) |
| POST `/learning/admin/nudges/run`; GET `/learning/admin/nudges/run` | HR | start a run for the HR's people (202; 409 while one runs) / its state and counts |
| GET `/learning/admin/nudges/report?from&to&course_id&channel` | HR | per course × channel counts (scoped), test-mode flag |
| GET `/learning/admin/nudges/report/export` | HR | Excel |
| GET `/learning/admin/nudges/people?course_id&channel&status` | HR | the rows behind a count |
| GET `/learning/admin/lms` | HR | state: mode, name, last good sync, last error, next try, running, counts (no address, no key) |
| POST `/learning/admin/lms/sync` | group HR | start a sync (202; 409 not set up or running) |
| GET `/learning/admin/lms/courses?state` | HR | the catalogue with mapping and change flags |
| POST `/learning/admin/lms/courses/{id}/map` `{course_id}` or `{create: {category, mandatory}}`; `.../unmap`; `.../apply-change` | group HR | map (applies its waiting completions) / unmap / apply a title or off-host link change |
| GET `/learning/admin/lms/completions?status` | HR | completions received, unmatched first (scoped) |
| POST `/learning/admin/lms/completions/{id}/apply` `{employee_id?, note}` | group HR | apply again, or to a chosen person with a note |
| GET `/learning/admin/lms/template.xlsx?kind`; POST `/learning/admin/lms/import?kind&check` `{file, note}` | group HR | file import: check (dry run) then import with a note |
| GET/PUT `/system/settings/lms`, POST `/system/settings/lms/check` | root | the connector; key never returned |

Changed: the course editor's `PUT /learning/admin/courses/{id}` takes `mandatory`, `nudge_rule_id`, `recommend`;
assignment rows carry `completed_via`, `mandatory`, `reminders_on`, `lms`; the player carries the LMS name and link.

## Data model & migration
Revision `85226480d5d7`, down `c4e6a8b0d2f4`. New models in new files: `backend/app/models/learning_nudges.py`,
`backend/app/models/lms.py`.

| Table / column | Fields |
|---|---|
| `learning_nudge_rules` | name, before_days JSON, on_due, overdue_every, overdue_max, channels JSON, escalations JSON `[{after, to, person_id, channels}]`, note, send_hour, is_default, is_active, created_by, timestamps |
| `learning_nudges` | assignment_id (CASCADE), employee_id (the learner: scoped), course_id (CASCADE), rule_id (SET NULL), step (`before:7`, `due`, `overdue:2`, `esc:0`), recipient_id, channel, status (`sending / sent / failed / skipped / test / legacy`), reason, notification_id, message_log_id (SET NULL), token (unique, learner rows only), claimed_at, sent_at, opened_at. Unique (assignment_id, step, recipient_id, channel) |
| `learning_optouts` | employee_id, course_id (CASCADE), created_at; unique pair |
| `learning_rec_hides` | employee_id, course_id (CASCADE), created_at; unique pair |
| `learning_leases` | name (key: `nudges_run`, `lms_sync`), holder, lease_until, state JSON (the run's progress and counts) |
| `lms_courses` | external_id (unique), title, description, url, category, minutes, active, remote_updated_at, first_seen_at, last_seen_at, changed JSON, course_id (unique, SET NULL) |
| `lms_completions` | external_key (unique: the LMS id, else a hash of person + course + day), external_user, external_course_id, lms_course_id (SET NULL), employee_id (SET NULL), assignment_id (SET NULL), completed_at, score, status (`applied / already_passed / no_person / not_mapped / ignored`), reason, source (`api / file`), sync_run_id, received_at, applied_at, applied_by |
| `lms_sync_runs` | trigger (`schedule / manual / file`), started_at, finished_at, ok, error, cursor_before, cursor_after, pages, counts JSON, file_sha256, note, by_id |
| `courses` + | `mandatory` (bool), `nudge_rule_id` (FK SET NULL, null = default rule), `recommend` JSON `{designations, department_ids, keywords}` |
| `course_assignments` + | `completed_via` (`quiz / items / hr / session / lms`; null = before this phase) |

Settings: the connector in its own `AppSetting "lms.connector"` (key sealed with `secretbox`); the sync state (cursor,
saved page, last good, failures, next try) in `AppSetting "lms.state"`. Data steps: `courses.mandatory` on for the
categories in decision 3 and for "before work" courses; `learning_nudges` rows (`legacy`) from the
`approval_reminders` "course" rows of open assignments (level 1 → `before:3`, 2 → `due`, 10 + w → `overdue:w+1`, and
`esc:0` with level 10). Up / down / up on a throwaway Postgres 16; `compare_metadata` clean.

## Backend changes
**A. Completion source and outside courses (L1)** (`services/learning.py`, small edits)
- `pass_assignment(..., via=, tell=)` records `completed_via`; the four callers pass `items / hr / quiz / session`,
  the LMS passes `lms` (and `tell=False` for completions older than 7 days). Assignment rows and the player return
  it; the source list gains `self` and `lms`.
- `mark_seen` never passes an LMS course (`lms.is_lms_course`); its reminders go on after the link was opened.
- `assign`, `apply_rules` and `assign_from_journey` turn an open `self` assignment into the real one (source, due
  date, rule, assigner) instead of skipping the person.
- The report dataset `learning` gains "Completed by" (one new line in `report_datasets.py`).

**B. LMS connector (L2, edge cases)** (`services/lms.py`, `services/lms_rest.py`, `services/lms_files.py`)
- Config (root): mode `rest` or `file`; base URL (http(s); host checked with `central_settings.check_host`, and every
  request's resolved address refused when loopback, link-local, multicast or unspecified); auth bearer / header /
  basic; user match field; first sync date; paths, list field, next-page field, the updated-since parameter and
  field names for courses and completions, with defaults; sync hours. Check before save; key sealed, never returned;
  audited `lms_settings_changed` / `lms_settings_tested`, never the key. Errors shown to HR through
  `central_settings.scrub` (no address).
- REST adapter (httpx through a replaceable `client_factory`, no redirects, 20 s timeout, 10 MB a page read as a
  stream, JSON only; next-page links followed only on the base URL's host). Catalogue: a full pull each sync.
  Completions: since the cursor: the updated-since filter when the LMS offers it, else the last good run's start
  minus 48 h, plus a daily re-read of the last 30 days; duplicates dropped by `external_key`. A run reads at most 200
  pages and saves where it stopped; the next run goes on from there; the cursor moves only when the last page was
  read. A failed page leaves the cursor, so nothing is lost.
- Catalogue: new, changed (title, URL, minutes, active) and gone courses flagged; a mapped course's link follows a URL
  change on the same host at once (audited), other changes wait for HR (Apply Change); a gone course is flagged,
  never switched off. Mapping adds the link item when the course has none.
- Completions: match person (e-mail case-insensitive or employee code, active or not) and course (mapped). An open
  assignment passes with the LMS's day and score, unless an earlier pass of that course is as new or newer (an old
  completion never passes a renewal: `already_passed`); none open → a new passed assignment (source `lms`); otherwise
  kept as `no_person` / `not_mapped` with the reason. Applying runs outside any request scope.
- Runs: a scheduler job every 15 minutes (`lms_sync`) syncs when due (every N hours) or when a retry is due after a
  failure (15 min, 30 min, 1 h, 2 h, then every 6 h). Sync Now starts the same run in a background thread. One run
  at a time (lease `lms_sync`). Each run is an `lms_sync_runs` row and an audit line `lms_synced` / `lms_sync_failed`
  with its counts.
- File import: `bulk_import.read_rows(columns=…)` (its size and row limits); completions (person, LMS course id or
  title, completed on, score) and catalogue (id, title, link, minutes); Check is a dry run; Import (note required)
  applies through the same code as the API (source `file`), audited with the file's SHA-256 and the note.

**C. Reminder engine (L3, L4)** (`services/learning_nudges.py`)
- `rule_for(course)`: the course's rule, else the default row, else the built-in Standard.
- `steps(rule, due)` as in Assumptions. `run(db, today=None, people=None)`: for each open assignment with a due date,
  not waiting (failed with no attempts left; an HR-marked link course already opened; opted out of a non-mandatory
  course), the latest learner step whose day has come goes if none of its channels went; then each escalation whose
  day has come and that never went for the assignment. From the scheduler a person's step waits for the rule's hour
  in their site's time (`location_service.local_time`); Run Now and tests send at once.
- Claim, then send: the step's rows are inserted as `sending` and committed (a unique clash → skip); then each channel
  is sent and its row saved (`sent`, `failed`, `skipped` with the reason, `test`). A `sending` row older than an
  hour becomes `failed` ("stopped before sending") and is never re-sent. `run_daily()["reminders"]` counts learner
  steps sent.
- Sending reuses the learning texts (`MSG`, the course title in the person's language, `local_months`, `_link`), the
  in-app `notify` (event `training_due`, so the phone push follows), `messaging.notify_employee` and
  `messaging.notify_email`. A new `messaging.why_not(db, employee, event)` gives the reason a phone message would not
  go (also usable by other callers); e-mail is `test` with the test provider, else skipped when
  `central_settings.email_ready()` is false or the person has no real address (`mail_addresses`). When every channel
  is skipped the app notification goes.
- Links carry a token (`/learning/<id>?n=<token>`; in e-mail and WhatsApp the full address); the player sends it to
  `POST /learning/nudges/opened`.
- `learning.run_daily` calls the engine instead of its fixed loop (renewals and expiry stay; an opted-out optional
  course gets no renewal notice); `reminder_level` stays for the old test. The engine never reads `ApprovalReminder`
  (the migration copied what it needs).
- Run Now: the request starts a background thread on a fresh session (lease `nudges_run`) with the HR's visible
  employee ids (none for group HR); the state is polled. Audited `nudges_run_now`.
- Opt-out: `PUT /learning/courses/{id}/reminders`; refused on a mandatory course (409 `mandatory_course`); audited
  `course_reminders_off` / `_on`.

**D. Delivery report (L6)** (`services/learning_nudges.py`)
- From `learning_nudges` (scoped by the learner) and, read by id outside the scope, their `message_logs`: sent = not
  skipped or legacy; delivered = app rows, WhatsApp / SMS logs at `delivered` or `read`; e-mail and Twilio delivery
  "not known"; failed = the row or its log failed; opened = token used, and WhatsApp `read` shown apart. Escalations
  apart, counted per message. Test mode (messaging provider "test"): the report says nothing left the server.
- `wa_selfservice.statuses`: Meta's `delivered` and `read` now update the message log too, ranked (`sent` <
  `delivered` < `read`; `failed` only before `delivered`), for every WhatsApp message.

**E. Recommendations (L5)** (`services/learning_recommend.py`)
- Signals per active, non-mandatory course that is not open or validly passed and not hidden: the course's Recommend
  For has the person's designation (40) or department (25); one of their open development / training goals, or a goal
  of a PIP they can see, shares a keyword with the course (35); at least 3 people with the same designation passed it
  in the last 12 months (10). Top 5 by score, each with its reasons as codes the page translates (no review
  results, decision 6).
- Start: only a course in the person's current top 5; an assignment with source `self`, no due date. Hide: a
  `learning_rec_hides` row.

**F. Shared files: new lines only, next to the learning entries**: `models/__init__.py` (:198), `main.py` (:199, two
routers), `scheduler.py` (:860, the `lms_sync` job), `report_datasets.py` (:537, one field), `retention.py`
(anonymise blanks a leaver's `lms_completions.external_user`), `ai/app_notes.json` (a task each for `/learning` and
`/learning/admin`), `frontend/src/i18n/areas.js` (:27). New functions in `messaging.py` (`why_not`) and new lines in
`wa_selfservice.statuses`. No Sidebar, App.jsx, Inbox, `central_settings.KEYS` or `system_settings.py` change.

## Frontend changes
- `frontend/src/pages/LearningAdmin.jsx`: two tabs, Reminders and Outside LMS, from new files
  `frontend/src/components/LearningNudges.jsx` (rules editor, delivery report table with filters, drill-down, export,
  Send Due Reminders Now with its run state) and `frontend/src/components/LearningLms.jsx` (state card, Sync Now,
  catalogue with Create Course / Link / Unlink / Apply Change, unmatched completions with Pick a Person, file import
  with Check); group-only buttons hidden for other HR.
- `frontend/src/components/LearningCourseEditor.jsx`: Mandatory, Reminder Rule, Recommend For; an LMS course shows
  its LMS id and a note.
- `frontend/src/pages/Learning.jsx` and a new `frontend/src/components/LearningRecommend.jsx`: Recommended for You
  (reasons, Start / Open in <LMS>, Not Interested); Stop / Restart Reminders on optional rows.
- `frontend/src/pages/LearningPlayer.jsx`: the LMS note, the reminders switch, the `?n=` token.
- `frontend/src/pages/system/LmsCard.jsx` and one line in `frontend/src/pages/system/Settings.jsx`.
- Employee texts in a new i18n area `learnnudge` (10 languages); HR and root screens English, as the rest of
  Learning Admin and the System Console. Mobile 360 px, RTL, the shared Tabs, Modal and ConfirmDialog.

## Security considerations
- The LMS key: root only, sealed, never returned or logged; HR sees the state without the address or key.
- Outbound calls: host checked when saved and the resolved address on every request; no redirects; next-page links
  only on the same host (the key never goes elsewhere); byte, page and time limits; JSON only; values cut to their
  column sizes; LMS links must start with http(s) (the item rule).
- Completions never come from a click: only the LMS (API, or a file HR imports with a note), a quiz, a trainer's mark
  or HR's note. Pick a Person needs a note. Group HR only for install-wide LMS actions and rules.
- Open tokens: random, one recipient, mark opened only; another person's token answers 404.
- Opt-out cannot touch a mandatory course (server check). Reminder texts never include scores. Recommendations use
  only what the employee may see.
- Self-start only on a course recommended to the person now.
- Background runs use a fresh session outside the request scope, limited to the asking HR's people.
- File import: `read_rows` limits; output cells through `excel.csv_safe`.

## Observability
Audit: `lms_settings_changed`, `lms_settings_tested`, `lms_synced`, `lms_sync_failed`, `lms_course_mapped`,
`lms_course_unmapped`, `lms_course_change_applied`, `lms_completion_applied` (by hand, with the note),
`lms_file_imported` (hash, note), `nudge_rule_saved`, `nudge_rule_deleted`, `nudges_run_now`,
`course_reminders_off`, `course_reminders_on`, `course_started_self`. Logs: sync counts, pages and duration;
reminders per run (sent, skipped, failed). The scheduler's job monitor names the `lms_sync` job.

## Tasks
- [x] 1. Migration and models (data steps for `mandatory` and the legacy rows); up / down / up on a throwaway
      Postgres 16; `compare_metadata` clean.
- [x] 2. A: completion source, outside-course rules, self → real assignment, dataset field — unit tests.
- [x] 3. B: connector config and check (root), REST adapter, catalogue, completions, cursor, saved progress, retries,
      lease, mapping, unmatched, file import, sync job — unit tests (httpx MockTransport, no network).
- [x] 4. C: rules, steps, claim-then-send, channels and reasons, fallback, escalations, send hour, opt-out, Run Now,
      the legacy switch — unit tests; `test_learning.py` and `test_phase1_66.py` still pass.
- [x] 5. D: report, export, drill-down, opened tokens, Meta delivered / read ranking — unit tests.
- [x] 6. E: recommendations, start, hide — unit tests.
- [x] 7. Frontend: Learning Admin tabs, course editor, My Learning, player, System Console card; i18n (10 languages),
      app notes; `vite build`, `check-i18n`, `check-contrast`, `build-app-map --check`.
- [x] 8. Playwright (one worker, 5205 stack of this branch): rule with e-mail → Run Now → report counts → the learner
      opens from the link → opened; LMS file import → course passed "Outside LMS"; recommendation with a reason →
      Start; opt-out on an optional course and refused on a mandatory one; axe on the new screens.
- [x] 9. Looked at in a real browser (Chromium through Playwright: desktop, 390 px phone, Arabic) for the new screens;
      Claude in Chrome was not available in this session.
- [x] 10. Merge the latest main, re-point down_revision, full unit suite; roadmap §75 "as built", ADRs 0010-0011,
      tester notes in `AGENTS.md`, client questions kept in the requirement file.

## Test plan
| Criterion | Level | Cases |
|---|---|---|
| L1 outside link | unit + Playwright | mapped course: all items opened → not passed, reminders go on; a mapped course with only text items is not passed by viewing; LMS completion → passed, `completed_via = lms`; quiz → `quiz`; session → `session`; HR note → `hr`; HR without a note → 422 |
| L2 sync | unit | catalogue new / changed / gone flagged; same-host URL follows, other host waits; completions since the cursor applied with source `api`; two pages; duplicate dropped; next link to another host refused; unknown person / unmapped course kept, applied after mapping or Pick a Person (note required); an old completion does not pass a renewal and sends no "passed"; file import check then apply (source `file`, hash in the audit) |
| L2 edge | unit | LMS down → run failed, cursor kept, retry times 15 min / 30 min / 1 h, last good time shown, nothing lost on the next good run; page budget → saved progress, the next run finishes; one run at a time; key never in any answer or audit row; HR changing the connector → 403; scoped HR cannot sync, map or import |
| L3 rule | unit | "7 before, every 3 overdue, e-mail + app, HR after 2": due−7, due+1, due+4, HR on due+7, each once per channel; claim clash → no second send; a `sending` row left over → failed, not re-sent; missed days send only the latest step; a channel added later starts at the next step; an escalation goes once even after the manager changes; send hour waits from the scheduler, Run Now sends; Standard days; the legacy rows stop repeats after the switch |
| L3 channels | unit | no e-mail → e-mail skipped "no e-mail", app sent; e-mail not set up → skipped, not failed; only e-mail chosen and no e-mail → app; WhatsApp without yes → skipped with the reason |
| L4 opt-out | unit + Playwright | optional course off → no more reminders, escalations or renewal notice, also after a renewal; back on → resumes at the next step; mandatory → 409 |
| L5 recommendations | unit + Playwright | role, department, goal keyword, visible PIP goal, peers; a PIP waiting for HR not used; mandatory / open / passed / hidden / inactive left out; at most 5; reasons returned; Start only on a recommended course, no reminders; a later HR or rule assignment turns it into the real one |
| L6 report | unit + Playwright | counts per course and channel: sent, delivered (app, WhatsApp delivered / read), e-mail and Twilio not known, failed, skipped, opened by token; escalation counted per message and visible to a scoped HR; Meta delivered after read keeps read; test-mode flag; scoped HR sees only their people; Run Now from a scoped HR sends only for their people |

## Risks & rollout
- SV University's API is unknown: the REST adapter follows common shapes with field mapping; it may need a change when
  the client answers. The file import works on day one either way.
- E-mail volume: one e-mail per course and step; Standard keeps e-mail off until HR adds it. The scheduler's hourly run
  sends e-mail one by one (one SMTP connection each), so a big day makes that run longer.
- Reminders move from just after midnight to 09:00 site time, and Standard's weekly overdue days move by one day
  (tester notes).
- "Opened" needs a click on the link; e-mail opens without a click are not counted (no tracking pixel). WhatsApp
  `read` depends on the person's read-receipt setting.
- Rules and LMS actions are group HR's: a scoped HR head can read them but not change them.
- Merge with phases 8 and 10: only new lines in the shared files listed in F; migration id reserved; the later branch
  re-points down_revision at merge.
- Rollout: unit and browser checks on 5205 → 5195 testers; 5185 only on the owner's go. Rollback: code revert; the
  downgrade drops the new tables and columns (the learning setting, messages and old once-guard rows stay).

## ADRs needed
- 0010: the outside LMS connector (pull by cursor with overlap and re-read, saved progress, field mapping, file
  fallback, completions only from the LMS, the root's key).
- 0011: one reminder engine with HR rules (the old fixed reminders become the Standard rule, claim-then-send, "opened"
  counted from the message's link, no tracking pixel).

## Questions for the client (kept in the requirement file)
- What API, SSO or export does SV University offer (paths, sign-in, how people and courses are identified)?
- Is the in-house LMS used at all, or only SV University?
- Does SV University need people enrolled before they can open a course (an enrolment call from the HRMS)?

## As built (2026-12-25)
- Routes as planned. Opt-out is `PUT /learning/courses/{course_id}/reminders` (per person and course, as the review
  asked), not per assignment. The root's routes are in `backend/app/routers/system_lms.py` with the setting row
  `lms.connector` (not `central_settings.KEYS`).
- Migration `85226480d5d7` (down `c4e6a8b0d2f4`; `main` at `cfd80bc` has no newer migration; since the merge into
  main down `9f6c59c97811`, §74's): the new tables, the course
  and assignment columns, Mandatory by category, and the old "course" once-guard rows of open assignments copied as
  `legacy` steps (level 1 → `before:3`, 2 → `due`, 10 + w → `overdue:w+1`, level 10 also `esc:0` to the manager).
  Checked on a throwaway Postgres 16 with seeded rows: up, down, up twice; `compare_metadata` shows nothing for this
  phase's tables (the 99 other differences are older).
- A learner step whose day was before the course was given is skipped (the "New training" message went that day); the
  browser spec found this when it assigned a course due in 3 days under a "7 days before" rule.
- An LMS course's link step is untitled, so the player shows its own translated "Open the Link" button; the LMS note
  above it names the LMS. Tables on the new screens scroll inside their card on a phone.
- Also fixed: Learning Admin's Rules tab never listed departments (the API answers `{departments: [...]}`).
- Checks (2026-12-25): unit `test_learning_nudges_p9` 24, `test_lms_p9` 14, `test_learning_recommend_p9` 5;
  `test_learning`, `test_phase1_66` and `test_app_map` pass unchanged (119 with the new ones); the full unit suite on the final code (main `cfd80bc` merged; `PORTAL_MODE=all_roles`, as
  in `.env`): 3000 passed, 6 skipped.
  Playwright (one worker) on 5205 with this branch's images (`hr-backend:p9`, `hr-frontend:p9`, a fresh demo company):
  `learning_nudges_p9` 4 (with axe on the Reminders tab, the rule editor, My Learning and the player on a phone, the
  Outside LMS tab), and `learning`, `learning_link_66`, `central_settings_57`, `page_scroll` (23) pass; the stack was
  taken down with its volumes after. Screenshots looked at: HR desktop and phone, the employee pages in Arabic (right to
  left) on a phone, the root's LMS card on desktop and phone. `vite build`, `check-i18n`, `check-contrast`,
  `build-app-map --check` pass; the main script grows by 1.3 KB.
