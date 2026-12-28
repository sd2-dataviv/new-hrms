# Plan: Offboarding playbooks by separation type (Phase 3)

- **Date:** 2026-12-25
- **Status:** Built (OK 2026-12-25), branch `feat/offboarding-playbooks`; on 5215 only, see "As built"
- **Related:** `docs/requirements/offboarding-playbooks.md`, `docs/plans/2026-12-24-sop-gap-analysis.md` (section 4,
  Phase 3)

## Context
The client's Offboarding SOP has six separation types, each with its own steps, letters, payments, notices and
benefit rules. new-hrms has strong exit cases (`backend/app/services/exits.py`) and a full-and-final settlement
(`backend/app/routers/compliance.py` `_settlement`), but every type is treated the same. Checked in the code:
- Kinds are resignation, termination, end_of_contract, absconding, retirement, death, not_confirmed, other; there is
  no redundancy (`backend/app/models/exit.py:17`).
- `approve()` tells the employee and the manager "Exit approved" for every kind, death included, and sends the same
  WhatsApp text (`exits.py:279-284`). HR-started cases (`start_by_hr`, `exits.py:310`) approve straight away, so a
  termination reaches the employee at once. There is no confidential flag (`models/exit.py:33-64`).
- Any case is visible to the employee and their managers (`routers/exits.py:109-148`); approving sets the person to
  "notice" with a last working day on their profile (`exits.py:288`).
- One clearance list for every kind: journey conditions are entity, site, department, employment type, pay basis,
  country and site type (`services/journeys.py:28`); the exit kind is not one of them.
- Relieving and experience letters are refused only for death (`exits.py:575`); absconders get both.
- End Access (`exits.py:617`, `POST /exits/{id}/end-access`) removes login, tokens and face, but only on an approved
  case, and tells HR only. Journey owners per site are IT, Admin, Stores and Finance (`models/journey.py:23`); there
  is no Security owner.
- The settlement has a notice line only as a deduction (`compliance.py:1274`); no notice pay in lieu, no redundancy
  pay, no payee (`models/compliance.py:165`).
- No long-absence detection (`services/alert_service.py:80` looks at today only), no retirement age, and benefit
  cover ends on the last day (`services/benefits.py:608-622`).
- The next of kin is only `Employee.emergency_contact` {name, relation, phone} (`models/employee.py:96`), not used by
  exits. Exit notices are pushed with the generic "Waiting for your approval" text (`services/push.py:160`).

Owner decisions (2026-12-25):
- All 11 acceptance criteria in **one phase**; the client's open questions get defaults that HR can change.
- A confidential termination is released by **any HR person with exit rights**; every release and view is audited.
- Redundancy pay: **statutory default that HR can edit**: India 15 days' pay per completed year plus notice pay in
  lieu; Gulf notice pay in lieu, EOSB as today.
- Security is told through a **new Security owner per site**, next to IT, Admin, Stores and Finance.

## Scope
In: the 11 acceptance criteria of the requirement, in eight parts (A to H below).
Out: leaving certificates for countries other than India and the Gulf; pension and insurer APIs (notices as files and
tasks); paying the settlement (there is no F&F payout today; the payee is recorded and printed); a legal-heir dispute
flow; AI or camera data in termination decisions (never).

