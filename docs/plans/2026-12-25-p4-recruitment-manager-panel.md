# Plan: Phase 4, recruitment manager and panel steps

- **Date:** 2026-12-25
- **Status:** Built on branch `feat/recruit-panel` (owner's OK 2026-12-25); see "As built" at the end
- **Branch / worktree:** `feat/recruit-panel` from `8995282`, in `../new-hrms-p4` (Phase 2 CCTV is staged on
  `feat/cctv-alerts` in the main folder; Phase 3 is planned in another session)
- **Related:** `docs/requirements/recruitment-manager-and-panel.md` (criteria 1-12), gap report
  `docs/plans/2026-12-24-sop-gap-analysis.md` section 1 (REC-01..10), Phase 1 plan
  `docs/plans/2026-12-24-phase1-quick-fixes.md` and roadmap §67 (done, not redone here)

## Context

The client's Recruitment SOP gives the department manager real decisions: approve the job advert, return a
shortlist within two working days, sit on the panel and sign one joint rating sheet. Today in new-hrms a manager
can only raise a requisition and view the pipeline of vacancies where they are the hiring manager; HR does every
step, the panel gets nothing before the interview, each interviewer fills a separate scorecard, and passing the
automatic screening shortlists an applicant with no person deciding. This phase adds the manager's and the panel's
steps, the regret letter with coded reasons, the human shortlist decision and the offer fallbacks, so a vacancy
goes from requisition to accepted offer inside the HRMS with no e-mail side channel.

Already done in Phase 1 (commit `8995282`, §67), not touched again: an offer above the band needs another
authorised signatory (criterion 8, owner decision 2026-12-24); messages to applicants without a phone go by e-mail
and show "not sent" when nothing could go (most of criterion 11; the regret letter and coded reason are new here).

## Evidence (code at `8995282`)

| Req | Today | Evidence |
|---|---|---|
| REC-01 JD on requisition | No JD field on a requisition; only `template_id`. Submit checks the headcount plan, not a JD. No "send back" action | `backend/app/models/recruit.py:69-103`; `requisition_act` submit `backend/app/services/recruit_vacancies.py:433-446`; actions `submit/approve/reject/cancel` `backend/app/routers/recruit.py:279-283`; templates HR-only `backend/app/routers/recruit.py:123-138`; comment kinds `backend/app/services/recruit_vacancies.py:396` |
| REC-02 Advert approval | Opening a vacancy only validates fields; HR publishes at once. No approval fields on `Vacancy` | `vacancy_status` `backend/app/services/recruit_vacancies.py:651-681` (open branch 661-664); `Vacancy` `backend/app/models/recruit.py:119-162`; route HR-only `backend/app/routers/recruit.py:377-380`; the public advert fields `job_of` `backend/app/services/recruit_channels.py:143-160` |
| REC-03 Channels, dates | Posts close only when the vacancy is paused/closed/filled; nothing closes them on `closes_on` (the careers page hides the job, portals keep it). No run dates per channel, no record of date extensions | `_close_posts` `backend/app/services/recruit_vacancies.py:714-726`; `is_open` `backend/app/services/recruit_channels.py:166-169`; `close_post` calls the portal `backend/app/services/recruit_channels.py:265-273`; `ChannelPost` `backend/app/models/recruit.py:423-441`; no closing job in `backend/app/scheduler.py` (recruit jobs 389, 513, 840-841) |
| REC-05 Screen, pre-screen, manager shortlist | Passing the automatic screening moves to `shortlisted`; Meera then offers interview times at once. Managers cannot move applicants (`require_admin`); no pre-screen record. Manager scope is `Vacancy.hiring_manager_id` only (no delegate); others get 404. Hiring pages and inbox recruit items need role admin or manager | `careers.screen` `backend/app/services/careers.py:766-790` (786); `meera.finish` `backend/app/services/meera.py:1162-1173` (1172); move route `backend/app/routers/recruit.py:587-591`; `ensure_can_see_vacancy` `backend/app/services/recruit_applicants.py:85-100`; `_manages` `backend/app/routers/interviews.py:231-232`; `may_read_cards` `backend/app/services/recruit_interviews.py:1058-1060`; `hr_or_manager` `backend/app/routers/recruit.py:35-38`; inbox gate `backend/app/services/recruit_vacancies.py:859-861`; Hiring route `frontend/src/App.jsx:382`, tabs `frontend/src/pages/hiring/HiringLayout.jsx:11-22` |
| REC-06 2-day SLA | SLA reminders cover leave, overtime, corrections, expenses, travel, headcount plans only (every 30 min); reminders are unique per (kind, item, level) | `SLA_DEFAULTS` `backend/app/services/workflow.py:23-32`; `run_sla` 106-145; `_approval_sla_job` `backend/app/scheduler.py:555-566`; `ApprovalReminder` `backend/app/models/workflow.py:36-44` (unique 38); working-day rule `_off_day` `backend/app/services/recruit_interviews.py:543-549`, `is_holiday` `backend/app/services/attendance_status.py:390` |
| REC-07 Scheduling | Candidates book from 1 hour ahead. Only the candidate is messaged on booking; interviewers and reception get nothing; no attendance confirmation; no application form | `LEAD` `backend/app/services/recruit_interviews.py:36`, used 501 and in `book`; `notify` 744-753 (candidate only); `schedule` 850-874; `Interview` `backend/app/models/recruit.py:331-356`; interviewers' own pages `frontend/src/App.jsx:378-380` |
| REC-07 Pack access | Resume download is HR or the hiring manager only (and role admin/manager); an interviewer cannot open it. Meera's summary holds the expected pay | `download_file` `backend/app/routers/recruit.py:501-510` via `ensure_can_see_applicant`; summary `backend/app/services/careers.py:760-763` |
| REC-08 Questions, joint sheet | One `Scorecard` per interviewer (unique), criteria 1-5, no total out of 60, no bands, no signatures; `panel()` averages; no interview question list | `Scorecard` `backend/app/models/recruit.py:359-372` (361); `save_scorecard` `backend/app/services/recruit_interviews.py:1073-1113`; `panel` 1123-1173; `validate_rounds` `backend/app/services/recruit_vacancies.py:198` |
| REC-09 Backups, JD, working days | No ranked 2nd/3rd choice; a decline only notifies every HR person; `select` marks the vacancy filled counting dropped joiners too and needs a phone; drop logic lives in the router; offer deadline in calendar days (default 7); no JD with the offer | `decline` `backend/app/services/candidates.py:797-811`; filled count `backend/app/services/recruit_interviews.py:1432-1444` vs `openings_taken` 1362; phone 1387-1388; drop `backend/app/routers/candidates.py:445-461`; `offer_deadline` `backend/app/services/candidates.py:363-375` (371); `expires_in_days` `backend/app/routers/candidates.py:213` |
| REC-10 Regret letter, reasons | Reason is free text (300); the rejection message is a short text; no letter. Every rejection goes through `rc.move`: knock-out, pipeline move, interview panel, closing a vacancy (also its erased-applicant branch) | `rc.move` `backend/app/services/recruit_core.py:205-228`; callers `backend/app/services/careers.py:771`, `backend/app/services/recruit_applicants.py:478`, `backend/app/services/recruit_interviews.py:1468`, `backend/app/services/recruit_vacancies.py:702-704`; `RejectIn` `backend/app/routers/interviews.py:118-120`; `notify_email` has no attachments `backend/app/services/messaging.py:1298-1318`, `_send_email` takes them `backend/app/services/alert_service.py:43-64`; letter PDFs `backend/app/services/document_service.py:50-72` (xhtml2pdf); reject dialog `frontend/src/pages/hiring/interviewCommon.jsx:503-530` |
| Erasure | `erase` clears answers and summary and sets open applications to withdrawn directly (not through `move`) | `backend/app/services/recruit_core.py:474-498` |
| Settings, texts | Hiring settings are one install-wide JSON (`AppSetting "recruit"`); candidate texts exist in all 10 languages | `DEFAULTS` `backend/app/services/recruit_core.py:40-50`; `backend/app/services/recruit_texts.py:7-176`; Meera texts in `backend/app/services/meera.py` |

## Owner decisions (2026-12-25)

- **Q1 REC-09 is in this phase:** ranked 2nd/3rd choices with "Offer to the Next Candidate", the approved JD with
  the offer, reply deadline in working days (default 3).
- **Q2 Advert approval: one switch** in Hiring Settings for every vacancy, off by default (no per-grade list).
- **Q3 Meera after a passed screening: a per-vacancy switch** "Candidates Book Right After Screening", off by
  default. Off: the applicant is "Screened" and a person shortlists. On: today's instant booking.
- **Q4 Internal applications by employees: a later phase.** This phase does REC-03's run dates, auto-close and
  date extension history only.

Input still needed from the client (does not block building): the SOP's 12 rating-sheet traits and band names and
ranges. The sheet ships as an HR-editable template with a placeholder set (end of this file); only "Exceptional
48-60" is known from the SOP.

## Scope

**In**
1. REC-01: a job description on the requisition, required for a new position; HR can return a requisition to the
   manager for changes; the approved JD becomes the vacancy's description.
2. REC-02: advert approval by the vacancy's hiring manager (or their delegate) when the switch is on.
3. REC-03: run dates per channel post; posts closed automatically after their run or the vacancy's closing date;
   closing-date extensions kept with a reason.
4. REC-05: automatic screening marks applicants "Screened" (stage `hr_review`), never "Shortlisted" (unless the
   vacancy's Q3 switch is on); HR's phone pre-screen record; HR sends screened applicants to the hiring manager; the
   manager shortlists or rejects with a coded reason; the manager's delegate acts while they are away.
5. REC-06: shortlist due date in working days (default 2); reminder to the manager the next working morning, HR
   told one working day later; an on-time report per manager.
6. REC-07: minimum booking notice as a setting; panel members confirm availability; reception on each interview;
   the panel gets the candidate pack (schedule, resume, answers, pre-screen, form, JD, questions, rating sheet) in
   the app; the candidate gets an attendance confirmation request and an application form link.
7. REC-08: interview questions per round (HR, situational, job); a joint rating sheet per round (12 traits x 1-5,
   total out of 60, band), final only when every panel member has signed.
8. REC-09: ranked 2nd/3rd choices, "Offer to the Next Candidate" after a decline or expiry, the approved JD as an
   annexure page of the offer letter, reply deadline in working days.
9. REC-10: a coded reason on every rejection; a regret letter (PDF attached for e-mail candidates), sent once.

**Out**
- §65 items A-E (discussion step, portal accounts, website embed, pool suggestions, meeting links).
- Internal applications by employees (Q4: later phase), JD templates with versions or file attachments,
  Outlook / Graph invites (the ICS feed stays), eRecruiter, gate visitor passes for candidates.
- Offer above band (Phase 1). Translating the HR/manager hiring screens: they are English today like the rest of
  Hiring. Candidate pages and candidate messages are in the 10 languages, as `recruit_texts` and Meera are now.
- WhatsApp documents: phone-only candidates get the regret as a text in their language, not as a PDF.

## Assumptions
- "Department manager" = the vacancy's hiring manager (`Vacancy.hiring_manager_id`); a requisition raised by a
  manager already makes them hiring manager (`vacancy_from_requisition`, `recruit_vacancies.py:602`). Their active
  delegates (`ApprovalDelegation`, `workflow.delegators_for`) act for them on dates the delegation covers, within
  the delegator's vacancies only (the requirement's "manager on leave" case; ADR below).
- Not-yours stays 404 in `/recruit/*` and 403 in `/recruit/interviews/*`, each router's existing rule (others'
  records are not revealed). Criterion 4 says 403; its wording is updated to match.
