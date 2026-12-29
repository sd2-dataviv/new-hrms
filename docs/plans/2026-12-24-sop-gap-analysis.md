# Plan: Gap analysis of new-hrms against the client's SOPs and use cases

- **Date:** 2026-12-24
- **Status:** Phases 1-10 built and merged into `main` (2026-12-26): see "Status after phases 1–10". Phase 11
  (§77, the smaller items) built on `feat/sop-leftovers-p11`: see "Closed by phase 11". Phase 12 (§78): see
  "Status after phase 12". Re-checked on 2026-12-29 with Jamaica now in scope: see "Re-check of the four files and
  Jamaica". The area sections keep the 2026-12-24 analysis as written.
- **Related:** `docs/ENTERPRISE_HRMS_ROADMAP.md` §66 (this report's pointer), §29 and §65 (hiring),
  requirement files in `docs/requirements/` (listed at the end)

## Context

The owner shared five client documents and asked which of their needs new-hrms does not meet yet:

1. Recruitment SOP (6 steps, "Under Review – March 2022")
2. Employee Onboarding SOP ("Under Review – March 2022")
3. Employee Offboarding SOP: resignation, redundancy, retirement, termination, job abandonment, death
   ("Under Review – March 2022")
4. HR People and Security use cases: HR reports and analytics, recruitment screening, performance and
   incentives, payroll to bank, learning nudges, supplies forecasting, and AI monitoring of cash handling on
   CCTV (marked P0)
5. "HRMS & Security Management Platform: Requirements & Architecture", draft v1.0 of 2026-12-24, which turns
   1-4 into numbered requirements (REC-01..10, ONB-01..10, SEC-01..09) and non-functional targets

This report lists, per requirement, what new-hrms already does, what it does in part and what is missing, with
code evidence. Each area with real gaps has a requirement file (Draft) so it can go through plan-feature and the
owner's OK one phase at a time.

## Reading rules (owner decisions, 2026-12-24)

- **Jamaica items are process reference only.** TRN, NIS, P45, Sagicor, the Ministry of Labour and the 65/60
  retirement ages are mapped to the India/Gulf equivalents (table near the end) and are not counted as gaps.
  *Changed 2026-12-29: the owner asked to include the Jamaica points; see "Re-check of the four files and
  Jamaica" and `docs/requirements/jamaica-country-pack.md`.*
- **Audience: the internal team.** File paths and reuse notes are kept; nothing here is client-facing.
- **The SOPs are from 2022 and marked "Under Review".** Where they contradict themselves (the termination and
  job-abandonment pages reuse retirement text), this report follows the intent and lists the point as an open
  question; the software must not copy the contradiction.
- **Status words:** BUILT (does what is asked), PARTIAL (a real part exists; the gap is named), MISSING (nothing
  usable). "Pattern" means code that can be reused but does not do the job today.

## Method

- Four read-only code searches across `backend/app` (routers, services, models, scheduler) and
  `frontend/src/pages`, one per area, each told to read the code rather than file names.
- Every claim below that drives a decision was checked again by hand in this session:
  - `KINDS` in `backend/app/models/exit.py` has no redundancy kind
  - `approve()` in `backend/app/services/exits.py` (line 262) calls `messaging.notify_employee` (line 283)
  - `GET /gulf/bank-file` in `backend/app/routers/gulf.py` builds the WPS file directly
  - `MIN_SCORE = 0.45` (`backend/app/services/face_events.py:30`), `CHECKIN_MIN_SCORE = 0.45`
    (`backend/app/routers/face.py:51`)
  - `/face/stream` relays the model's live video through the HRMS (`backend/app/routers/face.py:444`)
  - `learning.mark_seen` passes a course with no quiz once every item is opened
  - `pan` and `uan` are plain columns in `backend/app/models/compliance.py` (lines 70-73); `bank_account` is sealed
  - `deploy/backup/backup.sh` runs a nightly `pg_dump` (line 61), no WAL archiving
  - `band_warning` says "the offer will need approval" but `candidates.make_offer` / `send_offer` never check it
  - `recruit_core.tell` sends WhatsApp/SMS only; with no phone it records "email" and sends nothing
  - `LEAD = timedelta(hours=1)` in `backend/app/services/recruit_interviews.py:36`
- Every file path in this report was checked to exist (see Verification at the end).

## Summary

| Area | Status | Biggest gap |
|---|---|---|
| Recruitment | Mostly BUILT | Department manager steps (advert approval, shortlist with a 2-day SLA), joint panel rating sheet, ranked backups |
| Onboarding | PARTIAL | Payroll checker on new-hire data, HelpDesk access ticket, checklists and eligibility rules per company/role |
| Employee records | PARTIAL | Type/status history and "as of date" reports; document sensitivity levels |
| Offboarding | PARTIAL | Playbooks by separation type: redundancy, confidential/urgent termination, death, abandonment detection, retirement age |
| Performance | BUILT | Fixed approval stages only |
| Incentives | MISSING | No incentive plan model; production incentive goes into payroll without approval |
| Payroll to bank | PARTIAL | No batch hash or bank response import; Gulf WPS file skips approval |
| Learning nudges | PARTIAL | No external LMS link; fixed reminders; a link-only course passes on click |
| Supplies forecasting | MISSING | No inventory code at all |
| HR reports and analytics | Mostly BUILT | Succession planning, staff movement report, time per stage |
| CCTV cash-handling (P0) | Largely MISSING | No detection beyond faces, no alert queue, no evidence custody |
| Platform (NFR) | Mostly BUILT | Plain tax IDs, audit not append-only, RPO about 24 h vs 15 min |

## Status after phases 1–10 (2026-12-26)

All ten proposed phases are built and merged into `main` (`0f64bac`): roadmap §67-§76, each with its plan in
`docs/plans/` and its tests. Checked on 2026-12-26 by reading each phase's as-built section and each requirement
file's "Out of scope", then searching `main` for every item below.

| Area | 2026-12-24 | After phases 1-10 |
|---|---|---|
| Recruitment | Mostly BUILT | BUILT: §67 (offer above band, e-mail), §70 (REC-01..10); small items left |
| Onboarding | PARTIAL | BUILT: §71 (ONB-02..09); small items left |
| Employee records | PARTIAL | Mostly BUILT: §74 (dated history, Headcount On a Date), §71 (restricted documents) |
| Offboarding | PARTIAL | BUILT: §69 (playbooks by kind, alerts, cover after exit, letters); small items left |
| Performance | BUILT | BUILT; approval stages and rating versions left |
| Incentives | MISSING | BUILT: §73 (plans, maker and approver, finalise checker) |
| Payroll to bank | PARTIAL | BUILT: §73 and the Gulf follow-ups (batches only, file hash, bank response, control total) |
| Learning nudges | PARTIAL | BUILT: §67 (link-only course), §75 (outside LMS, reminder rules, recommendations) |
| Supplies forecasting | MISSING | BUILT: §76 |
| HR reports and analytics | Mostly BUILT | BUILT: §74 (succession, staff movement, time per stage) |
| CCTV cash-handling (P0) | Largely MISSING | HRMS side BUILT: §68; the detection model waits for the client |
| Platform (NFR) | Mostly BUILT | BUILT: §72 (sealed IDs, append-only audit, PITR, webhooks, SAML, SCIM groups, scope); some items left |

**The hand-checked claims under Method, now:**
- Fixed: `KINDS` has `redundancy`; termination, redundancy and not confirmed stay confidential until HR releases
  them, and a death sends nothing to the person (`CONFIDENTIAL_KINDS`, §69); `GET /gulf/bank-file` answers 410
  `moved_to_batches` (§73); a link-only course is not passed by opening it (§67, §75); `pan` and `uan` are
  `SealedString` (§72); WAL archiving and point-in-time recovery, RPO 15 min / RTO 4 h in `docs/RUNBOOK.md` (§72);
  another signatory signs an offer above the band (§67); `recruit_core.tell` e-mails candidates without a phone
  (§67); the interview notice is a Hiring Setting (default 1 hour; the SOP's 2 days can be set, §70).
- Unchanged: the face match score 0.45 and the `/face/stream` relay (face attendance; see below). The CCTV module
  has its own confidence per rule and keeps video in the client's VMS (§68).

### Left out on purpose (waiting for the client or a vendor)

- The cash-handling detection model: the separate model project or a vendor, after the client's answers to
  `docs/plans/2026-12-24-p0-discovery-checklist.md`. Tamper or blur checks and regions of interest come with the
  detector; the HRMS has none.
- ISO 20022 pain.001, host-to-host or SFTP to the bank: until the client names a bank that needs it.
- 99.9 % availability (replica, failover, SLO monitoring): until it is confirmed as a firm requirement.
- Connectors: eRecruiter, SAGE / eHRMS, an outside payroll, ITSM, Microsoft Graph invites, pension and insurer
  APIs, background-check vendors, supplier portals, sales systems.

### Not built yet (smaller items from the area tables; no phase took them)

- **Recruitment:** JD templates stay HR-only, with no versions or attachment (`/recruit/templates` needs
  `require_admin`; the requisition's JD is §70's); no campaign record; employees can refer but not apply to an
  internal job themselves (`backend/app/services/referrals.py`); a knock-out answer still rejects by default
  (`meera_knockout` in `backend/app/services/recruit_core.py`; HR can switch it off).
- **Onboarding and records:** the handbook acknowledgement is still after Day 1 (a form signed from the join link
  can carry it, §71); no earlier extra probation reminder; documents have the restricted flag only, with no review
  date or access rule per category.
- **Offboarding:** no resignation letter upload (`POST /exits/resign` takes a reason and a date); no leaving tax
  certificate (`backend/app/services/tds_certificates.py` makes annual ones); no termination letter from exits (a
  discipline dismissal opens a termination exit and has its own letter); no pension options statement, funeral or
  welfare request, phone number transfer step, fixed-asset transfer notice or redundancy counselling information.
  The labour office notice is a checklist step, not a letter; the pension and insurer notice is a step for
  retirement only (a template can add it to other kinds).
- **Performance:** approval stages are fixed (the manager's manager can view, `_skip_level`); draft ratings and self
  answers are not versioned.
- **Payroll to bank:** in file mode a person still marks the batch sent (`mark_sent`); no bank statement matching
  (the bank's response file is imported, §73).
- **Learning:** the LMS connector reads the catalogue and completions; it does not enrol people in the LMS or sign
  them in to it.
- **Reports:** the Report Builder has no movement dataset and its person columns are today's values (owner's
  decision in §74; Workforce Reports cover movements and headcount on a date); no trend over time.
- **Face attendance cameras (not the CCTV module):** the match score is fixed at 0.45; live video still goes through
  the HRMS (`/face/stream`, `/devices/cameras/{id}/snapshot`); an HR view of a punch photo is not audited (only a
  refused one is).
- **Platform:** MFA is required for HR only (`MFA_REQUIRED_FOR_HR`); no per-case scope; audit rows are append-only
  with a daily seal but not hash-chained; no privacy request register with deadlines; no general approval-route
  designer; the virus scanner stays off until `CLAMAV_HOST` is set.

### Closed by phase 11 (§77, 2026-12-26)

Built from the list above on `feat/sop-leftovers-p11` (plan `docs/plans/2026-12-26-p11-sop-leftovers.md`,
requirement `docs/requirements/sop-leftovers-p11.md`):
- **Recruitment:** JD template versions (view, restore), a JD document and managers' proposals that HR approves or
  returns; employees apply to internal jobs themselves (ADR 0016); a failed knock-out goes to HR review on a new
  install, and an install that already hires keeps automatic rejection (ADR 0015).
- **Onboarding and records:** policies read and accepted on the join link before Day 1 (tracked, never blocking); an
  early probation reminder; document review dates with reminders, and per category "restricted by default" and
  "review every N months".
- **Offboarding:** the resignation letter (the person or HR); Termination Letter, Notice to the Labour Office (HR's
  draft), Retirement Benefits Statement and Leaving Tax Statement (India; Form 16 still comes from TRACES); phone
  number transfer, fixed-asset notice and redundancy counselling steps; the pension and insurer notice for more
  kinds; welfare support as an F&F line on a death (§69 already had the funeral request step).
- **Face attendance cameras:** the match threshold is a setting, with an optional threshold per camera; views of
  punch photos, unmatched faces, camera snapshots and visitor photos by anyone but the owner are audited.
- **Platform:** two-step sign-in for HR, HR and managers, or everyone (sign-in by code stays for everyone but HR);
  a privacy request register with due days, reminders, the data export and anonymisation.

Still open after phase 11: a campaign record; the Performance, Payroll to bank, Learning and Reports items above;
live video through the HRMS; per-case scope, the audit hash chain, the approval-route designer and the virus
scanner setting.

## 1. Recruitment

Built in §29 and §65: requisitions approved by HR (`backend/app/models/recruit.py` `Requisition`,
`backend/app/services/recruit_vacancies.py` `requisition_save` / `requisition_act`), JD templates
(`/recruit/templates`), job posts to portals with tracked links (`backend/app/services/recruit_channels.py`,
`backend/app/services/job_connectors/`), email-in and manual applicants with encrypted resumes, rule screening
(`backend/app/services/recruit_core.py` `evaluate`), talent pool (`backend/app/services/talent_pool.py`), Meera on
the careers page and WhatsApp (`backend/app/services/meera.py`), interview slots and self-booking, scorecards,
offers with signatories, pre-boarding. The §65 gaps A-E (discussion step, real portal accounts, website embed,
pool suggestions on a vacancy, meeting links) are confirmed and not repeated here.

| Req | Status | Evidence | What is missing | Reuse |
|---|---|---|---|---|
| REC-01 Requisition + JD | PARTIAL | `Requisition`, `JobTemplate` (`backend/app/models/recruit.py`); UI `frontend/src/pages/hiring/Requisitions.jsx`, `frontend/src/pages/hiring/Templates.jsx` | A new position does not need a JD; templates are HR-only (`require_admin`), edited in place, no versions or attachment; managers cannot review or revise a JD | Requisition comments/approval flow |
| REC-02 Advert approved by the manager | PARTIAL | `recruit_vacancies.draft` (AI or template text), `vacancy_status` | No approval step by the department manager before publishing; HR can publish straight away | Requisition approval pattern |
| REC-03 Campaign, channels, dates, extensions, internal posting | PARTIAL | `Vacancy.opens_on` / `closes_on` / `is_public`; `ChannelPost` (posted/closed, cost); `referrals.internal_jobs`; UI `frontend/src/pages/hiring/Channels.jsx`, `frontend/src/pages/JobsReferrals.jsx` | No campaign record, no run dates per channel, no extension history; posts are not closed on `closes_on`; employees can see internal jobs but cannot apply themselves (`referrals.refer` sends them to the careers page) | `ChannelPost` |
| REC-04 Applications from all channels, original resume kept | BUILT | `recruit_channels.fetch_post`, `InboundMail`, `POST /recruit/applicants`, `ApplicantFile` (encrypted, SHA-256) | Paper CVs only by scan/photo (fine) | — |
| REC-05 HR screen, phone pre-screen, manager shortlist | PARTIAL | `recruit_core.evaluate`; a "phone" round kind exists | No pre-screen record of its own; managers can only view: `/applications/{id}/move` is HR-only, so there is no manager shortlist decision | Pipeline board `frontend/src/pages/hiring/PipelineBoard.jsx` |
| REC-06 Shortlist back within 2 days | MISSING | `ApprovalReminder` covers leave, overtime and corrections only | SLA, reminder and escalation for the manager's shortlist | `backend/app/services/workflow.py` SLA reminders |
| REC-07 Scheduling | PARTIAL | `recruit_interviews.suggest`, `bulk_slots`, `send_reminders` (day before, 2 h before); UI `frontend/src/pages/hiring/Slots.jsx`, `frontend/src/pages/InterviewBook.jsx` | Minimum notice is 1 hour (`LEAD`), not 2 days; panel never confirms availability; no attendance confirmation; no application form sent before the interview; panel and reception get no schedule, resumes or rating sheet | Slots, reminders, ICS feed (`backend/app/services/calendar_feeds.py`) |
| REC-08 Question list + one joint rating sheet | PARTIAL | `Scorecard`, one per interviewer (`uq_scorecard_interviewer`), criteria 1-5, recommendation; `panel()` averages | No question bank (HR, situational, job-based); no single joint sheet, no total out of 60 or bands (Exceptional 48-60 ...), no panel sign-off | Scorecard criteria |
| REC-09 Selection, ranked backups, offer | PARTIAL | `recruit_interviews.select`; signatories (`backend/app/services/signatories.py`); `expires_in_days` (default 7); `candidates.decline` tells HR | No 2nd/3rd ranked choice; a decline does not go to the next candidate or reopen shortlisting; JD not sent with the offer; expiry in calendar days, not working days; **offer above band is not enforced although the warning says it "will need approval"** | Offer flow |
| REC-10 Regret letters, reasons, history | PARTIAL | `recruit_interviews.reject(tell)`, bulk reject on close, `RecruitMessage` thread | No regret letter document; **candidates with no phone get no messages at all** (`recruit_core.tell`); reason is free text, not coded | Letters/e-sign templates |
| Explainable AI screening, human decides | PARTIAL | `score_detail` shows matched skills and checks; low-confidence resumes go to HR | `careers.screen` moves passing applicants to "shortlisted" with no person deciding; knock-out answers reject automatically by default (`meera_knockout`) | — |

Requirement file: `docs/requirements/recruitment-manager-and-panel.md`.

## 2. Onboarding

Built: onboarding starts when the offer is accepted (`backend/app/services/preboarding.py` `start`), background
checks (`set_bgv`, with override and risk owner), journeys with task owners, due-day reminders and escalation
(`backend/app/services/journeys.py`), probation policy and reminders (`backend/app/models/probation.py`,
`backend/app/services/probation.py`), welcome and birthday posts (`backend/app/services/feed.py`), leave pro-rated
from the joining date.

| Req | Status | Evidence | What is missing | Reuse |
|---|---|---|---|---|
| ONB-01 Start on acceptance, linked case | BUILT | Offer acceptance → `preboarding.start` → onboarding journey | Link to the requisition is indirect; joiners added by hand have none | — |
| ONB-02 Configurable document checklist | PARTIAL | `REQUIRED_DOCS`, `DOC_KINDS` in `backend/app/services/preboarding.py`; journey upload steps with `offset_days` | Document list is fixed; can be set only for India vs Gulf, not per company or role; no due date per document (the SOP's police record is due within 6 weeks) | Journey steps |
| ONB-03 Forms to fill and sign, reading material | PARTIAL | Versioned e-sign templates with a "candidate" party (`backend/app/models/esign.py`); policy acknowledgement per version; bank section in pre-boarding; UI `frontend/src/pages/JoinLink.jsx` | No fill-in forms for the joiner (related-party and connected-party disclosures, ID signature sheet); handbook acknowledgement only after day 1 | e-sign, `HRPolicy` / `PolicyAck` |
| ONB-04 Personnel file, access to sensitive documents | PARTIAL | Vault (`EmployeeIdDocument`, `vault.can_see`), `Document.is_confidential` | No sensitivity level per document; any HR user sees every vault file | Vault |
| ONB-05 Tasks to other teams | PARTIAL | Journey tasks with owners (`OWNERS` in `backend/app/models/journey.py`: hr, it, admin, stores, finance, manager, buddy, employee, candidate) | No facilities, security, payroll, outside vendor or landlord owners; no eligibility by grade/level (vehicle, company card, business cards, building pass); no all-staff email or signage notice | Journey owners per site |
| ONB-06 Payroll approves employee master data | MISSING | `hiring.hire` writes the employee, bank details and IDs straight from verified pre-boarding data | Maker/checker by Payroll before the record is used | Payout approval pattern (`backend/app/services/payouts.py` `approve`) |
| ONB-07 IT access/device request to HelpDesk | PARTIAL | Journey `it` tasks, `issue_asset`, `webhook` step | No HelpDesk ticket or user access form (`HelpTicket` needs an existing employee) | `backend/app/services/helpdesk.py` |
| ONB-08 Background check, security/vehicle tracking for senior staff | PARTIAL | `Preboarding.bgv_*`, `set_bgv`, `ensure_bgv` | No security or tracking task by level (no grade conditions on steps) | — |
| ONB-09 Orientation schedule with attendance | PARTIAL | `TrainingSession` / `SessionAttendee`, `assign_course` step; UI `frontend/src/pages/LearningAdmin.jsx` | No per-joiner schedule of meetings (person, place, date, attended) such as day-1 head of HR or chairman after a month | Training sessions |
| ONB-10 Probation reminder 2 weeks before | BUILT | `ProbationPolicy.decision_lead_days`, `probation.run_daily`; UI `frontend/src/pages/Probation.jsx` | Set the lead to 14 days; there is no extra earlier reminder | — |

Requirement file: `docs/requirements/onboarding-handoffs.md`.

## 3. Employee records

| Item | Status | Evidence | What is missing |
|---|---|---|---|
| Effective-dated history | PARTIAL | `JobChange` (`backend/app/models/job.py`) with effective date and before/after; `job_changes.timeline`; UI `frontend/src/pages/JobChanges.jsx` | Employment type and status not tracked; no report can run "as of" a past date (datasets read current rows) |
| Controlled documents | PARTIAL | Vault categories, expiry reminders, replaced versions; `Document.version`, `is_confidential`, `expires_at` | No sensitivity level, review date or access rule per category |
| Self-service with approval | BUILT | `ProfileChangeRequest`, HR approval, old values kept; UI `frontend/src/pages/MyProfile.jsx`, `frontend/src/pages/ProfileChanges.jsx` | — |

Covered by `docs/requirements/succession-and-workforce-reports.md` (history) and
`docs/requirements/onboarding-handoffs.md` (document sensitivity).

## 4. Offboarding

Built: exit cases with a kind (`KINDS` in `backend/app/models/exit.py`: resignation, termination, end_of_contract,
absconding, retirement, death, not_confirmed, other); resign / acknowledge / approve / withdraw / interview /
settlement / letters (`backend/app/services/exits.py`, `backend/app/routers/exits.py`); clearance steps
(`EXIT_STEPS`, `OFFICE_EXIT_STEPS` in `backend/app/services/exits.py`) run as an exit journey; access turned off on
the last day (`run_due`), reportees moved, leave cancelled; anonymous exit interviews; relieving and experience
letters; **full and final settlement** (`_settlement` in `backend/app/routers/compliance.py`: salary, leave
encashment, gratuity in India or end-of-service + air ticket in the Gulf, notice shortfall, loans, expenses,
unreturned assets, benefit refunds, clearance charges, approved by someone other than the subject); leaver
reports; UI `frontend/src/pages/Exits.jsx`, `frontend/src/pages/MyExit.jsx`, `frontend/src/pages/Alumni.jsx`.

| SOP item | Status | Evidence | What is missing |
|---|---|---|---|
| Separation type | PARTIAL | `KINDS` | No `redundancy` kind |
| Checklist by type | MISSING | Exit journey; `CONDITION_KEYS` in `backend/app/services/journeys.py` (entity, location, department, employment type, pay basis, country, site type) | Kind is not a condition, so every type gets the same clearance |
| Resignation | PARTIAL | Full flow above | No upload of the resignation letter; manager "acknowledge" is a status, not an HR letter listing final documents, items to return and the open loan; no final letter listing every payment and deduction (only the F&F sheet); no leaving tax certificate (`backend/app/services/tds_certificates.py` handles annual certificates only); no pension/insurer exit notice; no calendar invite for the exit interview/meeting (`calendar_feeds.py` has no exits); no phone-number transfer step |
| Redundancy | MISSING | HR would use `termination` | Kind, redundancy pay, notice pay in lieu, labour-office letter, longer health cover, counselling information |
| Retirement | PARTIAL | `retirement` kind feeds gratuity / end-of-service | No retirement-age setting or alert (date of birth exists but is unused); no retirement payment line, pension options statement or longer health cover |
| Termination / non-renewal | PARTIAL | `start_by_hr` approves at once; dismissal letter text in `backend/app/services/discipline_letters.py` | `approve()` messages the employee immediately in the app and by WhatsApp, so Security cannot be told first and the case is not confidential; managers see pending terminations; a discipline dismissal does not open an exit; no termination letter from exits; no notice pay in lieu |
| Urgent termination | PARTIAL | `/exits/{id}/end-access` (login off, tokens deleted, face removed, `employee.deactivated` webhook) | No single urgent step; IT, Security and Finance are not told; email, VPN and building access stay manual checklist items |
| Job abandonment | PARTIAL | `absconding` kind; alumni login blocked; rehire asks for confirmation | Manual only: no "absent more than N days, no contact" detection (`_exits_job` in `backend/app/scheduler.py` only turns access off); no manager / next-of-kin confirmation step; no record of documents posted; relieving letters can still be issued |
| Death | PARTIAL | `death` kind; letters refused; gratuity minimum service waived | `approve()` sends "Exit approved" to the deceased; no next-of-kin step, all-staff notice, beneficiary payee (F&F pays the employee's own account), funeral/welfare benefit request, or items returned on their behalf |
| Benefit cover after exit | MISSING | `backend/app/services/benefits.py` `run_daily` ends cover on the last working day | Extension periods per separation type as policy values (SOP: 3 months redundancy, 6 months retirement; to be confirmed) |
| Next of kin | PARTIAL | `emergency_contact` {name, relation, phone} on `backend/app/models/employee.py`; nominees in pre-boarding | No address or beneficiary record; not used by abandonment or death |
| Returned items routed to owners | PARTIAL | Clearance tasks to it / admin / stores / finance / manager / hr with charges; assets and PPE listed | No "security" owner; corporate card, bank token and health card not modelled; no fixed-asset transfer notice to Finance |

Requirement file: `docs/requirements/offboarding-playbooks.md`.

## 5. Performance and incentives

| Item | Status | Evidence | What is missing |
|---|---|---|---|
| Review cycles, templates, goals, inputs, calibration, acknowledgement | BUILT | `ReviewCycle` (draft → open → calibration → released → closed), `ReviewTemplate`, goals and OKRs, self / manager / peer input, calibration with reasons and 9-box, acknowledgement ("I disagree" opens a ticket) in `backend/app/models/performance.py`, `backend/app/services/performance.py`; UI `frontend/src/pages/ReviewCycle.jsx`, `frontend/src/pages/ReviewForm.jsx` | — |
| Approval stages | PARTIAL | Fixed flow self → manager → calibration → release | Configurable stages; skip-level approval |
| Rating history | PARTIAL | `CalibrationChange` (from, to, reason, who, when); audit on submit, calibration, release | Draft ratings and self answers are overwritten, not versioned |
| Incentive plans (eligibility, measures, versioned formula, exceptions, approval, export to payroll) | MISSING | Only shop-floor `PieceRate.incentive_rate`, `PayInput` kind "incentive", one-time bonus in pay revision | A plan model end to end. Today production incentive is read straight into payroll (`production_pay` in `backend/app/services/payroll_service.py`) with no approval, and payroll `finalise` (`backend/app/services/payroll_run.py`) has no checker |

Requirement file: `docs/requirements/incentive-plans.md`.

## 6. Payroll to bank

| Item | Status | Evidence | What is missing |
|---|---|---|---|
| Approved payroll only | PARTIAL | `backend/app/services/payouts.py` takes final payslips / final off-cycle runs | "Final" is set by one person (see incentives) |
| Validation | PARTIAL | `prepare`: live-batch, held, net ≤ 0, cash/no bank; flags for changed / unverified / shared accounts; limits at approval; IBAN checksum (Gulf) | Control total against the payroll register; currency check; value date is the download day, not the pay date; no file-level duplicate check |
| Per-bank file / API | BUILT | `PRESETS` + custom layouts in `backend/app/services/bank_files.py` (India: generic NEFT, HDFC, ICICI, SBI, Axis, Kotak); Gulf WPS layouts (`backend/app/services/gulf_bank_files.py`); RazorpayX API (`backend/app/services/razorpayx.py`) | No ISO 20022 pain.001 or host-to-host link |
| Maker / checker | PARTIAL | `approve` needs another pay HR person and a 2-step code | **Gulf `GET /gulf/bank-file` (`backend/app/routers/gulf.py`) builds the file with no batch and no approval** |
| Batch evidence | MISSING | Per-line `account_hash` only | File/batch hash; automatic submission time (today a manual "mark sent") |
| Bank acknowledgement | PARTIAL | RazorpayX payout id, UTR and status via signed webhook and poll; file mode `mark_paid` with typed reasons | Import of the bank's response file; whole-file rejection status |
| Reconciliation | PARTIAL | `reconciliation()` for India month batches | Off-cycle, Gulf and bank-statement matching |
| Safe retry, masking | BUILT | Idempotency key per attempt; `retry_line` needs a second person; `account_masked` | The company's own account number is shown in full |

Requirement file: `docs/requirements/payroll-bank-controls.md`.

## 7. Learning nudges (client LMS: "SV University")

| Item | Status | Evidence | What is missing |
|---|---|---|---|
| External LMS (catalogue, enrolment, completion, SSO) | MISSING | In-house LMS only (`backend/app/models/learning.py`, `backend/app/services/learning.py`, `frontend/src/pages/Learning.jsx`) | Any connector or completion import; **a course without a quiz passes once every item is opened (`mark_seen`), so a link to an outside course counts as complete on click** |
| Recommendations | MISSING | Courses assigned by rule (`CourseRule`) only | Suggestions from role, skill gaps or review results |
| Reminder rules | PARTIAL | `reminder_level` / `run_daily`: 3 days before, due day, weekly overdue; in-app, push, WhatsApp; manager told once | HR-set cadence per course, email channel, editable text, opt-out, escalation to HR |
| Reports | PARTIAL | `learning.report`, learning dataset, 7 library reports | Reminder delivery report; outside enrolment status |
| Never complete from a reminder | BUILT | Reminders only notify | (see link auto-pass above) |

Requirement file: `docs/requirements/learning-nudges.md`.

## 8. Supplies forecasting

**MISSING: there is no inventory, stock, reorder, supplier or purchase-order code.** Reusable patterns only:
`backend/app/models/asset.py` (category, location, supplier, cost, movement log; one row per serial item, no
quantity), `MaterialItem.qty` / `back_qty` in `backend/app/models/gate.py`, the expense two-step approval with SLA
(`SLA_DEFAULTS` in `backend/app/services/workflow.py`), and headcount plans (`backend/app/services/manpower.py`) as
a demand driver. Requirement file: `docs/requirements/supplies-forecasting.md`.

## 9. HR reports, analytics and succession

| Item | Status | Evidence | What is missing |
|---|---|---|---|
| Report builder and library | BUILT | `backend/app/services/report_builder.py`, `backend/app/services/report_datasets.py` (about 32 datasets), about 200 reports in `backend/app/services/report_library.py`, scheduled email; UI `frontend/src/pages/ReportBuilder.jsx`, `frontend/src/pages/Reports.jsx` | — |
| Recruitment funnel, time in stage | PARTIAL | `backend/app/services/recruit_reports.py` (`funnel`, `time_to_hire`, sources, cost); `Application.stage_at` | No stage-change history, so no average time per stage |
| Onboarding completion; separations by type; performance; learning | BUILT | Library reports, exits dataset with `kind`, `frontend/src/pages/Attrition.jsx` | Attrition risk is a rule score, not a model (fine) |
| Headcount, movements, staff movement report | PARTIAL | `backend/app/routers/analytics_org.py` headcount; `JobChange` + `frontend/src/pages/JobChanges.jsx` | No dataset for transfers/promotions; no period report opening → joiners / leavers / transfers → closing; no trend over time |
| Succession planning | MISSING (9-box only) | `nine_box` in calibration (`backend/app/services/performance.py`); library report `high_potential` | Critical roles, successor slates, readiness levels, talent review |

Requirement file: `docs/requirements/succession-and-workforce-reports.md`.

## 10. Security and Surveillance P0: AI monitoring of cash handling and vault areas

The camera stack is built for **face attendance only**; nothing detects cash handling, raises security alerts or
runs a monitoring queue. It is still a strong base for the camera registry, health checks and event ingestion.
Note: in this codebase "vault" always means the document vault (`backend/app/routers/vault.py`), and
`backend/app/models/security.py` covers sign-in security, not CCTV.

| Req | Status | Evidence | What is missing |
|---|---|---|---|
| SEC-01 Camera registry | PARTIAL | `Camera` in `backend/app/models/device.py` (site, direction, encrypted RTSP, face server); `backend/app/routers/devices.py`; UI `frontend/src/pages/Devices.jsx` | Zone, VMS channel, operational owner, monitoring purpose, retention class |
| SEC-02 Stream health | PARTIAL (strong) | `check_health` every minute (`backend/app/services/device_service.py`), fault codes (`CODES` in `backend/app/services/camera_status.py`), `DeviceOutage`, offline/online webhooks, `backend/app/services/face_watchdog.py` | Degraded/tamper checks (blur, blocked view, frame rate); alerts go to HR, not Security; a model outage marks all its cameras offline |
| SEC-03 Detection rules per scenario and zone | MISSING | Only camera direction and liveness (`backend/app/services/liveness.py`) | Scenarios, regions of interest, rule storage |
| SEC-04 Deduplicated alerts | MISSING (ingestion reusable) | `run_link` in `backend/app/services/model_link.py` (resume cursor, 48 h replay), `process` in `backend/app/services/face_events.py` | Alert record with severity, confidence, model version, clip pointer |
| SEC-05 Monitoring queue | MISSING | Patterns: `AgentItem` (`backend/app/models/agent.py`), `HelpTicket`, `UnmatchedFace` | Acknowledge, assign, escalate, resolve, false positive |
| SEC-06 Evidence integrity and custody | MISSING | Hash pattern in `backend/app/services/evidence_pack.py` `build` and `AuditDigest` (`backend/app/services/controls.py`) | Hash per evidence item, access and export history, chain of custody |
| SEC-07 Operator decisions; AI is not a conclusion | PARTIAL (pattern) | `log_action`; `decided_by` on unmatched faces and agent items | Alert action log; a rule that AI output never feeds discipline (`backend/app/routers/discipline.py` has no camera link today, keep it so) |
| SEC-08 Model versions, thresholds, rollout | PARTIAL (weak) | Several face servers, one per camera; liveness threshold configurable | Match score fixed at 0.45; no model version on events, staged rollout or rollback |
| SEC-09 Dashboards | MISSING | Count tiles on `frontend/src/pages/Devices.jsx`; outages per date | Uptime %, alert volume, acknowledgement and review time, false-positive rate, case outcomes |
| VMS integration; video kept out of the HRMS | MISSING / PARTIAL | Direct RTSP only; live video relayed through the HRMS (`/face/stream`) and snapshots every second (`/devices/cameras/{id}/snapshot`) | VMS adapter; detections as data only |
| Role separation | PARTIAL | Custom HR roles (`backend/app/core/access_areas.py`); pay and bank are separate switches | Cameras sit in the "attendance" area; no security-operator role outside HR |
| Evidence views logged, watermarked exports | PARTIAL / MISSING | HR exports logged (`hr_export`); `watermark` exists for letters (`backend/app/services/letter_view.py`) | Punch/unmatched photos and snapshots not logged; the Camera Log CSV is built in the browser; no watermark on CCTV evidence |

**No object or activity detection exists** (no OpenCV, torch, ONNX or YOLO in `backend/requirements.txt`); the face
model is a separate project (`../Attendence`) that only recognises people. Detecting cash-handling events is new
model work outside this repo; the HRMS side (registry fields, alert queue, evidence, roles, dashboards) can be built
here. Requirement file: `docs/requirements/cctv-cash-handling-monitoring.md`.

## 11. Platform and non-functional requirements

| Item | Status | Evidence | What is missing |
|---|---|---|---|
| SSO, MFA, SCIM | PARTIAL | OIDC with PKCE (`backend/app/services/sso.py`), TOTP / code MFA (`backend/app/services/mfa.py`), SCIM Users (`backend/app/routers/scim.py`) | SAML; MFA enforced for HR only; SCIM Groups |
| RBAC + attribute scope | PARTIAL | Custom HR roles; entity/division scope (`backend/app/services/org_scope.py`) | HR scope by department or location; per-case scope |
| Field encryption, masking | PARTIAL | `SealedString` (`backend/app/core/fieldcrypt.py`) on bank account, IBAN, vault IDs; masking by role (`backend/app/services/field_security.py`) | `pan`, `uan`, `esic_ip`, `pf_number`, `wps_person_id` stored plain; company `account_number` plain (`backend/app/models/payout.py`); unmasked views not audited |
| Documents | PARTIAL | ClamAV (`backend/app/services/malware_scan.py`), magic-byte checks, encryption at rest, versions, download audit, retention (`backend/app/services/retention.py`) | Scanner off unless configured; no short-lived signed URLs (files stream through the signed-in API, which is acceptable) |
| Audit | PARTIAL | `backend/app/models/audit_log.py`; HR exports audited; daily digests | Not append-only at database level; no row hash chain; retention deletes rows after 7 years |
| Privacy | BUILT | `backend/app/models/privacy.py` (notices, consent, legal hold, breach log), `/privacy/me/export` | Request register with deadlines |
| Backup and recovery | PARTIAL | Nightly encrypted `pg_dump` + documents, 30 days, monthly restore check (`deploy/backup/backup.sh`, `deploy/backup/restore-check.sh`) | No WAL archiving / point-in-time recovery, so RPO is about 24 h vs the 15 min asked; RPO/RTO not written in `docs/RUNBOOK.md` |
| Availability 99.9% | MISSING | Single host (`docker-compose.prod.yml`) with health checks and restart | Replica, failover, SLO monitoring |
| Accessibility | BUILT | axe WCAG 2.1 AA spec (`frontend/e2e/a11y.spec.js`) | Covers a page list, not every page |
| Workflow engine | PARTIAL | Delegation, SLA reminders, escalation, if-then automations (`backend/app/services/workflow.py`) | General approval-route designer; each module codes its own steps |
| Integration reliability | PARTIAL | `X-Request-ID`, Idempotency-Key (`backend/app/core/idempotency.py`), signed webhooks with retries and a log (`backend/app/services/webhooks.py`) | Durable retry queue, dead-letter queue, replay |

Requirement file: `docs/requirements/platform-hardening.md`.

## 12. Integrations named by the client

| System | Today | Gap |
|---|---|---|
| eRecruiter | In-house hiring; job-board connectors; `application.stage` / `offer.*` webhooks | No connector; public API has no applicant endpoints (open question: keep or replace eRecruiter) |
| eHRMS / SAGE HR | Public API (employees), SCIM, Excel import, `employee.*` webhooks | No connector (open question: system of record) |
| Outside payroll product | Payroll is built in; accounting journals to Zoho, QuickBooks, Xero, Tally | No export to an outside payroll (open question) |
| Bank platform | Bank-file layouts, Gulf WPS, RazorpayX | See section 6 |
| HelpDesk / ITSM | In-house helpdesk | No ITSM connector or ticket webhooks (folded into onboarding/offboarding) |
| SV University LMS | — | See section 7 |
| Outlook / Microsoft 365 | ICS feed (leave, 1:1s, interviews) | No Graph API meeting invites; exits not in the feed (folded into recruitment/offboarding) |
| Benefits / pension administrators | xlsx additions/deletions | No API (fine for now; exit notices folded into offboarding) |
| VMS / CCTV | Direct RTSP to the face model | See section 10 |

## 13. Jamaica items mapped (reference only, not gaps)

*Superseded on 2026-12-29: Jamaica is in scope now. The table stays as the 2026-12-24 mapping; the Jamaican
requirements are in `docs/requirements/jamaica-country-pack.md`.*

| SOP item (Jamaica) | new-hrms equivalent |
|---|---|
| TRN (tax number) | PAN (India), Emirates ID / Iqama number (Gulf), vault `national_id` |
| NIS (social security) | PF / UAN and ESIC (India), GOSI / GPSSA (Gulf) |
| P45 (leaving tax certificate) | Form 16 / TDS certificates (annual only today) and the relieving letter |
| Sagicor pension booklet, group life/health | Benefits module enrolment and insurer xlsx files (`backend/app/services/benefits.py`) |
| Ministry of Labour redundancy letter | Labour-office notice; to be a template letter in the redundancy playbook |
| Retirement at 65 men / 60 women | A configurable retirement age per entity (missing today; counted under offboarding as a generic gap) |
| JMD, Jamaican bank formats | Not needed while Jamaica is reference only |

Country support, if it is ever needed, lives in `backend/app/models/org.py` (`COUNTRIES`, `RULES_BY_PACK`),
`backend/app/services/payroll_service.py`, `backend/app/services/gulf_payroll.py` and
`backend/app/models/compliance.py`.

## 14. Architecture-doc differences (not gaps)

The client's architecture draft recommends choices new-hrms makes differently; none blocks a requirement:

| Draft recommends | new-hrms | Note |
|---|---|---|
| Modular monolith, FastAPI, PostgreSQL, SQLAlchemy/Alembic | Same | Matches |
| UUID primary keys | Integer keys | Not worth changing |
| Celery/RQ + Redis | APScheduler with an advisory lock | Fine at current scale |
| S3 object storage with signed URLs | Encrypted filestore streamed through the API | Fine on one host |
| React + TypeScript | React (JavaScript) + Vite | Fine |
| Separate video inference service | Separate face-model project | Matches the idea; detection model is new work |

## 15. Corrections to roadmap §65

§65's "already built" table overstates two items (left as written there; corrected in §66):
- "Offer above band needs approval": it is only a warning (`band_warning`); `candidates.make_offer` / `send_offer`
  never check the band, yet the warning text says the offer "will need approval".
- "HR talks to candidates": messages go by WhatsApp/SMS only; candidates without a phone receive nothing,
  including rejections (`recruit_core.tell`).

## Proposed phase order (recommendation; each needs the owner's OK and its own plan)

1. **Quick correctness fixes** (small, high value): offer above band (another authorised signatory signs);
   email for candidates without a phone; link-only course auto-pass (HR marks it complete). Plan:
   `docs/plans/2026-12-24-phase1-quick-fixes.md`. The Gulf WPS file moved to Phase 7 (owner, 2026-12-24): it needs
   Gulf accounts, currency and reconciliation in the India-only payout batches.
2. **P0 track, discovery first:** with the client, define the cash-handling events, cameras/zones, VMS, privacy
   review and acceptance thresholds. In parallel, build the HRMS side: security alert and case queue, evidence
   custody, security-operator role, logged evidence views.
3. Offboarding playbooks.
4. Recruitment manager and panel steps. Built: roadmap §70, plan `docs/plans/2026-12-25-p4-recruitment-manager-panel.md`.
5. Onboarding hand-offs.
6. Platform hardening.
7. Incentive plans and bank controls (including the Gulf WPS file through approved batches).
8. Succession and workforce reports.
9. Learning nudges.
10. Supplies module.

## Open questions for the owner / client

- Are the 2022 SOPs still current? Who confirms the corrected termination and job-abandonment steps?
- Systems of record: will SAGE / eHRMS, eRecruiter or an outside payroll stay, or does new-hrms replace them?
- Which bank and file format; does the bank accept ISO 20022 or host-to-host?
- Does SV University have an API, SSO or completion export?
- CCTV P0: which events count as "cash-handling" alerts, which cameras first, which VMS, how many cameras,
  what precision / recall / latency is acceptable, who reviews alerts, retention and privacy approval?
- Incentive plans: formulas, eligibility, cadence, approvers.
- Supplies: which items, locations, purchasing process, budgets.
- Hosting and recovery: is 15 min RPO / 4 h RTO / 99.9 % a firm requirement (it needs WAL archiving and a standby)?

## Requirement files (Draft)

| File | Area |
|---|---|
| `docs/requirements/recruitment-manager-and-panel.md` | Section 1 |
| `docs/requirements/onboarding-handoffs.md` | Sections 2 and 3 (documents) |
| `docs/requirements/offboarding-playbooks.md` | Section 4 |
| `docs/requirements/incentive-plans.md` | Section 5 |
| `docs/requirements/payroll-bank-controls.md` | Section 6 |
| `docs/requirements/learning-nudges.md` | Section 7 |
| `docs/requirements/supplies-forecasting.md` | Section 8 |
| `docs/requirements/succession-and-workforce-reports.md` | Sections 3 (history) and 9 |
| `docs/requirements/cctv-cash-handling-monitoring.md` | Section 10 |
| `docs/requirements/platform-hardening.md` | Section 11 |

## Verification

- All file paths in this report and the requirement files were checked to exist on 2026-12-24 (branch
  `docs/sop-gap-analysis`, base commit `54329fa`).
- The hand-checked claims are listed under Method.

## Status after phase 12 (2026-12-28)

Phase 12 (§78, `feat/sop-leftovers-p12`, plan `docs/plans/2026-12-28-p12-sop-leftovers.md`, requirement
`docs/requirements/sop-leftovers-p12.md`) built the items left open by "Status after phases 1–10" and phase 11 that
need no client answer:
- **Platform:** a general approval-route designer for leave, overtime, attendance corrections and expense claims
  (ADR 0017); per-case HR access for discipline cases, grievances and confidential exits (ADR 0018); the audit rows'
  hash chain (ADR 0019).
- **Performance:** configurable approval stages after the manager's review (skip-level, department head, HR, named
  people); versions of draft ratings and self answers.
- **Payroll to bank:** bank statement import (bank CSV / Excel, MT940, camt.053) and matching to lines and batches; a
  batch is marked sent by the statement or the bank's response file, and Mark Sent by hand needs the file. The
  off-cycle and Gulf parts of the reconciliation row were already built by §73.
- **Reports:** a movements dataset, months without rows shown as 0, a headcount trend by month.
- **Recruitment:** a campaign record (dates, budget per channel, vacancies, spend, sources, hires). Run dates per
  channel, closing posts at the end and the extension history were already built by §70.
- **Face attendance cameras:** live video can come from a WebRTC gateway at the site, so it no longer passes through
  the HRMS (ADR 0020); the relay stays the default until a site has a gateway.

Still open, waiting for the client or a vendor: the CCTV detection model (P0) with tamper checks and regions; ISO
20022 / host-to-host bank links; 99.9 % availability; the connectors; LMS enrolment and sign-in. Configuration only:
the virus scanner (`CLAMAV_HOST`).

## Re-check of the four files and Jamaica (2026-12-29)

The owner shared the Recruitment, Onboarding and Offboarding SOPs and the HR People and Security use cases again and
asked to check their requirements with the Jamaica points included (they were reference only until now, see the
reading rules). Checked against `main` at `f1d5d2d` (after §77, §78 and the restricted-exit fix):
- a line-by-line read of the SOPs' details (36 items) against the code, each claim with a file and line, the main ones
  checked again by hand (`CHANNELS`, `RATING_DEFAULT`, the regret letter's signer, `retirement_age_for`,
  `INTERVIEW_RATINGS`, the join link's channel);
- the country code for what a Jamaican entity would need (`COUNTRIES`, the payroll, F&F, letter, bank file and privacy
  code);
- Jamaica's current rules from public sources (links below), all to be confirmed by the client's adviser.

**Use cases:** unchanged since "Status after phase 12": HR reports, recruitment screening, performance and incentives,
payroll to bank, learning nudges and supplies are built; the CCTV detection model (P0) waits for the client.

| Finding | Where it goes |
|---|---|
| A company cannot be set to Jamaica: no `JM` in `COUNTRIES` (`backend/app/models/org.py:24`), no JMD; payroll outside India and the Gulf makes no deductions (`backend/app/services/payroll_service.py:443`); the F&F warns that the country's rules are not built (`backend/app/routers/compliance.py:1311`); payroll is monthly only | `docs/requirements/jamaica-country-pack.md` (J1-J11) |
| Jamaican statutory items: TRN and NIS numbers; NIS, NHT, Education Tax, HEART and PAYE; S01, S02, P24 and P45; JMD bank files; vacation, sick and maternity rules; ten public holidays; ETRP Act notice and redundancy pay; the Ministry of Labour letter; NIS letter; retirement 65 / 60; the Data Protection Act's 72-hour breach report | the same file |
| 16 SOP details with no code yet: named posting channels, interview follow-ups, a yes / no hire question, the regret letter's signatory, the selection call, a welcome e-mail, yearly disclosures, parking and workspace, grade order, cash shortage, the pension exit notice, a configurable exit interview, a signed separation checklist, home security / tracking transfer, two redundancy meetings with counselling content, abandonment confirmations and the death notice by e-mail with nominee shares | `docs/requirements/sop-details-after-p12.md` (D1-D16) |
| Details that are settings, not code: the rating sheet's 12 traits and bands, advert approval, a 48-hour interview notice, probation 90 days with a 14-day reminder, the onboarding hand-offs by grade | "Setup only" in the same file |

Already right and kept: the shortlist due in 2 working days, offer replies in 3 working days with the next ranked
choice, documents due after joining (the police record), the health cover after exit per kind (3 / 6 months),
abandonment after 3 working days, leave taken beyond the earned days in the F&F, Security and IT before a confidential
exit is told.

**Proposed order (each needs the owner's OK and its own plan):**
1. Jamaica country pack, after the owner answers the pay-frequency question; seeded from the public figures and every
   figure editable, as the Gulf packs were (§78's reserved numbers move on: roadmap §79, ADR 0021, the next alembic
   revision after `f9e35230ae45`). **Built the same day** (owner: monthly pay only): roadmap §79, branch
   `feat/jamaica-pack`, plan `docs/plans/2026-12-29-p13-jamaica-country-pack.md`.
2. The SOP details (D1-D16), one block. **Built the same day** with D0 and D17 (owner: build every requirement of
   the four files): roadmap §80, branch `feat/sop-details-p14`, plan `docs/plans/2026-12-29-p14-sop-details.md`.
   What is still open needs the client or a vendor: the CCTV detection model, SV University enrolment and sign-in,
   host-to-host bank links, the eRecruiter / SAGE / pension-administrator connectors, the Jamaican adviser's answers.

**Sources for the Jamaican rules (read 2026-12-29):**
[TaxAtlas: income tax](https://taxatlas.io/country/jamaica/income-tax),
[Zettaz Paytime: payroll deductions 2026](https://paytime.zettaz.com/blog/jamaica-payroll-deductions-2026/),
[Workzoom: NIS and NHT](https://www.workzoom.com/jamaica/compliance/nis-nht/),
[activpayroll: Jamaica](https://www.activpayroll.com/global-insights/jamaica),
[Caribbean National Weekly: minimum wage](https://www.caribbeannationalweekly.com/posts/jamaica-approves-minimum-wage-increase-to-j17000-per-week),
[Tradewinds Brief: minimum wage](https://tradewindsbrief.com/jamaica/minimum-wage-17000/),
[JIS: paternity and adoption leave](https://jis.gov.jm/information/get-the-facts/family-matters-paternity-adoption-leave/),
[Workzoom: sick, vacation and maternity leave](https://www.workzoom.com/blog/jamaica-sick-vacation-maternity-leave-employer-guide/),
[MLSS: Holidays with Pay Order 1973](https://www.mlss.gov.jm/wp-content/uploads/2018/02/Holidays-with-Pay-Order-of-1973.pdf),
[MLSS: FAQ](https://www.mlss.gov.jm/faq/),
[Ministry of Justice: ETRP Act](https://laws.moj.gov.jm/legislation/statutes/E/Employment%20(Termination,%20etc.)%20Act.pdf),
[ILO NATLEX: ETRP Act Regulations](https://natlex.ilo.org/dyn/natlex2/natlex2/files/download/15016/JAM15016.pdf),
[OECD/IDB: employment protection, Jamaica](https://www.oecd.org/content/dam/oecd/en/publications/reports/2025/03/employment-protection-information-2015-country-notes_c15de892/jamaica_e7ca670d/720f40c5-en.pdf),
[triblockhr: S01, S02 and P24](https://triblockhr.com/jamaica-s01-s02-filing/),
[activpayroll: tax reporting update](https://www.activpayroll.com/news-articles/jamaica-updates-to-tax-reporting-process),
[Myers, Fletcher & Gordon: data breaches](https://myersfletcher.com/responding-to-a-data-breach-in-jamaica/),
[JIS: NIS pension age](https://jis.gov.jm/age-disparity-for-nis-benefits-being-adjusted/),
[Office Holidays: Jamaica 2026](https://www.officeholidays.com/countries/jamaica/2026),
[JCBA ACH specifications](https://citibank.com/icg/sa/latam/jamaica/cash-management/assets/docs/jcba-ach-rules-appendices-specifications.pdf),
[NCB: e-Link upload guide](https://www.jncb.com/getmedia/a5cd8a7d-5b35-46cf-8ae8-d4a22d1d161a/Troubleshooting-Guide-for-e-Link-File-Upload.pdf?ext=.pdf),
[Bank of Jamaica: ISO 20022](https://boj.org.jm/?p=35332).
Most are payroll vendors and law firms, not TAJ or the Ministry: the adviser's confirmation is an open question in
the requirement.
