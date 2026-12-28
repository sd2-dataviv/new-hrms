# Plan: Phase 11, SOP leftovers (from "Status after phases 1–10")

## Context

`docs/plans/2026-12-24-sop-gap-analysis.md` now has a "Status after phases 1–10 (2026-12-26)" section (staged on
`docs/gap-status-after-phases`, not committed). It lists smaller SOP items that no phase built. The owner asked to
plan and build them. Owner decisions (2026-12-26):
- **Scope: "SOP leftovers, one block"** (all items together, tested at the end, as the owner prefers). Waiting for a
  later phase: approval-route designer, per-case HR access, configurable review stages and rating history, audit hash
  chain, bank statement matching, movement dataset and trend charts. Waiting for the client: CCTV detection model,
  ISO 20022 / host-to-host, 99.9 %, connectors, SV University enrolment and sign-in.
- **Knock-out answers:** new default is HR review; existing installs keep what they have.

Reserved (memory note on parallel phases): roadmap **§77**, ADRs **0015-0016**, alembic revision **`1a9a4798ecac`**
(unused in every branch), down_revision **`752eb7d96f80`** (main's head). Branch **`feat/sop-leftovers-p11`**, made
from the current `docs/gap-status-after-phases` state, so the staged status section travels with it.

Defaults chosen here (the owner can change them at approval): policy acknowledgements on the join link are tracked,
not blocking Ready to Join; an internal applicant's manager is not told unless HR switches it on; welfare support is
off (amount 0); privacy requests are due in 30 days; two-step sign-in stays "HR only" until HR picks more.

## Scope (14 items)

Offboarding: X1 resignation letter upload, X2 four new exit letters, X3 new default exit steps, X4 welfare support on
a death. Onboarding and records: O1 policy acknowledgement before Day 1, O2 an earlier probation reminder, O3 document
review dates and per-category settings. Hiring: R1 JD template versions and manager proposals, R2 employees applying to
internal jobs, R3 knock-out goes to HR review by default. Platform: P1 two-step sign-in for more people, P2 photo views
audited, P3 face match threshold setting, P4 privacy request register.

## Offboarding

**X1. Resignation letter.** `ResignIn` (`routers/exits.py:54`) is JSON; `ExitCase` (`models/exit.py:31`) has no file.
Add `exit_cases.resignation_file` (JSON) and `POST /exits/{id}/resignation-letter` (multipart; the person while the
exit is requested, or HR; a new file replaces the old one, audited). Store with `vault.store` (`services/vault.py:75`:
PDF/JPEG/PNG, 8 MB, magic bytes, encrypted, virus scan via `filestore.write`), serve with `filestore.send`. Seen by HR
and the person only, like the reason (`exits.view` :940). UI: optional file in `ResignForm` (`MyExit.jsx:35`), shown in
`ExitDetail` (`Exits.jsx:1958`).

**X2. New letters** (Jinja templates in `backend/app/templates/` on `_base_letter.html`, `TEMPLATE_MAP` in
`services/document_service.py:50`, made by `exits.publish_letter` :794 beside §69's `exit_playbooks.acknowledgement_letter`
/ `final_letter`; listed in `EXIT_LETTERS` `components/exitCommon.jsx:29`; names `doc.letter.*` in
`i18n/messages/documents.js`; pay letters in `PAY_DOC_TYPES` / `CONFIDENTIAL_TYPES` `routers/documents.py:30`):
- Termination letter (termination, not confirmed, discipline dismissals): last day, notice pay in lieu, items to
  return; visible to the person only after a confidential exit is released.
- Notice to the labour office (redundancy): a document on the case for HR to file; nothing is sent.
- Retirement benefits statement: gratuity or end-of-service, encashment, last salary from the F&F
  (`_settlement` `routers/compliance.py:1239`), UAN and PF number (`EmployeeStatutory`), health cover end
  (`exit_playbooks.cover_end` :384), PF / pension options as text (no EPS or NPS amounts exist).
- Leaving tax statement (India only): the tax year to the last day from `tax_declarations.statement` (:599) and
  `tax_statement_pdf.build`, plus the F&F lines paid in the settlement (F&F amounts are not payslips,
  `compliance.py:1579`), with a note that the TRACES Form 16 follows.

**X3. New default exit steps.** Like §69's migration `f3a5c7e9b1d4_offboarding_playbooks_69.py` (insert missing
titles into existing exit templates, delete by title on downgrade) and in `EXIT_STEPS_69` (`services/exits.py:568`):
"Transfer or close the company phone number" (IT), "Fixed-asset transfer notice to Finance" (Finance), "Share
counselling and support information" (HR, redundancy), "Funeral and welfare support for the family" (HR, death); the
"Pension and insurer exit notice" also for resignation, termination and redundancy where its kinds are still the
default `["retirement"]`.