- Working days = the company's weekend days and the site's holidays (the rule in `_off_day`), in the site's time.
  Reminders go at or after 09:00 site time.
- HR's own scheduling (`POST /recruit/interviews`) is not limited by the booking notice (HR agreed the time with the
  candidate); candidate booking, Meera and invite links are.
- The application form asks: contact details, education, past employers (filled from the parsed resume), two
  references (name, relation, phone), a declaration and the typed name. Answers go to the applicant record.
- The coded reason is internal; the regret letter never states it.
- Any stage change by HR closes an open manager request (decision `hr`), so HR can always act.
- The manager's "Not Suitable" rejects without telling the candidate; HR sends regret letters in one go from the
  vacancy page (the SOP has HR write to candidates).
- Reception defaults to the site's gate keepers (`Employee.gate_location_id`, `backend/app/models/employee.py:125`);
  HR changes it per interview. No new per-site setting.
- A reserve without a phone cannot be offered (a joiner record needs a phone, `select` today): the panel shows
  "Add a phone number" next to that choice, and Offer Next asks for it.

## User flows
1. **Requisition (manager):** Hiring -> Requisitions -> New -> picks a template (fills the JD) or writes it ->
   Send. A new position with no JD: "Add a job description for a new position." HR opens it -> Approve, Reject or
   **Return for Changes** (note, kept as a comment) -> the manager edits and sends again. Approved -> HR makes the
   vacancy; its description is the approved JD.