## Assumptions & open questions
Defaults until the client answers (all changeable by HR under Exits → Settings):
- Abandonment: alert after **more than 3 working days** absent with no leave (the SOP's 3 days).
- Retirement age **60** for every company; a company can have its own age or none.
- Health cover after exit: **redundancy 3 months, retirement 6 months** (the SOP); other kinds end on the last day.
- During the extra cover months no premium is taken from the person (no payslip); the company carries it.
Open (to the client, added to the discovery checklist): are the SOP numbers current; working or calendar days for
abandonment; retirement ages per company; does a termination need its own "for cause" letter text.

## User flows
1. **Redundancy:** HR starts an exit of kind Redundancy for a person, sets the last day and notice pay in lieu days
   → the redundancy steps start (labour-office notice, redundancy letter) → Make Settlement shows Notice Pay in Lieu
   and Redundancy Pay lines that HR may edit with a reason → after the last day health cover runs 3 more months.
2. **Confidential termination:** HR starts Termination with Keep Confidential ticked → only HR sees the case; the
   Security and IT steps start, nothing reaches the employee, managers, webhooks or the profile → HR presses Release
   → the employee and manager are told, the profile shows notice, the other steps start, leave after the last day
   is cancelled.
3. **End Access Now:** on any open HR case, HR presses End Access Now (confirm dialog) → login, sessions and face
   are removed at once; IT, Security and Finance each get a task; audited. On an unreleased confidential case this
   also releases it (the person will notice).
4. **Death:** HR records Death → next of kin is filled from the emergency contact (editable) → nobody messages the
   deceased; the manager and HR get a respectful notice → a hidden all-staff announcement draft and a welfare /
   funeral request task are created → the settlement names the next of kin as payee; an open loan waits for HR to waive
   or recover it.
5. **Absconding:** HR records Absconding (or from an abandonment alert) → relieving and experience letters are
   refused → a Documents Posted step records the date and address.
6. **Abandonment alert:** the daily job finds someone absent more than 3 working days with no leave → HR and the
   manager are told, with the emergency contact → HR confirms (starts Absconding), or closes it with a reason; it
   closes by itself when the person punches again.
7. **Retirement:** 90 days before a person reaches the retirement age, HR gets a task → Start Retirement opens the
   case with that last day.
8. **Letters and meeting:** approving a resignation publishes an acknowledgement letter (documents to come, items to
   return, open loans); approving the settlement publishes a final payments letter; HR can set an exit meeting and
   send it as a calendar invite.

## API contract (all under `/api/exits` unless noted)
| Method | Path | Who | What |
|---|---|---|---|
| POST | `/start` (changed) | HR | + `confidential`, `notice_pay_days`, `next_of_kin` |
| POST | `/{id}/release` | HR | release a confidential case (409 when not confidential or already released) |
| POST | `/{id}/end-access` (changed) | HR | + `urgent: true`: any open case, tasks for IT, Security, Finance |
| PUT | `/{id}/next-of-kin` | HR | name, relation, phone, email, address |
| PUT | `/{id}/meeting` | HR | date-time, place, note; `send: true` e-mails an invite (.ics) |
| GET | `/alerts` | HR | open abandonment and retirement alerts (scope: HR's companies) |
| POST | `/alerts/{id}/close` | HR | reason required |
| POST | `/alerts/{id}/start` | HR | starts Absconding or Retirement from the alert |
| GET/PUT | `/settings` (changed) | HR | + `abandon_days`, `retirement_age` per company, `cover_months` per kind |
| POST | `/api/compliance/settlements` (changed) | pay HR | reason `redundancy`; `notice_pay_days`; payee |

Errors use the existing shapes; new codes: `exit_confidential`, `exit_not_confidential`, `letters_refused`.

## Data model & migration
One migration after `e1a3c5e7b9d2` (Phase 2):
- `exit_cases`: `confidential` bool (default false), `released_at`, `released_by`, `next_of_kin` JSON,
  `notice_pay_days` int, `meeting` JSON.
- `final_settlements`: `payee` JSON.
- New `exit_alerts`: id, employee_id, kind (abandonment / retirement), on_date (first absent day or retirement day),
  days, status (open / closed / started), close_reason, exit_id, created_at, closed_at, closed_by; one open alert per
  person and kind.
- No migration for kinds, owners or step filters (strings and the step's `config` JSON).

## Backend changes
**A. Kinds and checklists per kind (AC 1, 2)**
- `models/exit.py`: `redundancy` in KINDS and SETTLEMENT_REASON; alumni like resignation.
- `JourneyStep.config["exit_kinds"]` (empty = every kind); `journeys.start(..., exit_kind=)` skips steps for other
  kinds; `_set_leaving` passes the case's kind. New default steps added to the seeded exit templates the way §37
  added its steps (`exits.py:377`): Security deactivates badge and gate (termination, redundancy, absconding);
  labour-office notice and redundancy letter (redundancy); contact next of kin, documents to next of kin (death);
  Documents Posted, a form with date and address (absconding); pension / insurer notice (retirement). Steps that
  need the person (handover, exit interview) are skipped for death and absconding.
- `models/journey.py`: `security` in OWNERS and ROLE_OWNERS.

**B. Confidential termination and End Access Now (AC 3, 4)**
- `confidential` allowed on HR-started termination, not_confirmed and redundancy cases.
- While unreleased: `approve()` tells HR only, skips WhatsApp, webhooks and `_set_leaving`'s profile changes
  (employment status, last working day); the journey starts with only the Security and IT steps.
- `release()`: does the deferred `_set_leaving`, tells the employee and manager, sends the webhook, adds the other
  steps to the same journey, cancels leave after the last day; audited `exit_released`.
- Visibility: `_may_see`, `GET /exits`, `GET /exits/me`, the manager's Inbox (`services/inbox.py:265`) and the AI
  tools (they call `/exits`) skip unreleased confidential cases for anyone but HR; each HR view is audited
  `exit_confidential_viewed`. The report dataset of exits (`services/report_datasets.py:496`) leaves them out for
  everyone until release, because HR can share a report with managers (`routers/report_builder.py:80`). A person's
  own data export (`services/privacy.py:517`) leaves it out too. The other readers are HR screens (benchmarks,
  pay revision, review cycles, contract registers, reconciliation) and stay as they are.
- `end_access(urgent=True)`: any open HR case; sets the last day to today when none; does what End Access does today
  plus one task each for IT, Security and Finance (owners per site); audited `exit_access_ended_urgent`.

**C. Death (AC 7)**
- `next_of_kin` filled from `emergency_contact`; all notices skip the employee; the manager's text is
  "{name}: HR has recorded their death in service"; a hidden announcement draft (`FeedPost`, kind announcement,
  hidden) and a welfare / funeral request task for HR.
- Settlement: payee = next of kin; loan balances become a "decide: waive or recover" line, left out until HR
  includes it (like `leave_over`, `compliance.py:1241`).

**D. Absconding (AC 6)**: `make_letters` refuses relieving and experience letters for absconding as for death
(`letters_refused`); the Documents Posted step.

**E. Abandonment (AC 5)**: a daily job uses `attendance_status.statuses_for_range_many` to count trailing absent
working days (weekly offs and holidays skipped, leave breaks the count) for active people without an open exit;
more than `abandon_days` → an alert, notices to HR and the manager with the emergency contact; closed by itself when
the person is present again ("came back").

**F. Retirement (AC 8)**: the same daily job: date of birth + the company's age within 90 days, no open exit, no alert
for that day yet → an alert and an HR task with Start Retirement.

**G. Cover after exit (AC 9)**: `benefits._end` and `run_daily` end health plans `cover_months[kind]` after the last
day for a completed exit of that kind.

**H. Letters, meeting, notices (AC 10, 11)**
- Acknowledgement letter on approving a resignation (documents to come, assets to return from the asset register,
  open loans); final payments letter on settlement approval (each line, to the payee for death); both published to
  Documents like the relieving letter (`exits.py:567`), letterhead and signature reused.
- Exit meeting: saved on the case, in the person's calendar feed (`services/calendar_feeds.py`), and sent as an
  e-mail with an .ics file (`messaging.notify_email`).
- Exit notices get their own push text per kind in 10 languages (`push.PUSH_EVENTS` `exit_update`) instead of
  "Waiting for your approval".

## Frontend changes
- `frontend/src/pages/Exits.jsx` (HR, English): Redundancy kind; Keep Confidential and Notice Pay in Lieu on the
  start form; Confidential badge and Release button; End Access Now (danger `ConfirmDialog`); Next of Kin card;
  Exit Meeting with Send Invite; Alerts tab (abandonment, retirement: Confirm / Start / Close); Settings dialog with
  absent days, retirement age per company, cover months per kind.
- Journeys template editor: Only For Exit Kinds on exit steps; Owners: Security.
- F&F view: Notice Pay in Lieu and Redundancy Pay lines, payee for death, loan decision line.
- `frontend/src/pages/MyExit.jsx` (10 languages): unreleased confidential cases never show; the two new letters
  and the meeting card.

## Security considerations
- Confidential cases: HR only until release; no notification, push, WhatsApp, webhook, profile change, Inbox item or
  AI answer reveals them; views and release audited.
- End Access Now is HR only, confirmed in a dialog, audited, idempotent (a second press does nothing new).
- A deceased person's case never messages them; next-of-kin details are personal data (field security "personal",
  removed by retention like the emergency contact).
- No AI or camera data feeds any exit decision; the abandonment alert only asks HR to check.

## Observability
Audit actions `exit_released`, `exit_confidential_viewed`, `exit_access_ended_urgent`, `exit_alert_opened`,
`exit_alert_closed`; the daily job logs how many alerts it opened and closed.

## Tasks
- [x] 1. Migration and models; up / down / up on Postgres; `compare_metadata` clean.
- [x] 2. A: redundancy kind, step filter by kind, Security owner, new default steps — unit tests.
- [x] 3. B: confidential cases, release, visibility everywhere, End Access Now — unit tests.
- [x] 4. C and D: death and absconding — unit tests.
- [x] 5. E and F: daily abandonment and retirement job, alerts API — unit tests.
- [x] 6. G: cover after exit — unit tests.
- [x] 7. Settlement: redundancy pay, notice pay in lieu, payee, loan decision — unit tests.
- [x] 8. H: acknowledgement and final letters, meeting invite, push texts — unit tests.
- [x] 9. Frontend: Exits, Journeys, F&F, My Exit; 10 languages for employee texts; app notes and map.
- [x] 10. Playwright on 5215: confidential termination → release; death; redundancy settlement; alert from absence.
- [x] 11. Roadmap "as built", tester notes in `AGENTS.md`, discovery questions added.

## Test plan
| Behaviour | Level | Cases |
|---|---|---|
| Kinds and steps | unit | redundancy saved; steps filtered by kind; empty filter = all kinds; Security owner resolved per site |
| Confidential | unit | unreleased: employee 404 on the case, `/exits/me` empty, manager list, Inbox, the exits report and the person's data export skip it, no notice, no webhook, profile unchanged, only Security / IT tasks; release: all of these appear, leave after the last day cancelled; views audited |
| End Access Now | unit | login refused, tokens gone, face deleted, three tasks; second press no change; unreleased case released |
| Death | unit | no notification or WhatsApp to the employee; next of kin from the emergency contact; hidden announcement; payee; loan line left out until included |
| Absconding | unit | letters refused with `letters_refused`; Documents Posted step present |
| Abandonment | unit | 4 absent working days → one alert (threshold 3); weekly off and holiday skipped; leave breaks the run; punch closes it; no second open alert |
| Retirement | unit | 90 days before the age → one alert; company without an age → none; open exit → none |
| Cover | unit | redundancy: health ends 3 months after the last day; resignation: on the last day |
| Settlement | unit | India 15/26 × pay × years (part over 6 months counts) + notice in lieu; Gulf notice in lieu; HR edit needs a reason |
| Letters, meeting | unit | acknowledgement letter lists assets and loans; final letter lists every line; .ics valid; push text per kind |
| UI | Playwright | the four journeys in Tasks 10, desktop and phone, axe |

## Risks & rollout
- Hidden leaks of a confidential case through a reader not covered: every reader of `ExitCase` was listed
  (`routers/exits.py`, `services/inbox.py`, `services/report_datasets.py`, `services/privacy.py`, the AI tools
  through `/exits`; the rest are HR screens) and each non-HR reader gets a test.
- Two migration heads: Phase 4 is planned in another session from `8995282`; the branch merged second points its
  migration at the other's head.
- This phase builds on Phase 2 (`feat/cctv-alerts`), so Phase 2 is committed first.
- Rollout: 5215 → 5205 suites → 5195 (on its machine); 5185 on the owner's go. Rollback: code revert; the migration's
  downgrade drops only the new columns and table.

## ADRs needed
None: the work stays inside the exits, journeys and settlement modules and their existing patterns.

## As built (2026-12-25)
Code on branch `feat/offboarding-playbooks` (from `feat/cctv-alerts`, commit `4b03e60`); roadmap §69.
- **Backend:** migration `f3a5c7e9b1d4` (columns on `exit_cases` and `final_settlements`, table `exit_alerts`, the new
  steps on existing exit templates); `backend/app/services/exit_playbooks.py` (alerts, death notice, letters, meeting,
  next of kin, documents posted, cover after exit); confidential flow, release and End Access Now in
  `backend/app/services/exits.py`; settlement lines and the loan decision in `backend/app/routers/compliance.py`;
  retrenchment pay in `backend/app/services/india_compliance.py`; two letter templates.
- **Frontend:** `Exits.jsx` (start form, confidential panel and Release, Urgent Exit, Next of Kin, Documents
  Posted, Exit Meeting, Alerts tab, settings), `Compliance.jsx` (payee, loan Recover / Waive, redundancy fields),
  `MyExit.jsx` (meeting and letters, 10 languages), Journeys template editor (Only For Exit Kinds), document labels.

Changes from the plan, found while building and looking at it:
- Push text: one neutral "Exit update" in 10 languages, not one per kind, so a lock screen never names the kind.
- End Access Now also ends the alumni sign-in (the requirement says the login is removed).
- More places a confidential exit could leak were closed: the journeys list and journey page, letters (refused
  until release; an F&F letter approved earlier is made at release), the F&F rows of the personal data export.
- A confidential exit whose last day passes unreleased still loses access; HR is told to inform the person.
- The status chip says "Recorded" for a death and "Approved" (not "on notice") for an unreleased confidential exit.
- Documents posted (absconding) is saved on the exit (date, address) next to its checklist step, because form steps
  write to custom fields.
- An exit meeting changed after its invite is marked as not sent again.

Checks:
- `backend/tests/test_offboarding_69.py`: 15 tests, three runs in a row; the old exits, journeys, benefits,
  compliance pack, privacy, report builder, calendar and push tests pass. Full unit suite: see the handover.
- Migration on a throwaway Postgres 16: up, down, up; the step data on an old exit template checked; no model
  differences.
- Playwright on 5215 (one worker): `frontend/e2e/offboarding_69.spec.js` 5 passed, with `exits`, `journeys` and
  `compliance` specs 16 passed. The mobile `ui_tabs_dialogs` Leaves test failed once and passed twice after
  (it counts tabs before they render; not this phase).
- Looked at in Chrome: confidential exit, Urgent Exit dialog, death exit (desktop and phone), Alerts (desktop and
  Arabic phone), settings, start form, F&F, journeys templates; axe clean on all 10.
- `vite build`, `check-i18n`, `check-contrast`, `build-app-map --check` pass.

Not done here: the 5205 suites and the 5195 deploy (on the owner's go; 5195 is on another machine).