**X4. Welfare support.** Exit Settings (`SettingsIn` `routers/exits.py:114`, beside `retirement_ages` per company)
gets `welfare_amounts` per company (0 = off). A death exit's F&F then gets a "Funeral and welfare support" line through the
existing extra lines (`extra_items` `compliance.py:1211`), payee the next of kin. Kept as is and written down: any
F&F is paid outside payment batches (`payouts.py` only skips claims in an F&F); §69's roadmap text says the F&F "is
paid to the next of kin", corrected to "names the next of kin as payee".

## Onboarding and records

**O1. Policies on the join link.** New join-link section "policies" (`SECTIONS` `models/preboarding.py:22`, on/off in
the `preboarding` setting `services/preboarding.py:52`): policies with `require_ack` whose audience fits the joiner
(`vault._audience_ok` :391 through a stand-in, as `preboarding._tell_hr` :497 does), the PDF served through the link
session (`candidates.check_session` :664), acknowledgements kept in `pb.data["policies"]` like consent. At
`hiring.hire` (after :314, beside `joiner_documents.at_hire`) they become `PolicyAck` rows with their time. Readiness
shows "2 of 3 acknowledged"; it does not block. UI `JoinLink.jsx` (copy `ConsentSection` :923), text in `join.js`.

**O2. Earlier probation reminder.** `probation_policies.early_reminder_days` (0 = off; the form suggests 14). In
`probation.run_daily` (:426), N days before the decision date the manager (or HR via `journeys.hr_for`) is told
once (`ApprovalReminder` kind `probation_early`, `models/workflow.py:36`). `PolicyIn` (`routers/probation.py:184`),
`NUMBERS` in `components/ProbationPolicies.jsx:15`.

**O3. Documents.** `employee_id_documents.review_date` (re-check by, e.g. a police record each year); reminders at 30
and 0 days in `vault.run_daily` (:354) as `ApprovalReminder` kind `doc_review`. Per-category settings in an
app_settings JSON `vault_categories` (categories from `ID_DOCUMENT_CATEGORY` `models/org.py:196`): "restricted by
default" (a new document of that category gets §71's `restricted`) and "review every N months" (fills
`review_date`). Edited where documents are managed; `vault.blocked` / `can_see` stay the single check.

## Hiring