2. **Advert (switch on):** HR drafts the vacancy (AI or template) -> **Ask {manager} to Approve** -> the manager's
   Inbox: "Approve the advert for {title}" (link) -> the advert read-only -> **Approve** or **Ask for Changes**
   (note). HR presses Open: refused until approved ("{manager} has not approved this advert yet. We asked them
   again."). Changing the advert text of a live job with the switch on: "Pause the job to change its advert, then
   ask {manager} again." Extending the closing date or openings is not an advert change.
3. **Shortlist:** applicants pass the automatic screening -> "Screened" column -> HR may record a **Phone
   Pre-screen** (outcome and notes) -> selects applicants -> **Send to {manager}** (due {date}) -> the manager's
   **To Shortlist** tab (badge) and Inbox link; a delegate with an employee login gets **My Hiring Tasks** -> per
   applicant: resume, answers, pre-screen -> **Shortlist** or **Not Suitable** (reason) -> HR sees "Shortlisted by
   {name}" -> invites or schedules as today. Not decided by the due day: the manager (and delegate) is reminded the
   next working morning; HR is told one working day later.
4. **Interview:** HR schedules (panel from the round, reception from the site's gate keepers) -> each panel member
   gets "Interview with {name}, {when}: confirm" (Confirm / Can't Make It) and the pack on My Interviews; reception
   gets name, time, round and place -> the candidate gets the booking message, then "Please confirm you will come"
   and the application form link -> the booking page shows **Confirm I Will Attend**; HR sees confirmed, panel
   replies and form status.
5. **Joint rating sheet:** from the start time, any panel member (or HR) fills 12 traits, comments and
   recommendation -> total out of 60 and band shown live -> each panel member presses **Sign** -> "Signed by 2 of
   3" -> all signed: Final. A change after a signature clears the signatures ("The sheet changed: sign again").
   Two people saving at once: the second gets "Someone saved this sheet just now: check it and save again."
6. **Rejection:** every Reject dialog asks a **Reason** (codes) and offers **Send the Regret Letter** -> e-mail
   candidates get the letter as a PDF with a short note in their language, phone candidates a polite text -> the
   applicant page shows "Regret letter sent {date}" and HR opens the PDF from the applicant's files. Closing a
   vacancy with open applicants queues at most one letter each.
7. **Next candidate:** on the interview panel HR marks 2nd and 3rd choices -> the 1st declines or lets the offer
   lapse -> HR's Inbox and the joiner page: **Offer to the Next Candidate: {name}** -> a new joiner record with the
   same terms (a passed joining date asks for a new one) -> HR makes the offer as usual. No choice left: the vacancy
   is paused and HR sees "No ranked choice left: shortlist again."

Error states: no hiring manager on the vacancy ("Choose the hiring manager first: they approve the advert" /
"... they shortlist"); nobody reachable ("not sent: no phone or e-mail", Phase 1); sheet incomplete when signing
("Rate every trait and choose a recommendation"); a joint-sheet round with no panel ("Add the panel first"); a
panel member removed after signing (their signature goes and a final sheet re-opens).

## API contract
All under `/api`. "HR" = `require_admin` (auditor refused for changes as today). "Acting manager" = the vacancy's
hiring manager or their active delegate (`acting_manager_ids`); anyone else gets 404 (403 in the interviews router).

| Method | Path | Who | Request | Response | Errors |
|---|---|---|---|---|---|
| POST, PUT | `/recruit/requisitions[/{rid}]` (existing) | HR, manager (own draft) | adds `job_description` (str <= 20000) | adds `job_description` | as today |
| POST | `/recruit/requisitions/{rid}/submit` (existing) | raiser, HR | — | — | 422 `job_description` "Add a job description for a new position." (reason `new`, blank JD) |
| POST | `/recruit/requisitions/{rid}/return` (new action) | HR | `{note: 3-500}` | requisition (status `draft`, comment kind `returned`) | 409 not pending; 422 note; refused on own requisition |
| POST | `/recruit/vacancies/{vid}/advert/ask` | HR | — | vacancy view with `advert` | 409 `no_hiring_manager`; 409 already approved and unchanged |
| POST | `/recruit/vacancies/{vid}/advert/approve` | acting manager | — | vacancy view | 404; 409 not waiting |
| POST | `/recruit/vacancies/{vid}/advert/changes` | acting manager | `{note: 3-500}` | vacancy view | 404; 409 not waiting; 422 |
| POST | `/recruit/vacancies/{vid}/status` (existing) | HR | unchanged | unchanged | 409 `advert_not_approved` (asks the manager when not already asked); 409 `advert_changed` |
| PUT | `/recruit/vacancies/{vid}` (existing) | HR | adds `date_reason` (3-300), `instant_booking` (bool) | adds `advert`, `date_changes`, `instant_booking` | 409 `advert_locked` (advert fields of an open job, switch on); 422 `date_reason` when `closes_on` moves later on an open or paused job |
| GET | `/recruit/vacancies` (existing) | HR, acting manager | unchanged | managers also see vacancies they stand in for | — |
| PUT | `/recruit/channels/posts/{pid}` (existing) | HR | adds `runs_from`, `runs_to` (dates) | adds both | 422 `runs_to` before `runs_from` |
| POST | `/recruit/applications/{id}/prescreen` | HR | `{outcome: pass/fail/hold, notes <= 2000}` | application view with `prescreen` | 409 closed application |
| POST | `/recruit/vacancies/{vid}/send-to-manager` | HR | `{application_ids: 1-200, note <= 500}` | `{sent, due_on, skipped: [{id, why}]}` | 409 `no_hiring_manager` |
| GET | `/recruit/shortlist` | any signed-in user (empty unless acting manager), HR | `?vacancy_id=` | open requests with `due_on`, `overdue`, applicant summary, pre-screen; adverts waiting for this person | — |
| POST | `/recruit/shortlist/{request_id}/decide` | acting manager | `{decision: shortlist/reject, reason_code, note <= 500, version}` | request + application view | 404; 409 not open; 422 `reason_code` (reject) |
| POST | `/recruit/applications/{id}/move` (existing) | HR | adds `reason_code` | unchanged | 422 `reason_code` when moving to `rejected` |
| POST | `/recruit/interviews/applications/{id}/reject` (existing) | HR | adds `reason_code`; `reason` required only for `other` | unchanged | 422 |
| POST | `/recruit/vacancies/{vid}/regrets` | HR | — | `{queued, not_reachable}` | — |
| GET, PUT | `/recruit/settings` (existing) | HR (PUT full HR) | adds `advert_approval` (false), `shortlist_sla_days` (1-10, 2), `booking_notice_hours` (0-336, 1), `offer_reply_days` (1-30, 3), `offer_attach_jd` (true), `panel_sees_pay` (false), `rating_sheet` ({traits, bands}), `reason_codes` ([{code, label}]) | merged settings | 422 bands with gaps or overlaps; 422 a reason code in use removed |
| GET | `/recruit/lookups` (existing) | HR, managers | — | adds `reason_codes` | — |
| POST, PUT | `/recruit/interviews[/{iid}]` (existing) | HR | adds `reception_ids` | adds `reception`, `panel_replies`, `confirmed_at` | 422 unknown person |
| POST | `/recruit/interviews/{iid}/reply` | a panel member | `{reply: yes/no, note <= 300}` | interview view | 403 not on the panel; 409 cancelled or past |
| GET | `/recruit/interviews/{iid}` (existing) | panel, HR, acting manager | — | adds `pack` (resume file ids, answers, pre-screen, form, JD, round questions; summary and pay only for HR, the acting manager, or when `panel_sees_pay`) | as today |
| GET | `/recruit/interviews/{iid}/files/{fid}` (new) | a panel member of this non-cancelled interview until 30 days after it, HR, acting manager | — | the applicant's resume or other file (not `regret`) | 403; 404 file not this applicant's (each open audited `applicant_file_opened`) |
| GET | `/recruit/interviews/{iid}/sheet` | panel, HR, acting manager | — | sheet view (`traits, ratings, total, max_total, band, comments, recommendation, signatures, status, version, can_edit, can_sign`) | 403; 409 not a joint-sheet round |
| PUT | `/recruit/interviews/{iid}/sheet` | panel, HR | `{ratings: [{trait, score 1-5, note <= 500}], comments <= 4000, recommendation, version}` | sheet view | 409 `version` (someone saved first); 409 before start, cancelled or final; 409 no panel; 422 |
| POST | `/recruit/interviews/{iid}/sheet/sign` | a panel member (never HR for them) | `{version}` | sheet view | 403; 409 `version`; 409 incomplete; 409 already signed |
| POST | `/public/interview/book/{token}/confirm` | candidate link | — | `{confirmed_at}` | 404/410 link; 409 no scheduled interview |
| GET, POST | `/public/interview/form/{token}` | candidate link (purpose `form`) | form fields | `{saved_at}` | 404/410; 409 erased or closed; 422 |
| POST | `/recruit/interviews/applications/{id}/reserve` | HR | `{rank: 2, 3 or null}` | panel view | 409 selected or closed; 409 rank taken |
| POST | `/candidates/{cid}/offer-next` | HR | `{joining_date?, phone?}` | `{candidate, application_id}` or `{no_reserve: true}` | 409 the candidate has not declined or expired; 422 joining date or phone |
| POST | `/candidates/{cid}/offer` (existing) | HR | `expires_in_days` now working days, default `offer_reply_days` | unchanged; the letter has the JD annexure | as today |

## Data model & migration
One revision, `backend/alembic/versions/<id>_recruit_panel_p4.py`, additive only (nullable columns or server
defaults; recruitment tables are small), `down_revision = "d5f7a9c1e3b6"`.

| Table | Change |
|---|---|
| `requisitions` | `job_description` Text |
| `vacancies` | `advert_status` String(10) default `none` (none / waiting / approved / changes), `advert_sha256` String(64), `advert_asked_at` DateTime, `advert_decided_by` FK employees SET NULL, `advert_decided_at` DateTime, `advert_note` String(500), `date_changes` JSON ([{field, from, to, reason, by, at}]), `instant_booking` Boolean default false |
| `channel_posts` | `runs_from` Date, `runs_to` Date |
| `applications` | `prescreen` JSON ({by, at, outcome, notes}), `reason_code` String(30), `regret_due_at` DateTime, `regret_sent_at` DateTime, `form` JSON, `form_submitted_at` DateTime, `reserve_rank` SmallInteger; partial unique index (`vacancy_id`, `reserve_rank`) where `reserve_rank` is not null |
| `interviews` | `reception_ids` JSON, `panel_replies` JSON ({id: {reply, note, at}}), `confirmed_at` DateTime |
| `shortlist_requests` (new) | `id`, `application_id` FK applications CASCADE (index), `vacancy_id` FK vacancies CASCADE (index), `entity_id` FK legal_entities CASCADE (index), `manager_id` FK employees SET NULL (the hiring manager when sent), `sent_by` FK SET NULL, `sent_at`, `note` String(500), `due_on` Date (index), `decision` String(10) null (shortlist / reject / hr / closed), `decided_by` FK SET NULL, `decided_at`, `reason_code` String(30), `decision_note` String(500). One row per application per send, so sending again starts a new request with its own reminders |
| `panel_sheets` (new) | `id`, `interview_id` FK interviews CASCADE unique, `entity_id` FK legal_entities CASCADE (index), `traits` JSON (snapshot), `ratings` JSON, `total` Integer, `max_total` Integer, `band` String(40), `comments` Text, `recommendation` String(10), `signatures` JSON ([{id, name, at, sha256}]), `status` String(8) default `draft`, `version` Integer default 1, `updated_by` FK SET NULL, `updated_at`, `finalised_at` |

- No column named `employee_id` (the recruit models' rule, `models/recruit.py:20`). New models go in
  `backend/app/models/recruit.py` and the import line `backend/app/models/__init__.py:33`.
- Reminders reuse `ApprovalReminder` with kind `shortlist` and `item_id` = the request id.
- No backfill: old applications keep their stage; old rejections have no `reason_code` (allowed for old rows).
- `ApplicantFile.kind` is String(12): the stored regret letter uses kind `regret`.
- Merge with Phase 2: its `e1a3c5e7b9d2_cctv_alerts_68.py` also sits on `d5f7a9c1e3b6`. If CCTV merges first,
  this branch re-points its `down_revision` before its commit; if this branch reaches 5195 before CCTV merges, add
  an `alembic merge` revision instead of re-pointing.
- Settings stay in `AppSetting "recruit"` (no migration).

## Backend changes
- `backend/app/models/recruit.py`: the columns above, `ShortlistRequest`, `PanelSheet`, `REASON_DEFAULTS`;
  `FILE_KINDS` in `recruit_applicants.py` gains `regret`.
- `backend/app/services/attendance_status.py`: `is_off_day(db, day, entity_id, location_id)` next to
  `is_holiday`; `backend/app/services/recruit_core.py`: `working_days_after(db, entity_id, location_id, start, n)`;
  `recruit_interviews._off_day` calls `is_off_day` (one rule).
- `backend/app/services/recruit_core.py`: new `DEFAULTS` keys; `move(..., reason_code=None)` requires a known code
  when moving to `rejected` (422 "Choose a reason"), stores it, and closes any open `ShortlistRequest` of the
  application on a stage change (decision `hr`, or the decision being made); `erase` also clears `form`,
  `prescreen`, request notes and sheet comments, and closes open requests (`closed`); `tell(...,
  attachments=None)`; the attachment name goes in the thread message's `meta`.
- `backend/app/services/messaging.py`: `notify_email(..., attachments=None)` passed to `_send_email` (the test
  provider sends nothing, as today).
- `backend/app/services/recruit_applicants.py`: `acting_manager_ids(db, user)` (own id + people they stand in for
  today); `manager_vacancy_ids`, `ensure_can_see_vacancy(db, user, v)` and `ensure_can_see_applicant` use it;
  `move_and_tell` passes `reason_code` and queues the regret letter when `tell`.
- `backend/app/routers/recruit.py` and `backend/app/routers/interviews.py`: the vacancy list filter (`recruit.py:347`)
  and `_manages` (`interviews.py:231-232`, 296) use `acting_manager_ids`; `recruit_interviews.may_read_cards` too.
- `backend/app/services/recruit_vacancies.py`: `job_description` in `REQ_FIELDS`; submit check; `return` action
  (status draft, a `RequisitionComment` kind `returned`, the raiser told, audit `requisition_returned`);
  `vacancy_from_requisition` copies the JD into `description`; `advert_fields(v)` = `recruit_channels.job_of` minus
  `closes_on`, `openings`, `apply_url`, and `advert_hash(v)`; `vacancy_status` open check; `vacancy_save` lock (only
  those fields) and `date_changes`; `inbox_items` adds advert and shortlist items as links (no inline actions) for
  any acting manager, whatever their role; `_reject_open` passes code `filled` (also on the erased branch, 702) and
  queues letters instead of sending them inline.
- `backend/app/services/careers.py`: `screen` moves a pass to `hr_review` (screening `passed` = "Screened"), or to
  `shortlisted` only when the vacancy has `instant_booking`; knock-outs pass code `knockout`.
- `backend/app/services/meera.py`: `finish` says new text `m_end_screened` (10 languages) and offers times only when
  `instant_booking`.
- New `backend/app/services/recruit_shortlist.py`: `prescreen`, `send_to_manager`, `decide` (row locked with
  `with_for_update`, as `backend/app/services/esign.py:979`), `open_for(user)`, `run_sla(db, now)`: level 1 on the
  first working day after `due_on` from 09:00 site time to the manager and their delegates, level 2 one working day
  later to the vacancy's recruiter plus `manpower.eligible_ids(db, {"who": "hr"}, entity_id)` (not every HR head:
  that list holds other companies' HR and auditors); one message per person per vacancy listing the names;
  `sla_report(db, since)`.
- `backend/app/services/workflow.py`: `run_sla` calls `recruit_shortlist.run_sla` at its end (the existing 30-minute
  job; `backend/app/scheduler.py` is not touched).
- New `backend/app/services/recruit_regret.py`: `reason_codes(db)`, `check_code(code, reason)`, `letter_pdf(app)`
  through `document_service` with a new `regret_letter` template (`backend/app/templates/regret_letter.html`
  extending `_base_letter.html`, English, as the other letters); `send(db, app, by)` (once: `regret_sent_at`; the PDF
  stored as an `ApplicantFile` kind `regret`, so the existing file route serves it and erase deletes it; e-mail with
  the PDF and a note in the candidate's language; phone: the existing polite text; audit `regret_sent`);
  `queue(app)` sets `regret_due_at`; `send_due(db, limit=100)`. A single rejection sends at once; bulk ones (closing
  a vacancy, Send Regret Letters) are queued and sent by the 10-minute `recruit_interviews.run()`.
- New `backend/app/services/recruit_panel.py`: `notice_hours(db)` (replaces `LEAD` in `open_slots`, `book`,
  `invite`); `send_pack(db, iv)` on booking, reschedule and panel change (in-app + push to each new panel member;
  reception gets the schedule only; cancel tells both); `reply` (interview row locked); candidate `confirm_ask`
  (new link purpose `form`, message `interview_confirm_ask`, 10 languages); `confirm`; `form_view` / `save_form`;
  `sheet_view`, `save_sheet`, `sign` (row locked, `version` checked, signature holds the content hash),
  `on_panel_change` (drops removed members' signatures, re-opens a final sheet, audit); `pack_of(iv, user)` (no
  summary or pay unless allowed); `file_for(iv, user, fid)`.
- `backend/app/services/recruit_interviews.py`: `validate_rounds` accepts `questions` [{category hr / situational /
  job, text}] (<= 30) and `sheet` (`individual` / `joint`); a joint round needs interviewers; `panel()` adds the
  joint sheet and leaves joint rounds out of "missing scorecards"; `schedule` / `reschedule` / `book` call
  `recruit_panel`; `select` counts with `openings_taken` (not every joiner ever made) so a dropped joiner frees the
  opening; `run()` also runs `recruit_channels.close_due_posts` and `recruit_regret.send_due`; `reserve`,
  `next_reserve`.
- `backend/app/services/recruit_channels.py`: `update_post` takes run dates; `close_due_posts(db, today)` closes
  live posts past `runs_to` or the vacancy's `closes_on` (calls the portal as `close_post` does) and tells the
  recruiter once per vacancy.
- `backend/app/services/candidates.py`: `drop(db, c, reason, by)` moved from the router
  (`backend/app/routers/candidates.py:445-461`, which then calls it); `offer_deadline` counts working days;
  `make_offer` appends the approved JD (requisition JD, else vacancy description) as an annexure page when
  `offer_attach_jd`; `decline` and `expire_offers` tell HR "Offer to the Next Candidate" when a reserve exists;
  `offer_next` (`drop` with "Declined the offer" / "Offer lapsed", the application to `withdrawn`, the vacancy to
  `paused` if it was filled and its requisition back to `approved`, `select` with the previous terms).
- `backend/app/services/recruit_texts.py`: candidate keys in 10 languages: `interview_confirm_ask`, `regret_note`,
  `regret_subject`. `backend/app/services/recruit_reports.py`: `shortlist_sla` block.
- Routers: `backend/app/routers/recruit.py` (requisition action, advert, pre-screen, send-to-manager, shortlist,
  decide, regrets, settings, lookups), `backend/app/routers/interviews.py` (reply, files, sheet, public confirm and
  form, reserve), `backend/app/routers/recruit_channels.py` (run dates), `backend/app/routers/candidates.py`
  (offer-next, drop via the service). No new router file, so `backend/app/main.py` is not touched.
- `backend/app/mcp/recruit_tools.py`: stage word "Screened"; the AI tools never shortlist.
- `backend/app/ai/app_notes.json`: To Shortlist, My Hiring Tasks, rating sheet and regret letters for the assistant.

## Frontend changes
- `frontend/src/pages/hiring/Requisitions.jsx`: JD text area (filled from the chosen template), read-only after
  sending; HR **Return for Changes** (note); returned comments in the history.
- `frontend/src/pages/hiring/VacancyPage.jsx` + new `AdvertApproval.jsx`: status card (Not Asked / Waiting for
  {name} / Approved by {name} {date} / Changes Asked: note), Ask to Approve (HR), Approve / Ask for Changes (acting
  manager); Open shows the 409 text; "Regret letters to send: N" with **Send Regret Letters**.
- `frontend/src/pages/hiring/VacancyForm.jsx`: reason field when the closing date moves later; date history list;
  "Candidates Book Right After Screening" switch with help text; rounds editor: questions and "Joint Rating Sheet".
- `frontend/src/pages/hiring/VacancyPosts.jsx`: run dates per post.
- `frontend/src/pages/hiring/PipelineBoard.jsx`: column label "Screened" for `hr_review` + passed; badges "With
  {manager}, due {date}" / "Overdue" / "Shortlisted by {name}"; select and **Send to Manager**.
- New `frontend/src/pages/hiring/ShortlistQueue.jsx`: adverts to approve and applicants to shortlist (cards on
  phones), resume viewer, answers, pre-screen, Shortlist / Not Suitable (reason). Two routes in
  `frontend/src/App.jsx`: tab "To Shortlist" under `/hiring` (`HiringLayout.jsx` TABS, admin + manager, badge) and
  `/my-hiring` "My Hiring Tasks" for delegates with any role, next to `/my-interviews` (`App.jsx:378-380`).
- `frontend/src/pages/hiring/ApplicantPage.jsx`: Phone Pre-screen dialog, manager decision line, reason label,
  "Regret letter sent".
- `frontend/src/pages/hiring/interviewCommon.jsx`: `RejectDialog` and the pipeline move dialog get the reason select
  (required) and "Send the regret letter" (default on); schedule dialog gets Reception.
- `frontend/src/pages/hiring/InterviewPanel.jsx`: panel replies, confirmed, form status, joint sheet summary,
  "2nd Choice" / "3rd Choice" marks (with "Add a phone number" when missing).
- New `frontend/src/pages/hiring/RatingSheet.jsx` at `/my-interviews/:id/sheet` (any panel member) and linked from
  Hiring: 12 traits as radio rows 1-5 (keyboard and screen-reader friendly), live total and band, comments,
  recommendation, Sign, signatures list, the 409 "someone saved first" message. `Scorecard.jsx` shows the Candidate
  Pack (files through the interview's file route) and links to the sheet for joint rounds.
- `frontend/src/pages/hiring/HiringSettings.jsx`: the new settings; rating sheet editor (traits, bands); reason
  codes.
- `frontend/src/pages/hiring/Reports.jsx`: Manager Shortlist On Time block.
- `frontend/src/pages/InterviewBook.jsx`: Confirm I Will Attend; link to the form. New public
  `frontend/src/pages/ApplicationForm.jsx` (route `/interview-form/:token`); texts in
  `frontend/src/i18n/messages/careers.js` (10 languages).
- Joiner page: "Offer to the Next Candidate" button and the no-reserve message.
- Reuse: `Modal`, `Field`, `Badge`, shared tab row, `splitErrors`, `confirmDiscard`, react-query keys under
  `['hiring']`. UI labels in Title Case. No Sidebar change; `build-app-map.mjs --check` still run.

## Security considerations
- Manager acting on others' applicants -> every manager endpoint resolves the vacancy and checks
  `acting_manager_ids`; others 404 (403 in the interviews router); nothing written (tests).
- Delegates -> only on the delegation's dates and only the delegator's vacancies; every action records who acted
  and for whom.
- Panel reading resumes -> only through the interview's own file route, for a non-cancelled interview they are on,
  until 30 days after it; each open audited; Meera's summary and pay hidden unless `panel_sees_pay`.
- Advert changed after approval -> content hash of the public fields checked at Open; those fields locked on a live
  job while the switch is on.
- Signature forgery, lost signatures -> only listed panel members sign, never HR for them; signature holds the
  content hash; row lock and `version` on save and sign; any edit clears signatures; each save and sign audited.
- Public form and confirm links -> hashed tokens with expiry (`RecruitLink`), rate limited like booking, length caps,
  refused for erased or closed applications.
- Regret letter -> never states the internal reason; sent once (`regret_sent_at`), even across bulk closes; bulk
  sends queued (max 100 a run), not inside the request.
- Erasure -> the new personal fields (form, pre-screen, notes, sheet comments, the letter file) go with the rest.

## Observability
Audit: `requisition_returned`, `advert_asked`, `advert_approved`, `advert_changes_asked`, `vacancy_extended`,
`post_closed_auto`, `application_prescreened`, `shortlist_sent`, `shortlist_decided`, `shortlist_reminded`,
`shortlist_escalated`, `interview_panel_reply`, `interview_confirmed`, `application_form_saved`,
`applicant_file_opened` (also from the panel route), `panel_sheet_saved`, `panel_sheet_signed`,
`panel_sheet_unsigned`, `panel_sheet_final`, `regret_sent`, `offer_next`. Messages in the Messaging log as today.
Report: manager shortlist on time.

## Tasks (in this order; each ends with its unit tests passing)
- [ ] 1. Migration, models, settings keys, working-day helper, `acting_manager_ids` (`models/recruit.py`,
  `models/__init__.py`, `attendance_status.py`, `recruit_core.py`, `recruit_applicants.py`, alembic) — upgrade and
  downgrade on a copy of the 5205 database.
- [ ] 2. REC-01 JD + return; REC-02 advert approval; REC-03 run dates, auto-close, extensions — unit tests.
- [ ] 3. REC-10 reason code in `rc.move` (all paths), regret letter, queue, send once, e-mail attachment — unit tests.
- [ ] 4. REC-05/06: screened not shortlisted, Meera text, pre-screen, shortlist requests, decide, delegates, SLA,
  report — unit tests; update the tests that expect auto-shortlisting or instant times
  (`backend/tests/test_recruit_d.py:131, 212-213, 391, 654, 658`, `backend/tests/test_recruit_live.py:650`).
- [ ] 5. REC-07 notice, pack, panel file route, replies, reception, confirm, form; REC-08 questions and joint sheet
  — unit tests.
- [ ] 6. REC-09: `candidates.drop` service, reserves, offer next, `openings_taken` in `select`, working-day deadline,
  JD annexure — unit tests.
- [ ] 7. Frontend in the order of tasks 2-6; candidate pages and texts in 10 languages.
- [ ] 8. Playwright spec and the existing hiring specs updated (`frontend/e2e/hiring.spec.js:150-187`).
- [ ] 9. Docs: two ADRs (below), roadmap section (next free number at build time; §68 is CCTV, Phase 3 may take
  §69), "As built" here, tester notes in `AGENTS.md`, requirement status and criterion 4 wording.

## Test plan
New backend files `backend/tests/test_recruit_p4_manager.py` and `backend/tests/test_recruit_p4_panel.py`
(SQLite, `-m unit`).

| Criterion / behaviour | Cases |
|---|---|
| 1 JD | new position without JD -> 422 text; replacement without JD -> ok; JD copied to the vacancy; return -> draft + `returned` comment + raiser told; return by a manager -> 403; HR returning own requisition -> refused |
| 2 Advert | switch off: open as today; on: open unapproved -> 409 and the manager has one Inbox item (not two on retry); approve -> open ok; text edit after approval -> 409 `advert_changed`; live text edit -> 409 `advert_locked`; live closing-date extension -> ok (with reason); another manager approves -> 404; delegate approves -> ok; delegate with an employee role sees it on `/recruit/shortlist`; no hiring manager -> 409 |
| 3 SLA | due date skips weekend and a site holiday; not decided -> one reminder the next working morning, HR one working day later (recruiter + this company's HR only); decided before -> nothing; sent again after an HR close -> a new request with its own reminders; manager on leave -> delegate reminded |
| 4 Scope | other manager: GET applicant, decide, file -> 404, nothing changed; acting manager -> ok; manager cannot call `move` -> 403; expired delegation -> 404 |
| 5 Notice | notice 48 h: a slot in 24 h not offered by `open_slots`, refused by `book`, not listed by Meera; HR `schedule` in 24 h -> ok |
| 6 Pack | booking -> each panel member and reception one notification; reception text has no resume link; panel member (role employee) opens the resume through the interview route -> ok and audited; non-panel employee -> 403; cancelled or 31 days later -> 403; pack hides summary and pay unless `panel_sees_pay`; candidate gets confirm and form messages; confirm sets `confirmed_at`; form saves to the applicant; erased -> 409 |
| 7 Sheet | 12 x 1-5 -> total out of 60 and band; score 6 -> 422; before start -> 409; joint round without panel -> 409; sign incomplete -> 409; two of three signed -> draft; all -> final; edit after a signature clears it; stale `version` -> 409; panel member removed -> signature dropped, final re-opens; HR cannot sign -> 403; bands with a gap -> 422 in settings |
| 8 Above band | Phase 1 tests stay green (`backend/tests/test_phase1_66.py`) |
| 9, 10 Next candidate | reserve 2nd/3rd, same rank twice -> 409; decline -> HR told with the next name; offer next -> old joiner dropped, application withdrawn, vacancy paused, requisition approved again, new joiner with the same pay; two openings with one dropped -> not filled early; reserve without phone -> 422 until given; no reserve -> `no_reserve`, vacancy paused; deadline 3 working days skips weekend and holiday, never after the joining day; letter HTML has the JD annexure |
| 11 Regret | e-mail-only candidate: MessageLog channel email, thread message meta names the PDF, file kind `regret` stored; phone: text; no code -> 422 on move, reject, decide, also the erased branch of closing a vacancy; `other` needs text; close vacancy twice -> one letter; 150 applicants -> queued, sent 100 then 50; erase deletes the letter file |
| 12 Human shortlist | passed screening -> `hr_review` / `passed`, never `shortlisted`; Meera says the screened text and offers no times; `instant_booking` on -> today's behaviour; MCP tools cannot shortlist |
| REC-03 | post past `runs_to` -> closed once; vacancy past `closes_on` -> posts closed, recruiter told once; extend without reason -> 422; with reason -> history row + audit |

Playwright on 5215, one worker: new `frontend/e2e/hiring_p4.spec.js` (manager approves the advert, HR opens; HR
sends to manager, manager shortlists one and rejects one with a reason; two panel members sign the sheet, Final;
reject with regret letter shows "Regret letter sent"; offer next after a decline); update `hiring.spec.js` for
"Screened".

Checks: backend unit suite to a log file (never `tail`), `vite build --outDir <temp>`, `check-i18n.mjs` (from a path
without spaces), `check-contrast.mjs`, `build-app-map.mjs --check`; each changed screen looked at in Chrome on
5215 at 360 px and desktop (not the Punch page). Known: about 34 unit tests fail on this machine on unchanged `main`
(the local `backend/.env`); compare against that list.

## Risks & rollout
- Behaviour change for every customer: screening no longer shortlists and Meera stops offering times for passed
  applicants -> per-vacancy `instant_booking` restores it; tester notes say so; 5195 first.
- More messages to employees (pack, reception, reminders) -> in-app and push only, one per person per event.
- Merge with Phase 2: `alembic` head (above), `backend/app/models/__init__.py`, `frontend/src/App.jsx`,
  `backend/app/ai/app_notes.json`, `AGENTS.md`, roadmap, ADR numbers; `scheduler.py` and `main.py` untouched on
  purpose (`workflow.py` is not in Phase 2's files).
- Portal calls when posts auto-close -> already the behaviour of `close_post`; failures stay on the post as today.
- Rating-sheet traits are placeholders until the client sends the SOP list -> HR edits them in Settings.
- Rollback: revert the commit and `alembic downgrade -1` (additive columns and two new tables; nothing old changes).

## ADRs needed (written in task 9; numbers after Phase 2's 0001-0002 and whatever Phase 3 adds)
- "Automatic screening never shortlists": a product-wide default change with the per-vacancy way back.
- "Hiring-manager duties follow approval delegation": who a delegate stands in for in hiring, on which dates, and
  how it stays within the delegator's vacancies and company.

## Placeholder rating sheet and reason codes (until the SOP's list arrives)
Traits (1-5 each, total 60): Presentation and Manner; Communication; Job Knowledge; Relevant Experience; Problem
Solving; Planning and Organisation; Teamwork; Initiative; Integrity; Customer Focus; Adaptability; Motivation for
the Role. Bands: Exceptional 48-60 (SOP); Very Good 40-47, Good 32-39, Fair 24-31, Weak 12-23 (placeholders).
Reason codes (HR can rename): Not Shortlisted, Does Not Meet the Requirements, Not Successful at Interview, Did Not
Attend, Position Filled or Closed, Did Not Pass a Screening Question (automatic), Other (write why).

## As built (2026-12-25)

Roadmap §70. Migration `a7c2e4f6b8d1_recruit_panel_70`. ADRs `docs/adr/0003-screening-never-shortlists.md`,
`docs/adr/0004-hiring-manager-delegation.md` (the next numbers after Phase 2's 0001-0002; Phase 3 added none).

Merging (checked with `git merge-tree` against `ff578a5`, the CCTV §68 + offboarding §69 line):
- Migration: the main line's head is now `f3a5c7e9b1d4` (§69, after `e1a3c5e7b9d2` §68). After the merge, set
  `down_revision = "f3a5c7e9b1d4"` (or the head then) in `a7c2e4f6b8d1_recruit_panel_70.py` and run
  `backend/tests/test_migration_graph.py` (one head).
- Text conflicts: `AGENTS.md` and `docs/ENTERPRISE_HRMS_ROADMAP.md` only (both sides added a section at the same
  place): keep both, §68 and §69 before §70. `messaging.py` was made identical to the main line's `notify_email`
  (both added `attachments`), so it merges cleanly; `app_notes.json`, `models/__init__.py`, `document_service.py`,
  `org_scope.py` and `App.jsx` merge by themselves.

Differences from the plan:
- The manager-shortlist report is its own route, `GET /recruit/shortlist/sla`, not a block inside
  `recruit_reports.py`.
- The regret e-mail reuses the existing polite rejection text (already in 10 languages) as the message, with the
  English PDF attached; no new `regret_note` / `regret_subject` keys. The subject is the existing "A message from
  {company}".
- Closing a job with a custom message keeps sending that message at once (no letter): HR chose its own words. Without
  a message, letters are queued (`regret_due_at`) and sent by the 10-minute job, 100 a run.
- `workflow.run_sla` calls the shortlist SLA but keeps its own result unchanged (the shortlist counts are in the
  audit log), so the approvals job's output and its tests are as before.
- A panel change keeps the sheet final when every remaining member had signed the same content; it re-opens when a
  signature is dropped and the new panel has not all signed.
- HR scoped to some companies sees only those companies' shortlist requests (`_open_query(scoped=True)`, the request
  lookup checks `org_scope.visible_entity_ids`).
- The AI notes keep 3 tasks for Hiring (the limit `test_app_map.py` checks): "Add an applicant to a vacancy" gave
  way to "Shortlist applicants as the hiring manager".
- Pipeline items and application views carry `with_manager`, `shortlisted_by`, `reason_code`, `regret_sent`,
  `reserve_rank`, `prescreen`, `shortlist` (for the screens; not in the API table above).
- Added while building the screens: `POST /public/interview/book/{token}/form` (a fresh form link from the booking
  page) and `form_submitted` on the booking page; `can_decide` on each shortlist request (so an HR person standing in
  for a manager gets the buttons); `from_vacancy` on a declined / lapsed joiner (the joiner page then offers "Back to
  Shortlisting" when no ranked choice is left); reception now also follows a reschedule to an open time; the
  "can't come" notification opens `/hiring/interviews/<id>`; Inbox chips for the new kinds `advert` and `shortlist`
  (10 languages).

Frontend (new): `pages/hiring/ShortlistQueue.jsx` (To Shortlist, `/hiring/shortlist`, and My Hiring Tasks,
`/my-hiring`), `pages/hiring/ShortlistBadge.jsx`, `pages/hiring/AdvertApproval.jsx`, `pages/hiring/RatingSheet.jsx`
(`/my-interviews/:id/sheet`, `/hiring/interviews/:id/sheet`), `pages/ApplicationForm.jsx` (`/interview-form/:token`).
Changed: Requisitions, VacancyPage, VacancyForm, VacancyPosts, PipelineBoard, ApplicantPage, ApplicantFiles,
InterviewPanel, Interviews, Scorecard (Candidate Pack, panel reply), HiringSettings, Reports, HiringLayout,
interviewCommon (reject reason, reception), hiringCommon (shared ReasonField, FileList, rounds editor), Joiners
(Offer to the Next Candidate, Back to Shortlisting, working-day reply), InterviewBook (confirm, form), Inbox,
`i18n/messages/careers.js` (42 keys x 10 languages), `i18n/messages/inbox.js`.

Checks:
- Backend unit: new `backend/tests/test_recruit_p4_manager.py` (29) and `backend/tests/test_recruit_p4_panel.py`
  (17) pass; the 25 hiring-related test files together: 297 passed; the full unit suite: 2778 passed, 39 failed on the first run; 34 of them fail the same way on the
  unchanged base commit (sign-in codes, SSO, privacy and others, this machine's environment) and the other 5 came
  from this change and were fixed (reason codes in three old tests, the queued regret letter in `test_qa37_b`, the
  AI notes' task limit).
- Old tests updated for the new rules: JD on "new" requisitions (`test_recruit_bc`, `test_manpower`,
  `test_recruit_live`), reason codes (`test_recruit_bc`, `test_recruit_e`, `test_recruit_core`,
  `test_sweep_hiring`, `test_recruit_live`), instant booking in the Meera world (`test_recruit_d`,
  `test_recruit_live`), working-day offer deadline (`test_candidates`).
- Frontend: `vite build` passes; `check-i18n.mjs` "all message files complete" (run from a copy in a path without
  spaces); `check-contrast.mjs` "all required pairs pass" (its 4 warnings are old); `build-app-map.mjs --check` "app
  map up to date".
- Playwright, one worker, on a throwaway stack of this branch (project `hrms-p4`: images built from this worktree,
  web 5225 on this computer only, API 8071, a fresh demo company; `docker-compose.e2e.yml` needs no `.env`; removed
  after the run, 5215 and 5205 untouched). The migration ran on Postgres from an empty database, then down and up
  again. Results:
  - `hiring_p4.spec.js` 5/5 passed (advert approval, Send to Manager and the manager's decisions, the joint sheet
    signed, reject with the regret letter, Offer to the Next Candidate).
  - `hiring_interviews` 4/4, `hiring_roles` 3/3, `careers` 3/3, `joiners` 4/4, `sweep_hiring` 8/8, `hiring` 11/12:
    the one left needs an agency, which the demo company has none of.
  - `hiring_admin` 8/8 and `manpower` 4/4 after adding what the suite company has and the demo lacks (company 3, the
    Production and Quality departments). `hiring_admin`'s Channels test is flaky: it reads the API before its second
    save finishes; it passed on the retry, and its code is unchanged by this phase.
  - Two specs checked the applicant page's detail before it loaded; they now read the toggle's `aria-expanded`
    (`hiring.spec.js`, `hiring_p4.spec.js`).
- Looked at in screenshots at 360 px and 1280 px (this session has no Chrome tool): To Shortlist, the vacancy page
  (Screened and "With {manager}" badges, the advert card), Hiring Settings, the booking page (Confirm I Will Attend,
  the form button), the application form, the interview page's Candidate Pack and the rating sheet. Seen but older
  than this phase: on a phone the vacancy page's "Where It Is Posted" heading wraps onto three lines next to its
  buttons.