**R1. JD templates.** `job_templates.version` and `file` (an optional JD document, encrypted like `ApplicantFile`);
new `job_template_versions` (a snapshot of `TEMPLATE_FIELDS` per save, who, when, note; view and restore) and
`job_template_proposals` (a manager proposes changes with a note; HR approves, which saves a new version, or returns
it with a comment, copying §70's requisition return in `recruit_vacancies.requisition_act` :451). Managers get a
read-only Templates view with Propose a Change (`HiringLayout.jsx:22` roles); HR sees proposals in the Inbox.

**R2. Internal applications.** `applicants.internal_employee_id` (recruit tables must not have `employee_id`,
`recruit.py:22`) and channel `internal` (`CHANNELS` :44). An active employee not on notice applies from Jobs &
Referrals (`JobsReferrals.jsx`, text `referrals.js`) through `recruit_core.upsert_applicant` / `apply` (one
application per vacancy, recruiter owner, audit); `referrals.refer` keeps refusing self-referrals. HR sees
"Internal: current job, manager". Hiring Setting "Tell an internal applicant's manager" (off). Selection uses the
existing paths for an employee (`hiring.hire` :261, `preboarding.mark_ready_without_preboarding` :743).

**R3. Knock-out default.** `DEFAULTS["meera_knockout"]` (`recruit_core.py:47`) becomes false, so a failed knock-out
goes to `hr_review` with `knockout_review` (`careers.screen` :766). The migration writes `meera_knockout: true` into
the `recruit` setting of installs that have hiring data and never saved the key, so they keep today's behaviour; new
installs get HR review. `test_recruit_d.py:224` sets the setting itself.

## Platform

**P1. Two-step sign-in.** `signin_security` gets `mfa_required_for`: `hr` (default, today) / `hr_managers` /
`everyone`, kept in step with `mfa_required_for_hr` (`login_security.py` `_defaults` :63, `save_policy` :90,
`requirement` :260; `PolicyBody` `routers/security.py:49`; `PolicyCard` `Security.jsx:428`; texts in `MfaSetupBanner.jsx`,
`AuthContext.jsx:186`, `login.js`). Same grace period. Under the rule, sign-in by code is refused as for HR today
(`login_codes.refusal`); kiosks are untouched; `controls.c_mfa_required` and `evidence_pack` count everyone covered.

**P2. Photo views audited.** A successful view by anyone but the owner is logged (copy `field.py:251`) on punch
photos (`devices.py:816`), unmatched faces (:777), camera snapshots (:611) and visitor photos (`gate.py:262`); once per
viewer and photo per 10 minutes (in-process cache), so Camera Log thumbnails and the 1-second snapshot don't flood it.

**P3. Face match threshold.** `match_threshold` beside `liveness_threshold` (`services/liveness.py:23`,
`FaceSettingsIn` `face.py:72`, Group HR, audited), 0.30–0.90, default 0.45, used by `face_events.py:30` (camera looked
up before the check), `face.py:51` and `kiosks.py:58`; optional `cameras.min_score` per camera. UI `FaceAttendance.jsx`
beside `Liveness()` (:110) and the camera form.

**P4. Privacy requests.** New `privacy_requests` (kind access / correction / deletion / objection / other; an employee
or an outside person; received, due = received + the setting's days, status open / in progress / done / refused,
owner, outcome, extension with reason). Employees file from My Privacy (`Privacy.jsx`); HR works them on a Requests
tab of `PrivacyAdmin.jsx` (read `require_admin`, change `require_privacy_hr`). Actions: `privacy.build_export`
(access), a profile change (correction), `retention.anonymise` for a leaver not on legal hold (deletion, refused with
the reason otherwise). Reminders before due and when overdue, copying the helpdesk SLA job (`scheduler.py:286`).

## Migration `1a9a4798ecac` (one, additive, reversible)

Columns: `exit_cases.resignation_file`, `probation_policies.early_reminder_days` (0), `employee_id_documents.review_date`,
`job_templates.version` (1) and `file`, `applicants.internal_employee_id`, `cameras.min_score`. Tables:
`job_template_versions`, `job_template_proposals`, `privacy_requests`. Data: the new exit steps (X3) and the
`meera_knockout` pin (R3), both undone on downgrade. Settings that are JSON need no migration.

## Shared files (new lines only)

`models/__init__.py`, `scheduler.py` (privacy reminders), `services/inbox.py` + `pages/Inbox.jsx` + inbox i18n (JD
proposals, privacy requests), `ai/app_notes.json`, `retention.py` (privacy requests kept 7 years). Employee-facing
text in 10 languages: `myexit.js`, `join.js`, `referrals.js`, the privacy messages, `documents.js`, `login.js`.

## Docs

`docs/requirements/sop-leftovers-p11.md` (acceptance criteria, from the template), `docs/plans/2026-12-26-p11-sop-leftovers.md`
(this plan + As built), ADR 0015 "a person decides on knock-out answers", ADR 0016 "internal applicants", roadmap
§77, the §69 F&F wording, and the gap analysis status section updated with what Phase 11 closed.

## Verification

- Backend: new `test_sop_leftovers_p11_exits.py`, `_onboarding.py`, `_hiring.py`, `_platform.py` (patterns:
  `test_offboarding_69.py`, `test_preboarding.py`, `test_recruit_p4_manager.py`, `test_signin_security.py`,
  `test_privacy.py`); a PostgreSQL test for the migration up and down (pattern `test_supplies_pg_76.py`); then the
  full unit suite (about 15 min, log to a file).
- Frontend: `vite build`, `check-i18n` (scratch copy), `check-contrast`, `build-app-map --check`.
- E2E `frontend/e2e/sop_leftovers_p11.spec.js` (resign with a letter on a phone, the four letters, join-link policies,
  JD proposal, internal application on a phone in Arabic, MFA setting, threshold, privacy request; axe on new screens)
  plus the related older specs (`offboarding_69`, `exits`, `preboarding`, `hiring_p4`, `probation`, `vault`, `privacy`,
  `signin_security`, `face_models`) on a fresh 5205 stack with one worker; `down -v` after.
- Screens looked at in Chrome at 1440 and 390 px (screenshots).
- Handover: stage on the branch and give the commit command; the owner commits, pushes and merges.

## As built (2026-12-26)
Code on branch `feat/sop-leftovers-p11` (from `docs/gap-status-after-phases` on `main` `0f64bac`); roadmap §77;
requirement `docs/requirements/sop-leftovers-p11.md`; ADRs 0015 and 0016.
- **Backend:**
  - The migration `1a9a4798ecac` is as planned.
  - New services:
    - `exit_extras.py`: the letter and the four letters.
    - `joiner_policies.py`.
    - `job_template_versions.py`.
    - `internal_applications.py`.
    - `privacy_requests.py`.
  - Changes in existing services:
    - `exits.py`: the steps, the welfare line, the draft letter, and `india` in HR's view.
    - `probation.py`: the early reminder.
    - `vault.py`: review dates and categories.
    - `login_security.py`: the levels.
    - `liveness.py`: the match threshold.
    - `audit_service.log_view_once`.
  - Inbox kinds `jd_proposal` and `privacy_request`.
  - A scheduler job for privacy reminders.
  - Retention keeps closed requests for 7 years.
  - Four letter templates.
- **Frontend:**
  - My Exit (letter, 10 languages) and Exits (letter, four letters, welfare amount).
  - Probation rules.
  - Join link (Company Policies, 10 languages).
  - Pre-boarding HR (Policies x of y, the switch).
  - ID documents (Review By, chips) and Check Documents (Category Settings).
  - Templates (versions, JD, proposals; managers read and propose).
  - Jobs & Referrals (Apply, My Applications, 10 languages).
  - Hiring Settings, and the Applicant page (Internal Applicant).
  - Sign-in Security (level select) and the two-step banner (everyone covered, 10 languages).
  - Face Attendance (Match Threshold) and Devices (a camera's threshold).
  - My Privacy (My Requests; English like the rest of the page) and Privacy (HR) (Requests tab).
  - Inbox (two kinds).
  - HR Documents names the new letters and offers no Publish for the labour office notice.
  - The AI's app notes.

Changes from the plan, found while building and looking at it:
- **Two-step sign-in:** sign-in by code stays refused for HR only. For the other levels a code is still allowed,
  because it already proves the phone; only password and single sign-on sign-ins ask the second step. This way a
  factory worker without a smartphone is not locked out.
- **No separate funeral step:** §69 already has "Welfare and funeral support request". §77 adds only the F&F line.
  Like every F&F, it is paid outside payment batches. §69's roadmap text now says the F&F "names the next of kin as
  payee".
- **Join-link policies are a setting** (Pre-boarding Settings → Policies on the Join Link), not a section that HR
  checks and sends back. Acceptances given before HR switches it off still become acknowledgements on Day 1.
- **Review dates:**
  - A new or changed review date may be at most a year back.
  - An overdue one kept as it is can still be saved.
  - An edit that does not send the date keeps it.
- **The labour office notice** can never be published from the Documents page. The API refuses it with 409.
- **HR's exit view carries `india`**, so the screen offers the leaving tax statement without guessing from the
  currency.
- **A single privacy request:** added `GET /api/privacy/requests/{id}` for the Inbox link. Privacy Inbox items go only
  to HR with the privacy area, and their title names the requester.
- **JD proposals:** the manager's notification about a decided proposal opens that proposal. The two-step 409 texts no
  longer say "HR accounts".
- **Internal applications:** withdrawing one does not allow applying for the same job again; the dialog says so. The
  channel shows as "Internal (employee)" in hiring lists.
- **Per-worker caches:** photo-view audit rows are kept once per viewer and photo in 10 minutes per API worker. The
  match threshold is read again within 10 seconds by each worker.

Checks:
- **Backend unit tests:**
  - `backend/tests/test_sop_leftovers_p11_exits.py` (11), `_onboarding.py` (9), `_hiring.py` (9), `_platform.py` (9).
  - `test_recruit_d.py` now sets the knock-out setting itself, in two tests.
  - Full unit suite on the final code: 3111 passed, 22 skipped (the PostgreSQL ones, run below).
- **PostgreSQL 16:** `backend/tests/test_sop_leftovers_pg_p11.py` (4): no model differences, the new steps on old
  exit templates, the knock-out pin, down and up. The 18 older PostgreSQL tests also pass on the new chain.
- **Frontend checks:** `vite build` passes; the main script is 1.03 MB, as before the phase (+3 KB of English
  messages). `check-i18n`, `check-contrast` and `build-app-map --check` (94 pages) pass.
- **Playwright on a fresh 5205 stack** (images of this branch, one worker):
  - `frontend/e2e/sop_leftovers_p11.spec.js` passed twice: 12 desktop tests and 1 phone test. axe found nothing on
    the join link's policies, document category settings, template versions, the propose dialog, Apply (Arabic),
    My Requests and HR's Requests tab.
  - 23 related older specs: 99 passed and 2 failed, with 6 not run after the failures. Both failures need 5195's data,
    as on 2026-12-24: `hiring_admin`'s logo for company 3 and `hiring`'s agency link.
  - Of the 6 tests that did not run: Channels needs company 3 too; the other 4 (Referrals included) passed alone.
  - On the phone: 4 passed.
- **Looked at in Chrome** at 1440 and 390 px, with no page errors: My Exit with a letter (phone), an exit's Letters,
  Exit Settings (welfare), Category Settings, Templates (HR) and Propose a Change (manager, phone), Apply in Arabic
  (phone), Sign-in Security (level), Face Match, My Requests (phone), HR's Requests and a request, and the Inbox
  chips.

Follow-ups added before the commit (2026-12-28, same branch):
- **File viewer** (`ReceiptViewer`, opened by every View File button): its buttons and PDF note in the 10 languages;
  the exit status chip on My Exit too (it was English).
- **HR adds or replaces a resignation letter** on the exit (Add Letter, Replace Letter after a confirm, Take a Photo
  on a phone), while the exit is not closed; `LetterPick` moved to `exitCommon.jsx` and is shared with My Exit.
- **Templates tab badge:** the JD proposals waiting for this HR person (not their own; none for a manager or auditor).
- **"Internal Applicant" chip** on the pipeline's cards and table rows.
- Checks: `vite build`, `check-i18n`, `check-contrast` pass; on a fresh 5205 stack the p11 spec passed 14 desktop
  tests and 1 phone test; exits, expenses, helpdesk, hiring, offboarding, vault and AI chats specs passed (52; the one
  failure is `hiring`'s agency link, which needs 5195's data); looked at in Chrome (pipeline chip, badge, Add Letter
  at 1440 and 390 px, the viewer in Arabic on a phone).

Not done here: the 5215 update and the 5195 deploy (on the owner's go), the commit, push and merge (the owner's).
