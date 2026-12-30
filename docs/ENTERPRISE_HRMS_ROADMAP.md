# From factory attendance to a complete enterprise HRMS: gap analysis and roadmap

*Research, 13 Nov 2026. We compared this product against Darwinbox, Keka, greytHR, Zoho People / Recruit, Workday, SAP SuccessFactors, Oracle HCM, BambooHR, Rippling, Personio and HiBob. The sources are vendor product and help pages; the research notes are in the session.*

## 1. What we have today (phases 0–9)

| Area | Built |
|---|---|
| Core HR & org | Employees, departments, companies (entities) per country, divisions, sites, scoped HR, bulk import, employee codes |
| Attendance | CCTV face (primary), ZKTeco / eSSL machines, phone (GPS geofence, liveness), kiosk, offline punches, shifts and rosters, corrections, timesheet sign-off, TimeGuard anomaly detection |
| Leave | Policies, half-day / short leave, comp-off, carry-forward, multi-level approval |
| Payroll | India (PF, ESI, PT, LWF, TDS, minimum wage, Factories Act) and six Gulf countries (WPS, GOSI, GPSSA, …); payroll runs, loans, F&F, statutory files, Tally / GL export |
| Contract labour | Agencies, daily / hourly pay, contractor statements |
| Shop floor | Piece rates, skills matrix, line staffing, canteen, safety and PPE |
| Performance | Goals, AI-written reviews (basic) |
| Documents | Letters (offer, appointment, relieving, …), uploads, HR policies |
| Communication | Notifications, broadcasts, WhatsApp / SMS, Hindi / Arabic |
| Analytics | Dashboards, attrition, factory dashboard, scheduled reports, AI assistant |
| Integrations | ERP API (read and write), webhooks, Tally, face model, devices |
| Mobile | Installable web app (PWA) for punching and self-service |

## 2. What a complete enterprise HRMS has that we don't

| # | Module | Missing pieces | Seen in |
|---|---|---|---|
| 1 | **Recruitment (ATS)** | Requisitions with approval; job openings; careers page plus QR / WhatsApp apply (for bulk factory hiring); candidate pipeline (kanban); interview scheduling and scorecards; offers with approval, expiry and e-sign | Zoho Recruit, Keka Hire, Darwinbox |
| 2 | **Pre-boarding** | Candidate portal; document and statutory details collection (PAN, Aadhaar, UAN, bank, passport / visa); document verification; background verification (BGV) vendor hook; e-sign; welcome message; buddy | Keka, SuccessFactors, BambooHR |
| 3 | **Onboarding journeys** | Checklist templates by entity / site / role / worker type; tasks for HR, IT, Admin, Manager and the new hire; due dates relative to the joining day (D-7 … D+90); reminders and escalation; a journey dashboard | Oracle Journeys, HiBob, Rippling |
| 4 | **Probation and confirmation** | Probation end date from policy; 30 / 60 / 90-day check-ins; confirm / extend / terminate; confirmation letter; status change | Keka, greytHR |
| 5 | **Job changes** | Effective-dated job history; transfer / promotion / role change with approvals and letters; position management | Workday, SuccessFactors |
| 6 | **Offboarding** | Resignation from self-service; notice period and shortfall; clearance checklist (IT, Admin, Finance, Manager, Assets); exit interview; access revocation; alumni access to payslips (F&F already exists) | greytHR, Keka, Rippling |
| 7 | **Workflow engine** | No-code approvals: conditions, multi-level, parallel steps, delegation, reminders, escalation, SLAs. Our approvals are written into each module | Workday BPF, Rippling, Darwinbox |
| 8 | **Inbox / approvals hub** | One place for every pending approval and task, bulk approve, one tap on mobile | Workday, BambooHR |
| 9 | **Custom fields and forms** | HR adds fields to employee, candidate and other records, usable in workflows and reports | HiBob, SAP MDF, Zoho |
| 10 | **Expenses and travel** | Claims with receipt photo / OCR; per-diem; limits; advances; approval by amount; paid through payroll | Darwinbox, Rippling, Zoho |
| 11 | **Helpdesk (HR cases)** | Tickets by category, owners, SLAs and escalation; knowledge base; AI answers first | Keka, Zoho, greytHR |
| 12 | **Assets** | Inventory; issue on Day 1; recovery at exit (PPE exists on the shop floor) | greytHR, Keka |
| 13 | **Employee self-service extras** | Profile change requests (approved); India tax declarations and proofs (12BB, Form 16); nominations; document vault with expiry; directory and org chart | All of them |
| 14 | **Learning (LMS)** | Courses; mandatory safety induction before the first shift; compliance training with due dates; certificates linked to the skills matrix | SuccessFactors, Darwinbox |
| 15 | **Performance (full)** | Review cycles (self, manager, 360); calibration and 9-box; performance improvement plans; OKRs; continuous feedback | Workday, Keka, HiBob |
| 16 | **Compensation planning** | Pay bands; merit / bonus cycles with budgets; approvals; then to payroll | Workday, HiBob |
| 17 | **Benefits and insurance** | Plans, dependants, enrolment, insurance (group mediclaim) | Workday, Rippling, greytHR |
| 18 | **Engagement** | Pulse surveys, eNPS, recognition (kudos), birthdays and anniversaries, announcements feed | HiBob, greytHR, Keka |
| 19 | **Enterprise security** | MFA; standard SSO (SAML / OIDC, today only through WorkflowHub); SCIM; field-level security; data retention and consent (DPDP Act, GDPR); WCAG accessibility | All enterprise vendors |
| 20 | **Report builder** | HR builds their own reports (fields, filters, schedule) | greytHR (100+ reports), Workday |

## 3. Error handling: where we stand and the standard to adopt

**Today**
- **Client:**
  - No React error boundary, so a crash in a page leaves a white screen.
  - The error-message helper is copied into 25 pages.
  - Messages differ from page to page.
- **Server:**
  - No handler for unexpected errors: the user just sees "Internal Server Error".
  - No request ID.
  - The `detail` of an error is sometimes text, sometimes a list, sometimes an object, and there are no error codes.
  - Idempotency exists only for punches (`client_uuid`).

**The standard (Phase 10)**
- **Server:**
  - Every error is RFC 9457 *problem details* (`type`, `title`, `status`, `detail`, a stable `code`, field `errors[]`, and the `request_id`).
  - Unexpected errors are logged with the request ID and answered politely.
  - An `Idempotency-Key` on every create or money action (offline replays, payroll, F&F, imports).
  - Records that are edited at the same time get version checks (ETag / If-Match → 412).
  - Every 429 carries `Retry-After`.
- **Client:**
  - One error module: plain-language text, field errors shown on the fields, and a "Reference: abc123" for support.
  - An error boundary per page, with a "Try again" button.
  - Retry with backoff for network / 5xx errors only.
  - Form drafts are kept.
  - Destructive and money actions always ask first.
  - Offline queues show their sync status.

## 4. The pipeline: from selected candidate to regular employee

```
Requisition ─approved─► Job opening ─► Candidate: Applied → Screening → Interview(s) → Selected
   │                                                                              │
   │                                         Offer (approval if above the band) ─► e-sign ─► Accepted
   ▼                                                                              │
PRE-BOARDING (Accepted → Day 1)                                                   ▼
  candidate portal / WhatsApp link: personal, bank, PAN / Aadhaar / UAN (India) or passport / visa / ID (Gulf),
  nominations, documents, a selfie / face photos ─► HR verifies ─► BGV (vendor) ─► appointment letter e-sign
  journey tasks start at D-7: IT, Admin (ID card, PPE, locker), Manager (buddy, first-day plan)
                                                                                  │
DAY 1 ("hired": automatic)                                                        ▼
  employee record from the candidate (no retyping) · employee code from the series · login (temporary password / OTP)
  site, shift, line, reporting manager, leave policy, holiday calendar · payroll from the joining day (first month pro rata)
  face enrolment from the pre-boarding photos ─► the CCTV recognises them on day 1 · device user ID to the machines
  assets / PPE issued · safety induction course assigned (must be done before the first shift) · welcome on WhatsApp
  webhook employee.created ─► the client's IT / AD creates the email and app accounts
                                                                                  │
PROBATION (automatic dates from the policy)                                       ▼
  30 / 60 / 90-day check-ins to the manager (reminders, escalation) ─► confirm / extend / terminate
  ─► HR approves ─► confirmation letter (e-sign) ─► status "confirmed"; confirmed-only benefits and leave unlock
                                                                                  │
REGULAR EMPLOYEE                                                                  ▼
  effective-dated job changes (transfer, promotion: approvals, letter, payroll), reviews, training, expenses, helpdesk
                                                                                  │
SEPARATION                                                                        ▼
  resignation (self-service) ─► approvals ─► last day from the notice period ─► clearance tasks (IT, Admin, Finance,
  Assets, handover) ─► exit interview ─► F&F (exists) ─► relieving / experience letter ─► access revoked
  (webhook employee.deactivated) ─► alumni: payslips and Form 16
```

**How the automation works:** a small rules engine.
- **When** an event happens (`offer.accepted`, `employee.hired`, `probation.due`, `resignation.approved`, …) …
- **… and** the conditions match (entity, site, role, worker type) …
- **… then** it runs actions: create a journey of tasks, send WhatsApp / email, generate a letter, assign a shift / course / asset, or fire a webhook.
- **Tasks** have an owner role, a due day relative to the event, reminders and escalation.
- **The templates are data**, so each client sets them up without code.

## 5. Roadmap (proposed order)

| Phase | Scope | Why this order |
|---|---|---|
| **10. Platform foundation** | Error standard (server and client, see §3); workflow and rules engine (approvals, SLAs, delegation, escalation); unified Inbox; custom fields; global search | Every later module uses these. Error handling was asked for explicitly |
| **11. Recruitment (ATS)** | Requisitions, openings, careers page and QR / WhatsApp apply, pipeline, interviews, scorecards, offers with e-sign | The start of the pipeline |
| **12. Pre-boarding → onboarding → probation → confirmation** | §4 from offer acceptance to confirmation, journeys and templates | The pipeline asked about |
| **13. Job changes and offboarding** | Effective-dated job history, transfers and promotions, resignation, clearance, exit interview, access revocation, alumni | Completes the lifecycle |
| **14. Employee services** | Expenses and travel, helpdesk with SLA and AI answers, assets, document vault and e-sign, India tax declarations, profile changes, directory and org chart | Daily use by everyone |
| **15. Talent** | Full performance cycles, OKRs, compensation planning *(LMS dropped 2026-11-16: not needed)* | |
| **16. Engagement** | Surveys and eNPS, recognition, feed, birthdays | |
| **17. Enterprise security and admin** | MFA, SAML / OIDC, SCIM, field-level security, retention and consent, report builder, WCAG audit | Needed before enterprise sales; parts can move earlier |
| **18. (Optional) native mobile app** | Android first, if the PWA isn't enough | |

Every phase follows the usual gate: a plan, then your OK, then building it, unit / integration / HR-only / Playwright tests, a Claude in Chrome walkthrough, and your manual checklist.

---

## 6. Phase 10: as built (2026-11-13)

### 10 A: error handling, both sides
- **Server** (`app/core/errors.py`):
  - Every error is RFC 9457 problem details: `type`, `title`, `status`, a stable `code`, `detail` (old shape kept, so existing screens still work), `request_id`, `instance`, and `errors[{field, message}]` for field problems.
  - A handler's own `HTTPException(422, [{loc, msg}])` (custom fields) gets the same `errors[]`.
  - Every response carries `X-Request-ID`; the client may send its own.
  - An unexpected error is logged and the user sees "Something went wrong… reference <id>", never internals.
  - A 429 says when to retry (`Retry-After`).
- **Safe retries** (`app/core/idempotency.py`):
  - A write carrying an `Idempotency-Key` runs once; a retry gets the saved answer (`Idempotency-Replayed: true`).
  - The same key with a different body → 422 `idempotency_key_reused`; the same key still running → 409.
  - Failed writes are not kept, so a retry runs again. Records are kept 24 hours (nightly purge).
- **Edit conflicts:** an employee record carries a `version`. Saving with `If-Match` on an old copy → 412 `edit_conflict` ("changed by someone else… reload"); nothing is overwritten.
- **Client** (`src/services/errors.js`, `api.js`, `ErrorBoundary.jsx`):
  - One `errorText()` instead of 25 copies, with plain-language offline, 429 and 5xx messages (with the reference).
  - `fieldErrors()` puts server field errors next to the right input.
  - Each write gets an `Idempotency-Key`. GETs and keyed writes are retried twice on a network error, 502, 503 or 504, with backoff.
  - A crashing page shows "Try again" with a reference instead of a blank screen.
- **Migration:** `a5b6c7d8e9f1`.

### 10 B: Inbox, search, custom fields
- **Inbox** (`/inbox`, every user):
  - Shows everything waiting on you: leave, overtime, corrections and portal access, plus HR reminders (unknown faces, payroll drafts, login sheets, safety incidents, failing webhooks).
  - Approve or reject right there, one at a time or in bulk, with a note where one is needed. Overdue items (48 h+) come first.
  - The sidebar badge shows the count.
- **Ctrl K search:**
  - Finds pages, people and sites. HR sees everyone; managers see full details for their team and the directory for others.
  - Fully keyboard-driven.
- **Custom fields** (Organisation → Custom fields, HR):
  - Field types: text, number, date, select or yes/no; optionally required, shown in the list, or editable by the employee.
  - Values are checked by type on create, edit, bulk import (each field becomes a column) and the v1 API.
  - Employees fill their own fields from their dashboard.
- **Migration:** `b6c7d8e9f0a2`.

### 10 C: workflow engine
- **Stand-in / delegation** (Workflow → Stand-in):
  - "While I'm away, X approves for my team", with dates. It works through the existing manager check (`is_manager_of`, `team_member_ids`), so leave, overtime, corrections, timesheets and the Inbox all honour it.
  - A stand-in never decides their own request.
  - Only managers or HR can stand in. HR can set one up for any manager. It can be ended at any time.
  - The picker lists active managers and HR (`GET /workflow/approvers`).
- **Approval reminders** (HR):
  - Per kind, two times in hours: after the first, the approver (and any stand-in) is reminded; after the second, the skip-level manager and HR are told.
  - Each message is sent once per request. It runs every 30 minutes, and HR has a "Run now" button.
  - Defaults: leave 24/48, overtime 12/24, corrections 24/72.
- **Automations** (HR):
  - "When <event> and <conditions>, then notify / create a task for the employee / their manager / HR." Uses the same 14 events as webhooks.
  - Conditions: eq, ne, in, contains, ≥, ≤, >, <. Titles and messages can use `{field}` placeholders.
  - Each run is logged (OK / failed). A broken rule never breaks the HR action that fired it.
  - Starter templates: new joiner ID card, long leave, safety incident.
- **Migration:** `c7d8e9f0a1b3`.

### Tests added
- **Unit:** `test_errors_and_idempotency.py` (6), `test_inbox_custom_fields.py` (4), `test_workflow.py` (9).
- **Integration:** `test_errors_api.py` (3 + 1 HR-only), `test_workflow_api.py` (5 + 1 HR-only).
- **Playwright:** `errors.spec.js` (2), `inbox.spec.js` (3), `workflow.spec.js` (3).
- **Migration roundtrip:** all three Phase 10 migrations, down and up.

---

## 7. Plan: from selected candidate to regular employee, and out (draft for approval, 2026-11-13)

This replaces roadmap rows 11–13 with the order the client asked for. It starts from a **selected candidate**, which is how factory hiring works today (walk-ins, contractors, referrals), and runs through to exit. Recruitment sourcing (requisitions, careers page, interviews, scorecards) moves to the phase after (the old "11. ATS"), and it will feed the same Candidate record.

Everything runs on the Phase 10 C engine ("when this event happens and these conditions match, do this"), extended with **journeys**: task lists that are data, so each client sets them up without code.

### What exists already and is reused
- **Documents:** letter templates for offer, appointment, promotion and relieving letters (`routers/documents.py`).
- **Pay and kit:** F&F (`compliance /settlements`, gratuity, encashment); PPE issue (`shopfloor`).
- **Setup tools:** the login sheet with a password change at first login (8A); bulk face enrolment (`bulk_import.run_face_batch`); shift rosters.
- **Messaging and engine:** WhatsApp/SMS (7B); webhooks `employee.created` / `employee.deactivated` (8B); tasks, notifications, the Inbox, automations and SLA reminders (10).
- **Gap found:** `employees.join_date` is the record's creation time and cannot be edited, and payroll ignores it. Someone who joins on the 15th is paid for the weekly offs and holidays before the 15th. Phase 11 D adds a real joining date and fixes payroll: nothing is paid before the joining day, or after the last working day (Phase 13).

### Phase 11: offer → pre-boarding → Day 1 (four parts, each gated)

**11 A. Journeys engine**
- **`JourneyTemplate`:**
  - kind: pre-boarding, onboarding, probation, confirmation or exit
  - name, and whether it is active
  - conditions: entity, site, department, employment type, and worker type (contractor, piece or daily)
- **`JourneyStep`:**
  - title, required or not, type, and help text
  - owner: HR, IT, Admin, Stores, Finance, the manager, the buddy, the employee or the candidate
  - day offset from the anchor date (the joining day or the last day), e.g. −7, 0, +30
- **Step types:**
  - `checklist`: tick it
  - `form`: custom fields from 10 B
  - `upload`: a document
  - `acknowledge`: read a policy or watch a video
  - `issue_ppe` / `issue_asset`
  - `letter`: generate and e-sign
  - `webhook`: call the client's IT
  - `whatsapp`
- **`Journey`:** one per person per kind, with its template, anchor date, status and progress %.
- **`JourneyTask`:**
  - due date and status (open, done, skipped with a reason, or blocked)
  - assignee, resolved from the owner, e.g. the manager of *this* person or the site's IT person
  - who did it and when, the evidence, and a note
- **Daily job:** due today → remind the owner; overdue → escalate to their manager and HR, once each (the 10 C pattern). Tasks show in the Inbox.
- **New automation actions:** `start_journey`, `send_whatsapp`, `generate_letter`, `call_webhook`. Notify and task already exist.
- **New events:** `offer.sent`, `offer.accepted`, `offer.declined`, `preboarding.submitted`, `preboarding.verified`, `employee.hired`, `probation.checkin_due`, `probation.decided`, `employee.confirmed`, `resignation.submitted`, `resignation.approved`, `employee.exited`. Each is also a webhook.
- **Seeded templates:** India factory worker, India staff, Gulf worker (visa, medical and Emirates ID / Iqama steps), and a short contractor one. HR can copy and edit them.
- **UI:**
  - Organisation → Journeys: the template editor, with drag to reorder, a day-offset timeline, and a preview ("for a welder at Pune").
  - A person's journey: a timeline with progress.
  - My tasks: in the Inbox.

**11 B. Candidate and offer**
- **`Candidate` record:**
  - contact: name, phone (required; used for WhatsApp), and email (optional)
  - placement: entity, site, department, designation, manager, shift, line, employment type and worker type
  - pay: pay basis, and salary or rate
  - joining: the proposed joining date, the source (walk-in, referral, agency or portal), and who referred them
- **Candidate status:** selected → offered → accepted, declined or expired → pre-boarding → ready → hired. A candidate can also be dropped, with a reason.
- **Duplicate check:** on phone, ID number and email, including people who left. If it matches someone who left: "Rejoining? Link the old record."
- **`Offer`:**
  - Generated from the offer-letter template using the candidate's data.
  - Approval is optional, needed when pay is above the grade's band; by default HR approves its own offers.
  - Sent by WhatsApp, SMS or email as a link that expires (default 7 days).
- **Accepting an offer:**
  - The candidate opens the link. There is no login; the link carries a signed token that is single-purpose, hashed in the database, expiring and rate limited.
  - An OTP goes to their phone, then they read the offer.
  - **Accept** needs their typed full name and the OTP. **Decline** asks for a reason.
  - On acceptance, a signed PDF is stored with an audit page: name, time, IP, phone, and the document's SHA-256.
  - `offer.accepted` fires and starts the pre-boarding journey.
- **UI:** People → Joiners.
  - A pipeline board with columns Selected, Offered, Accepted, Pre-boarding, Ready and Hired, plus a list view.
  - "Send offers" in bulk, and filters by site and joining week.

**11 C. Pre-boarding portal** (on the candidate's phone; Hindi, Arabic or English)
- **The link:** `/join/<token>` from the same token family. It is valid until 30 days after joining, asks for an OTP once per device, and saves as the candidate goes, so they can resume any time.
- **Steps** (each one can be switched on or off per template):
  1. **Personal:** name as on the ID, date of birth, gender, marital status, address, emergency contact.
  2. **Bank:** India IFSC format plus the account number entered twice; Gulf IBAN with its checksum checked.
  3. **IDs, India:** PAN (format check); Aadhaar, storing only the last 4 digits plus a masked copy (see decision 3); UAN if they had one before.
  4. **IDs, Gulf:** passport (number, expiry), visa / Emirates ID / Iqama (number, expiry), labour card.
  5. **Nominations:** PF / gratuity / insurance nominees, with shares that must add up to 100%.
  6. **Documents:** photo, ID copies, education, the previous relieving letter. Type and size are checked; a phone photo is compressed in the browser.
  7. **Face photos:** 3 live captures with on-screen guidance ("look straight, then a little left, then right"). The face model checks each one: one face, sharp, not too dark, and liveness if it is switched on. A bad photo is refused with the reason and retaken.
  8. **Consent:** data processing (wording per India's DPDP Act 2023, UAE PDPL and KSA PDPL, for an advisor to confirm) and WhatsApp opt-in.
  9. **Review and submit.**
- **HR checks each section:** Verify, or Send back with a reason. The candidate gets a WhatsApp message saying exactly what to fix. Verified sections are locked.
- **Background check (BGV):** status is not started, in progress, clear, or discrepancy (needs an HR decision), plus the report upload. It is vendor-neutral, so a vendor's API can plug in later (decision 4).
- **Appointment letter:** generated, e-signed by the candidate (the same OTP signing), then countersigned by HR with a click.
- **Ready to join:** when every required step is verified, the BGV is clear (or HR overrides it with a reason) and the letter is signed, the status becomes *ready*.
- **Tasks from D-7:** the onboarding journey starts them automatically.
  - IT: email / AD account, or a webhook.
  - Admin: ID card, locker, and uniform and PPE sizes from the form.
  - Manager: a buddy and the first-day plan.
  - Stores: the PPE kit.

**11 D. Day 1: hiring is automatic**
- **When:** at 00:05 site time on the joining day, for candidates who are *ready*. HR can also press "Hire now", or "Postpone" with a new date (the journey's dates move with it).
- **One transaction** creates the employee, reusing the 8A import checks so the rules are identical:
  1. The employee record from the candidate's verified data, with no retyping, including custom fields, bank, IDs and nominees.
  2. **Employee code** from a new **code series** per entity or site, e.g. `PN-{yyyy}-{seq:04}`. It has no gaps and is safe when two hires happen at once.
  3. **Login:** a temporary password, sent by WhatsApp or put on a login sheet, with a password change at first login (8A).
  4. **Joining date** (the new real column) is set to that day.
  5. **Placement:** site, shift (a roster from that day), line, reporting manager, leave policy and holiday calendar.
  6. **Payroll** counts from the joining day (the fix above), so the first month is pro rata.
- **Face enrolment** uses the 3 verified photos, so the CCTV recognises them on Day 1. If the site has a ZKTeco device, a device user is queued.
- **PPE and assets:** the template's steps become PPE issue rows (with sizes), and the employee acknowledges them in the app.
- **Safety induction:** an `acknowledge` or video step, due before the first shift. If it is not done, the first punch is **flagged** in TimeGuard, not blocked (decision 6).
- **Webhooks:** `employee.hired` and `employee.created` go to the client's IT (email / AD). A welcome WhatsApp sends the login and the first-day plan.
- **If a step fails** (e.g. the face model is down), the hire still happens. That step becomes a red task such as "Face enrolment failed: retry", with the reason. There is never a half-made employee.

### Phase 12: probation and confirmation
- **Probation policy** per entity and employment type:
  - Settings: the length, the check-in days (default 30 / 60 / 90), the longest extension allowed, and the notice period during probation.
  - Country defaults (an advisor should confirm them):

    | Country | Probation length |
    |---|---|
    | India | 6 months |
    | UAE | at most 6 months |
    | KSA | 90 days, extendable to 180 with written agreement |
    | Qatar | at most 6 months |
    | Kuwait | at most 100 days |
    | Oman | at most 3 months |
    | Bahrain | 3 to 6 months |

- **Employee fields:** `employment_status` (pre-boarding, probation, confirmed, notice or exited), `probation_end` and `confirmed_on`. The migration sets existing people to confirmed, or to probation if they joined within the probation length.
- **Check-ins:** at each check-in day the manager fills a form.
  - Ratings of 1–5 for attendance, skill, safety and behaviour, plus a comment. HR can add custom questions.
  - The attendance and lateness summary is prefilled from punches.
  - Reminders and escalation apply.
- **The decision** at the end is due 7 days before the probation ends:
  - **Confirm:** HR approves, the confirmation letter (a new template) is e-signed, the status becomes confirmed, and `employee.confirmed` fires.
  - **Extend:** a new end date and a reason, within the maximum, plus a letter.
  - **Not confirmed:** starts the exit flow (Phase 13) with "end of probation" as the reason.
- **Confirmed-only benefits:** policy flags such as "leave accrues only after confirmation" and "loans only after confirmation", plus automations on `employee.confirmed` (e.g. an insurance enrolment task).
- **Overdue decisions** escalate to the skip-level manager and HR. A dashboard card shows probations ending in the next 30 days.

### Phase 13: exit
- **Resignation (self-service):**
  - The employee gives a reason and the last day they would like. The policy shows the notice period and the earliest possible last day.
  - They can withdraw it until it is approved.
  - The manager, then HR, approve. They can agree an earlier last day (notice waived or paid in lieu) or a buyout, which is recovered in F&F.
- **HR-started exits:** termination, end of contract, absconding (after N days with no punches, suggested by TimeGuard), retirement, death. Each has its own reason code and letters.
- **Exit journey (clearance):**
  - IT, Admin and Finance (loans and advances) sign off.
  - Stores checks the PPE and assets issued: returned, or charged.
  - The manager confirms the handover.
  - Each owner signs off with remarks, and any charge goes into F&F.
- **Exit interview:** a form with an anonymous option. Only HR sees the answers, and reports are aggregated.
- **F&F:** the existing settlement is prefilled from the exit: last day, reason, notice shortfall, leave balance, gratuity, loans and charges. It waits for clearance (HR can override with a reason) and is paid through payroll.
- **Letters:** relieving and experience letters (new), e-signed and sent on WhatsApp.
- **Access ends at the end of the last day** (site time):
  - Login is switched off, and the refresh token no longer works.
  - They are removed from face recognition and from the punch devices (ADMS delete), and kiosks refuse them.
  - The `employee.exited` / `employee.deactivated` webhook goes to the client's IT.
- **Alumni access:** for N months (default 12), a read-only login to payslips, Form 16, letters and F&F only (decision 7).
- **Payroll:** nothing is paid after the last working day, and the final month is pro rata.

### Testing, for every part (11 A … 13)
1. **Automated suites:** unit, integration, HR-only and Playwright on the e2e2 stack, with nothing skipped.
2. **Claude in Chrome on port 5195,** covering every scenario of the part:
   - **The happy path for each role:** HR, manager, IT/Admin owner, the candidate on the phone link, and the employee.
   - **Responsive layouts:** phone 390 px, tablet 768 px, and desktop 1280 px or wider. No horizontal scroll, buttons usable with a thumb, and tables turn into cards on the phone.
   - **Error handling:**
     - every form's inline field errors
     - server refusals in plain words: an expired or used link, a wrong OTP and too many tries, a duplicate candidate, a step that is not allowed yet, an edit conflict
     - a double-click on Submit happens once
     - network down (I stop the e2e2 backend for a moment): "Can't reach the server", and the retry works
     - a 500 error shows a reference
     - empty and loading states
   - **Languages and keyboard:** Hindi and Arabic (right to left) on the candidate portal, and keyboard-only use.
   - **Clean run:** no errors in the console. Only the fake camera and fake location are used. A GIF of the main flow.
3. **Fix, then retest in Chrome.** Anything wrong is fixed and tested again in Chrome. I move on to the next part only when everything passes. I report each part's results, and you test whenever you like.

### Decisions (my default first)
1. **E-signature:** built in now: typed name + OTP + audit page + document hash. Aadhaar eSign, DocuSign or UAE Pass can plug in later. An advisor should confirm its legal standing in each country.
2. **Candidate link:** an OTP to the phone on first open, valid until 30 days after joining. *(Or: no OTP, the link only.)*
3. **Aadhaar:** keep only the last 4 digits and a masked copy; the full number is never stored. *(Or: the full number, encrypted.)*
4. **BGV:** manual statuses and a report upload now; a vendor API later.
5. **Employee code series:** per entity, `PREFIX-YYYY-NNNN`. Existing codes are kept.
6. **Safety induction not done on Day 1:** flag the punch, don't block it. *(Or: block the first punch.)*
7. **Alumni access:** 12 months, read-only.
8. **Probation lengths:** the country defaults above, editable per entity.

### Size
| Part | Sessions |
|---|---|
| 11 A + 11 B | about 1 |
| 11 C | 1 |
| 11 D | 1 |
| 12 | 1 |
| 13 | 1–1.5 |

Each part gets the full test gate and the Chrome round before the next one starts.

---

## 8. Phase 11 A: as built (2026-11-13)

**Backend**
- `models/journey.py`: JourneyTemplate, JourneyStep, JourneyOwner, Journey, JourneyTask.
- `services/journeys.py`:
  - Starter templates (India factory worker, India staff, Gulf worker, Contractor) are seeded once, the first time Journeys is opened.
  - The best-fitting template wins, by the number of matching conditions.
  - Owners resolve as: site person → company-wide person → HR's shared queue. The manager and buddy come from the person's own record.
  - Each step type is checked and does its own work:
    - PPE steps create PPE issue rows.
    - Asset steps need an asset tag.
    - Accept-type steps can be accepted only by the employee.
    - Upload steps need a real PDF, JPG, PNG or WebP of at most 10 MB.
    - Form steps write custom fields.
    - Webhook and WhatsApp steps run themselves on their day.
  - Hourly job: reminders on the due day, escalation once a task is overdue (once each).
- `routers/journeys.py`: templates (CRUD, copy, preview for a person), owners, tasks (done, skip, reopen, reassign, file), journeys (list, start, move dates, buddy, cancel), and "run now".
- **Inbox:** tasks due within 7 days, or overdue. A tick-box task can be done right there.
- **Automations:** new actions `start_journey` and `whatsapp`.
- **Events:** `journey.step` and `journey.completed` (webhook and automation events); `hr_message` (messaging event).
- **Migration** `d8e9f0a1b2c4`. It also converts `employees.custom` to JSONB on databases created before the fix.

**Frontend**
- `pages/Journeys.jsx`: tabs People, My tasks, Templates and Owners, plus the journey detail page.
- Components: `JourneyTemplates.jsx` (editor, timeline and per-person preview), `JourneyTaskActions.jsx` and `journeyCommon.jsx`.
- Other pages: a Journeys card on the employee page; journey tasks in the Inbox.

**Fixes found by the Phase 10 / 11 A gate**
- **Idempotency:** the result is now stored *before* the answer reaches the client. A very fast retry used to get 409 "in progress".
- **`employees.custom` is now JSONB:** plain JSON broke `SELECT DISTINCT` over employees, so a site's payroll run failed.
- **Offline:** TanStack Query paused requests while offline, so a Save button spun with no message. Now `networkMode: 'always'`, there is an offline banner, and a 2-minute request timeout says "taking too long". Bulk import gets 15 minutes.
- **Load errors** (new `LoadError` component) show the reason and the reference, with "Try again". Custom fields used to show "no fields" on a failed load.
- **Dates** show the year when it is not the current year (Inbox, Journeys).
- **Journeys owners:** saving the owners didn't reassign open tasks, because the session doesn't autoflush.

**Tests added**
- Unit: `test_journeys.py` (7).
- Integration: `test_journeys_api.py` (3 + 1 HR-only).
- Playwright:
  - `journeys.spec.js` (3)
  - `error_states.spec.js` (4)
  - `responsive.spec.js`: every page at 390 / 768 / 1280 px, with no sideways scroll, no console errors, and a screenshot per size
- Migration roundtrip of `d8e9f0a1b2c4`.
- **Claude in Chrome round:** pending, because the extension is not connected in this session.

---

## 9. Phase 11 B: as built (2026-11-13)

**Backend**
- **`models/candidate.py`:**
  - **Candidate.** The site is required, so HR scoped to sites sees only their own joiners. It carries the job, the pay (monthly, daily, hourly or piece rate), the joining date, the source, who referred them, a link to their old record if they are rejoining, and their language.
  - **Offer.** It keeps the terms as offered, the letter HTML and its SHA-256, the expiry, and the signature (typed name, time, IP, browser, masked phone, when the code was checked). The signed PDF and its SHA-256 are stored with it.
  - **CandidateLink.** Only the token's SHA-256 is stored. Each link has one purpose and an expiry. It also holds the OTP (hashed) and its limits: 60 s between codes, 5 an hour, and a 15-minute lock after 5 wrong codes.
- **`services/candidates.py`:**
  - **Duplicate check.** Matches on the last 10 digits of the phone (spaces, dashes and brackets ignored) or on the email. It finds open joiners, active employees and people who left (shown as "rejoining?").
  - **The letter** is built from the existing offer-letter template. Daily, hourly and piece pay are described in words.
  - **Sending** uses WhatsApp/SMS through `messaging.notify_phone` (new). The code is masked in the message log unless the provider is "test".
  - **If messaging is off,** the link alone opens the offer and no code is asked for. HR is told this when sending.
  - **Accepting** needs the typed name to match the one on the letter (case and spaces ignored). The PDF gets an electronic-acceptance page, HR is notified, and `offer.accepted` fires.
  - **Changes after sending.** If the job or pay changes after the offer was sent, the offer is withdrawn and its link stops working, so HR makes a new one. Expired offers are closed by the hourly job.
- **`routers/candidates.py`** has the HR endpoints (`/candidates`, `/offers`) and the public ones (`/public/offer/{token}`, rate limited).
  - Errors are plain words: 404 for a bad link, 410 for one that expired or was replaced, 401 for "enter the code first", 422 for a wrong code ("N tries left") or a name that doesn't match, and 429 with Retry-After.
- **New events** (webhooks and automations): `offer.sent`, `offer.accepted`, `offer.declined`. New messaging events: `offer_sent` and `candidate_otp`.
- **Migration** `e9f0a1b2c3d5` also adds `message_logs.candidate_id`. The new setting `PUBLIC_APP_URL` is the base address for candidate links.

**Frontend**
- **`pages/Joiners.jsx`** (HR):
  - The board (Selected → Hired, plus Closed) is shown as cards on a phone.
  - The add/edit form warns about duplicates as you type and offers to link a rejoiner. Editing uses If-Match.
  - The offer card lets HR make, preview (sandboxed iframe), send, copy the link, withdraw, download the signed PDF, and drop the joiner.
- **`pages/OfferLink.jsx`** (the candidate, no login, phone first, in English, Hindi or Arabic with right-to-left):
  - The steps are: hello → code → the letter → accept with their typed name, or decline.
  - `api.js` gets a `__public` mode, so a lapsed code session never redirects the candidate to the HR login.

**Tests**
- Unit: `test_candidates.py` (6).
- Integration: `test_candidates_api.py` (3 + 1 HR-only).
- Playwright: `joiners.spec.js` (3, the candidate part at 390 px), plus Joiners pages added to `responsive.spec.js`.
- Migration roundtrip of `e9f0a1b2c3d5`.

**Not built (for later):** approval for an offer above the pay band (no grade bands exist yet); a QR code (no QR library); a status-history table.

---

## 10. Phase 11 C: as built (2026-11-13)

**Backend**
- `models/preboarding.py`:
  - `Preboarding`: one per joiner. Stores the data and state of each section (empty / filled / submitted / verified / returned, plus HR's note), the BGV (status, note, override reason) and `ready_at`.
  - `CandidateFile`: the documents and the 3 face photos, each with the face model's check.
- `Offer.kind` is either `offer` or `appointment`.
- `CandidateLink.token_sealed` keeps the link encrypted, so HR can show it again and a re-send reuses the same link.
- `services/preboarding.py`: the checks for each section and country.

  | Section | India | Gulf |
  |---|---|---|
  | Personal | PIN code, emergency contact who is someone else; minimum age 18 (a setting) | (same) |
  | Bank | IFSC, account number typed twice | IBAN mod-97 checksum, length per country |
  | IDs | PAN; Aadhaar: only the last 4 digits are ever kept; UAN | passport expiry after the joining day; Emirates ID / Iqama / QID formats |
  | Nominees | shares must total 100 % | (same) |

- **File checks:**
  - **Documents:** type is checked from the content (PDF / JPG / PNG / WebP), up to 8 MB.
  - **Face photos** must pass all of these:
    - The size and light are right.
    - There is exactly one face.
    - Liveness passes.
    - The face is *not already enrolled for someone else*.
  - If the face model is down, the photo is kept and HR checks it.
- **Submitting and checking:**
  - The joiner presses submit once everything needed is there.
  - HR verifies each section, or sends it back with a note; the joiner gets a WhatsApp message saying what to fix.
  - A section that is submitted or verified is locked.
- **BGV:** clear, or a reason from HR to go ahead without it.
- **Appointment letter:** made from its template, e-signed by the joiner on the same link (OTP + typed name, with an audit page), then countersigned by HR. The joiner is "Ready to join" when all sections are verified, the BGV is done and the letter is signed and countersigned.
- **Accepting the offer** sends the pre-boarding link (valid until 30 days after joining) and starts the onboarding journey for the candidate. `Journey.candidate_id` is set, so the D-7 tasks run before Day 1:
  - Manager and buddy tasks go to the joiner's manager.
  - The joiner's own steps wait until Day 1.
  - PPE is marked "prepared" and issued on Day 1 (11 D).
  - Scoped HR sees joiners' journeys by site.
- **Codes and links:**
  - The 60-second wait between codes applies only while an unused code is pending. A repeat request within that time returns `otp_recently_sent`, and the page says "use the code we sent a moment ago".
  - `extend_links()` keeps the links open after a postpone (called from 11 D).
- `routers/preboarding.py`: the public `/public/join/{token}` (code, form, sections, files, submit, appointment, sign) and the HR endpoints (view with numbers masked, file view (audited), verify / return, BGV, appointment / countersign, settings).
- **Migrations:** `c3e5a7b9d1f2` (pre-boarding, `offers.kind`, FK on `journeys.candidate_id`) and `d4e6f8a0b2c5` (sealed link token).

**Frontend**
- `pages/JoinLink.jsx`: the joiner's phone portal, in English, Hindi or Arabic.
  - One step per screen, and the joiner can resume where they left.
  - Face photos use the front camera, with a file fallback; the shutter waits for the first frame.
  - Toasts are de-duplicated.
- `components/preboardingHr.jsx`: the HR pre-boarding card (readiness, link, sections, files, BGV, appointment letter) and the settings.
- `components/linkCommon.jsx`: the code step shared with the offer page. It also handles phone-friendly letters, pay text in the page's language, and isolated phone numbers.

**Also fixed in this round** (from the 11 B Chrome round by the second session):
- **Letters:**
  - The letter follows the pay basis.
  - It states the shift and its weekly offs, and the probation period of the country.
  - No placeholders are left in it.
  - It says "accept online by".
  - The phone is masked in ASCII in the PDF.
- **Candidate pages:**
  - Separate language storage.
  - Hints on the accept button.
  - Phone tap targets.
- **App-wide:**
  - The shift list follows the site's company.
  - An offer past its date shows as expired as soon as it is read.
  - A withdrawn offer says "withdrawn".
  - A 502/503/504 from the gateway reads as "can't reach the server", and the retries are no longer doubled.
  - HR search finds joiners and phone numbers by digits.

**Tests:** unit `test_preboarding.py` (5) and additions to `test_candidates.py`; integration `test_preboarding_api.py` (2 + 1 HR-only); Playwright `preboarding.spec.js` (3, phone flow end to end). The final gate on e2e2 with 11 D, run by the second session: unit 429, integration 434, HR-only 36, Playwright 145/145.

---

## 11. Plan: internships and apprenticeships (draft for approval, 2026-11-14)

Today "Intern" is only an employment type: payroll, leave, gratuity and service years treat an intern exactly like a regular employee (salary, PF, ESI, TDS). This adds the internship itself. It reuses what exists: the joiner flow and Day 1 (11 B–D), journeys (11 A), the probation check-in screens (12), letters (Documents), and payroll.

Two tracks share one model:
- **Intern:** a college or graduate internship, mostly office. It is usually short (1 to 6 months), paid a stipend or unpaid, and needs a mentor, learning goals and a certificate.
- **Apprentice:** India factories, under the Apprentices Act 1961. Seat quota, a contract registered on the apprenticeship portal, a minimum stipend set by the government, and no PF/ESI on the stipend. Gulf apprenticeship schemes are country-specific; they are left out unless needed.

### What is built
**1. The internship record (`Internship`, one per person and stint)**
- Fields:
  - track (intern / apprentice) and the dates: start, end (planned) and actual end
  - status: planned → active → completed / converted / ended early
  - mentor (an employee) and an optional college: name, course, coordinator name/email
  - stipend: monthly amount or none (unpaid), plus a note
  - apprentice only: trade, contract number, and its registration date on the portal
- Extending moves the end date, with a reason (history kept).
- HR's list: People → Interns. Filters by status, ending this month and site. The person's page shows an Internship card.
- Joiner flow: when employment type is intern, the offer form asks for the end date, the stipend and the mentor. The offer letter uses an internship template ("internship offer"), not the job offer. On Day 1 the person is hired with the internship attached and the intern journey template starts.

**2. Stipend in payroll (new pay basis `stipend`)**
- The monthly stipend is paid pro rata by days, like monthly pay: joining and end day, unpaid absence. There is no HRA, overtime or bonus unless HR adds one.
- Statutory deductions follow a per-company setting:

  | Rule | Default | Note |
  |---|---|---|
  | PF on stipend | off | interns and Act apprentices are usually outside EPF; an advisor confirms |
  | ESI on stipend | off | same |
  | TDS | on (normal slab check) | a stipend is usually taxable income; most stipends fall below tax |
  | Professional Tax / LWF | state rule | some states exempt; an advisor confirms |
  | Minimum wage check | off for interns; apprentices are checked against the stipend floor HR enters | |

- The payslip says "Stipend" and the internship dates. Gratuity, leave encashment, bonus and confirmation do not apply.
- Unpaid interns get no payroll record, but attendance is still kept for the certificate.

**3. Mentor, goals and reviews (reuses the Phase 12 check-in screens)**
- **Goals:** 3–5 learning goals, set by the mentor in week 1 (e.g. "Build the stock report in Excel").
- **Check-ins:** at the middle and the end, or at each 30 days for longer stints. The mentor rates learning, quality, attitude and attendance from 1 to 5, marks each goal achieved, partly or not, and comments.
- Reminders and escalation as in Phase 12 (the mentor, then their manager and HR).
- The intern sees their goals and the final outcome, not the ratings.

**4. Leave and attendance**
- Leave rules per track:
  - Interns: no paid leave by default; HR can give a few days (e.g. 1 a month).
  - Apprentices: the leave the Act allows (casual / medical), as a separate leave set.
- Attendance and punches work as for everyone (CCTV, kiosk, phone).
- A monthly attendance sheet can be emailed to the college coordinator (optional per internship).

**5. The end: certificate, or a job**
- **Completion:** on the end day the final review is due. HR then marks it completed. The completion certificate (a new template) is signed by HR and released on Documents: dates, role/department, goals achieved and attendance %, plus optional mentor remarks. Login and access end as in an exit, without F&F.
- **Ended early:** a reason is recorded, and the certificate is optional.
- **Conversion to a job:** "Offer a job" on the internship creates a joiner (11 B) from the same person, with no re-typing. The offer letter is a job offer and the joining day is chosen. On acceptance the same employee record continues (same login and code), with employment type, pay and status changed on the joining day. Probation (12) can be shortened or skipped for converted interns; this is a per-company setting.

**6. Apprentices (India), on top of the above**
- **Seat quota per site:** an Act band of 2.5–15% of the workforce, with the % entered by HR. A warning appears when a site is below or above it.
- **Contract:** the portal registration number and date. A reminder fires if it isn't registered within 30 days of the start.
- **Stipend floor:** HR enters the government's prescribed minimum per year of training. Payroll warns if the stipend is below it.
- **Reports:** apprentices by site and trade, seats used versus allowed, contracts pending registration.

**7. Dashboards and the Inbox**
- **HR:** interns ending in 30 days, final reviews due, certificates to issue, unregistered apprentice contracts.
- **Mentor:** my interns, goals, the review due.
- **Intern (own app):** my internship (dates, mentor, goals), and the certificate when ready.

### Data changes (one migration)
- Tables: `internships` (above), `internship_goals`, `internship_reviews` (or the probation review table with a kind), `apprentice_settings` per site (quota %, stipend floors).
- Employees: `pay_basis` gains `stipend`, and `stipend_amount` is added (or `monthly_salary` is reused with the basis).
- Legal entity rules: `stipend_pf`, `stipend_esi`, `stipend_tds`, `stipend_pt` (the defaults above).
- Existing people with employment type intern get an internship record from their joining day with an open end, which HR fills in. Their pay is untouched until HR switches them to a stipend.

### Testing (as every phase)
Unit and API tests (stipend payroll rules, the dates, conversion keeping the same employee, permissions: mentor / HR / intern), Playwright (offer → Day 1 → mentor review on a phone → certificate; conversion to a job), then the Chrome round (390 / 768 / 1280, errors, the intern's own view, no ratings leaked).

### Decisions (my default first)
1. **Scope:** both tracks, intern and India apprentice. *(Or: interns only now, apprentices later.)*
2. **PF/ESI on stipend:** off by default, per company, an advisor confirms. *(Or: on, as a salary.)*
3. **Converted interns' probation:** shortened by the internship length, never below 30 days. *(Or: skipped, or full probation.)*
4. **Certificate:** released automatically when HR marks the internship complete. *(Or: HR reviews and publishes it by hand.)*
5. **College reports:** off by default, turned on per internship.

### Size
About 1 session (interns) plus half a session (apprentices).

**Decided by the user (2026-11-14):** both tracks (interns first, then apprentices); PF/ESI off on stipends by default (per company, an advisor confirms); converted interns' probation shortened by the internship length, at least 30 days; the completion certificate released automatically when HR marks the internship complete. College reports off by default (per internship).

### Internships: the joiner side, as built (2026-11-14)
- **Joiner (Candidate) fields:** `internship_track` (intern / apprentice), `internship_end`, `mentor_id` and `college` {name, course, coordinator_name, coordinator_email}. Migration `e6a8c0d2f4b3` (after `c1e3a5b7d9f0`). Day 1 (`hiring.hire`) makes the Internship from them.
- **Pay basis `stipend` / `unpaid`:** for interns only (otherwise a 422 on `pay_basis`). A stipend needs the monthly amount. An intern needs a last day after the joining day, at most 4 years later. The intern fields are cleared for any other employment type.
- **Letter:** a new `internship_offer` template, used for both the offer and the appointment letter. It has the dates and duration, the stipend (or unpaid), the mentor and the college, plus the Apprentices Act, 1961 clause for apprentices. It has no CTC table and no probation. The candidate's page says "A stipend of … per month" / "Unpaid internship" in English, Hindi and Arabic.
- **Converting an intern to a job:** a joiner whose `rejoin_of_id` is an *active* employee is a conversion (`candidates.is_conversion`).
  - The duplicate check skips that same person.
  - Accepting the job offer makes them **ready** at once, with no pre-boarding: their bank, IDs and face are already on file (`preboarding.mark_ready_without_preboarding`). HR is told.
  - `internship.convert` refuses an empty job title with a 422 (it used to fail with a database error).
- **Joiners form:** an "Internship" section appears when the employment type is Intern. Pay offers Stipend / Unpaid only for interns. The details show the internship, the college and "already works here".
- **Tests:** unit tests for the intern and apprentice letters and for conversion and duplicates; an API test for the intern's checks and letter and for a conversion that accepts and becomes ready.

---

## 12. Phase 13: exit, detailed plan (2026-11-14; building, per the approved §7 plan)

**The flow**
1. **Resignation (self-service, employee).**
   - The employee gives a reason (a code plus text) and the last day they would like.
   - The **notice period** comes from policy:
     - during probation: the probation policy's notice (Phase 12)
     - after confirmation: the country default, editable under Exit settings: IN 30 days, AE 30, SA 60, QA 30, KW 90, OM 30, BH 30
   - The earliest last day is shown before they send it.
   - The employee can withdraw it until HR approves.
2. **The manager** acknowledges it, can propose another last day, and adds a note (e.g. "tried to retain").
3. **HR approves** and sets the last day.
   - If that day is earlier than the notice allows, the shortfall is **waived**, or **recovered** in F&F (a buyout).
   - The employee's status becomes "notice", and the exit journey starts, anchored on the last day.
4. **HR-started exits:** termination, end of contract, absconding, retirement, death, or not confirmed (Phase 12 sets "notice" and tells HR). These go straight to approved. A list of people on notice without an exit offers one-click starts.
5. **Clearance** uses the seeded "Exit" journey template:
   - IT: accounts off, laptop or assets back, removed from the punch machine
   - Admin: ID card, locker
   - Stores: the PPE issued (from the PPE register), returned or charged
   - Finance: loans and advances
   - the manager: handover
   - Any step can record a **charge** (amount and reason), and charges go into F&F.
6. **Exit interview** (employee, optional): the main reason, five 1–5 ratings (manager, pay, growth, workload, culture), "would you come back", and comments.
   - If marked **anonymous**, HR sees only aggregated reports, never the person's answers.
   - Managers never see any answers.
7. **F&F:** the existing settlement is prefilled with the last day, the reason, the notice shortfall (unless waived), the leave balance, gratuity / end-of-service benefit, loans and clearance charges.
   - It is saved as a draft for HR to approve.
   - Approving it while clearance is still open needs a reason from HR.
8. **Letters:** relieving and experience letters, generated from their templates and published to the person's documents.
9. **Access ends** at the end of the last day, site time. The scheduler handles this, or HR can press "End access now".
   - The login is turned off and refresh tokens are revoked. The person is removed from face recognition.
   - **Punches from someone who has left are refused** (machine, camera, kiosk, phone).
   - The status becomes "exited". `employee.exited` and `employee.deactivated` webhooks are sent.
10. **Alumni** (12 months): a read-only login that reaches only payslips, Form 16, letters and the F&F statement.
11. **Payroll:** a new `employees.last_working_day`. No day after it is paid, which also fixes the final month in F&F (weekly offs and holidays after the last day used to be counted).

**Decisions (defaults, as approved in §7):** the notice periods above (editable); the manager acknowledges and HR approves; withdrawal until HR approval; clearance blocks F&F approval unless HR gives a reason; the anonymous interview is aggregated only; access ends at the end of the last day; 12 months of alumni access.

**Testing:** unit, API, HR-only and Playwright (the employee resigns on a phone, the manager acknowledges, HR approves, clearance with a charge, F&F prefilled, letters, access off, alumni login sees only payslips and letters), then the Chrome round.

### Phase 13: as built (2026-11-14)
- **Backend:**
  - `models/exit.py` (ExitCase) and `employees.last_working_day`. Migration `f7b9d1e3a5c6`, after `e6a8c0d2f4b3`.
  - `services/exits.py`: notice, resign, acknowledge, approve with a shortfall (waived or recovered), withdraw, HR-started exits, suggestions, a seeded "Exit clearance" template, clearance and charges, the PPE register, the private interview with its totals, F&F prefill (`compliance._settlement`), letters (relieving and experience, published), end access / `run_due` every 15 minutes, `is_alumni`.
  - `routers/exits.py`, and exit items in the Inbox: the manager has "Acknowledge"; HR opens the exit.
  - New events: `resignation.submitted`, `resignation.approved`, `exit.started` and `employee.exited` (webhooks and automations).
- **Gaps fixed on the way:**
  - Punches from someone who has left are now refused: camera sightings, explicit punches and the punch machine (it says to remove them from the machine).
  - Payroll pays nothing after the last working day (the final month's weekly offs and holidays used to count).
  - Clearance charges work on any journey step (`values.charge`).
- **Alumni login (12 months; not after absconding or death).** Login and refresh are allowed. Every other call returns 403 "As a former employee you can see your payslips, letters and F&F only" (`ALUMNI_PATHS`). `/me` returns `alumni: true` and no permissions.
- **Frontend:**
  - `pages/Exits.jsx` (list, start, settings, suggestions, interview totals, detail with acknowledge / approve / withdraw / last day / clearance / PPE / F&F / letters / end access).
  - `pages/MyExit.jsx` (resign with the notice shown, confirm, status, withdraw, the exit interview).
  - `pages/Alumni.jsx`, an alumni-only shell in Layout.
  - A charge on exit journey tasks, and an "Exits" chip in the Inbox.
- **Tests:**
  - Unit: `test_exits.py` (7).
  - Integration: `test_exits_api.py` (2 + 1 HR-only; the whole flow including alumni access and blocked pages).
  - Playwright: `exits.spec.js` (4: the phone resignation and interview → manager in the Inbox → HR approve with a shortfall, charge, F&F with an override, letters, access off → alumni sees only payslips and letters), plus the Exits pages in `responsive.spec.js`.
  - Migration down/up OK.

---

## 13. Phase 14: employee services, plan (approved 2026-11-14 with the defaults below)

Daily-use services for every employee: money back (expenses and travel), help when stuck (helpdesk), the things they hold (assets), their papers (document vault), and, in India, their income tax (declarations and correct TDS). Each part is built and gated on its own: unit, API, HR-only and Playwright tests, then the Chrome round (390 / 768 / 1280, errors).

### Found while planning: TDS is over-deducted today
`payroll_service._monthly_tds` uses the **FY 2024-25** new-regime slabs (3 / 7 / 10 / 12 / 15 lakh) and **no section 87A rebate**.
- Under the current new regime (Budget 2025, from FY 2025-26):
  - slabs: 0–4 L nil, 4–8 L 5 %, 8–12 L 10 %, 12–16 L 15 %, 16–20 L 20 %, 20–24 L 25 %, over 24 L 30 %
  - rebate: up to ₹60,000 when taxable income is at most ₹12 L, so effectively no tax up to ₹12.75 L gross for salaried people
- The effect: someone on ₹50,000 a month (₹6 L a year) has about ₹975 a month taken as TDS, when the correct amount is ₹0.
- **Fix first (14 E-0, small):**
  - Tax slabs become **data per financial year and regime**, seeded with FY 2025-26 (an advisor confirms them for FY 2026-27).
  - Add 87A with marginal relief, 4 % cess, and surcharge for high incomes.
  - TDS becomes **annualised**: the projected yearly tax, minus TDS already deducted this year, spread over the months left.

### 14 A. Expenses and travel
- **Expense claims:**
  - Each line has a date, a category (travel, local conveyance, food, lodging, mobile/internet, medical, other), an amount and currency (a foreign currency with its rate), the purpose, and a receipt (photo or PDF, type and size checked, phone-camera friendly).
  - Kilometre claims use a rate per km.
  - Per-day food or stay can be capped per day.
- **Policy per company:**
  - limits per category, per grade or designation, per day or claim
  - when a receipt is required (e.g. above ₹500)
  - how old a claim may be (e.g. 60 days)
  - Breaches are warned about, or blocked if HR chooses.
- **Travel requests:** where from and to, the dates, the purpose, the mode, the estimated cost, and an optional **advance**. They are approved first; the trip's claims are later matched against the advance, and the balance is paid or recovered.
- **Approval:** the manager, then Finance/HR (they show in the Inbox, with Phase 10 reminders and escalation). Duplicate receipts are flagged (same amount, date and merchant), as are weekend or holiday claims.
- **Payment:** approved claims are added to the **next payroll** as a non-taxable reimbursement line, or exported as a bank file. A GL export (expense accounts per category, cost centre per department) reuses the accounting service.
- **Screens:** "My expenses" (phone first: add a line by taking a receipt photo), the approver's queue, Finance's "to pay", and reports by category, department and person.

### 14 B. Helpdesk
- **Tickets:**
  - Categories: HR, Payroll, Attendance, IT, Admin/facilities, Other, plus **Grievance (confidential)**.
  - Each ticket has a subject, a description and attachments, and is raised from the app (and later WhatsApp).
  - Each category has owners (per site, like the journey owners), and an unassigned ticket goes to a queue.
- **SLA per category:**
  - First response and resolution times, in working hours.
  - A reminder, then escalation to the owner's manager and HR, each sent once.
  - The breach is shown on the ticket.
- **The conversation:** replies, **internal notes** the employee does not see, statuses (open, waiting for the employee, resolved, closed; reopen within 7 days), and a 1–5 satisfaction rating when resolved.
- **Knowledge base:** HR writes FAQ articles. Before a ticket is raised, the AI (the Ollama server) suggests answers from the articles and policies ("Did this answer your question?"). It never closes a ticket by itself.
- **Confidential grievances:** only a named committee sees them (not all HR); access to them is audited.
- **Reports:** volume, SLA met %, average resolution time and satisfaction, per category and site.

### 14 C. Assets register
- **The asset:** category (laptop, phone, tool, vehicle, uniform set, ...), asset tag, serial number, model, site, purchase date and cost, warranty / AMC end date, and status (in stock / assigned / in repair / retired / lost).
- **Movements:**
  - Assign it to a person, who **acknowledges it in the app**. Return it with a condition.
  - Repair, retire or report lost, with the full history kept.
  - Bulk import uses the existing importer (a new "assets" kind). Printable QR labels.
- **Links:**
  - Onboarding's "issue an asset" step assigns a real asset.
  - The **exit clearance** lists the person's assets: one not returned becomes an F&F charge at its book value (straight-line over 3 years by default; HR can edit it).
  - The employee page shows assets and PPE together.
- **Alerts:** warranty / AMC ending within 30 days; assets assigned to someone who has left.

### 14 D. Document vault
- **The employee's own documents:** certificates, licences, ID copies, visa or work permit, medical fitness. Each has a category and number, an issue date and an **expiry date**.
  - Type and size are checked.
  - HR verifies them (verified / rejected with a reason).
  - The pre-boarding documents (11 C) and the ID documents already on file appear here as well.
- **Expiry reminders:** 60 and 30 days before, to the person and HR (visas, iqamas and licences matter most in the Gulf). There is an "expiring soon" report.
- **Policy acknowledgements:**
  - HR publishes a policy (a PDF or text, with its version) to everyone or a group. Each person reads it and acknowledges it in the app.
  - HR sees who has not acknowledged it and can send reminders.
  - A new version needs a new acknowledgement.
- **Access:** the employee sees only their own documents; managers see none unless HR shares one; every HR view and download is audited. The letters from the existing Documents module stay as they are.

### 14 E. India income tax (declarations and TDS)
- **Regime choice** per financial year: new (the default) or old, made by the employee at the start of the year. HR locks it after a set date.
- **Declarations:**
  - 80C (PPF, ELSS, LIC, tuition fees, home-loan principal; PF counted automatically), 80D (health insurance: self and parents), 80CCD(1B) NPS, 24(b) home-loan interest
  - **HRA**: rent per month, city (metro or not), and the landlord's PAN when rent is over ₹1 L a year
  - **previous employer's income and TDS** for someone who joined mid-year
  - Only what applies to the chosen regime is asked for.
- **Proofs:** a window set by HR (default 1 Jan – 15 Feb). The employee uploads proofs and HR verifies each item (accepted amount, or rejected with a reason). After the window, unproven declarations stop counting.
- **The TDS engine** (also in 14 E-0):
  - annual taxable income = salary paid so far + projected salary + previous employer's income, minus exemptions (HRA by the rule) and deductions per regime
  - tax by the slabs, with 87A, surcharge and cess
  - monthly TDS = (annual tax − TDS already deducted) ÷ months left
  - The employee sees their **tax computation**, and how much switching regime would save.
- **Year end:** a yearly tax statement per employee (the Form 16 Part B details, as information: the official Form 16 comes from TRACES), Form 12BB data, and a CSV export of the salary TDS for the quarterly 24Q return.
- **Gulf companies:** no personal income tax there, so this part is hidden.

### 14 F (small, optional). Profile change requests
Employees ask to change sensitive details (bank account, address, phone, emergency contact, name). HR approves; a bank change is audited and the employee is told on WhatsApp/SMS, which protects against fraud. A directory and org chart come with it.

### Decisions (my default first)
1. **Order:** **14 E-0 (the TDS fix) right away**, then 14 A expenses → 14 E declarations (before the January proof season) → 14 B helpdesk → 14 C assets → 14 D vault → 14 F. *(Or: the A–F order.)*
2. **Expense approval:** the manager, then Finance/HR. Policy breaches **warn** (they do not block) by default; HR can switch any rule to block.
3. **Expense payment:** in the **next payroll** (a non-taxable line). *(Or: a separate bank file.)*
4. **Travel advance:** allowed, needs approval, settled against the trip's claims; an unsettled balance is recovered in payroll after 30 days.
5. **Helpdesk AI suggestions:** on, using only the company's own articles and policies; never closes a ticket by itself.
6. **Grievances:** only a named committee sees them.
7. **An asset not returned at exit:** charged at book value (straight-line over 3 years); HR can edit the amount.
8. **Document expiry reminders:** 60 and 30 days before.
9. **Tax:** the new regime by default; the slabs are data per year, seeded with FY 2025-26, and **an advisor confirms the FY 2026-27 values**; proof window 1 Jan – 15 Feb.

### 14 E-0: the TDS fix, as built (2026-11-14)
- **New `services/income_tax.py`:**
  - Slabs are data per financial year and regime (app setting `income_tax`), seeded for FY 2024-25 and 2025-26.
  - FY 2026-27 carries the 2025-26 values forward, marked `to_confirm` until a tax advisor saves them (`save_year`).
  - `annual_tax`: slabs, then the 87A rebate with marginal relief (new regime), then the surcharge, then the 4 % cess.
  - `monthly_tds`: the year's projected tax minus the TDS already deducted this financial year, spread over the months left including this one. The months after this one are projected at the full monthly pay.
- **`payroll_service`:** the old `_monthly_tds` (FY 2024-25 slabs, no rebate) is gone. India payroll calls `income_tax.monthly_tds` with the employee's `tax_regime` (default new).
  - The "to confirm" state is not repeated on each payslip; it will be shown once in the tax settings (14 E).
- **Effect:** ₹50,000 a month now gives ₹0 TDS (it was about ₹975).
- **Tests:** `tests/test_income_tax.py` (4 unit tests), plus the payroll, compliance and exit API tests.

### Chrome round for 11 C, the intern joiner and Phase 13 (2026-11-14): what it fixed
- **Exit last day:** HR could approve, or change to, a last day *before the person resigned*. Payroll would have stopped early and access ended at once (seen live: the scheduler ended access within minutes). `exits._check_last_day` now refuses it for resignations. HR-started exits, such as absconding, can still be backdated up to 60 days. The approve form warns when the day is in the past.
- **Negative F&F:** when the notice recovery is more than what is owed, a negative total now reads "They owe the company ₹X" for HR and "To pay back to the company ₹X" for the person, in red, not "Total payable: -₹X".
- **Hints meant for HR:** the person's own F&F lines no longer show them, e.g. "(Employees page)". The stored lines are unchanged.
- **HR pre-boarding panel:** the Day 1 card's "Still to do" list now refreshes after each check, background-check save or countersign, without a reload.
- **Resign form:** a past date shows only its error, not the "N days before your notice ends" hint as well. "Clearance: 0 of 0 still open" is hidden until a clearance exists.
- **Passed with no change needed:**
  - Section send-back: a missing note gives an inline error and moves the cursor to it.
  - Background check: a discrepancy needs a note.
  - Appointment letter: a wrong typed name is refused; the joiner signs at 390 px and HR countersigns, then "Ready to join".
  - Intern form: the stipend amount, end date and college email are checked; the internship letter's content is right.
  - Exit: the manager doesn't see the private reason or the interview; the negative charge error; the F&F override needs a reason.
  - Former employee: the alumni page at 390 and 768 px; other pages redirect there and the API refuses them.

### 14 A: expenses and travel, as built (2026-11-14)
- **Data:** migration `a9c1e3f5b7d9` adds `travel_requests`, `expense_claims` and `expense_lines`, plus `payroll_records.reimbursement` and `reimbursement_items`.
- **Policy:** per company (app setting `expense_policy`, keyed by legal entity). Starting values depend on the currency: India in ₹; the Gulf in dirhams or riyals; KWD, OMR and BHD at a tenth of that.
  - For each category: on or off, a limit per day, a limit per claim, and warn or block.
  - A receipt is needed above an amount (₹500); claims can be up to N days old (60). Each of these two rules warns or blocks.
  - Weekends and holidays are flagged.
  - Mileage uses a rate per km for car and two-wheeler.
  - Overrides by designation, or by the `grade` custom field.
- **Checks** (`expenses.check`):
  - over a limit: per day, across the person's active claims, so splitting a claim doesn't avoid it
  - no receipt, too old, category switched off
  - a duplicate: the same receipt file, or the same date, amount and merchant
  - a weekend or holiday
  - Only rules set to block stop the claim from being sent.
- **Flow:** draft → manager → HR / Finance → approved → paid.
  - With no manager, the claim goes straight to HR.
  - Nobody approves their own claim. Sending back needs a reason; the person can edit and send again.
  - HR can cut a line, which needs a reason.
  - Inbox items have kinds `expense` and `travel`.
  - Reminders and escalation (Phase 10) use the kinds `expense`, `expense_hr`, `travel` and `travel_hr`.
- **Payroll:** an approved claim is stamped to the next payroll that is computed. That month must be no earlier than the month before approval, so a recompute of an old month doesn't pick up new claims.
  - The amount is added to net pay, outside gross, so it isn't taxed.
  - Finalising the month marks the claim paid; reopening the month sets it back to approved.
  - Payslip PDF: a line "Expense claims paid back (not taxed)", in English, Hindi and Arabic.
  - The journal debits a new ledger, "Staff Expense Reimbursements".
- **Travel:**
  - A trip is approved by the manager, then HR, who may lower the advance. Finance marks the advance paid.
  - When HR approves one of the trip's claims, the claim is set against the advance first, and only the rest is paid.
  - Cash returned closes the advance.
  - An advance still open 30 days after the trip becomes a one-instalment `EmployeeLoan` of kind "advance", recovered within the deduction limits. A daily job does this at 06:30 IST, or HR can do it at once.
- **Files:** receipts are photos or PDFs (checked by their content, at most 8 MB), stored in `stored_documents/expenses`. Only people who can see the claim can open its receipts.
- **Leavers:** the full and final settlement adds approved claims not yet paid with a salary (paid there, and payroll then skips them) and any travel advance still open (recovered). Approving the settlement marks those claims paid and closes those advances.
- **Tests:** `tests/test_expenses.py` (10 unit) and `tests/test_expenses_api.py` (4, plus 1 HR-only).

### 14 E: India income tax declarations, detailed plan (approved 2026-11-14 with the defaults)
Built on the 14 E-0 engine (`income_tax.monthly_tds` already takes other income and deductions).
- **Data (one migration):**
  - `tax_declarations`, one per person per financial year:
    - the regime (new or old), and whether it is locked
    - the declared items as JSON (each section with its amount)
    - HRA: rent per month, metro city or not, the landlord's name and PAN
    - previous employer: income and TDS
    - status: draft, submitted, or proofs being checked
    - the totals: accepted and declared
  - `tax_proofs`: one file per item, with the amount accepted by HR (or rejected, with a reason).
  - An app setting per company: the regime lock date (default 30 April) and the proof window (1 Jan – 15 Feb).
- **The rules, as data per financial year** (next to the slabs):
  - 80C: up to ₹1.5 L, with the person's PF counted automatically.
  - 80D: self ₹25,000 (₹50,000 for seniors); parents ₹25,000 (₹50,000 for seniors).
  - 80CCD(1B) NPS: ₹50,000.
  - 24(b) home-loan interest: ₹2 L.
  - HRA exemption: the least of the HRA received, rent minus 10% of basic, and 50% (metro) or 40% of basic.
  - The new regime allows only the standard deduction (and the employer's NPS), so the form asks only what applies to the regime chosen.
- **TDS:**
  - Payroll uses the person's regime and the deductions that count.
  - Before the proof window ends, declared amounts count. After it ends, only the amounts HR accepted count.
  - The previous employer's income and TDS are included.
- **The employee ("My tax", phone first):**
  - Choose the regime, with a side-by-side comparison of the tax under each.
  - Declare the items.
  - See the year's computation: gross, exemptions, deductions, taxable income, tax, TDS so far, and TDS per month for the rest of the year.
  - Upload proofs during the window.
- **HR:**
  - A list per year: who declared, and whose proofs wait to be checked.
  - Check each proof: accept the amount, part of it, or reject with a reason.
  - Lock the regimes.
  - Tax settings: the slabs and limits per year. The "advisor to confirm FY 2026-27" note shows here, once.
- **Year end (data only; the official Form 16 comes from TRACES):**
  - A yearly tax statement per person (the Form 16 Part B figures) as a PDF.
  - Form 12BB data.
  - A CSV of each quarter's salary TDS for the 24Q return.
- **Gulf companies:** all of this is hidden (no personal income tax).
- **Tests:** unit tests (HRA, the limits, new vs old regime, the effect of the proof window on TDS), API tests including permissions, Playwright (declaring on a phone, HR checking a proof), then the Chrome round.
- **Decisions (my default first):**
  1. Regime lock: 30 April, and HR can unlock one person.
  2. After the proof window, unproven declarations stop counting from the next payroll (not backdated).
  3. A landlord's PAN is required when the rent is over ₹1 L a year (the law's rule).

### 14 E: as built (2026-11-14)
- **Data:** migration `b3d5f7a9c1e2` adds `tax_declarations` (one per person per FY, unique) and `tax_proofs`.
- **Settings:** app setting `tax_declarations`, as MM-DD: `lock` 04-30, `proof_start` 01-01, `proof_end` 02-15.
- **Limits:** `income_tax.LIMITS` is stored per year next to the slabs (`limits_for`). `PUT /api/tax/rules` saves a year and marks it confirmed.
- **`services/tax_declarations.py`:**
  - The regime lock: after the lock date, a change needs HR's unlock, which allows one change.
  - The year closes after `proof_end`: no edits and no new proofs.
  - Rent over ₹1 L a year needs the landlord's PAN (format checked). The previous employer's TDS can't be more than its salary.
  - `annual()`: basic, HRA, PF and PT for the year. It adds what was paid before this month, this month (from payroll at compute time), and the months left estimated from the salary (basic, 40% HRA, PF at the ceiling) or from the last payslip.
  - `deductions()`, old regime only:
    - HRA exemption: the least of the HRA, rent minus 10% of basic, and 50% or 40% of basic.
    - 80C including this year's PF and the previous employer's PF, capped at ₹1.5 L.
    - 80D: self and parents, with the senior limits.
    - 80CCD(1B) and 24(b).
    - Professional tax, up to ₹2,500.
    - The previous employer's salary counts in both regimes. Its TDS is credited as declared before the window ends; after that, only when HR has accepted Form 12B.
  - After the proof window, only accepted proof amounts count. This is based on the date the payroll is computed, so it applies from the next payroll and nothing earlier changes.
- **Payroll:** PT and LWF are now worked out before TDS. `income_tax.monthly_tds` takes `prior_tds`. Payroll passes the person's regime, deductions, other income and prior TDS (`tax_declarations.tds_inputs`).
- **Year end:**
  - `statement()` uses finalised payslips only and accepted proofs only. It covers gross, the previous employer, standard deduction, deductions, taxable income, tax, TDS and the balance, plus the Form 12BB data.
  - The PDF is `services/tax_statement_pdf.py` (English, amounts as "Rs.").
  - `quarter_rows()` gives the 24Q CSV per person per month (PAN from `EmployeeStatutory`).
- **India only:** `applies()` is false outside India; `GET /tax/me` then returns `applies: false` and the rest refuses.
- **Tests:** `tests/test_tax_declarations.py` (8 unit), `tests/test_tax_api.py` (2, plus 1 HR-only), `e2e/tax.spec.js` (3) and the responsive checks for the tax pages.
- **Frontend:** `pages/MyTax.jsx` and `components/taxCommon.jsx` (the employee), `pages/TaxAdmin.jsx` (HR: declarations, settings, rules, year end, and `TaxDeclarationPage` for one person).

### 14 B: helpdesk, detailed plan (approved 2026-11-16 with the defaults)
Employees raise questions and problems to HR, Payroll, IT or Admin from their phone. Every ticket has an owner and a time limit. Confidential grievances go only to a named committee.

- **Data (one migration):**
  - `help_categories`, per company:
    - name, an icon key, owners per site (as for journey owners: a person or a role), and a fallback queue (HR)
    - the SLA: first response and resolution, in working hours
    - whether it is confidential
    - the starting set: HR, Payroll, Attendance, IT, Admin / facilities, Other, and **Grievance (confidential)**
  - `help_tickets`:
    - number (HD-2026-0001), person, category, site, subject, description, priority (normal / urgent)
    - status: open → in progress → waiting for you → resolved → closed; reopened within 7 days
    - assignee, plus the times (first response, resolved, closed), both SLA due times and breach flags
    - satisfaction: 1–5 with a comment
    - for confidential tickets, an anonymous-to-the-handler option (the committee sees the person only if they agree)
  - `help_messages`: the thread, with internal notes the person never sees, and attachments (photo or PDF, 8 MB, checked by their content like receipts).
  - `help_articles`: a short help base, with title, body (plain text with simple formatting), category, published or draft, and "helpful / not helpful" counts.
  - `help_committee`: who may see grievances. Every view of a grievance is written to the audit log.
- **Working hours for the SLA:**
  - Per company: working days and hours (default Mon–Sat 09:30–18:30, site time), skipping that site's holidays.
  - First-response timer: it runs from creation until the first reply by the team.
  - Resolution timer: it pauses while the ticket is "waiting for you" (waiting for the employee).
- **Reminders and escalation:**
  - The scheduler checks every 15 minutes.
  - At 80% of a time limit: a reminder to the assignee, or to the owners when it is unassigned.
  - At the breach: an escalation to the assignee's manager and to HR, sent once.
  - A breach is shown on the ticket and in reports.
  - These use the existing approval reminder records, under the kinds `help_response` and `help_resolution`.
- **AI suggestions before a ticket is raised (Ollama, the company's own content only):**
  - While the person types the subject, the best-matching help articles and HR policies are found by simple text search (no embeddings: the server is slow).
  - The AI then writes a 2–3 line answer from those texts only, with links to them. It has a timeout of about 25 seconds, and simply shows the matching articles if the AI doesn't answer in time.
  - "Did this answer your question?": "Yes" records a deflection (counted in the reports). "No, raise a ticket" continues.
  - The AI never closes or answers a ticket by itself.
  - For grievances the AI step is skipped, so their text never goes to the AI server.
- **Who sees what:**
  - The person: their own tickets, without internal notes.
  - The category owners: their categories, limited to their sites.
  - HR: everything except grievances.
  - The committee: grievances only.
  - A manager: nothing of their team's tickets (they are private).
- **Screens:**
  - **"Help" for everyone, phone first:** search the help articles, raise a ticket (AI suggestions first), my tickets, and the conversation with attachments, "Mark as solved", reopen, and the rating.
  - **"Helpdesk" for the team:** a queue with filters (mine, unassigned, breaching soon, category, site, status); assign to me or someone else; reply or add an internal note; change the status; and canned replies from the articles.
  - **"Help articles" for HR:** write, publish and organise articles.
  - **Settings:** categories, owners, SLAs, working hours, and the committee.
  - **Reports:** volume, first-response and resolution SLA met %, average resolution time, and satisfaction, per category and site; deflections by the help articles.
- **Links:** new tickets assigned to someone, and breaches, show in that person's Inbox (kind `help`). A WhatsApp or SMS message (test provider in tests) goes to the person when the team replies or resolves the ticket.
- **Tests:**
  - Unit: working-hours SLA maths across a weekend or holiday and the pause; grievance visibility; the AI fallback with a fake model server.
  - API: permissions for employee, owner, HR and committee.
  - Playwright: an employee raises an IT ticket on a phone after the suggestions; the owner replies with an internal note, and the person doesn't see it; resolve, rate, and an SLA breach shows. A grievance is visible to the committee member and hidden from other HR.
  - Then the Chrome round.
- **Decisions (my default first):**
  1. **Working hours** for SLAs: Mon–Sat 09:30–18:30 site time, skipping holidays; HR can change them per company.
  2. **Default SLAs:**
     - HR, Payroll, Attendance: respond in 8 working hours, resolve in 3 working days.
     - IT, Admin: respond in 4 working hours, resolve in 2 working days.
     - Grievance: respond in 2 working days, resolve in 15 working days.
  3. **Grievance identity:** the person can choose to stay anonymous to the committee. The system still knows who it is, so that only they see the replies. An admin can't see the name.
  4. **Closing:** a resolved ticket closes by itself after 7 days without a reply. The person can reopen it within those 7 days.
  5. **Help articles:** written by HR (none pre-written); HR policies are searched too.

### 14 B: as built (2026-11-16)
- **Data:** migration `c5e7a9b1d3f4` adds `help_categories` (seeded with the 7 defaults; `entity_id` null means all companies), `help_tickets`, `help_messages`, `help_articles`, `help_committee` and `help_deflections`.
- **`services/helpdesk.py`:**
  - `Clock`: working minutes per site (that site's time zone and holidays, the working days and hours in app setting `helpdesk`).
  - Due times: on creation, the first-response and resolution due times, plus reminder times at 80% of each.
  - "Waiting for you" pauses the clock. Leaving that state pushes the resolution due time back by the working minutes spent waiting.
  - A reopen restarts the resolution clock. Rating a ticket closes it. A solved ticket closes by itself after `close_after_days` (default 7).
  - `run_due` (every 15 minutes) uses `approval_reminders` with the kinds `help_response` and `help_resolution`:
    - Level 1 is the reminder at 80%.
    - Level 2 is the escalation at the breach: to the assignee's manager and HR, or for grievances only the committee.
  - Who sees what:
    - The person sees their own tickets; internal notes and their files are never shown to them.
    - Handlers are HR, the assignee, and the category's owners (per site, or "all").
    - For grievances, only the committee. Every view by someone other than the person is written to the audit log as `grievance_viewed`.
    - An anonymous grievance hides the person's name and their messages' author.
  - `suggest()`: published articles and active HR policies, scored by the words they share with the question. Then an Ollama answer from those texts only, with a 25 s timeout (`timeout`, `no_answer` and `unavailable` fall back to the matches). Grievances are never sent to the AI (`skipped`).
- **Links:** Inbox kind `help` (my assigned or unassigned tickets, plus "your reply is needed" for the person), WhatsApp on a reply or solve, and scheduler job `helpdesk`.
- **Tests:** `tests/test_helpdesk.py` (7 unit), `tests/test_helpdesk_api.py` (3, plus 1 HR-only), `e2e/helpdesk.spec.js` (4) and the responsive checks.
- **Frontend:** `pages/Help.jsx` (the person: articles, raise a ticket with suggestions, my tickets), `pages/HelpTicket.jsx` (one ticket, both sides), `pages/Helpdesk.jsx` (the queue; HR: articles, categories, settings, committee, reports), `components/helpCommon.jsx`.
- **After the Chrome round:** search drops matches under 60% of the best score; `POST /help/articles/{id}/feedback`; HR opening an article is not a view; `LoadError` shows no "Try again" on a 403 or 404.

### 14 C: assets register, detailed plan (approved 2026-11-16 with the defaults; segno download approved)
What the company owns and who holds it: laptops, phones, tools, vehicles, uniforms and so on. Each one is handed over against an acknowledgement, comes back with a condition, and is charged at exit if it doesn't.

- **Data (one migration):**
  - `asset_categories`, editable, with defaults:
    - Laptop, Desktop, Phone, SIM card, Tablet, Tool / equipment, Vehicle, Uniform set, Access card, Other
    - each with an optional depreciation life in years (default 3) and a tag prefix (LAP-, PHN-, ...)
  - `assets`:
    - tag (unique, e.g. LAP-0042), category, name or model, serial number (unique per category, when given), site
    - purchase date and cost (company currency), supplier and invoice number
    - warranty end and AMC end dates
    - status: in stock / assigned / in repair / retired / lost
    - condition: new / good / fair / damaged
    - the current holder, and notes
  - `asset_movements`, the full history:
    - assigned (to whom, by whom, expected return date), acknowledged (by the person in the app, when), returned (condition, note, received by), sent to repair / back from repair (vendor, cost), retired (reason), reported lost (by whom, note), transferred to a site
- **Book value:** the cost less straight-line depreciation over the category's life, monthly, never below 0. It is shown on each asset and used for the exit charge (HR can edit the charge).
- **Flow:**
  - **Assign:** HR or the category's owner (IT for laptops, Admin for uniforms) assigns an in-stock asset to a person.
    - The person sees it in "My assets" and taps **"I have received it"**. Until then it shows as "waiting for acknowledgement", with a reminder after 2 days.
    - A WhatsApp or SMS message goes to them.
  - **Return:** with a condition and a note. Damaged goes to "in repair" or "retired"; anything else back to stock.
  - **Lost:** the person or HR reports it. HR decides whether to charge it, as a salary deduction or in the F&F.
  - **Bulk import** from Excel: a new "assets" kind in the existing importer, with a template and checks (tag and serial unique, dates, cost).
  - **QR labels:** a printable A4 PDF of labels (tag, name, serial, company). Scanning a label opens the asset page.
- **Links to what exists:**
  - **Onboarding:** the journey step "Laptop or desk" (issue_asset) offers the in-stock assets of that category and assigns the chosen one. The typed tag still works for assets not in the register.
  - **Exit clearance:**
    - The person's assets are listed on the exit page and in the IT and Stores clearance tasks.
    - Returning them there closes them.
    - One not returned by the last day becomes an F&F charge at its book value (HR can edit it), and the asset is marked lost.
  - **Employee page:** an "Assets" card, with the PPE register shown next to it.
- **Alerts** (a daily job; Inbox and email to the owners):
  - warranty or AMC ending within 30 days
  - assets still held by people who have left
  - acknowledgements outstanding for more than 2 days
- **Screens:**
  - **"Assets" for HR and the category owners:**
    - the register with search and filters (category, status, site, holder, warranty ending)
    - the asset page with its history, the actions, and its label
    - "Add" / "Import" / "Print labels", and a reports tab (count and book value by category, site and status; assets held per person)
  - **"My assets" for everyone (phone first):** what I hold, "I have received it", "Report lost / damaged".
- **Tests:**
  - Unit: book value, the movement rules (only in stock can be assigned, etc.), exit charges.
  - API: permissions (an owner only for their categories; the person only their own), the importer.
  - Playwright: HR assigns a laptop and the person acknowledges it on a phone; a return marked damaged goes to repair; at exit, an unreturned phone shows as an F&F charge.
  - Then the Chrome round.
- **Decisions (my default first):**
  1. **Labels:** QR codes, using the `segno` Python package (pure Python, about 50 KB, BSD licence; installed into the backend image, **needs your OK to download**). The alternative is Code 39 barcodes drawn by the PDF library already in use (no download, but less easy to scan with a phone).
  2. **Who manages assets:** HR for everything, plus each category's owners for their own category.
  3. **Depreciation:** straight-line, monthly, over 3 years by default (per category). An exit charge is the book value, and HR can lower or waive it with a reason.
  4. **Acknowledgement:** required. A reminder after 2 days, then it shows in HR's alerts. It doesn't block anything.
  5. **PPE:** stays in the shop-floor register (consumables with sizes), shown next to assets on the employee page. It is not merged.

### 14 C: as built (2026-11-16)
- **Data:** migration `d7f9b1c3e5a6` adds `asset_categories` (10 defaults with a tag prefix and life in years; SIM and access cards have life 0, so they aren't depreciated), `assets` (tag unique, serial unique per category) and `asset_movements`. `segno==1.6.1` was added to `requirements.txt`.
- **`services/assets.py`:**
  - `book_value`: straight-line over the category's life, whole months, never below 0.
  - The movements and when each is allowed:

    | Movement | Allowed when |
    |---|---|
    | assign | in stock only |
    | acknowledge | the holder only |
    | return | from assigned or lost; damaged or retired needs a note |
    | repair, repair_back | |
    | retire | needs a note |
    | lost | the holder or a manager; needs a note |
    | found | |
    | set_exit_charge | HR; below the book value needs a note; 0 waives it |

  - `settlement_items` / `settle_with_fnf`: at exit, an asset still held is charged at its book value (or HR's amount) in the F&F. Approving the F&F writes it off as lost.
  - `run_daily` (07:00 IST) uses `approval_reminders` kinds `asset_*`, so each alert goes out once:
    - warranty or AMC ending within 30 days
    - held by someone who left
    - not acknowledged after 2 days (to the person) and after 4 days (to the managers)
  - `labels_pdf`: A4 sheet, 3 × 8 labels; the QR code opens `PUBLIC_APP_URL/assets/{id}`.
  - Bulk import kind `assets`. The importer now finds the header row by the kind's key column (the employee code, or for assets the category). "Held by" records the asset as handed over and received.
- **Who manages:** HR manages everything; a category's owners manage that category.
- **Links:**
  - Journey `issue_asset` accepts `values.asset_id`, which assigns that asset to the joiner.
  - The exit view lists the person's assets (`assets`).
  - The F&F (`compliance._settlement`) adds the asset charges.
- **Tests:** `tests/test_assets.py` (7 unit), `tests/test_assets_api.py` (3, plus 1 HR-only), `e2e/assets.spec.js` (5) and the responsive checks.
- **Frontend:** `pages/MyAssets.jsx` (/my-assets), `pages/Assets.jsx` and `pages/AssetDetail.jsx` (**/asset-register**, /asset-register/:id), `components/assetCommon.jsx`; cards on the employee page and the exit pages; the journey step picks an in-stock asset.
- **Found in testing:** the page path `/assets` clashed with the built JavaScript folder (nginx `location /assets/`), so `/assets` redirected away and `/assets/12` gave 404. The pages moved to `/asset-register` (QR labels and notifications too). The API stays at `/api/assets`. Also added `GET /api/assets/people` and `/api/assets/sites` (for category owners who are not HR), currency in the report, assets on the exit view for the manager, and focus on a server error's field after the form re-enables (5 forms).

### 14 D: document vault and policy acknowledgements, detailed plan (approved 2026-11-16 with the defaults)
Each person's own papers in one place, checked by HR, with reminders before they expire. HR policies that people must read and acknowledge, version by version. This builds on what exists:
- the ID documents table (`employee_id_documents`: kind, number, issue and expiry dates; no file)
- the "expiring" report and its 30-day email
- the HR Policies module (text, no versions or acknowledgements)
- the pre-boarding files

- **Data (one migration):**
  - **`employee_id_documents` gains:**
    - the file (photo or PDF, ≤ 8 MB, checked by its content)
    - a `category`: ID / visa or permit / licence / certificate / medical fitness / other, with more kinds (driving licence, forklift or crane licence, degree certificate, trade certificate, medical fitness, police verification, ...)
    - `status` (pending / verified / rejected), the reason when rejected, who verified it and when
    - `source` (hr / employee / preboarding)
    - Existing rows become status verified, source hr.
  - **`hr_policies` gains:**
    - `version` (1, 2, ...), `require_ack`, an audience (everyone, or chosen companies, sites, departments), `published_at`, and an optional PDF
    - Publishing a change raises the version, and people must acknowledge again.
  - **New `policy_acks`:** policy, version, person, when, and the device (IP and app), one per person per version.
- **The person ("My documents", phone first):**
  - Their documents with the status; add one (kind, number, issue and expiry dates, take a photo or pick a PDF).
  - Replace an expired one. A new upload of the same kind and number replaces the file, and the old one is kept in the history.
  - The pre-boarding documents and HR's letters (the Documents module) appear here read-only, so everything is in one place.
- **HR:**
  - A "to verify" queue: verify, or reject with a reason (the person is told).
  - The expiring report (existing) now includes the person's own uploads.
  - Each person's documents on the employee page.
  - Who can see what:
    - the person: only their own
    - managers: none, unless HR shares one document with them (for example a driving licence for a transport supervisor)
    - every HR view or download is written to the audit log
- **Expiry reminders:**
  - 60 and 30 days before (as approved), and on the day it expires, to the person and to HR.
  - Each is sent once, by in-app notice and WhatsApp.
  - The Gulf matters most (visa, iqama, labour card). HR's daily email keeps its section.
- **Policy acknowledgements:**
  - HR publishes a policy (or a new version) to everyone or a group.
  - People see "Policies to read" on their dashboard and in the Inbox, open it (text or PDF), and tap **"I have read and accept this policy"**.
  - HR sees per policy who has acknowledged it (% done) and who hasn't, and can send a reminder to those who haven't (WhatsApp / in-app), at most once a day.
  - New joiners get the published policies from Day 1; people who leave drop out of the counts.
  - The AI assistant and helpdesk search keep using the latest version's text.
- **Tests:**
  - Unit: reminders (60/30/0, each once), who sees what, a new version needs a new acknowledgement, the audience rules.
  - API: permissions, the audit log on HR downloads.
  - Playwright: a worker uploads a driving licence on a phone and HR rejects it with a reason, then verifies a better photo; HR publishes a policy, the worker acknowledges it, and the % changes; a new version asks again.
  - Then the Chrome round.
- **Decisions (my default first):**
  1. **Extend, don't duplicate:** the ID documents table and HR Policies are extended (the existing screens keep working). No separate new vault.
  2. **Expiry reminders:** 60 and 30 days before and on the day, to the person and HR (60/30 approved earlier; "on the day" is new).
  3. **Managers see** no one's documents unless HR shares a specific document with them.
  4. **Policy acknowledgement:** a tap on "I have read and accept" with the time and device recorded (not an e-signature). A new version asks everyone in the audience again.
  5. **Files people upload themselves** start as "pending" and count for reports only after HR verifies them. The expiry reminders run for them anyway.

### 14 D: as built (2026-11-16)
- **Data:** migration `e9b1d3f5a7c8`.
  - `employee_id_documents` gains: status (existing rows become verified), reject_reason, verified_by and verified_at, source, the file fields, superseded, and shared_with.
  - It has 9 more kinds (national ID, driving, forklift and crane licences, degree, trade and training certificates, medical fitness, police verification), plus a category per kind (`ID_DOCUMENT_CATEGORY`).
  - `hr_policies` gains: version (0 means never published), require_ack, audience, published_at and published_by, a PDF, and last_reminded_at.
  - New table `policy_acks` (one per person per version).
- **`services/vault.py`:**
  - `add_mine`: the person's upload starts as pending. The same kind (and number) replaces the old one (superseded, kept as history). Passport, visa, residence ID, work permit, labour card and driving licence need an expiry date.
  - `verify` / `reject`: a rejection needs a reason, and the person is told in the app and on WhatsApp. Nobody checks their own documents.
  - `share`: managers only.
  - `can_see`: the person, HR, or a manager it was shared with. A view by HR or a manager is written to the audit log (`vault_document_viewed`).
  - `run_daily` (the 07:00 job): reminders 60 and 30 days before and on the day. Only the nearest step is sent for an old document, so there is no burst of three. Each goes to the person and to HR, once.
  - Policies:
    - `publish` raises the version, so the audience must accept again.
    - The audience is everyone, or chosen companies, sites or departments.
    - `acknowledge` records the time, IP and device.
    - `status` gives the % done and who is still pending.
    - `remind` can be sent at most once in 24 hours.
- **The existing `/org` ID-documents list:** hides replaced documents and now returns check, reject_reason, source and file. Its "status" (the expiry state) is unchanged.
- **Inbox:** kind `policy` (the person) and kind `document` (HR, with Verify and Reject actions).
- **Tests:** `tests/test_vault.py` (5 unit) and `tests/test_vault_api.py` (2, plus 1 HR-only).
- **Frontend:**
  - `pages/MyDocuments.jsx` (/my-documents: documents, policies, from HR, shared), `pages/PolicyRead.jsx` (/policies/:id: "I have read it" ticked, then accept), `pages/DocumentsCheck.jsx` (/documents/check: the queue and expiring), and `components/vaultCommon.jsx`.
  - Publishing and acknowledgements on `pages/HRPolicies.jsx`; check, attach, share and older versions in `components/IdDocuments.jsx`.
  - Inbox chips Policies and Documents (Verify / Reject from the Inbox), and dashboard cards (policies to read, documents expiring).
- **Gate (2026-11-16):**
  - Unit 503, integration 455, HR-only 42, Playwright 239/239 (after the fixes below), plus the Chrome round.
  - The locations window now hides inactive sites behind "Show inactive sites (N)". The test database had 1,217 of them, so adding a site was too slow for the test.
  - The AI test "uses tools on real data" now asks about one named person: with 70+ employees the model summarised them without names.

### 14 F: profile change requests, directory and org chart, detailed plan (for approval, 2026-11-16)
Employees ask to change sensitive details, and HR approves. A bank change is logged and the person is told at once, which protects against salary fraud. Plus a staff directory and an org chart.

**What exists:**
- Employees can today change their own **name and phone directly**, with no approval. The language and WhatsApp consent are also direct.
- Bank details live in `employee_statutory` (bank, account, IFSC / IBAN) and only HR edits them.
- There are no address or emergency-contact fields on the employee; pre-boarding collects them but they stay on the pre-boarding record.
- There is no directory or org chart page. The reporting lines exist (`reporting_manager_id`).

- **Data (one migration):**
  - `employees` gains:
    - `address` (JSON: line, city, state, PIN / postal code, country)
    - `emergency_contact` (JSON: name, relation, phone)
    - `directory_show_phone` (default off)
  - These are filled at hire from the pre-boarding record. Existing hired joiners are filled once by the migration.
  - New table `profile_change_requests`:
    - the person; the group (name, phone, address, emergency contact, bank)
    - the new values; the old values (bank: masked)
    - an optional proof file (photo or PDF)
    - status (pending / approved / rejected / cancelled), with a reason when rejected
    - who decided and when, and when it was raised
- **Flow:**
  - **"My profile" (phone first):** the person sees their details. Pressing "Ask to change" on a group opens a form with the new values and a proof (a cancelled cheque or passbook for bank, an ID or gazette for a name). It is sent to HR.
  - One request per group can be pending at a time, and the person can cancel it.
  - Language and WhatsApp consent stay direct. Name and phone move to requests.
  - **HR:** a "Profile changes" queue showing old next to new (bank masked except the last 4 digits) and the proof. Approve, or reject with a reason; both are also in the Inbox.
  - Approving applies the change to the record, with the full before and after in the audit log.
  - HR's own direct edits on the employee page still work, and are logged as today.
- **Bank change protection:**
  - When a bank change is approved, the person gets a WhatsApp / SMS and an in-app message: "Your salary account was changed to ••••1234 on <date>. If this wasn't you, tell HR now." If the phone was changed in the last 30 days, the message also goes to the old number.
  - Payroll's bank file and the payroll run flag "bank changed this month" for that person.
- **Directory** (`/directory`, everyone):
  - Search by name, designation, department or site. Each card shows name, designation, department, site, manager and work email.
  - The phone shows only if the person turned "Show my phone in the directory" on. HR sees everything.
  - People who have left are not shown.
- **Org chart** (`/org-chart`, everyone):
  - A tree of the reporting lines. It starts at "me" with my manager above and my team below, and can go up to the top.
  - It is searchable, each node shows the number of people under it, and a phone view collapses it to one level at a time.
  - No face photos (they are biometric data); initials are shown instead.
- **Tests (as you asked):** only unit tests (the rules: one pending per group, proof needed, apply on approve, bank masking, the alert, directory privacy) and a smoke test (the pages open; a request goes from raising to approval through the API). No full gate and no Chrome round.
- **Decisions (my default first):**
  1. **Needs HR's approval:** name, phone, address, emergency contact, bank. Direct: language and WhatsApp consent.
  2. **Proof:** required for bank (cancelled cheque or passbook) and name (ID or gazette); optional for the rest.
  3. **Bank alert:** to the person (and to the old phone if it changed in the last 30 days). The payroll run flags "bank changed this month".
  4. **Directory phone:** hidden unless the person turns it on; HR always sees it.
  5. **Org chart:** visible to everyone, with names, designations and initials (no photos).

### 14 F: as built (2026-11-16)
- **Migration `f1a3c5e7b9d2`** (after `e9b1d3f5a7c8`):
  - `employees.address`, `emergency_contact` (JSON) and `directory_show_phone` (off by default).
  - `employee_statutory.bank_changed_at`; new table `profile_change_requests`.
  - Backfills address and emergency contact once from the pre-boarding of people already hired. `hiring.hire` copies them for new joiners.
- **`services/profile_changes.py`:**
  - Checks per group:
    - name: proof needed
    - phone: E.164, not the current number
    - address: line and city; a 6-digit PIN in India
    - emergency: name, relation, phone, and not the person's own number
    - bank: proof needed; India needs the account typed twice plus an IFSC, the Gulf needs the IBAN typed twice
  - Rules: one pending request per group; the person can cancel; HR approves or rejects (a reason is required). HR cannot decide their own request.
  - Approving applies the change and audits the before and after, with the bank account masked to its last 4 digits.
  - A bank change sets `bank_changed_at`, notifies the person in the app, and sends a WhatsApp message to the current phone and to any phone changed in the last 30 days (only if the person opted in).
  - An approved phone change messages the old number.
  - The person sees their own new account masked.
- **Endpoints (`routers/profile.py`):**
  - `/profile/me`, `/profile/me/settings`
  - `/profile/requests` (create, cancel, HR queue, approve, reject, proof)
  - `/directory`: active people; the phone only if the person shares it, to themselves, or to HR; searchable by site
  - `/org-chart`: a flat list; the screen builds the tree
- **Other places:**
  - A self-edit of name or phone through `PUT /employees/{id}` now returns 422 "use My profile → Ask to change".
  - Payroll warns "Bank account changed on …".
  - The NEFT file gains a last column, "Bank changed this month".
  - The Inbox gains kind `profile_change` (approve, or reject with a reason).
- **Frontend:**
  - Pages: `MyProfile.jsx` (/my-profile), `ProfileChanges.jsx` (/profile-changes, HR), `Directory.jsx` (/directory), `OrgChart.jsx` (/org-chart: opens at "me", search, "Show me", team counts); shared helpers in `components/profileCommon.jsx`.
  - Sidebar "People" entries, with nav labels in en, hi and ar, and the Inbox chip "Profiles".
  - Also fixed: the 14D sidebar and Layout entries that were there twice.
- **Tests (unit and smoke only, as agreed):**
  - `tests/test_profile_changes.py`: 7 tests; the unit suite is now 510.
  - `e2e/profile.spec.js` (4 tests) and `smoke.spec.js` (4): all 8 pass on the test stack. The migration goes down and back up cleanly.

---

## 14. Phase 15: talent, plan (for approval, 2026-11-16)
Learning, performance reviews, OKRs and feedback, then job changes and pay revisions. It is built in four parts, like Phase 14: each part gets a short detailed plan and your OK before it is built. Testing is unit tests and a smoke test only (the 2026-11-16 rule).

**What exists:**
- Goals and KPIs: target, progress, weight and due date (`goals`).
- AI-written reviews (`/reviews/generate`): written from attendance and pay, but not saved and not part of any cycle.
- Probation and internship reviews (Phases 11 and 12).
- The skills matrix (`skills`, `employee_skills`, with certificate expiry) and PPE and safety incidents on the shop floor.
- Pay: `monthly_salary`, or a daily or hourly `pay_rate`; allowances with effective dates. There is no salary or job history and no promotions, and Phase 13 built only the exit side.

### The four parts (in this order)
| Part | What | Why here |
|---|---|---|
| **15 A. Learning (LMS)** | Courses, quizzes, classroom sessions, assignment rules, the safety induction before the first shift, certificates that update the skills matrix | Factories need this for compliance; every new joiner needs it |
| **15 B. Review cycles** | Cycles (self, manager, optional peer / 360), a rating scale, calibration with a 9-box, the final rating, PIPs | It uses the goals that exist |
| **15 C. OKRs and continuous feedback** | Objectives with key results, aligned up to the company's; check-ins; 1:1 notes; feedback and praise | It feeds the next review cycle |
| **15 D. Job changes and pay revisions** | Effective-dated job and salary history; promotions and transfers with approval and a letter; pay bands; a revision cycle with a budget and a merit matrix from 15 B's ratings; payroll uses the new pay from its date | Needs 15 B's ratings |

### 15 A. Learning: detailed plan
**Data (one migration):**
- `courses`:
  - Basics: title, description, language(s), category (safety / compliance / skill / induction / other), estimated minutes, active.
  - Pass rule: a pass mark (%) and the number of attempts allowed.
  - Validity: how many months a completion stays valid (e.g. 12 for forklift, empty for "never expires").
  - Skill link: optional `skill_id` and `skill_level`. Passing it sets the skill in the matrix, with `certified_until` from the validity.
- `course_items`, in order:
  - Content: a PDF, images, a video (an upload up to 25 MB, or a link such as YouTube), or text.
  - Quiz questions: single or multiple choice, with the right answers kept on the server.
- `course_rules`: who must take a course automatically.
  - Targets: everyone, or by entity / site / department / designation / worker type (staff, worker, contractor, intern).
  - Who and when: new joiners only or everyone; due within N days of joining or of the rule's start.
  - Repeats when the completion expires.
- `course_assignments`:
  - Who, the course, and the due date.
  - Where it came from: a rule, HR, or a manager.
  - Status: assigned, in progress, passed, failed, or expired.
  - Score, attempts, when completed, and the certificate number.
- `training_sessions`: classroom training for workers without phones.
  - The course, the trainer, the site, and the date and time.
  - Who attended. The trainer marks it, and a pass with an optional score is recorded for everyone present.

**Flow:**
- **The learner (phone first; "My learning"):**
  - Courses due, with the date and overdue first.
  - Open a course, go through the items in order, and take the quiz. The score shows at once, with the correct answers after the last attempt.
  - Passing gives a PDF certificate (name, course, date, valid until, certificate number, and a QR code to check it).
  - Hindi and Arabic content shows where the course has it.
- **Safety induction before the first shift:**
  - A course marked "required before work".
  - If a new joiner punches in without it, the punch is **recorded but flagged**, and the supervisor and HR are told. The person sees "Finish your safety induction" on Punch and on the dashboard.
  - Whether to block the punch instead is decision 2 below.
- **HR (Learning admin):**
  - Courses: create and edit them, with a content editor and a quiz builder.
  - Rules, and assigning a course to people or a team.
  - Sessions: schedule them, mark attendance, and the attendance sheet as a PDF.
  - A compliance report: by course and by site, percent done, overdue and expiring, plus an Excel export.
- **Managers:** see their team's status and can assign a course.
- **Reminders** (the daily job, de-duplicated): 3 days before the due date, on the day, then weekly while overdue; 30 days before a certificate expires (re-assigned automatically). Sent in the app and on WhatsApp if the person opted in. They also appear in the Inbox as "Courses due".
- **Joiners:** onboarding journeys (Phase 11 A) can include "Assign course"; rules also assign courses on the joining day.
- **AI (optional, the Ollama server):** HR pastes a policy or SOP text and gets draft quiz questions to edit before saving.

**Pages:**
- `/learning`: everyone's own courses.
- `/learning/:id`: the course player.
- `/learning/admin`: HR's courses, rules, sessions and report. The URL starts with `/learning`, not `/assets`.
- Plus the team view inside `/learning` for managers, an Inbox chip, a dashboard card, and the Punch nudge.

**Tests:** unit tests (rules assign the right people, due dates, quiz scoring and attempts, a pass sets the skill and its expiry, re-assignment on expiry, reminders once, the induction flag on a punch, certificate check by number) and a smoke test (the pages open; HR makes a course with a quiz, a worker passes it on a phone, and the certificate downloads).

### Decisions (my default first)
1. **Order:** 15 A Learning → 15 B Reviews → 15 C OKRs and feedback → 15 D Job changes and pay. *(Or: reviews first.)*
2. **Safety induction not done at the first punch:** **record the punch, flag it, and tell the supervisor and HR**. *(Or: block the punch until it is done; this risks unpaid days when the training is late.)*
3. **Video:** **an upload up to 25 MB (today's limit) or a link** (YouTube / Drive). *(Or: raise the upload limit for longer videos.)*
4. **Quiz:** **pass mark 70%, 3 attempts**, set per course. After the last attempt a manager or HR can allow one more.
5. **Certificates:** **a PDF with a QR code to check it**, and a pass with a linked skill updates the skills matrix automatically.
6. **Classroom sessions:** **the trainer marks attendance and that counts as passed** (with an optional score). *(Or: attendance only, and the worker still takes the quiz.)*

**Update (2026-11-16): Learning (LMS) is dropped from the roadmap: the client has no need for employee training courses.** 15 A is not built; next is 15 B, then 15 C and 15 D.

### 15 B. Review cycles: detailed plan (for approval, 2026-11-16)
**Data (one migration):**
- `review_templates`:
  - The rating scale: 5 points by default, with labels (1 Needs improvement … 5 Outstanding).
  - Competencies, each with a description. A shop-floor set is ready-made: attendance, skill, safety, quality, teamwork. A staff set is ready-made too.
  - Text questions.
  - Weights: goals % against competencies % (default 60 / 40; workers 0 / 100).
  - Whether there is a self review and peer feedback.
- `review_cycles`:
  - Name, the period reviewed, and the template.
  - Who is in it: by entity / site / department / worker type; joined before a cut-off date; people on probation or serving notice left out.
  - Due dates: self review, peer feedback, manager review, calibration, release.
  - Status: draft → open → calibration → released → closed.
- `review_forms`: one per person per cycle.
  - Answers: the self answers, and the manager's ratings and comments.
  - Ratings: the goals score (from `goals`, weighted), the manager's proposed rating, potential (low / medium / high, for the 9-box), the calibrated rating and the final rating.
  - Progress: the status, and the person's acknowledgement and comment.
- `peer_requests`: the peer nominated, approved by the manager, then a rating and comments.
- `calibration_changes`: from → to, why, who and when.
- `pips`:
  - The person, the reason, and the goals to reach.
  - The support given, check-ins (every 2 weeks), and the length (30 / 60 / 90 days).
  - Status and outcome: successful, extended, or not successful.

**Flow:**
- **HR launches a cycle.** Forms are made for everyone in it, and people are told in the app and on WhatsApp (if they opted in).
- **Self review (phone first):**
  - The person rates their own goals and competencies and answers the questions.
  - A data panel shows the facts for the period: attendance (late, absent, overtime), goal progress, production against target (if on the shop floor), safety incidents and skills.
- **Peer feedback (if the template has it):**
  - The person nominates up to 5 peers, and the manager approves them.
  - Peers answer from their Inbox.
  - The person sees the answers grouped and without names, only once 3 or more have answered.
- **Manager review:**
  - The manager sees the self review, the peer feedback and the same data panel, then rates, writes comments, and sets a potential.
  - **AI draft:** a button writes a first draft of the comment from the data, using the Ollama server and today's review prompt. The manager edits it before saving.
  - The overall score is calculated from the weights, and the manager proposes a rating.
- **Calibration (HR and department heads):**
  - A 9-box grid (rating against potential) and the distribution of ratings by department. A guideline such as 10 / 20 / 40 / 20 / 10 gives a warning but forces nothing.
  - Moving someone needs a reason, and every change is in the audit log.
- **Release:**
  - HR releases the cycle, and each person sees their final rating and the manager's comments.
  - They acknowledge it with an optional comment. "I disagree" opens a helpdesk ticket to HR (Phase 14 B).
- **Reminders and the Inbox:**
  - Items: self review due, peer requests, manager reviews due, calibration, acknowledgement.
  - Reminders go out 3 days before, on the day, and weekly after.
  - Overdue manager reviews go to the manager's manager (de-duplicated as today).
- **PIP:**
  - Started by the manager (suggested for a rating of 1–2), with HR's approval.
  - It has goals, support and check-ins in the Inbox, and an optional PIP letter from the document templates.
  - The outcome is set by the manager and approved by HR. "Not successful" offers to **open an exit case** (Phase 13); nothing is ended automatically.
- **Reports:**
  - Completion by department and step, the rating distribution and the 9-box, as an Excel export.
  - The person's past ratings show on their employee page.
- **Today's "Performance Reviews" page (AI write-up):** it becomes the AI draft inside the manager's form. The old page stays as a link to the cycles.

**Who sees what:**
- **The person:** their own form, and their final rating only after release.
- **The manager:** their direct reports. The manager's manager can read those forms.
- **HR:** everyone in their scope (as today).
- **Peers:** only what they wrote.

**Pages:**
- `/performance`:
  - for everyone: my reviews, and peer requests to answer
  - for managers: my team's reviews
  - for HR: cycles
- `/performance/cycles/:id`: HR's setup, progress and calibration.
- `/performance/forms/:id`: the form (self, peer or manager view).
- `/performance/pips/:id`.
- An Inbox chip and a dashboard card.

**Tests:**
- **Unit:**
  - who gets a form
  - the weighted score
  - peer anonymity (fewer than 3 shows nothing)
  - the manager seeing only their team
  - calibration needs a reason and is audited
  - a rating hidden until release
  - acknowledging, and "disagree" opening a ticket
  - reminders and escalation once each
  - the PIP flow and its exit hand-off
- **Smoke:** the pages open; HR launches a small cycle; a worker does a self review on a phone, the manager reviews, HR calibrates and releases, and the worker sees the rating.

**Decisions (my default first):**
1. **Rating scale:** **5 points** (Needs improvement / Below expectations / Meets / Exceeds / Outstanding), with labels editable per template.
2. **Self review:** **on for everyone**, with a simpler competency-only form for shop-floor workers. HR can turn it off per cycle.
3. **Peer feedback:** **optional per template**; anonymous to the person, shown only when 3 or more have answered. The manager sees the names.
4. **Distribution guideline in calibration:** **a warning only**, never forced.
5. **Release:** **people see their final rating and the manager's comments**. Peer comments are shown only as an anonymous summary.
6. **PIP:** **manager starts, HR approves**. "Not successful" only *offers* to open an exit case.

**Update (2026-11-16): the user said "start 15B, 15C, 15D in parallel".** 15 B is built to the plan above. 15 C and 15 D are built to the defaults below; they had no separate approval round, at the user's request.

### 15 C. OKRs and feedback: defaults as built
- **Objectives:**
  - Each objective has a level (company / department / team / personal), an owner and a quarter, and can be aligned to one above it.
  - **Key results are rows in `goals`**, linked through the new `goals.objective_id`. Review cycles therefore count them, and progress is the weighted average of the key results.
- **Weekly check-ins:** the progress of each key result, plus a confidence (on track / at risk / off track) and a note. People get a reminder when a week passes without one.
- **Who sees objectives:** company and department ones are open to everyone. Team and personal ones are seen by the owner, their manager chain and HR.
- **1:1s:**
  - A manager and a direct report, on a set schedule (weekly / fortnightly / monthly).
  - A shared agenda and action items.
  - **Private notes that only the manager sees.**
- **Feedback:**
  - Praise is **public in a feed** by default, and the sender can make it private. It can be tagged with a company value.
  - Suggestions are private, seen by the person, their manager and HR.
  - People can ask someone for feedback; the request lands in that person's Inbox.

### 15 D. Job changes and pay: defaults as built
- **Job changes:** promotion, transfer, role, pay, grade or manager, each from an effective date.
  - A manager or HR proposes, and HR approves; nobody approves their own.
  - A future date is applied on the day; today or a past date is applied on approval.
  - HR's direct edits on the employee page are recorded in the history too.
  - A promotion or pay letter is created and published to the person.
- **Payroll:**
  - In the month of a change, pay is split by calendar days.
  - A past effective date in a month whose payroll is already final → **arrears in the next payroll**, inside gross (taxable; PF / ESI as usual), paid once.
- **Pay grades** with min / mid / max per entity, and the compa-ratio. Being outside the band is a **warning only**.
- **Pay revision cycles:**
  - A budget (an amount or a % of pay), and a merit matrix (rating × position in the band, default 0 / 2 / 6 / 10 / 14% below the mid-point and 0 / 1 / 4 / 8 / 12% at or above it).
  - Ratings come from a released 15 B cycle.
  - Managers propose and HR approves. Each approved line becomes a job change, with an optional one-time bonus paid in a chosen payroll month.

### 15 B, C, D: as built (2026-11-16; built in parallel)
- **Migrations:** `a2b4c6d8e0f1` (reviews) → `b4c6d8e0f2a3` (OKRs, adds `goals.objective_id`) → `c6d8e0f2a4b5` (job changes and pay; adds `employees.grade_id`, `payroll_records.arrears` and `arrears_items`). This is the single head. On PostgreSQL the chain goes up, back down to 14 F and up again cleanly.
- **15 B, reviews:**
  - Code: `models/performance.py`, `services/performance.py`, `routers/performance.py` (`/performance`).
  - Pages: Performance, ReviewCycle (with the 9-box), ReviewForm and PipPage; the PastRatings card on the employee page and a PerformanceCard on the dashboard.
  - The data panel also shows 15 C's praise and suggestions.
  - Inbox kinds `review` and `pip`.
  - The old `/reviews` menu entry is now "AI review write-up".
- **15 C, OKRs:**
  - Code: `models/okr.py`, `services/okr.py`, `routers/okr.py` (`/okrs`, `/feedback`, `/one-on-ones`).
  - Pages: Okrs, OkrDetail, Feedback, OneOnOnes and OneOnOne.
  - Company values default to Safety first / Quality / Teamwork / Ownership / Respect; HR edits them.
  - Inbox kinds `okr_checkin`, `feedback_request` and `one_on_one`.
- **15 D, job changes and pay:**
  - Code: `models/job.py`, `services/job_changes.py`, `services/pay_revision.py`, `routers/job_changes.py`.
  - Pages: JobChanges, PayGrades, PayRevisions and PayRevision; the JobHistory card on the employee page.
  - Payroll pays each day at the pay in force that day; arrears are paid in the next payroll; a revision bonus is paid in its chosen month.
  - HR's direct edits are recorded in the job history.
  - A new letter template, `salary_revision_letter`.
  - Arrears are now on the payslip PDF and in the screens (en / hi / ar).
  - Fixed by the lead: a month reopened after its arrears were paid keeps the old pay, so the rise is never paid twice (tested).
- **Tests:**
  - Unit: 564 pass.
  - Smoke and e2e on the test stack: 23 pass, covering `smoke`, `profile`, `performance` (a cycle from launch to release, with the self review on a phone), `okr` and `jobpay`.
  - A page crawl for HR and a worker found no page errors.

**2026-11-16: the user's manual testing of 15 B / C / D was OK; 5185 runs Phase 15.**

---

## 15. Phase 16: engagement, plan (for approval, 2026-11-16)
Surveys and eNPS, a company feed with announcements, celebrations (birthdays, work anniversaries, new joiners) and awards. It is built in two parts that can be built in parallel. Testing is unit tests and a smoke test only.

**What exists:**
- HR announcements go out as notifications (`POST /notifications`, `broadcast`): there is no feed, no read count and no WhatsApp.
- Praise exists (15 C) and shows in its own feed on the Feedback page.
- Pre-boarding collects the date of birth, but **the employee record has no date of birth**.
- The exit interview (Phase 13) is the only survey-like thing today.

### 16 A. Surveys and eNPS
**Data:**
- `surveys`:
  - Title, kind (pulse / eNPS / engagement / custom) and languages (en / hi / ar text per question).
  - The audience: entity / site / department / worker type.
  - Timing: opens and closes; it can repeat monthly or quarterly.
  - `anonymous` (on by default), and a status: draft → open → closed.
- `survey_questions`: the type (rating 1–5, eNPS 0–10, single or multiple choice, text), whether it is required, and the order.
- `survey_invites`: who was asked and whether they answered, so reminders go only to those who haven't. In an anonymous survey this is **not linked to the answers**.
- `survey_responses` and `survey_answers`: for an anonymous survey, only the person's department, site and worker type are kept, never who they are.

**Flow:**
- HR builds a survey from a ready-made template (a 5-question pulse, eNPS, a 20-question engagement survey) or from scratch, then opens it.
- **People answer on the phone** from the Inbox or a dashboard card, in their language. Workers who opted in get a WhatsApp link.
- Reminders go out after 3 days and the day before it closes, only to those who haven't answered.
- **Results:**
  - The response rate and each question's spread.
  - The eNPS: % of 9–10 minus % of 0–6, with its trend across repeats.
  - Each question by department, site and worker type. **A group with fewer than 5 answers is hidden** (shown as "fewer than 5").
  - Text comments are listed unnamed. An **AI summary** (the Ollama server) gives themes and an overall tone, and HR edits it before sharing.
  - An Excel export, which follows the same rule of at least 5.
- HR can share a short results post to the feed (16 B).

**Pages:**
- `/surveys`: my surveys to answer.
- `/surveys/:id`: answer one.
- `/surveys/admin`: HR builds and manages surveys.
- `/surveys/admin/:id`: the results.

### 16 B. Feed, announcements, celebrations and awards
**Data:**
- New employee columns:
  - `date_of_birth`: filled once from pre-boarding, like 14 F, and editable by HR.
  - `show_birthday` (on by default) and `show_work_anniversary` (on by default).
- `feed_posts`: the kind (announcement / praise / birthday / anniversary / welcome / award / survey result), the author, text, an optional image, the audience (everyone, or entity / site / department), pinned or not, and hidden by HR or not.
- `feed_reactions`: 👍 👏 ❤️ 🎉, one each per person.
- `feed_comments`.
- `post_reads`, for an announcement's read count.
- `awards`:
  - The award name (e.g. "Employee of the month", per site) and the period.
  - Nominations: by a manager, with a reason.
  - The winner, chosen by HR.

**Flow:**
- **The feed** (`/feed`, also a card on the dashboard): the posts for my site and department, newest first, with pinned posts at the top. People react and comment.
  - Anyone can report a comment, and HR can hide a post or a comment (audited).
- **Announcements:**
  - HR writes one in the feed: who should see it, an optional image, pinned or not, and an optional "also send on WhatsApp" to those who opted in.
  - HR sees the read count: "320 of 410 have read it".
  - The existing notification form becomes this. Plain notifications keep working.
- **Praise:** 15 C's public praise appears in the feed too, as one stream.
- **Celebrations** (the daily job):
  - Birthdays (day and month only, **never the year**) and work anniversaries ("5 years at the company") are posted for that person's site and department.
  - Managers get a reminder the day before.
  - A new joiner's welcome post appears on their first day, with their job, department and site.
  - Anyone who turns these off in My profile is left out.
- **Awards:**
  - HR sets up an award and its period, and managers nominate with a reason.
  - HR picks the winner, which is posted to the feed, and a certificate PDF goes to the person's documents.

**Pages:** `/feed`, `/awards` (managers nominate; HR manages), switches in My profile, and a "Date of birth" field on the employee page (HR).

### Decisions (my default first)
1. **Surveys anonymous by default**, with results hidden for any group of **fewer than 5 answers**. HR can make a survey named (e.g. a training feedback form); it then says so at the top.
2. **Birthdays:** **day and month only** in the feed; anyone can switch it off in My profile. Date of birth from pre-boarding (backfilled), and HR can edit it.
3. **Reactions and comments:** **on**. Anyone can report a comment, and HR can hide posts and comments.
4. **WhatsApp:** **survey links and announcements only when HR ticks it**, and only to people who opted in. Birthday wishes stay in the app.
5. **Awards:** **"Employee of the month" per site**, nominated by managers and chosen by HR, with a certificate PDF. Points or a rewards catalogue are not included.
6. **Build:** **16 A and 16 B in parallel**, like Phase 15.

### 16 A and 16 B: as built (2026-11-16; built in parallel)
- **Migrations:** `d8e0f2a4b6c7` (surveys) → `e0f2a4b6c8d9` (feed and celebrations; adds `employees.date_of_birth`, `show_birthday` and `show_work_anniversary`, with the date of birth filled once from pre-boarding). This is the single head. On PostgreSQL the chain goes up, back down to 15 D and up again cleanly.
- **16 A, surveys:**
  - Code: `models/survey.py`, `services/surveys.py`, `routers/surveys.py`.
  - Pages: Surveys (`/surveys`), SurveyAnswer (`/surveys/:id`), SurveysAdmin (`/surveys/admin`) and SurveyResults (`/surveys/admin/:id`); SurveyCard on the dashboard.
  - **How anonymity works:**
    - Anonymous answers keep no employee id and no time. Response ids are random.
    - The invite rows hold only the "answered" flag.
    - Fewer than 5 answers are hidden everywhere: per group, in comments, in Excel, in the AI summary and in feed posts. Also, if the hidden groups add up to fewer than 5, the next smallest group is hidden too, so a hidden one can't be worked out by subtraction.
    - Scoped HR see only answers from their own entities.
  - A repeating survey makes a new round each time (`series_id` / `round_no`).
  - Inbox kind `survey`.
- **16 B, feed:**
  - Code: `models/feed.py`, `services/feed.py`, `routers/feed.py` (`/feed`, `/awards`).
  - Pages: Feed and Awards; FeedCard on the dashboard; CelebrationSettings in My profile; a date-of-birth field in HR's employee edit form.
  - Praise from 15 C is merged into the feed and is read-only there.
  - Images are fetched with the sign-in.
  - Celebrations use each site's local date and are posted once.
  - The award certificate is a document (`award_certificate`).
  - Reports → Broadcast links to the feed composer.
  - Inbox kinds `feed_report` (Hide / Keep) and `award_nomination`.
- **Also fixed by the lead:**
  - The Sidebar no longer lights `/surveys` on `/surveys/admin` (the `end` flag on parent paths).
  - The Reports tab bar scrolled the page sideways on a phone; its tabs now scroll inside the bar instead.
- **Tests:**
  - Unit: 606 pass.
  - E2E on the test stack: `smoke`, `surveys`, `feed`, `profile` and `performance` all pass (29). The feed spec's read-count pattern was loosened (the text has a leading space).
  - A page crawl at 390 px found no errors and no sideways scroll.

**2026-11-16: the user's manual testing of Phase 16 was OK; 5185 runs Phase 16.**

---

## 16. Phase 17: enterprise security and admin, plan (for approval, 2026-11-16)
What enterprise buyers check before signing: strong sign-in, their own SSO, automatic user provisioning, who sees which fields, privacy law (India's DPDP Act 2023, GDPR-style rules in the Gulf), their own reports, and accessibility. It is built in five parts: A–D in parallel, then E. Testing is unit tests and a smoke test only.

**What exists:**
- Email + password sign-in with JWT tokens and refresh tokens (`routers/auth.py`), and sign-in through WorkflowHub (`platform_sso`).
- Rate limiting (slowapi) and an audit log.
- Roles HR / manager / employee, with the permissions in code (`core/permissions.py`).
- HR scope by entity (Phase 8) and API keys (Phase 10).
- Reports: a fixed set and a scheduled timesheet email; there is no builder.
- Not there yet: MFA, OIDC or SAML, SCIM, field-level security, retention rules, consent records.

### 17 A. Sign-in security
- **MFA with an authenticator app** (TOTP, RFC 6238, written with the standard library; the QR code uses the installed `segno`):
  - Set up by scanning a QR code; 10 single-use recovery codes are given.
  - At sign-in, the code is asked after the password.
  - "Remember this device for 30 days" (a signed cookie).
  - HR can reset a person's MFA (audited).
- **MFA policy:** required for HR and payroll roles; optional for everyone else. Workers without a smartphone are never forced.
- **Password policy:**
  - Length at least 10, and not one of the commonly leaked passwords (a small built-in list).
  - **Lock for 15 minutes after 5 failed tries** (the person and HR are told).
  - An optional expiry, off by default.
- **Sessions:** "Where you're signed in": device, browser, IP, last active. Sign out of one session or all of them. HR can sign someone out everywhere.
- **Sign-in history:** the person sees their last 20 sign-ins, and an unusual one (a new country or device) sends an alert.

### 17 B. SSO and SCIM
- **OIDC SSO** with Microsoft Entra ID (Azure AD), Google Workspace, Okta or any OIDC provider. It uses `httpx` + `python-jose`, already installed.
  - HR enters the issuer, client id and secret (stored encrypted with `secretbox`).
  - People are matched by work email.
  - Options: "SSO only for these email domains", or "password sign-in off for SSO users". Break-glass: the first HR account can always use password + MFA.
  - WorkflowHub sign-in keeps working.
- **SCIM 2.0** (`/scim/v2/Users`) so Entra / Okta create, update and deactivate employees automatically:
  - It uses a SCIM token (an API key with the scope `scim`).
  - Deactivation via SCIM **does not start an exit case**: it blocks sign-in and tells HR.
  - Mapped attributes: name, email, phone, job title, department, manager and employee number.
- **SAML 2.0:** **not in this part**. It needs a new XML-signing library (a download). It is added only if a client requires it; most can use OIDC.

### 17 C. Privacy, consent, retention and field-level security
- **Roles and field-level security:**
  - New roles:
    - **HR assistant:** everything HR does except pay, bank and tax.
    - **Payroll officer:** pay, bank, tax, payroll; no reviews or helpdesk.
    - **Auditor:** reads everything and the audit log; changes nothing; exports are logged.
  - **Sensitive fields** (salary and pay rate, bank account, ID numbers, date of birth, home address, personal phone): masked (`••••1234`) for any role without the right. One rule is applied everywhere: the employee API, the Excel exports and the report builder.
  - Managers already don't see their team's pay, and stay that way.
- **Consent (DPDP Act):**
  - At first sign-in, and again when the notice changes, a short notice in the person's language lists what is collected and why (employment, attendance by face or location, WhatsApp).
  - "I agree" is recorded with the date and the notice version.
  - A person who withdraws optional consent (WhatsApp, the directory phone) is handled as today. Withdrawing face or location for attendance means HR must offer another way to punch (PIN or kiosk): HR is told.
- **My data:** anyone can download "everything you hold about me" (a ZIP: JSON plus their documents). Corrections go through the 14 F "Ask to change" flow.
- **Retention rules** (the daily job; each is a setting HR can change; deleting is audited):
  - Rejected candidates: deleted after 12 months.
  - Unmatched face snapshots from cameras: deleted after 30 days.
  - Selfie punch photos: kept 90 days.
  - People who left:
    - **after 3 years**, the personal data is anonymised: name kept as initials, phone, address and documents removed;
    - **pay, PF / ESI and tax records are kept 8 years**, for statutory needs;
    - the audit log is kept 7 years.
  - A "what will be removed next month" preview lets HR place a **legal hold** on someone.
- **Breach log:** HR records an incident, the people affected and when they were told (the DPDP Act needs this).

### 17 D. Report builder
- **Datasets:** employees, daily attendance, leave, payroll, expenses, assets, reviews, helpdesk tickets.
- **Building a report:** pick fields, filters (date range, site, department, etc.), group-by with count / sum / average, and sort, with a live preview (first 50 rows).
- **What it respects:** HR scope (entity) and field-level security, so a masked field stays masked.
- **Saving and sharing:** save a report, then share it with named people or roles. Schedule it by email (daily / weekly / monthly) using today's SMTP report sender.
- **Export:** Excel or CSV. Every run is logged.

### 17 E. Accessibility (WCAG 2.1 AA), after A–D
- An automatic check of every page with **axe-core** inside the Playwright tests. **This needs the npm package `@axe-core/playwright`: a download, so I ask first.**
- Every "serious" and "critical" issue is fixed: labels, contrast, focus order, ARIA, keyboard traps.
- A keyboard-only walk through the main flows: punch, leave, payslip, expense, survey.
- A short accessibility statement page.

### Decisions (my default first)
1. **MFA:** authenticator app + recovery codes; **required for HR and payroll roles, optional for others**. *(Or: also WhatsApp / SMS codes; costs money and is weaker.)*
2. **Lockout:** **5 failed tries → 15 minutes**.
3. **SSO:** **OIDC now** (Entra, Google, Okta); **SAML only when a client needs it**.
4. **SCIM deactivation:** **blocks sign-in and tells HR**; it never starts an exit case by itself.
5. **New roles:** **HR assistant, Payroll officer, Auditor**, with the sensitive fields masked for anyone without the right.
6. **Retention:** **anonymise people who left after 3 years; keep pay and statutory records 8 years; face snapshots 30 days; selfie photos 90 days; rejected candidates 12 months**. HR can change each value, and a legal hold can stop it for one person.
7. **Accessibility (17 E):** **download `@axe-core/playwright`** (dev-only, used by the tests) after your OK.
8. **Build:** **17 A, B, C and D in parallel**, then 17 E.

### 17 A–E: as built (2026-11-17; A–D built in parallel)
- **Migrations:** `f2a4b6c8d0e1` (sign-in security) → `a4b6c8d0e2f3` (SSO / SCIM) → `b6c8d0e2f4a5` (privacy, `employees.hr_role`) → `c8d0e2f4a6b7` (report builder) → `d0e2f4a6b8c1` (lead's fix: `employees.address` / `emergency_contact` JSON → JSONB on PostgreSQL). On PostgreSQL the chain goes up, down and up cleanly.
- **17 A, sign-in security:**
  - TOTP (RFC 6238, standard library) + 10 recovery codes; "remember this device 30 days".
  - **MFA required for HR** after a **7-day grace period** (an HR banner shows during it). The demo accounts are never forced.
  - **Lockout:** 5 wrong passwords lock the account for 15 minutes (423).
  - **Passwords:** at least 10 characters and not a common one (new passwords only).
  - **Sessions:** a list, sign out of one or all; HR can sign someone out everywhere or reset their MFA.
  - **Sign-in history**, with an alert for a new device or country.
  - The access token now carries `sid`, so a revoked session or a SCIM block ends the access token too, at once.
- **17 B, SSO and SCIM:**
  - OIDC with PKCE, discovery and JWKS cached, ID token fully verified. The person is matched by email and the domains can be limited.
  - Break-glass: the first HR account keeps password sign-in.
  - SCIM 2.0 at `/api/scim/v2` using an API key with the `scim` scope. Deactivation blocks sign-in and tells HR (no exit case).
  - An SSO sign-in trusts the identity provider's MFA. SAML is deferred.
- **17 C, privacy and roles:**
  - HR sub-roles in `hr_role`: full / assistant / payroll / auditor; the role stays "admin".
  - Restrictions:
    - an **assistant** gets no pay, bank or tax endpoints;
    - a **payroll** officer gets no reviews or helpdesk;
    - an **auditor** is read-only, except their own sign-in and profile and report-builder runs, and their exports are logged.
  - `services/field_security.py` (`can_see` / `mask` / `apply`) masks fields in the employee API, the statutory details and the report builder.
  - **Consent notice:** the gate appears only after HR publishes a notice. The notice comes in en / hi / ar, and withdrawing a purpose has its effects (WhatsApp off, directory phone hidden, HR told about attendance).
  - **"My data"** as a ZIP, at most 3 a day.
  - **Retention:** a daily job with legal holds and a preview.
  - **Breach log.**
- **17 D, report builder:**
  - 8 datasets and 7 templates, compiled safely (no client SQL).
  - It follows HR scope and field security. Managers run reports shared with them, limited to their team.
  - Saved reports can be shared and scheduled (SMTP); runs and exports are logged.
- **17 E, accessibility (WCAG 2.1 AA):**
  - Added `@axe-core/playwright` 4.10.1 as a dev dependency, and `e2e/a11y.spec.js`, which scans the sign-in page, 33 HR pages and 15 worker pages on a phone.
  - The first scan found 55 serious or critical issues; the final scan found **0 issues of any level**.
  - Fixes:
    - The Tailwind `slate-400` / `slate-500` are darkened, which fixes contrast app-wide; the dark sidebar and the kiosk use slate-300.
    - The badge is rose-600, and the Punch "In" and "Break" buttons are green-700 / amber-700.
    - Labels were added on Payroll and Attendance, and icon-only links got names.
    - Inactive or hidden cards use a dashed border instead of being faded.
- **Bugs found and fixed by the lead:**
  - **The payroll run failed on PostgreSQL** whenever someone who left during the month had attendance. A `SELECT DISTINCT` over employees couldn't compare the plain-JSON 14 F columns; they are now JSONB, as `custom` already was.
  - Noted, not fixed: a rare duplicate-insert race in the Phase 10 approval SLA job (`uq_approval_reminder`) when two backend processes run the scheduler. It is harmless because the reminder is still recorded.
- **Tests:**
  - Unit: 724 pass.
  - E2E on the test stack:
    - the new specs pass: `signin_security` 5, `sso` 3, `report_builder` 3, `privacy` 6, `a11y` 3;
    - re-run specs pass: 43 for the earlier phases, then the 41 for the pages whose look changed (Feed, Shifts, Organisation, Punch, Inbox, Payroll run, Integrations, Kiosk, i18n);
    - the payroll run passes again after the JSONB fix.

**2026-11-17: the user's manual testing of Phase 17 was OK; 5185 runs Phase 17. The roadmap's features are complete (Phase 18, the native app, is optional and not planned). Next: the go-live plan, `docs/GO_LIVE_PLAN.md` (for approval).**

---

## 17. OTP sign-in and "Forgot password", plan (for approval, 2026-11-17)
Factory workers forget passwords. Two things are added: signing in with a one-time code sent to the phone (no password), and resetting a forgotten password by themselves, without waiting for HR. Testing is unit tests plus a smoke test.

**What exists:**
- Sign-in is by email or employee code, plus a password. HR uses password + authenticator (17 A).
- There is a lockout, sign-in history, new-device alerts, portal modes (`hr_only` lets no employee in) and the SCIM block.
- One-time codes exist only for candidates' offer / joining links (WhatsApp / SMS: 10 min, 60 s gap, 5 an hour, en / hi / ar).
- Messaging providers are WhatsApp Cloud API or Twilio, plus a `test` mode (messages are shown in the message log, not sent).
- Phone numbers are stored in E.164 and are **not unique**: a family or a team may share one phone.

### A. Sign in with a code
- **The sign-in page:** two tabs, "Password" and "Code on my phone".
  - The person types their **mobile number or employee code** and presses "Send code".
  - A 6-digit code arrives on WhatsApp, or by SMS if WhatsApp fails or isn't set up, or by email for people with a real email who have no phone.
  - They type the code (`autocomplete="one-time-code"`, so Android / iOS offer it from the message) and are signed in.
- **Code rules** (the same as the candidate codes, a little tighter):
  - Valid for **5 minutes**; at most **5 wrong tries** per code; then a new code is needed.
  - A new code only after 60 s; at most 5 codes an hour per person and 20 an hour per network address.
  - Codes are stored hashed and checked in constant time; a used code can't be used again.
- **The same answer whether or not the number exists** ("If this number belongs to an account, a code was sent"), so nobody can find out who works there.
- **One phone, several people:** the code is sent, and after it the person picks **their name and employee code** from the people on that phone (only first name + code shown).
- **Everything that guards password sign-in applies:**
  - the portal mode, the lockout (wrong codes count), the SCIM block, and "account turned off";
  - sign-in history (method "code") and the new-device alert;
  - and the 30-minute session as today.
- **HR accounts can't sign in with a code alone.** HR keeps password + authenticator, because a phone code is weaker (SIM swap, a shared phone).
- **HR turns it on:** a switch "Sign in with a code" (off by default), which channels to use, and which sites / entities. WhatsApp / SMS messages cost money, and a provider must be set up first.

### B. Forgot password
- **The flow:**
  - A "Forgot password?" link on the sign-in page. The person types their email, mobile number or employee code.
  - A code goes to their **email** (if real) or else their phone.
  - The same not-revealing answer as above.
  - With the right code, they set a new password: at least 10 characters and not a common one (the 17 A rules).
- **After a reset:**
  - All their other sessions are signed out and the lockout is cleared.
  - It is audited (`password_reset_by_code`), and they get a notification: "Your password was changed. If this wasn't you, tell HR now".
- **HR accounts:** the code **and** their authenticator code (or a recovery code) are both needed. If an HR person lost both, another full HR resets them (as today). A stolen or SIM-swapped phone then can't take over an HR account.
- **Workers without email or phone:** HR resets them (as today); the page says so.

### C. Around it
- **Messages:** new events `login_code` and `reset_code` in en / hi / ar.
  - They are always sent (like `candidate_otp`), even when the person turned off WhatsApp updates: these are messages they asked for.
  - The code is masked in the message log, except in `test` mode.
- **HR screen:** under Sign-in security → "Codes": the switch, the channels, and today's count and cost estimate of codes sent.
- **Data check for HR:** a small list of active people with **no phone** or an **invalid** one, who can't use codes. Shared phones are listed for information.
- **Changing your phone** still goes through HR (14 F). After the change, codes go to the new number, and the old number gets one "your number was changed" message (already built).

### D. Pages and tests
- **Pages:**
  - the sign-in page with tabs and a code step (phone first; numbers in a big field; the resend countdown; en / hi / ar);
  - `/forgot-password`;
  - the Sign-in security settings card.
- **Unit tests:**
  - code expiry, tries, gaps and hourly limits;
  - the same answer for unknown numbers;
  - shared phone → choose the person;
  - HR refused for code sign-in;
  - HR reset needs the authenticator;
  - portal mode / SCIM / lockout respected;
  - reset signs out other sessions and audits;
  - the code is masked in the log.
- **Smoke test** (test provider, the code read from the message log):
  - a worker signs in with a code on a 390 px phone;
  - a worker resets a forgotten password;
  - an HR account is refused code-only sign-in.

### Decisions (my default first)
1. **Who may sign in with a code:** **employees and managers; not HR** (HR keeps password + authenticator).
2. **Where the code goes:** **WhatsApp first, SMS if that fails, email for people with no phone**. *(Or: SMS only.)*
3. **Shared phones:** **after the code, pick yourself from the people on that phone**. *(Or: they must type their employee code first.)*
4. **On by default?** **Off until HR switches it on** (costs money; needs a provider). *(Or: on as soon as a provider is set.)*
5. **HR forgot password:** **code + authenticator; otherwise another HR resets**.
6. **Code lifetime:** **5 minutes**, 5 tries.

### 17: as built (2026-11-18)
- **Migration `a3c5e7f9b1d4`** (`login_codes`). **Settings:** app_settings `otp_settings` with **two switches, both off by default**: `enabled` (sign in with a code) and `reset_enabled` ("Forgot password?" by a code). They are separate because email resets are free and phone codes cost money.
- **Endpoints:** `POST /api/auth/code/send`, `/code/verify`, `/code/choose`, `/password/reset`. HR settings: `GET/PUT /api/security/codes` (changing needs full Group HR).
- **The plan's rules hold:**
  - 6 digits, HMAC-hashed, 5 min, 5 tries, single use, a 60 s gap, 5 / h per login (silent) and 20 / h per address.
  - The same answer for unknown logins.
  - A shared phone → the person chooses.
  - HR refused code sign-in; HR reset needs the authenticator / a recovery code.
  - The portal mode, SCIM / SSO-only blocks and the lockout are respected (a locked account may still reset, which clears the lock).
  - A reset revokes sessions and remembered devices, is audited and notifies the person.
- **Also:**
  - Code sign-in retires a temporary password, so the worker isn't stuck on the change-password screen.
  - Fixed: a Twilio SMS without a template sent the masked "••••••" text for candidate codes; it now sends the real body.
- **Frontend:**
  - Login "Password | Code on my phone" tabs (only when enabled and not hr_only).
  - `/forgot-password` (public).
  - Security → "Codes" card for HR (switches, channels, site / entity limits, today's counts, people with no or invalid phones, shared phones).
  - en / hi / ar.
- **Tests:**
  - Unit: 846 (27 new).
  - On the test stack: `otp.spec` 3 / 3 (code sign-in on a phone, reset and sign in, HR refused), plus `signin_security`, `sso` and `smoke`. One smoke teardown timed out at 1 GB free memory; it passed 4 / 4 twice when re-run.
- **2026-11-18, tested with the user's number (+91 99536 75155) on the test stack, through the mock providers (no real message sent):**
  - The test provider, Twilio WhatsApp, Twilio SMS (WhatsApp not set up → SMS), and Meta WhatsApp all signed in.
  - Forgot password → new password → signed in.
  - HR got the same answer and no message.
  - Timing over `127.0.0.1`: send 0.03 s, delivered 0.22 s, verify 0.02 s. The ~50 s seen at first came from Python on this Windows host trying IPv6 for `localhost` (5 s per new connection), not from the app.
- **Fixed (Meta):** `login_code` / `reset_code` now go as Meta "Authentication" templates with the code in the body **and** in the "Copy code" button (`sub_type url`, index 0); without it Meta refuses the message. Candidate codes are unchanged. Test: `tests/test_meta_auth_template.py`; the Meta mock now requires the button for these templates.
- **For a real launch with Meta:** create and approve the templates `hrms_login_code` and `hrms_reset_code` (Authentication, with copy-code), in en / hi / ar. With Meta there is no SMS fallback.
- **With Twilio SMS in India:** DLT registration (sender ID + template) is needed.

---

## 18. Two-step sign-in choices, official accounts and verified email, plan (for approval, 2026-11-18)
The user asked for three things:
- the authenticator app as one option for 2-step sign-in, next to a code sent to email and phone;
- sign-in and registration only with official (company) accounts and verified email;
- one-time codes sent to email and phone together.

**The user's answers (2026-11-18):**
- The allowed email domains are **a setting HR controls** (e.g. `dataviv.in`).
- Workers without a company email (made by HR, signing in with an employee code) **keep signing in with their code**; the domain rule applies to email sign-ins and registration.
- **HR may choose** either 2-step method.
- 2-step stays **required for HR and optional for everyone else**.

**What exists:**
- 2-step sign-in = authenticator app only (17 A); required for HR after a 7-day grace.
- Code sign-in / Forgot password (17) send the code to **one** channel: WhatsApp → SMS → email.
- Registration (`ALLOW_SIGNUP`): in `hr_only` mode an access request for HR to approve; in `all_roles` an employee account at once. **There is no email verification** and no domain rule (SSO has its own domain list).

### A. Two ways to do the second step
- **Two methods:**
  - (1) **Authenticator app** (as today);
  - (2) **A code by email and phone:** 6 digits sent at once to the person's **verified** email and phone (WhatsApp, or SMS when WhatsApp isn't set up).
- **Choosing:** on the Sign-in security page each person picks one (or sets up both and chooses the default). At sign-in, after the password, "Use another way" switches between them.
- **HR:** 2-step stays required, and HR may choose either method. The authenticator is **no longer forced**: an HR person who sets up email + phone codes meets the rule. Recovery codes stay available with either method.
- **Others:** optional, either method.
- **Code rules:** the same as 17: 5 min, 5 tries, 60 s between codes, 5 an hour. A wrong code counts toward the lockout. "Remember this device for 30 days" works for both methods.
- **HR policy switch (optional, off by default):** "HR must use the authenticator app", for companies that want the stronger method.

### B. Codes go to email and phone together
- Every code (2-step, code sign-in, Forgot password) goes to **all** of the person's verified channels at once: the email **and** the phone.
- Whichever arrives first can be used.
- An HR setting can switch back to "first channel that works".
- The not-revealing answer (17) stays: "If this account exists, a code was sent".

### C. Official accounts only
- **New HR setting "Allowed email domains"** (e.g. `dataviv.in`, `dataviv.ae`); empty = any domain, as today.
- **Registration:** only with an email on an allowed domain. Otherwise: "Use your company email address".
- **Sign-in with an email:** only accounts whose email is on an allowed domain. Others get the same "wrong email or password" answer and HR is told.
- **HR creating people:** HR sees a warning (not a block) for an email outside the domains.
- **Workers without email** (HR-made, internal address) **keep signing in with their employee code** (password or code on their phone).
- **SSO** keeps its own domain list. A note on the settings page says to keep the two lists the same.

### D. Verified email (and phone)
- **New fields** on each person: `email_verified_at`, `phone_verified_at`.
- **Registration:**
  - Typing the email sends a 6-digit code to it.
  - The account / access request is created **only after** the right code, so nobody can register someone else's address.
  - Then, as today: in `hr_only` it goes to HR for approval; in `all_roles` the person is signed in.
- **People who already exist:**
  - Their email is marked verified the first time a code to it is used correctly (2-step, reset, or a "Verify my email" button on My profile).
  - HR can see who is not verified yet.
- **Phones:** verified the same way (the first right code by WhatsApp / SMS, or "Verify my phone"). A phone change through HR (14 F) clears the verified mark until a code is used.
- **Codes go only to verified addresses,** except the code that verifies one. Sign-in by email password needs a verified email **only for accounts made after this change**; existing users are not locked out, but are asked to verify at their next sign-in.

### E. Pages
- **Sign-in:**
  - after the password, the 2-step screen with "Authenticator" / "Code by email and phone", and "Use another way";
  - registration with an email-code step;
  - the domain error.
- **Sign-in security (my page):** choose the method; set up the authenticator and / or email+phone codes; verify my email / phone.
- **HR settings:** allowed domains; "codes to all channels"; "HR must use the authenticator" (off); the list of people with unverified email or phone.
- **en / hi / ar.**

### F. Tests
- **Unit:**
  - both methods; HR satisfied by either; the switch "HR must use the authenticator";
  - codes to email + phone at once;
  - the domain rule on registration and email sign-in, and employee-code workers unaffected;
  - registration only after the email code;
  - verification marks set, and cleared on a phone change;
  - codes only to verified addresses;
  - lockout / limits as in 17.
- **Smoke:**
  - an HR user sets up email+phone codes instead of the authenticator and signs in with it;
  - registration with a non-company email is refused, and with a company email after the code;
  - an employee-code worker still signs in.

### Decisions (my default first; the four above are already the user's)
1. **When an existing user's email isn't verified yet:** **don't block, ask to verify at sign-in** (one code). *(Or: block email sign-in until verified.)*
2. **Codes to all channels at once:** **on by default** (as asked). *(Or: first channel that works.)*
3. **"HR must use the authenticator":** **off by default**. HR chooses, as answered.
4. **Registration:** **the email code first, then the account / access request**.

### 18: as built (2026-11-18)
- **Migration `b4d6f8a0c2e5`** (down from `a3c5e7f9b1d4`): `employees.email_verified_at`, `phone_verified_at`; `account_security.code_mfa_at` (the code way set up), `mfa_default` (app / code, asked first); `login_codes.email_to`, `email_hash`. Nobody is marked verified by the migration.
- **Settings:** in `signin_security`: `allowed_domains` (empty = any) and `hr_must_use_app` (off); in `otp_settings`: `deliver_to` = `all` (default) / `first`. HR card: `GET/PUT /api/security/accounts` (changing needs full Group HR, as the policy); the same keys are also accepted by `PUT /security/policy` and `PUT /security/codes`. Saving a domain list that the HR person's own email is not on is refused (no self lock-out).
- **A. Two ways:**
  - `POST /api/auth/login` → the challenge now carries `methods` (the ways that work now, default first), `method` (asked now), `code_to` (masked, where the code went), `resend_after`, `code_error`, `recovery`; for the set-up: `setup_methods` (`["app","code"]`, or `["app"]` when HR must use the app) and `contacts` (masked email / phone and whether verified).
  - With the code way the login itself sends the code (purpose `mfa`, the 17 limits: 5 min, 5 tries, 60 s, 5 / h, hashed, constant time; wrong codes count towards the lock).
  - `POST /api/auth/mfa/challenge/method {mfa_token, method}` = "Use another way" (and "Send a new code"; 429 + Retry-After within 60 s).
  - `POST /api/auth/mfa/verify` takes `method` (default: the app when set up). It may answer a set-up challenge instead of tokens: an HR person on the code way when "HR must use the authenticator" is on (after the grace period) sets up the app next.
  - Set-up during sign-in by code: `POST /api/auth/mfa/setup/code/send {mfa_token, channel}` and `/confirm {…, code, remember_device}` (proves the address, turns the code way on, signs in; recovery codes once when the person had none).
  - Self-service: `POST /api/security/mfa/code/enable` (needs a verified address), `/mfa/{app|code}/disable` (password again; HR can't remove the way that keeps them meeting the rule), `/mfa/default {method}`; `GET /security/me` adds `methods` and `contacts`.
  - Recovery codes work with either way (also for an HR password reset by code). Remember-device works with both (but not while HR still has to set up the required app). Session / history label: `mfa_code`.
- **B. All channels at once:** a code goes to the phone (WhatsApp → SMS) **and** the email, **each its own code** (so a right code says which address was proven). `first` = 17's order. Not-revealing answers unchanged. A shared phone still gets the code on the phone only.
- **The compatibility rule (which addresses get a code):**
  - 2-step code: **verified addresses only**.
  - Verify my email / phone, registration: the address being proven (the one exception).
  - 17 code sign-in / reset: the verified addresses; **while a person has no verified address at all** (everyone before this release, a worker HR just added, someone whose only verified address was changed) the addresses on record, as in 17. The first right code verifies the address it went to; from then on unverified ones get nothing until verified.
  - Why not "changed after the release = never": a code-only worker whose phone HR changes would be locked out (no other way in to verify it). HR-entered values are vouched by HR; the risk this rule leaves (an HR typo) is the one 17 already had.
- **C. Official accounts:** registration and sign-in by email (password, or a 17 code with an email typed, also reset) only for emails on the allowed domains; others get "Invalid email or password" / the not-revealing answer (the password is still checked for timing; event reason `domain_not_allowed`; never counts towards the lock), and HR is told in the app at most once a day per person when it was the right password. Employee code, phone and internal no-email accounts are unaffected. HR creating someone outside the domains: saved, with `warnings` in the response (shown in the create panel). SSO keeps its own list (a note on the card lists it).
- **D. Verified email / phone:**
  - Registration: `POST /api/auth/register/start {email, lang?}` → `{sent, resend_after, expires_in}` (the same answer for a taken email); `POST /api/auth/register` now needs `code` (422 on `code` when missing / wrong, 5 tries); nothing is made before the right code; `email_verified_at` set. A taken email → 400 only after the right code.
  - Marks are set by any right code to that address (2-step, 17 sign-in / reset, the verify buttons: `POST /api/security/verify/send {channel}`, `/verify/confirm {channel, code}`), and **cleared by a model listener whenever the email / phone changes** (HR edit, 14 F approval, bulk import, SCIM, anonymising).
  - Decision 1: a password-type sign-in with an unverified email answers `verify_email: true`; the app shows a skippable banner (one code). `/auth/me` adds `email_verified`, `phone_verified`, `mfa_methods`; My profile shows badges and Verify buttons.
- **Differs from the plan:**
  - "Sign-in by email password needs a verified email only for accounts made after this change": self-registered accounts are always verified, so it holds for them; accounts HR makes are asked, not blocked (decision 1's behaviour), since HR vouches for them.
  - The 2-step and verification codes on a phone reuse the `login_code` message (Meta's authentication template text is fixed anyway): no new WhatsApp templates are needed.
  - `/employees` PUT has no email field, so the "outside the domains" warning shows on create (an email changed by import / SCIM is not warned).
- **Tests:** unit 861 (13 new in `tests/test_twostep.py`; 1 changed in `test_login_codes.py` to the `first` mode). The live-stack register tests (`test_signup_and_test_accounts.py`, `test_hr_only_portal.py`) now check the refusal without the code; the approve / reject flows that need a fresh request are skipped there (an email code can't be read on a live stack) and covered in-process. Smoke: `frontend/e2e/twostep.spec.js` (not run): HR chooses codes and signs in with the phone code; registration refused for a non-company email and the code step for a company one (the success path is unit-tested: email codes aren't readable on the stack); an employee-code worker signs in; settings put back.

---

## 19. Codes on WhatsApp AND SMS at once, plan (for approval, 2026-11-18)

**Today:** a code to the phone goes on WhatsApp, and by SMS only when WhatsApp fails or isn't set up.
**Wanted:** the code goes on WhatsApp and SMS at the same time, as well as to the email.

### What changes
- **The same code on both phone channels.** One phone number, so one code: whichever message
  arrives first can be used, and it verifies the phone either way. The email keeps its own code,
  as in §18 (that is how the app knows which address the person has).
- **Tied to the existing HR setting** "Where codes go" (Sign-in security, HR):
  - **"To every verified channel at once"** (the default): email + WhatsApp + SMS together.
    Its text changes to say "email, WhatsApp and SMS".
  - **"The first that works":** unchanged (WhatsApp, then SMS, then email).
- **Covers every code:** OTP sign-in, Forgot password, 2-step sign-in codes and "Verify my phone".
- **Follows what the provider can send:**
  - test: two rows in the Messaging log (WhatsApp and SMS), nothing sent.
  - Twilio with both senders (WhatsApp and SMS numbers): both.
  - Twilio with only one sender: that one.
  - Meta: WhatsApp only (Meta has no SMS).
- **Follows HR's code channels:** if HR unticked SMS (or WhatsApp) in the OTP settings, only the
  other one is used.
- **Limits stay the same:** one code counts once (60 s gap, 5 an hour per login, 20 an hour per
  network address), even though it goes out twice.
- **If one channel fails** (for example WhatsApp template not approved), the other one has already
  gone; nothing is re-sent.
- **HR's "Codes today" counts** a both-channel code under WhatsApp and SMS.
- **No migration.** The code row records channel "both" (the column fits it).

### Cost note
Each code is now one WhatsApp message + one SMS (+ one email), so the SMS bill roughly doubles
compared with "WhatsApp first". HR can go back to "The first that works" at any time.

### Files
- `backend/app/services/messaging.py`: `send_code(..., together=True)` sends one log row per usable
  phone channel, in parallel, instead of the fallback chain.
- `backend/app/services/login_codes.py`: `_issue` asks for "together" when `deliver_to` is "all";
  the `after` hook records "both" / the one that worked; `today()` counts "both" on both.
- `frontend/src/pages/Security.jsx`: the setting's text; the sign-in "code sent" text names the channels.
- `HOW_TO_OPEN.txt`: the 2-step line.

### Tests (unit + smoke, as agreed)
- Unit tests:
  - test provider: two log rows with the same code.
  - Twilio mock: both channels.
  - Meta: WhatsApp only.
  - "The first that works": the old chain.
  - SMS unticked by HR: WhatsApp only.
  - Either code works and verifies the phone.
  - The limits count one code once.
  - The "Codes today" numbers.
- Smoke test on 5195 with the Twilio mock: a sign-in code and a 2-step code reach both
  WhatsApp and SMS mocks. Then 5185 is updated after your OK.

### §19 as built (2026-11-18)
- `messaging.send_code(..., together=True)` → `_send_together`: one log row per usable phone channel,
  each delivered on its own (a failed one is not re-sent, the other still goes); the code row's
  channel is "both" when both took it, else the one that did.
- `login_codes._issue` uses it unless `deliver_to` is "first"; `today()` counts "both" on WhatsApp and SMS.
- Security page: the setting reads "email, WhatsApp and SMS". **Differs from the plan:** the sign-in
  screen text is unchanged (it already says "use whichever arrives first" and shows the masked
  phone and email).
- **Tests:** unit 872 (10 new in `tests/test_codes_together.py`; 4 in `test_login_codes.py` changed to
  expect two log rows / both channels). Smoke on 5195 with the Twilio mock and +91 99536 75155:
  sign-in code and 2-step code reached both WhatsApp and SMS with the same code; "first that works"
  sent WhatsApp only. No real message was sent.

---

## 20. System root (super user) and "set your password" invitations, plan (for approval, 2026-11-18)

**Wanted:** a system root / super user who creates the Admin of any company or factory. The new
Admin gets an email:

> Hi Sahil Gupta!
> The Administrator created an account for you.
> Login: te2@dataviv.in
> [Click here to set your password]
> This link is valid for 2 days. After it expires, you can request a new one.

**Today:** the highest account is the HR Head (role admin, "Full HR"). The first one comes from
`INITIAL_ADMIN_*` on an empty database. Companies are legal entities, factories are sites
(locations) under an entity, and an HR Head limited to entities (HRScope) sees only their people.

### A. The system root account
- **A separate account, not an employee.** New table `system_users`. A root is never in employee
  lists, headcount, attendance, payroll, reports or the AI assistant.
- **Its own sign-in page** `/system` and its own token type, so a root token can't call employee
  APIs and an employee token can't call `/api/system/*`.
- **Root sees no employee data** (privacy): only companies, factories, admins and its own audit log.
- **Sign-in security:**
  - password + a 2-step code on every sign-in, sent to the root's email (as you prefer codes to the
    authenticator app); the authenticator app optional as a second way
  - 15-minute sessions; lockout after wrong tries; rate limits as for HR
  - optional `SYSTEM_ALLOW_IPS` (only these networks may open `/system`)
  - every root action audited (who, when, from where)
- **More roots:** a root can invite another root; the last active root can't be removed.
- **The first root:** on first start, if no root exists and `SYSTEM_ROOT_EMAIL` (+ optional
  `SYSTEM_ROOT_NAME`) is set, the root is created without a password and gets the same
  "set your password" email. The link is also printed once in the backend log, for a server
  without email. No root password is ever kept in a settings file.

### B. What the root can do (`/system` screens)
1. **Companies:** list, create, edit, deactivate (= legal entities: name, legal name, country,
   currency, timezone, weekend, payroll pack). Same rules as HR's Organisation screen today.
2. **Factories:** sites under a company (name, address, timezone; geofence left to HR).
3. **Admins:**
   - create an Admin for one or more companies (an HR Head with HRScope rows for those
     companies), or a Group Admin (all companies, no scope rows)
   - fields: name, email, HR type (Full HR by default), companies
   - resend the invitation, copy the link (when email isn't set up), deactivate / reactivate,
     reset their 2-step sign-in
   - shows: invited / active / link expired, last sign-in
4. **Audit:** the root actions, and sign-ins of root accounts.

### C. "Set your password" invitations (also used by HR)
- **The link:** `PUBLIC_APP_URL/set-password?token=…`, a random 32-byte token, stored only as a
  hash, valid **2 days**, works **once**. A new link ends the old one.
- **The email** (exactly your text; en, hi, ar by the person's language). Sent through the
  existing SMTP settings. Without SMTP the screen says so and offers "Copy link".
- **The page** `/set-password`: shows the name and login, asks for the new password twice (the
  app's password rules), then goes to sign-in. The email is verified by this.
- **Expired or used link:** "This link has expired." + **"Send me a new link"**. A new link goes to
  the account's own email only, with the same answer whether or not it exists; limits: 1 per
  minute, 5 per hour per account, 20 per hour per network.
- **Before the password is set** the account can't sign in ("Check your email for the link to set
  your password"); no temporary password exists.
- **HR's "Create user"** gets the same choice: "Email a link to set the password" (default when the
  person has an email) or a temporary password (as today, for workers without email).

### D. Data and files
- **Migration** (after head `b4d6f8a0c2e5`):
  - `system_users`: name, email, password hash, 2-step, active, last sign-in, created by.
  - `password_links`: who (system user or employee), token hash, purpose (invite / new_link),
    sent to, expires, used, created by.
  - `employees.invited_at` and `password_set_at`.
  - `audit_logs.system_user_id` (nullable) so root actions sit in the same audit log.
- **Backend:** `models/system_user.py`, `services/system_root.py`, `services/password_links.py`,
  `routers/system.py` (`/api/system/*`), `routers/auth.py` (set-password, new link),
  `seed.py` (first root).
- **Frontend:** `pages/system/*` (sign-in, companies, factories, admins, audit) with its own small
  layout, `pages/SetPassword.jsx`, the choice on HR's Create user.
- **5185:** `docker-compose.5185.yml` gets `SYSTEM_ROOT_EMAIL`; on 5185 the link is read from the
  backend log (no SMTP there).

### E. Tests (unit + smoke, as agreed)
- Unit tests:
  - the root can't use employee APIs and an employee can't use `/api/system/*`
  - the first root from `SYSTEM_ROOT_EMAIL`; the last root can't be removed
  - an Admin made for a company sees only that company
  - a link works once, ends after 2 days, a new one ends the old; "send me a new link" gives
    the same answer and keeps to the limits
  - no sign-in before the password is set; the email text and the link
  - every root action is audited
- Smoke on 5195: root sets a password from the log link, signs in with the email code, creates a
  company, a factory and its Admin; the Admin sets a password from the link and signs in, seeing
  only that company.

### Open decisions (defaults proposed)
1. **What is a "company":** a legal entity in this one installation (shared app settings such as
   messaging and sign-in security; data kept apart by the HR scope)? Default: yes. Fully separate
   customers with their own settings and database would be real multi-tenancy, a much larger phase.
2. **Root sees no employee data.** Default: yes.
3. **HR's Create user also gets the email link.** Default: yes, as a choice.
4. **Root 2-step:** a code to the root's email on every sign-in (authenticator optional). Default: yes.
5. **The first root's email** for 5185 and for production.

### §20 as built (2026-11-18)
- **Migration `c5e7a9b1d3f6`** (after `b4d6f8a0c2e5`): `system_users`, `password_links` (with `base_url`),
  `employees.password_pending_at` (one column instead of the planned invited_at / password_set_at),
  `audit_logs.system_user_id`.
- **Backend:** `models/system_user.py`, `services/system_root.py` (sign-in, tokens signed with a key
  derived for "system", 15-minute tokens renewed up to 8 hours, lock after 5 wrong tries, optional
  authenticator, `SYSTEM_ALLOW_IPS`), `services/password_links.py` (2 days, once, a new link ends the
  old; "send me a new link" never takes the address from the caller), `routers/system.py`
  (`/api/system/*` and `/api/auth/password-link`), `seed.py` (first root; `python seed.py --root-link`).
  `org.make_entity` / `change_entity` shared by HR and the root. HR's Create user: `invite: true`
  (password optional), `POST /employees/{id}/invite` (a new link). Sign-in refuses an invited person
  until the password is set; Forgot password / HR's reset / change password also clear it.
- **Without email:** the root's invitation link and sign-in codes are printed in the backend log, and
  the console / HR screens show the link to copy (never in production for codes).
- **Frontend:** `/system/login`, `/system` (Companies, Factories, Admins, System roots, Audit, My
  account; English only), `/set-password` (en / hi / ar), Create user "Email a link to set the
  password" (default) or a temporary password, "Send a new link" on the person's page.
- **Tests:** unit 887 (15 new in `tests/test_system_root.py`). Smoke on 5195: root link from the log,
  email code from the log, company + factory + Admin, Admin refused before the password, set from
  the link (used once), Admin sees only their company, root token refused by employee APIs, pages load.

### Fixes after the §20 browser test (2026-11-19)
- **Days outside employment are not "absent".** `attendance_status.resolve` gets the joining day and
  the last working day: before joining = `not_joined`, after the last day = `left` (a punch that day
  still counts). Every report that counts statuses (monthly report, timesheets, muster roll,
  probation, exports) stops showing them as absent; the monthly report leaves them out of working
  days. Payroll is unchanged (those days were already unpaid). No joining day known = as before.
- **The joining day is filled in:** HR's Create user and the root's Add Admin start with today
  (editable); the root uses the company's timezone. Bulk import keeps a blank one blank.
- **An HR Head of some companies** adding someone with no site: their first site (Create user and
  bulk import); a company with no site: a 422 on the site field, shown in the form.
- Tests: unit 894 (7 new in `tests/test_employment_window.py`); smoke on 5195.

---

## 21. Rehire and cancelling an approved exit, plan (for approval, 2026-11-19)

**Found in testing:** an exit sets `last_working_day`, `employment_status = "exited"`, turns the
account off and removes the face from the model. Nothing undoes that:
- **Reactivating** an exited person (Employees → edit → active) keeps the old last working day, so
  every day after it shows "Left" and **payroll pays nothing** after it, though they work again.
- **An approved exit can't be cancelled** (only withdrawn before HR approves). Someone who accepts a
  counter-offer during notice is still cut off on the old last day.

### A. Cancel an approved exit (they stay)
- HR: **"Cancel exit"** on an approved case, while the access is still on (before the last day ends).
- The case becomes "cancelled" with a reason; `last_working_day` is cleared; the status goes back
  (probation if the probation end is still ahead, else confirmed); the exit journey's open tasks
  are closed; the person, their manager and HR are told; audit + webhook `employee.updated`.
- After the access has ended: not offered; use Rehire (B).

### B. Rehire (bring back someone who left)
- HR: **"Rehire"** on an exited person (Employees with "show inactive", and the exit case page).
- A short form: **new joining day** (default today), site, designation, pay, probation (from the
  policy, can be switched off), keep the employee code (default) or a new one.
- What happens:
  - the same record comes back (history, payslips, letters and the old exit stay)
  - active again; `last_working_day` cleared; status probation / confirmed
  - **joining day = the new one** (payroll, attendance and leave start from it); the first
    joining day and the old exit are kept in the job history as a "rehire" entry
  - leave balances start fresh from the new joining day
  - sign-in: a **"set your password" link** is emailed (the old password is not reused)
  - face recognition: a task for HR to enrol the face again (it was removed at exit)
  - the person and HR are told; audit + webhook `employee.rehired`
- An exit of kind absconding or misconduct: HR sees a warning and must confirm.

### C. Also
- Reactivating an exited person through the plain edit is refused with "Use Rehire", so the old
  last working day can't be kept by mistake.
- Data: `exit_cases.status` gets "cancelled" (a text column: no table change); one migration only
  if the job history needs a "rehire" kind column value (checked at build).

### D. Tests (unit + smoke)
- Cancel: last day cleared, status back, journey closed, not after access ended; days after the
  old last day are not "Left"; payroll pays the whole month.
- Rehire: active, new joining day, last day cleared, history entry, fresh leave, link sent, face
  task; payroll from the new joining day; plain reactivation refused; absconding needs confirming.
- Smoke on 5195: an exit, cancel it; another exit to the end, rehire, sign in from the link.

### Open decisions (defaults proposed)
1. Rehire brings back **the same record** (default) or makes a new one?
2. Service for gratuity: **from the new joining day** (default) or continued from the first one?
3. Leave balances: **fresh** (default) or the old ones carried?
4. Absconding / misconduct exits: **warn and confirm** (default) or block rehire?

### §21 as built (2026-11-19)
- `exits.cancel` + `POST /exits/{id}/cancel` (reason): approved and access still on; last working day
  cleared, status back (probation if it hasn't ended, else confirmed), the exit journey's open tasks
  skipped and the journey cancelled, the person / manager / HR told, webhook `employee.updated`.
- `exits.rehire` + `POST /exits/rehire/{employee_id}`: the same record; new joining day (default
  today), site, designation, employee code, probation (default on); old open probation reviews
  cancelled; this year's leave balances dropped (made fresh); a `rehire` job-history entry with the
  old joining day, last day and exit; the old password replaced: a set-password link (or a temporary
  password without an email); HR told to enrol the face again; webhook `employee.rehired`.
  Absconding / termination: 409 `rehire_confirm` until confirmed.
- Plain reactivation of someone who left through an exit: 409 "use Rehire".
- No migration (text columns). Frontend: "Cancel exit…" on an approved exit, "Rehire…" on a
  completed exit and in the employee's edit box; `components/RehireForm.jsx`.
- Tests: unit 903 (9 new in `tests/test_rehire.py`). Smoke on 5195: cancel; plain reactivation
  refused; rehire; sign in from the link; only today can be absent.

---

## 22. Real WhatsApp + SMS on 5185, and the open items, plan (for approval, 2026-11-19)

### A. Real WhatsApp and SMS to +91 99536 75155 (5185 only)
**Found:** 5185 is started with the test stack's file, which points `TWILIO_API_URL` and
`META_GRAPH_URL` at the fake (mock) servers. Nothing real can leave until 5185's own file points
them at the real APIs.

**Provider:** Twilio (one account sends both WhatsApp and SMS). Meta sends WhatsApp only (no SMS).

**You do (keys and passwords are yours to enter):**
1. A Twilio account (a trial is fine). In Twilio, verify +91 99536 75155: a trial sends only to
   verified numbers, and adds "Sent from your Twilio trial account".
2. SMS: the Twilio number that comes with the account.
3. WhatsApp: the Twilio WhatsApp Sandbox. From your WhatsApp send the "join <word>" message Twilio
   shows to +1 415 523 8886. For 24 hours after your last message to it, our codes arrive.
4. In 5185 → Messaging, enter:
   - provider: Twilio
   - Account SID and Auth token
   - SMS number
   - WhatsApp number (`whatsapp:+14155238886`)

**I do:**
- `docker-compose.5185.yml`: the real Twilio / Meta addresses, then restart.
- Put +91 99536 75155 on your HR account.
- Then, with your OK on the day, send real messages to that number one by one:
  1. Messaging → "Send test".
  2. "Verify my phone".
  3. The OTP sign-in code (WhatsApp and SMS together).
  4. The 2-step sign-in code.
  5. Forgot password.
  6. "The first that works" (WhatsApp, SMS only if it fails).
- Each time: the Messaging log status, and you tell me what arrived.
- After: back to Test mode if you want. If the token was shared anywhere, make a new one in Twilio.

**Limits to expect:**
- **India SMS:** SMS from a foreign Twilio number to an Indian mobile may be filtered by the
  operators. A real launch needs DLT: the company's entity, a sender header and the code template
  registered.
- **WhatsApp outside the Sandbox:** this needs a registered WhatsApp sender and approved templates.
  The app already takes Twilio Content SIDs per message and language.
- **Cost:** trial credit; an India SMS costs a few rupees.

### B. The open items
1. **SSO sign-in bound to the browser (login CSRF).**
   - When the sign-in starts, the browser gets a random HttpOnly cookie (SameSite=Lax, 10 minutes).
     Its hash is kept with the sign-in state.
   - The callback is accepted only with that cookie. Without it: "Start again from the sign-in page".
2. **One rate limit for all workers.**
   - A small Redis service in `docker-compose.prod.yml`; the limiter stores its counts there.
   - If Redis is down, each worker counts on its own (as now) and the log says so.
3. **WorkflowHub embedding / ICLOCK_ALLOW.** No code. These are production settings for Stage 5,
   written into the RUNBOOK:
   - `FRAME_ANCESTORS` stays 'self' (standalone, as decided).
   - `ICLOCK_ALLOW` = the attendance machines' network.
   - Only 80/443 are open.
   - The WorkflowHub gate stays your decision.
4. **A blank joining day.**
   - Self-registration, a face record made by the camera, and SSO / SCIM's first sign-in: today.
   - Bulk import: a blank one stays blank, but the dry run warns on that row: "no joining day:
     earlier days count as absent".
5. **Change an email.** The root can change an Admin's email, and HR an employee's ("Change email").
   - The new email must be unused; an address outside the company domains gets a warning.
   - The verified mark is cleared and the person's sessions end.
   - The old address is told.
   - A waiting invitation is sent again to the new address.
   - It is in the audit log.
6. **"Send me a new link" right after an invitation.** The 60-second gap counts only "new link"
   requests, not the invitation itself.
7. **An HR Head with several sites must choose the site.**
   - The Create user form requires it, and the API answers 422 "Choose the site".
   - With one site it stays automatic.
   - Bulk import rows without a site are row errors when there is more than one.

**Tests (unit + smoke):** the SSO callback without the cookie is refused; the limit is shared across
two workers; the email change rules; the invite / new-link gap; the site choice.

### Open decisions (defaults proposed)
1. **Twilio** for the real test (default), or Meta WhatsApp only.
2. **Redis** for the shared limit (default), or a database table (no new service).
3. Blank joining day from self-registration, face record, SSO / SCIM: **today** (default) or blank.
4. Email change also by **HR for employees** (default), or by the root only for Admins.

### §22 as built (2026-11-19)
- **A (5185):** `docker-compose.5185.yml` points `TWILIO_API_URL` / `META_GRAPH_URL` at the real APIs
  (nothing is sent in Test mode). The real sends wait for your Twilio account and keys.
- **1 SSO:** migration `d7f9b1c3e5a8` (`sso_login_states.browser_hash`). `/api/sso/{id}/start` sets the
  HttpOnly cookie `hrms_sso` (SameSite=Lax, path /api/sso, 10 min); the callback needs it
  (`sso_wrong_browser`). States made before the update still work (no hash).
- **2 Rate limit:** `RATE_LIMIT_STORAGE_URI` (default `redis://redis:6379/0` in
  `docker-compose.prod.yml`, which gets a `redis:7-alpine` service); falls back to per-worker memory.
  `redis==5.2.1` is in `requirements.txt` (2026-11-19). Checked against a real Redis: 10 sign-ins
  split over two workers pass, the 11th is refused on both. Without Redis each worker counts on its own.
- **3:** RUNBOOK §5 b (the system root) and §13 (the go-live settings table).
- **4:** `location_service.joining_today()` for self-registration, platform SSO, the camera's new
  record and the AI assistant (SCIM already did); bulk import: a "Worth a look" warning per new row
  without a joining day (`Plan.warnings`, shown on the import page).
- **5:** `services/account_email.py`; `POST /employees/{id}/email` (HR; not their own) and
  `POST /system/admins/{id}/email` (root); the old email is kept as a face alias.
- **6:** the new-link gap counts only "new link" requests.
- **7:** `org_scope.scoped_site_ids`; Create user 422 "Choose the site" when an HR Head has more than
  one site; bulk import row error; the form requires the site.
- Tests: unit 914 (8 in `tests/test_open_items.py`, 1 SSO, 2 root/links). Smoke on 5195.

---

## 23. SMS from an Android phone (open source gateway) + WhatsApp from Meta, plan (for approval, 2026-11-20)

**Wanted:** real SMS and WhatsApp without a paid trial.
- **SMS:** an Android phone with its own SIM is the gateway. The open source app
  **"SMS Gateway for Android"** (capcom6, Apache-2.0) gives the phone an HTTP API; the HRMS asks it
  to send, and the phone sends from its SIM.
- **WhatsApp:** **Meta WhatsApp Cloud API**, already in the app (provider "meta"). Starting is free:
  Meta's test number, up to 5 verified recipients.

### A. SMS through the Android phone
- **The phone app** (you install it from its GitHub releases / F-Droid). Two ways:
  - **Local server** (default): the phone and the HRMS server on the same network; the HRMS calls
    `http://<phone IP>:8080/message`. Nothing goes through anyone's cloud.
  - **Cloud server:** the app's free relay (api.sms-gate.app); for a server that can't reach the
    phone. Optional.
- **Messaging page:** a new section, "SMS through an Android phone":
  - the phone's address, and the username and password the app shows (you type them; the password
    is kept sealed, like the other tokens)
  - "Send test SMS"
  - the sending limits
- **Per channel:** WhatsApp and SMS can come from different places, e.g. WhatsApp through Meta, SMS
  through the phone (today one provider does both).
  - "SMS through": the main provider (Twilio) / the Android phone / off.
  - Codes still go on WhatsApp AND SMS together (§19).
- **Delivery:**
  - The app sends back "sent / delivered / failed" to `POST /api/messaging/android/events`, signed
    with a secret. The Messaging log shows it.
  - Without that, the log says "handed to the phone".
- **Safety for the SIM:**
  - limits: 20 a minute and 300 a day by default, changeable
  - over a limit, codes go by WhatsApp / email only and HR sees a warning
- **When the phone is off or unreachable:** "failed: the SMS phone didn't answer". The code still
  went on WhatsApp / email. HR is told once an hour at most.

### B. WhatsApp through Meta (setup you do; small app changes)
- **You do:**
  1. developers.facebook.com: create an app and add WhatsApp. Meta gives a test number and a
     temporary token (24 h; make a permanent "system user" token later).
  2. Add +91 99536 75155 as a test recipient.
  3. Type the phone number ID and the token on the Messaging page.
- **App change:** a "Send test WhatsApp" that uses Meta's pre-approved `hello_world` template
  (no parameters), so the first message works before our templates are approved.
- **OTP on WhatsApp** needs our Authentication templates approved by Meta (`hrms_login_code`,
  `hrms_reset_code`, with the copy-code button). Until then the codes still arrive by SMS
  (the phone) and email.

### C. Limits to know
- **India:** a personal SIM sending OTPs in small numbers is fine for testing and a small factory.
  Operators may block a SIM that sends in bulk. A real launch at scale needs DLT and an SMS
  provider.
- **The phone:** it must stay on, charged, with the app running. Android may stop background apps:
  switch off battery optimisation for it.
- **Meta's free test number:** only for the 5 verified numbers. Real use needs your business
  verified on Meta and its own number.

### D. Files and tests
- **Backend:**
  - `services/messaging.py`: provider "android" for SMS; `sms_via`; limits; `deliver` for the phone
  - `routers/messaging.py`: settings fields, test SMS, the events endpoint
  - no migration (settings and the log already hold all of it)
- **Frontend:** the Messaging page section and "Send test SMS" / "Send test WhatsApp".
- **Mock:** a fake phone in the test stub (`/mock/android`).
- **Tests (unit + smoke):** send / failed / delivered; the limits; WhatsApp via Meta + SMS via the
  phone together for a code; the signed events; the phone unreachable; hello_world test.
- **Real test, with your OK on the day:** a test SMS and an OTP to +91 99536 75155 from your phone;
  WhatsApp once Meta is set up.

### Open decisions (defaults proposed)
1. The app: **SMS Gateway for Android, local server** (default); cloud server as an option.
2. **WhatsApp through Meta + SMS through the phone** at the same time (default).
3. Limits **20 a minute, 300 a day** (default).
4. Delivery reports through the app's **events** (default) or no reports.

### §23 as built (2026-11-20)
- `services/messaging.py`:
  - `provider_for(channel)` picks who sends each channel (test / meta / twilio / android); `sms_via`
    is provider / android / off; `phone_channels` and the message rows use it
  - `_android_send`: POST `<phone>/messages` (falls back to `/message` for older app versions), Basic
    auth, `id` = `hrms-<log id>`, `withDeliveryReport`
  - limits per minute and per day (`android_over_limit`); the phone unreachable tells HR once an hour
  - `refresh_android`: reads `GET <phone>/messages/{id}`: Delivered / Failed; a scheduler job every
    2 minutes; log status "delivered"
  - Meta's `hello_world` for the test message
- **Differs from the plan:** delivery comes from reading the phone back (polling), not from the app's
  webhooks: webhook signing isn't documented (the docs site wouldn't load; the README and the API spec
  were read), so the HRMS doesn't expose an endpoint for them.
- A provider chosen without its keys still writes a "failed: … not set" row (as before).
- Messaging page: an "SMS" section (through the provider / an Android phone / off; the address,
  username, password, limits), "Test WhatsApp" and "Test SMS".
- Test stub: a fake phone at `/mock/android` (`sms` / `test-sms-pass`; +15005550009 fails).
- Tests: unit 923 (9 in `tests/test_sms_phone.py`). Smoke on 5195 with the fake phone: test SMS; test
  WhatsApp refused when not set up; an OTP sign-in code by SMS through the phone, signed in.

---

## 24. An Indian SMS provider with DLT (for production), plan (for approval, 2026-11-20)

**Why:** in India, OTP SMS from a business must go through a licensed aggregator. The company,
the sender header and each message's template must be registered on DLT, or the operator drops
the SMS. The Android phone (§23) is for testing and small sites; this is the production way.

### A. What the client does (outside the app)
1. **Register on a DLT portal** (Jio, Airtel, Vi or Videocon / Tata) as a Principal Entity:
   company PAN / GST, letter of authorisation. This gives a **PE ID**.
2. **Register a header**, a 6-letter sender name such as `ACMEHR`. Messages then arrive as
   "VM-ACMEHR-S".
3. **Register the templates**, category Service Implicit for OTPs. The HRMS gives the exact text
   to register (B.4).
4. **Pick an aggregator** (MSG91, Gupshup, Kaleyra, Route Mobile, Twilio India...) and link the PE ID
   and header there. Many aggregators do the DLT paperwork for you.

### B. What the app gets
1. **"SMS through: Indian SMS provider (DLT)"** next to the provider and the Android phone (§23).
2. **Settings:** the PE ID, the header, and per message and language its **DLT template ID**. The
   aggregator's key is typed in by you and kept sealed.
3. **The aggregator:**
   - **MSG91**, built in (one of the most used in India).
   - **Generic HTTP** for any other: an address with `{to}`, `{text}`, `{template_id}`, `{header}`,
     `{pe_id}` filled in, GET or POST, and what a success answer looks like. No code change needed
     to use Gupshup, Kaleyra, etc.
4. **The exact texts:** the DLT template must match the SMS word for word. The Messaging page shows
   each SMS's text with `{#var#}` where the values go (code, name, date), in en / hi / ar, with
   "Download as Excel" to hand to whoever registers them.
   - Hindi / Arabic are sent as Unicode; their templates must be registered as Unicode.
5. **Only registered messages:** an SMS whose template ID is missing is not sent (it would be
   dropped anyway). It is logged "failed: no DLT template for login_code (hi)", and it still goes by
   WhatsApp / email.
6. **Delivery reports:** the aggregator's delivery callback where it has one (MSG91 does), otherwise
   "sent".
7. **Auto-fill on Android:** optional, a code SMS can end with the app hash for the SMS Retriever API.
   Not needed for the web portal.

### C. Files and tests
- `services/messaging.py` (provider "india", modes msg91 / generic), `routers/messaging.py`, the
  Messaging page section and the templates Excel.
- A fake aggregator in the test stub.
- **Tests (unit + smoke):**
  - the request carries the header, PE ID and template ID, with the right text
  - a missing template refuses and logs it
  - Unicode for Hindi
  - generic GET and POST with placeholders
  - the delivery callback
- **MSG91 detail:** its exact API fields are checked in its docs when building.

### Open decisions (defaults proposed)
1. **MSG91 built in + Generic HTTP** (default), or a different aggregator built in.
2. Which SMS need DLT templates: **only the codes** (OTP sign-in, Forgot password, 2-step, verify
   phone) (default), the other messages going by WhatsApp; or every event.
3. An SMS without a registered template: **not sent, logged** (default), or sent anyway.

### §24 as built (2026-11-20)
- `services/messaging.py`:
  - `sms_via = "india"`, provider "india"; the key sealed (`messaging_india_key`); `MSG91_API_URL`
    (the e2e stacks point it at the stub; 5185 at the real one)
  - `dlt_rows / dlt_text / dlt_vars`: the exact texts with `{#var#}` and the values in order, for
    login_code, reset_code and candidate_otp in en / hi / ar
  - **MSG91:** POST `/api/v5/flow` with `authkey`; `template_id` = MSG91's own template ID (its panel
    maps the DLT template, header and PE ID; per the MSG91 API spec they are not sent in the call);
    recipients `[{mobiles: "91…", VAR1…}]`; success `{"type":"success","message":"<request id>"}`
  - **Generic HTTP:** GET / POST (JSON or form) with `{to}`, `{to_plus}`, `{text}`, `{template_id}`,
    `{header}`, `{pe_id}`, `{key}`, `{unicode}` filled in (URL-encoded / JSON-escaped); success = 2xx
    and an optional text
  - a code without a template ID for its language: "failed: No DLT template for …", not sent; other
    messages never go by DLT SMS (WhatsApp instead)
- **Delivery reports:**
  - `POST /api/messaging/sms-report/<secret>` (public; the random secret in the address is the
    check; MSG91 status 1 = delivered, 2 / 16 / 17 / 20 / 25 = failed with `failureReason`)
  - `GET /api/messaging/dlt-templates.xlsx`
- Messaging page: "An Indian SMS provider with DLT" (aggregator, key, header, PE ID, the texts with a
  template ID per language, Download as Excel, the report address).
- **MSG91 details not in its docs** (Unicode flag, error JSON): the first real send is the check.
- Tests: unit 933 (10 in `tests/test_sms_india.py`). Smoke on 5195 with the fake MSG91: settings,
  the Excel, an OTP sign-in code by SMS (template + VAR1), signed in, the delivery report made it
  "delivered", a wrong report address 404.

---

## 25. Clear camera errors (off, network, password, path), plan (for approval, 2026-11-20)

**Today:** every camera problem shows the same text from the face model: "Can't open the camera.
Check its address, user name / password and network. Trying again in 900s." The model only knows
OpenCV / FFmpeg "did not open". It doesn't know why, and it waits up to 15 minutes between tries.

**Seen on 5185:**
- The two cameras point to the same address (`Channels/101` and `channels/101`).
- The address is a home / office network address (192.168.0.12). The model runs on a server on the
  internet (project-212), which can't reach such an address. So "can't open" is a network problem,
  not the camera.

### A. Face model (`Attendence/face/camera_worker.py`): find out why
When a camera doesn't open, a quick check (a few seconds) finds the reason, with a code and a plain
text:

| Check | Result | Code | Text |
|---|---|---|---|
| The address | can't be read / host unknown | `bad_address` | The camera address is wrong. |
| TCP to host:554, 3 s | no answer | `unreachable` | The camera isn't answering: it is off, or not on this server's network. 192.168.x / 10.x addresses work only from the same site. |
| TCP | refused | `port_closed` | The camera is on, but RTSP (port 554) is closed: turn RTSP on in the camera, or check the port. |
| RTSP DESCRIBE | 401 | `auth_failed` | The camera's user name or password is wrong. |
| RTSP DESCRIBE | 404 | `path_not_found` | The stream path is wrong (Hikvision: /Streaming/Channels/101). |
| RTSP | 200, but no video | `stream_failed` | The camera answers but its video won't open (codec / bandwidth). |
| Was running | the video stopped | `video_lost` | The video stopped HH:MM: the camera turned off or the network dropped. |

- **Retries:** 10 s, 30 s, 1 min, then every 2 min (today it doubles up to 15 min). A
  **"Retry now"** wakes it at once.
- **The camera view** gets `error_code`, `last_frame_at`, `next_try_at`, and `checked` (what was
  tried).
- **Note:** this model runs on project-212. The change is made in the code here and **you deploy it
  there**; I don't touch the server. Until then the HRMS shows the old text, as it does today.

### B. HRMS (Face Attendance, Devices, Live camera)
- **A badge per state:** Connected · Connecting · Offline · Wrong password · Wrong path ·
  Port closed · Video lost. Each with the plain text, **what to do**, the last time video came, and
  "next try in 40 s".
- **"Retry now"** button.
- **Live camera:**
  - the face model itself not answering → "The face model server isn't answering" (not a camera
    error)
  - a camera problem → the same clear text
  - the page keeps trying quietly and shows when it is back
- **The same camera twice** (the same address, letter case aside): a warning.
- **HR is told once** when a camera has been offline for 10 minutes, and when it is back (the
  device health job). The `device.offline` / `device.online` webhooks already exist.

### C. Tests (unit + smoke)
- **Model:** each reason, using a fake socket / RTSP server (unreachable, refused, 401, 404, 200).
- **HRMS:** the badges and texts per `error_code`; the old text from an old model still shown; the
  duplicate warning; Retry now; "model not answering" vs "camera".
- **Smoke on 5195:** the face stub returns each state.

### Open decisions (defaults proposed)
1. **Retries** 10 s → 30 s → 1 min → every 2 min (default).
2. **HR alert** after 10 minutes offline (default).
3. **I make the model change here, you deploy it on project-212** (default).

### As built (2026-11-20)
- **Face model** (`Attendence/face`, to be deployed on project-212 by you):
  - `utils/camera_check.py`: `diagnose(url)`. Standard library only. It does the address check, the
    host lookup, TCP (3 s), then one RTSP DESCRIBE with the address's own login (Digest MD5,
    SHA-256 or Basic). It returns `bad_address`, `unreachable` (plus a note for a local 192.168.x /
    10.x address), `port_closed`, `auth_failed`, `path_not_found` or `stream_failed`.
  - `camera_worker.py`: waits 10 s, 30 s, 1 min, then every 2 min (`CAMERA_RETRY_STEPS`).
    `auth_failed` waits 15 min instead, because cameras lock out after failed logins. A stream that
    stops gives `video_lost` with the time; a camera that opens but sends nothing gives
    `stream_failed`.
  - The view gains `error_code`, `reason`, `checked`, `next_try_at`, `down_since` and `can_retry`.
  - `POST /api/v1/cameras/{id}/retry` starts the waits again from 10 s.
  - Tests: `tests/test_camera_check.py` (a fake RTSP camera on 127.0.0.1) and
    `tests/test_camera_retry.py` (the real loop, with stand-ins where OpenCV isn't installed). 23 pass.
- **HRMS:**
  - `services/camera_status.py`: `describe()` gives the label, tone, text and what to do. An older
    model's text maps to "Can't connect" with the general checklist. Also `camera_key` and
    `same_cameras` for duplicates.
  - `GET /face/cameras` adds `status`, `same_as` and `can_retry`.
  - New `POST /face/cameras/{id}/retry` and `POST /devices/cameras/{id}/retry`. An older model
    without the route gives a clear 409.
  - Cameras gain `last_error_code` and `next_try_at` (migration `e9a1c3d5f7b2`). The health check
    stores them, and the outage alert uses the model's plain reason.
  - The HR alert after 10 minutes offline and when the camera is back already existed
    (`DEVICE_OFFLINE_MINUTES`).
  - The live view tells the face model server (`error_kind: "model"`) apart from the camera: HTTP
    403/404/5xx, no answer, timeout, dropped connection. The page keeps trying every 15 s while
    open.
  - Frontend: `components/CameraStatus.jsx` (badge, what is wrong, what to do, last video, a "next
    try in" countdown, Retry now, same-camera warning), used on Face Attendance and Devices.
  - Tests: `tests/test_camera_errors.py`, 23 tests. Unit total 956. The smoke test on 5195 (face
    stub) passed.
- **5185:** self sign-up is off (`ALLOW_SIGNUP: "false"` in docker-compose.5185.yml).

---

## 26. Payroll depth: the Razorpay Payroll gaps (items 1–7), plan (for approval, 2026-11-27)

**Why:** next to RazorpayX Payroll (razorpay.com/payroll, read 2026-11-27), our HR side is far wider,
but our payroll stops at "computed and exported". Razorpay also pays the salaries, tracks and files
the statutory dues, and issues Form 16. It also has salary structures, off-cycle runs, holds and a
bulk monthly sheet.

**Today, in the code:**
- `monthly_salary` is in effect the **basic**. HRA is a fixed 40 % of it (`payroll_service.py:214`,
  `:223`; `tax_declarations.py:346`), and TDS takes the month as `monthly_salary x 1.4`
  (`payroll_service.py:350`). There are no other components.
- **Employer ESI (3.25 %) is not computed**; only the employee's 0.75 %. So employer cost and CTC
  are short.
- There is **one `PayrollRecord` per person per month**, so no second (off-cycle) payment can exist.
- The bank file is one generic CSV (`statutory_files.py:108`). Gulf has WPS SIF files.
- Statutory outputs: PF ECR, the ESIC sheet, a 24Q **CSV** (not the return file format), and
  challans for **agencies only** (`ContractorChallan`).
- The yearly tax PDF is "for information"; the official Form 16 comes from TRACES
  (`tax_statement_pdf.py:1`).
- Bonus and deductions can be typed per person at compute time. There is no sheet for the month,
  and no way to correct paid days.

**Order of building:** D, G, F, E (inside our own payroll; no outside party), then A, B, C (banks,
government formats, signatures). Each part has its own gate: plan detail if needed, build, unit +
smoke tests.

### D. Salary structures and the CTC calculator (item 4)
1. **Structure templates**, per entity (India). Each template is a list of components:
   - **Kind:** earning, employer contribution (in CTC, not in gross), or benefit in CTC.
   - **Amount:** fixed; % of CTC; % of basic; % of gross; or the **balance** (special allowance takes
     what is left).
   - **Flags:** taxable, or exempt by rule (HRA by 10(13A) in the old regime; LTA and the like as
     declared); in PF wages; in ESI wages; paid by day (most) or fixed; shown on the payslip.
   - **Built-in lines:** Basic, DA / VDA (factories), HRA, Conveyance, Special allowance, employer
     PF, employer ESI, gratuity (4.81 % of basic) and LWF employer.
   - **Starter templates:** "Factory worker (Basic + DA)", "Staff (Basic 50 %, HRA, Special)", and
     "Today's rule (Basic + 40 % HRA)".
2. **Per employee:** an annual **CTC** and a template. The monthly breakup is worked out and saved,
   effective-dated, so pay revisions and job changes keep their history.
   - HR can override a line for a person; the override is audited.
3. **Payroll** pays each earning line by day, as basic is paid today:
   - **PF** on the lines marked PF wages.
   - **ESI** on the ESI wage lines, and the **employer ESI** is added (new field).
   - **TDS** on the real month total, replacing the 1.4 factor.
   - **Minimum wage** checked on Basic + DA.
4. **People without a structure** keep today's rule exactly (basic = `monthly_salary`, HRA 40 %).
   Daily, hourly, piece and stipend pay are untouched. Nothing changes until HR assigns a template.
5. **Checks** (warnings; an advisor confirms the rules):
   - **Labour Codes:** wages (Basic + DA + retaining allowance) below 50 % of the total; the excess
     counts as wages for PF / gratuity.
   - The balance line going negative.
   - The CTC under the grade's minimum (`PayGrade`).
6. **CTC calculator page:** CTC + template (+ state, regime) gives monthly / yearly lines, gross,
   employer cost, PF, ESI, PT, an estimated TDS and **take-home**. HR can try "what if" before an
   offer.
7. **Used by:**
   - **Offers:** `terms` gains the CTC and the breakup; the letter gets a salary annexure table.
   - **Pay revisions:** the new CTC gives the new breakup.
   - **Job changes; Day 1 hire:** the structure comes from the accepted offer.
   - **Payslip:** one row per line, plus employer contributions in a "Your CTC" box.
8. **Bulk:** the employee import gains `ctc` and `structure` columns.
9. **Gulf:** not in this part. Gulf keeps its contract allowances (housing, transport, …).

### G. Monthly inputs sheet ("bulk wizard") (item 7)
1. **One Excel per month** (entity / site filter), one row per person:
   - one-time **earnings** (bonus, incentive, other, each with a label)
   - one-time **deductions** (the existing kinds: canteen, uniform, fine, damage, other)
   - a **paid-days adjustment** (+ / − days with a reason, e.g. a day the camera missed)
   - **hold this month** (see F)
2. **Flow:** download the template, prefilled with this month's people → upload → **preview with
   errors per cell** (the `bulk_import` engine) → apply → the affected people are recomputed (draft
   only; final months are refused, as now).
3. **Data:**
   - `PayInput` (one-time earnings; deductions keep using `PayDeduction`)
   - `PayDayAdjustment` (days, reason, by whom)
   - every input is audited and shown as its own line on the payslip
4. **Also on screen:** the same inputs per person on the Payroll page, for one-off changes.
5. **Factory note:** a paid-days adjustment does **not** change attendance. It is a payroll line with
   a reason, so TimeGuard and the attendance registers stay true.

### F. Skip or hold a person's salary (item 6)
1. **Skip:** the person is left out of the runs for the chosen months and comes back on their own
   after that (e.g. a long unpaid absence). The run shows "skipped (till Mar 2027): reason".
2. **Hold payment:** computed and finalised as usual (PF / ESI / TDS stay right), but **left out of the
   bank file and payouts** until HR releases it (e.g. an absconding worker, a dispute).
   - On release, the money goes into the next payout batch or an off-cycle payment (E).
   - The payslip says "Held".
3. **Data:** `SalaryHold` (employee, kind skip / hold, from and to months or open-ended, reason, who,
   released when / by whom).
4. **Run payroll** and the monthly automatic run respect both. A list shows "On hold now", with the
   held total.

### E. Off-cycle payroll and one-time payments (item 5)
1. **More than one record a month:** `PayrollRecord` gains `run_kind` (regular / off_cycle), `pay_date`
   and a `label`. At most one regular record per person-month; off-cycle records are free.
2. **Off-cycle types:**
   - bonus / incentive
   - arrears only
   - reimbursements only (also used by "instant reimbursement" later)
   - a correction (missed pay)
   - releasing a held salary
3. **Tax and statutory:**
   - **TDS** on the lump sum: tax for the year with it, minus tax without it (the standard method).
   - **PF** on arrears of basic.
   - **ESI** per the ESI wage flag of the line (an annual bonus is not ESI wages; an incentive is).
   - **PT** not charged again in the month.
4. **No double pay:** the items it pays are stamped (as expenses, arrears and revision bonuses are
   today), and the next regular run doesn't pay them again. The regular run's TDS counts the
   off-cycle TDS already deducted.
5. **Flow:** pick people (or upload) → items → compute → finalise (same lock and reopen) → its own
   payslip ("Off-cycle: Diwali bonus") → into the bank file / payouts, the 24Q, Form 16 and the
   registers.

### A. Paying the salaries (item 1)
1. **Bank upload files** (no outside party; the quickest win):
   - presets for **HDFC, ICICI, SBI, Axis and Kotak** bulk salary upload, plus a **"custom layout"**
     (columns, order, separator, header / footer row, date format, same-bank vs NEFT / RTGS / IMPS
     code)
   - one file per batch: regular, off-cycle, released holds
   - held and cash-paid people are left out
   - **Note:** each bank tunes its layout per client agreement. The first real file is checked with
     the client's bank before use.
2. **Direct payout through a provider API** (the Razorpay way):
   - A **provider interface**, with **RazorpayX Payouts** built in (contacts, fund accounts, payouts;
     an `X-Payout-Idempotency` key per record). Other providers (Cashfree Payouts, a bank's
     connected-banking API) can follow on the same interface.
   - **Maker and checker:** HR creates the batch. **A different person approves it** with the 2-step
     code (§18), seeing the count, the total, the balance (when the API gives it) and people whose
     bank changed this month.
   - **Status per person:** queued → processing → processed (with **UTR**) / failed / reversed, from
     the provider's signed webhook plus a polling fallback. A failed one: fix the bank details, then
     retry only that one.
   - The payslip shows "Paid on 01 Dec, UTR …". There is a reconciliation report: computed vs paid
     vs failed.
   - **Optional bank account check** (penny drop) when an account is added or changed (Phase 14 F).
     The provider charges for each check.
   - Keys are typed in by you and kept sealed (secretbox), as for the SMS keys.
3. **Gulf:** stays on WPS SIF (paid through the bank / exchange house). Not in this part.
4. **Testing:** a fake RazorpayX in the test stub only. **No real money moves in tests.** The first real
   payout is made by you.

### B. Statutory dues: track, remind, file formats (item 2)
**What is not possible:** Razorpay pays and files as a registered intermediary. EPFO, ESIC and the
TDS portals have **no public API for paying or filing**. So in this part the app works out every
due, produces the portal files, tracks the challans and reminds people. The payment and upload
are done on the portals (or by your CA).
1. **Dues register** per entity, month and kind:
   - kinds: PF, ESI, TDS (salary), PT by state, LWF by state
   - for each: the amount **due** (from finalised records, off-cycle included), the **due date**, the
     amount **paid**, and the status due / paid / late / short-paid
   - challan details: PF TRRN, ESI challan no., TDS **CIN** (BSR code + date + serial), PT receipt;
     each with the receipt file
   - The agency challans stay as they are and show in the same list
2. **Calendar and reminders:**
   - due dates: PF / ESI on the 15th; TDS on the 7th (March: 30 April); 24Q 31 Jul / 31 Oct /
     31 Jan / 31 May; Form 16 by 15 June; PT / LWF per state (from the rates table)
   - a "Due this week" tile, and notifications to payroll HR 3 days before, on the day, and when
     overdue
   - an **estimated late cost** at configurable rates: TDS interest per month or part, the 234E late
     fee, PF / ESI interest and damages (an advisor confirms the rates)
   - **"Rates last reviewed"**: a reminder each April / October to check the statutory rates table
     (the app can't learn of law changes by itself)
3. **Files in the portals' formats:**
   - **24Q as the return text file** (Protean / NSDL file format, deductee rows linked to the CINs,
     Annexure II in Q4), ready for the free **FVU** tool. You validate it and upload it.
   - the **ESIC monthly contribution** upload in the portal's template (check against today's sheet)
   - **PF ECR** as today, checked against the current ECR layout
   - **PT:** a summary by state and month. State-specific return forms only on request.
4. **Cross-checks:**
   - TDS deducted vs deposited
   - PAN missing or invalid (20 % TDS rule warning)
   - UAN / IP missing for someone with PF / ESI

### C. Form 16 (item 3)
1. **Part A:** HR uploads the **TRACES** Part A files (a zip or single PDFs). They are matched to
   people by **PAN + TAN + year**, and the unmatched ones are listed.
2. **Part B:** generated in the prescribed layout (Rule 31; checked against the current notification
   when building) from finalised payslips (off-cycle included), declarations, the regime and the
   previous employer. Today's statement code (`tax_declarations.statement`) is reused.
3. **Merge and sign:** Part A + Part B as one PDF per person, then signed by the company's authorised
   signatory. How it is signed is a decision (below):
   - **(a) default:** a **small Windows signing tool** for the signatory's **USB DSC token**. It gets
     the batch, signs on that PC (PKCS#11) and uploads the results, so the key never leaves the
     token. It is a new tool, not the activity agent.
   - **(b)** a `.pfx` certificate on the server, signed there with `pyHanko`. Only if the client has
     one; most DSCs are now token-only.
   - **(c)** Aadhaar **eSign** through a licensed provider (paid per signature). Whether it is
     accepted for Form 16 is to be confirmed by your CA first.
4. **Publish:** the signed PDF goes to the employee's **My Tax** and the vault, and to **alumni** for
   people who left, with an email / WhatsApp "Form 16 is ready". A reminder before 15 June.

### Data and files (one migration per part)
- **D:**
  - `salary_structures`, `structure_components`, `employee_salary` (effective-dated breakup)
  - `PayrollRecord.earning_items` / `employer_items` (JSON) and `employer_esi`
  - `services/salary_structure.py`, `routers/salary.py`
  - pages: **Salary structures** and the **CTC calculator**
- **G:** `pay_inputs`, `pay_day_adjustments`; a new `monthly_inputs` kind in `bulk_import`.
- **F:** `salary_holds`.
- **E:** `PayrollRecord.run_kind`, `pay_date`, `label` (a unique index on regular person-month),
  `offcycle_runs`.
- **A:**
  - `payout_batches`, `payouts`, `bank_file_layouts`
  - `services/payouts.py` (provider interface + RazorpayX)
  - `services/bank_files.py`
- **B:** `statutory_dues`, `statutory_challans`; `services/statutory_dues.py`; the 24Q text writer in
  `services/tds_return.py`.
- **C:** `form16_docs`; `services/form16.py`; the signing tool in `tools/form16_signer/`.
- **Pages:** the Payroll page gains the tabs **Monthly inputs**, **Holds**, **Off-cycle** and
  **Payouts**. The Compliance page gains **Dues and challans** and the **calendar**. Tax admin gains
  **Form 16**.

### Testing (unit + smoke, as agreed)
- **D:**
  - each amount rule; balance line; employer ESI
  - TDS on the real month vs the old 1.4 rule
  - people without a structure give byte-identical results to today (a regression set from the
    current tests)
  - Labour Code 50 % warning; CTC calculator figures; offer annexure
- **G:** template, errors per cell, apply → recompute, final months refused, payslip lines.
- **F:** skip and auto-resume; hold left out of the bank file; release into a batch.
- **E:**
  - two records in a month; lump-sum TDS
  - no double payment of stamped items
  - regular TDS counts off-cycle TDS
  - 24Q / registers include it
- **A:**
  - each bank preset's file; custom layout
  - maker ≠ checker; 2-step code; idempotency on retry
  - webhook signature; failed → retry; UTR on the payslip (fake RazorpayX)
- **B:**
  - dues equal the finalised records; due dates and late status
  - the 24Q text file passes the format rules (checked with FVU by hand once)
  - reminders
- **C:**
  - Part A matching by PAN; Part B figures; merge
  - signing with a test certificate (pyHanko)
  - the tool's upload, using a fake token in tests
- **Smoke on 5195** for each part.

### Open decisions (defaults proposed)
1. **Order:** D → G → F → E → A → B → C (default), or the money parts (A) first.
2. **Payout provider:** **RazorpayX Payouts built in + bank files for any bank** (default), or a
   different provider (Cashfree, or the client's bank API) built in.
3. **Approving a payout batch:** **a second person with the 2-step code** (default), or the same HR
   with the code.
4. **Bank account check (penny drop):** **off, can be turned on** (it costs per check) (default), or
   on for every new / changed account.
5. **Form 16 signing:** **(a) the Windows tool with the USB token** (default), (b) `.pfx` on the
   server, or (c) Aadhaar eSign.
6. **PT returns:** **summary by state only** (default), or named state forms (say which states).
7. **Structures for Gulf entities:** **not now** (default), or in D as well.

### Size
D is the largest (it touches payroll, tax, offers, revisions and the payslip). Then A and C (outside
parties), E, B, and G and F (small). 7 gated parts, each about the size of a Phase 14 part (14 A … 14 F).

### 26 D: as built (2026-11-27; approved with the defaults)
**Before building:** all four docs, the backend and the frontend were read again and checked against
RazorpayX Payroll. Findings outside D, left for their own parts:
- The ECR uses the full basic as EPF wages, while PF is deducted on the ₹25,000 ceiling, so EE in the
  file differs from the PF deducted when basic is over 25,000. A test asserts today's behaviour; it
  needs your decision.
- Run payroll recomputes without the bonus typed at compute time (part G's stored inputs fix it).
- The HTML payslip's total deductions is wrong when expenses are paid back (the PDF is right).

**How pay is held (one deviation from the plan):**
- `monthly_salary` stays the one dated pay figure, so job changes, pay revisions, arrears and
  `pay_in_month` keep working unchanged. For someone on a structure it means the **monthly gross**.
  The template splits it, and the CTC follows from it.
- Instead of a saved, effective-dated breakup per person, a person's **structure is dated by payroll
  month** (`employee_salary_structures`). The lines are recomputed from the gross. Editing a template
  changes the split from the next month computed; final months are locked as before.
- Putting someone on a structure (or back on today's rule) records an applied, dated pay change
  (`source = "structure"`) because the meaning of `monthly_salary` changes. Months before it are still
  paid on the old figure. A month that is already final is refused (409).
- Dropped from the plan: "% of gross" lines (circular with the balance line) and a "taxable" flag.
  Exemptions stay with the declarations (HRA by 10(13A)).

**Backend**
- **Models:**
  - `models/salary.py`: `SalaryStructure` (components JSON) and `EmployeeStructure` (from year/month,
    overrides).
  - `PayrollRecord` gains `structure_id`, `earning_items`, `employer_items`, `employer_esi`, `pf_wages`,
    `esi_wages`.
  - `Candidate` gains `salary_structure_id` and `ctc_annual`.
  - Migration `f3b5d7e9a1c4` (head).
- **`services/salary_structure.py`:**
  - `clean_components`: one Basic, one balance line; statutory lines only for employer PF / ESI / LWF.
  - `compute(components, gross, ctx, overrides)` solves the % of CTC lines and the CTC together.
  - `gross_for_ctc`: bisection. Just over the ESI limit it takes the higher gross (no ESI).
  - `take_home`: PF, ESI, PT averaged over the year, TDS on 12 × gross.
  - `assign`, `change_ctc` (a pay change in Job changes), `employee_view`, `calculator`, `offer_pay`,
    `offer_table`.
  - `wages_monthly` and `record_wages`: Basic + DA for the other rules.
- **Starter templates** (made on first use): Factory worker (Basic as balance, DA, HRA 5 %), Staff
  (Basic 50 % of CTC, HRA 40 % of basic, Special = balance), Today's rule (Basic + 40 % HRA).
- **Payroll** (`payroll_service.calculate`), for monthly pay in India on a structure:
  - each earning line is paid by day at the pay in force that day
  - PF on the PF lines (plus arrears of them); ESI on gross less the non-ESI lines
  - TDS: the real month instead of × 1.4; HRA exemption on Basic + DA
  - overtime rate and minimum wage on Basic + DA
  - the employer's lines on the record
- **Employer ESI 3.25 %** is now computed for everyone with ESI and is in the journal (debit employer
  contributions, credit ESI payable).
- **Uses wages (Basic + DA) on a structure:**
  - minimum wage, leave encashment, gratuity in F&F
  - the statutory bonus (eligibility and bonus wages)
  - the factory dashboard's OT estimate
  - `tax_declarations` estimate and annual figures
- **Arrears on a structure** are on the whole gross; the PF part goes to PF wages
  (`job_changes._structure_arrears`).
- **Files:** the ECR uses `pf_wages` and the ESIC sheet uses `esi_wages` for records on a structure.
  Others are unchanged.
- **Payslip PDF:** the structure's lines and a "Paid by the company (part of your CTC)" box, in en / hi / ar.
- **Offers:**
  - A candidate can be offered a CTC on a structure; `monthly_salary` becomes the gross.
  - The letter's salary table comes from the structure. Without one it now shows payroll's real rule
    (Basic + 40 % HRA = Gross) instead of the old 50 / 20 / 30 "CTC" split, which didn't match payroll.
  - The appointment letter does the same.
  - Day 1 hire puts them on the structure from the joining month.
- **Bulk import:** the employees import gains `salary_structure` and `ctc` columns, for new people only.
- **Routes:** `routers/salary.py` (`/api/salary/*`, pay HR only; a person may read their own).

**Tests:** `tests/test_salary_structure.py`, 45 tests.


### 26 G: monthly inputs sheet, detailed plan (for approval, 2026-11-27)

**Why:** the one-time items of a month (a festival bonus, an incentive, a fine, a day the camera
missed) are typed one person at a time today, in three places:
- **Bonus and "other deductions"** are typed on Payroll → One employee. They are **not stored**: the
  next Run payroll recomputes the month without them, so they vanish.
- **Fines, damage, uniform, canteen, other** are added one by one on Compliance → Loans & deductions
  (`PayDeduction`, kept within the Payment of Wages Act limits by `plan_deductions`).
- **Paid days** can't be corrected at all. The only way is to change attendance, which also changes
  the registers and TimeGuard.

Razorpay's "Bulk Wizard" does all of it from one sheet. G gives the same: **one Excel for the whole
month**, plus the same inputs on screen per person, all **stored**, so every recompute and every run
pays them.

#### 1. What a month's inputs are
| Column in the sheet | What it does | Stored as |
|---|---|---|
| Bonus | A one-time bonus (festival, performance) | `PayInput` kind `bonus` → the record's Bonus |
| Incentive | A one-time incentive (besides the shop floor's production incentive) | `PayInput` kind `incentive` |
| Other earning + its label | Anything else paid once (e.g. "Night allowance Oct") | `PayInput` kind `other` |
| Fine, Damage, Uniform, Canteen, Other deduction (+ note) | One-time deductions | `PayDeduction`, the existing kinds |
| Paid days + / − and the reason | Corrects the paid days (e.g. +1: camera missed the day; −0.5: left early, not punched) | `PayDayAdjustment` |

- **Earnings** go into gross: taxable, not PF wages, in ESI wages as today (decision 3). On the
  payslip, one line each.
- **Deductions** are inside the existing limits: fines at most 3 %, all deductions at most 50 %.
  What doesn't fit is reported, as today.
- **Paid days:**
  - Change the month's paid days by half-day steps, never below 0 or above the days in the month.
  - Monthly pay and stipends: each structure line is paid by the new days (26 D), today's rule
    likewise. Daily pay: rate × days. Hourly and piece-rate pay: refused (correct the hours or
    production instead).
  - LOP days change to match.
  - The payslip shows "Paid days adjusted +1: camera missed 14 Oct".
  - **Attendance is not changed:** the registers, muster roll and TimeGuard keep what was recorded.
- **Hold this month** is a column added by F, not G.

#### 2. The sheet: download, fill, upload
1. **Payroll → Monthly inputs**: pick the month, and a company or site (optional).
2. **Download sheet**: one row per person paid that month (the same people Run payroll takes).
   - Code and name are filled in, plus **what is already entered** for the month, so download → edit →
     upload works.
   - Final people are marked "final: reopen first" and their row is locked.
3. **Upload** → **preview**, nothing saved yet:
   - errors per cell (unknown code, not a number, a reason missing, days out of range, the month
     already final for that person, hourly / piece pay with a days change)
   - per person: what is **added / changed / cleared**, and the month's totals
   - warnings that still let it import (e.g. a bonus over 50 % of the monthly gross: "check the amount")
4. **Apply**:
   - all-or-nothing (default) or only the good rows, as the other imports
   - each row **replaces the sheet's own inputs** for that person and month: a blank cell clears what
     an earlier sheet set (decision 1). Inputs added on screen are kept.
5. **Afterwards**: people whose month is already computed (draft) are **recomputed** at once
   (decision 5), with a progress bar like Run payroll. The rest are picked up by the next run.

Built on the import engine (`bulk_import`: the reader, the checks per cell, the preview), as a new
service because it needs a month and a scope.

#### 3. On screen, per person
- **Payroll → One employee:** a "This month's inputs" box above the result. Add, edit or remove a
  bonus, incentive, other earning, deduction or paid-days change, then compute.
- The **Bonus / Other deductions** boxes of the compute form now **save** inputs (decision 2). This
  fixes the "run wipes the bonus" problem.
- Compliance → Loans & deductions keeps working (same `PayDeduction` rows) and shows where each came
  from (screen / sheet).
- A final month: inputs can't be added or removed (409 "reopen first"), as with compute today.

#### 4. Records and reports
- **The payroll record:**
  - gains `input_items` (`[{id, kind, label, amount}]`), and `paid_days_adjustment` with its reason
  - bonus inputs go into the existing `bonus` column, so the bonus register and the reports still
    read it
- **Payslip** (screen and PDF, en / hi / ar): one line per input, the days note.
- **Run payroll Excel:** new columns Inputs (earnings), Inputs (deductions), Days adjusted.
- **A "Monthly inputs" register** (Excel): every input of the month, with who entered it, when, and
  from where.
- **Audit:** every add, change and removal is logged (the sheet as one entry, with its counts).

#### 5. Data (one migration)
- `pay_inputs`: employee, year, month, kind (bonus / incentive / other), label, amount, note,
  source (screen / sheet), created by / at.
- `pay_day_adjustments`: employee, year, month, days (±, half-day steps), reason, source, created
  by / at. One per person-month.
- `pay_deductions` gains `source` (screen / sheet; existing rows = screen).
- `payroll_records` gains `input_items`, `paid_days_adjustment`, `paid_days_note`.

#### 6. API
- `GET  /payroll/inputs?year&month&entity_id&location_id`: the month's inputs, by person
- `GET  /payroll/inputs/sheet.xlsx?…`: the prefilled sheet
- `POST /payroll/inputs/check?…`: the preview (file upload)
- `POST /payroll/inputs/import?…&mode=all_or_nothing|valid_only`: apply, then recompute the drafts
  (returns a progress id)
- `POST`, `PUT`, `DELETE /payroll/inputs/{employee_id}/{year}/{month}/…`: one input on screen;
  the days change likewise
- `GET  /payroll/inputs/register.xlsx?year&month`
- All pay HR only (`require_pay_hr`, scoped by company as everything else).

#### 7. Tests (unit + smoke, as agreed)
- **Unit:**
  - inputs paid on compute **and on a run** (the old bug)
  - bonus into Bonus; incentive / other as lines
  - deductions within the limits
  - days +1 / −0.5 for monthly, structure, daily and stipend pay; hourly refused; capped at 0 and the
    month's days
  - attendance untouched
  - a final month refused
  - the sheet: prefill round trip, errors per cell, replace vs keep-screen inputs, blank clears,
    all-or-nothing vs good rows
  - drafts recomputed after apply
  - the payslip PDF lines
- **Smoke on 5195:** download the sheet, fill two people, upload, preview, apply, see the payslips.

#### Open decisions (default first)
1. **Uploading a sheet again replaces the sheet's own inputs** for the people in it (a blank cell
   clears) (default), or it only adds.
2. **The compute form's Bonus / Other deductions are saved as inputs** (default), or they stay
   one-off as today.
3. **Bonus and incentives count in ESI wages, as today** (default), or a bonus is left out of ESI
   wages (the ESI Act leaves out an annual bonus; an advisor confirms).
4. **Paid-days changes for monthly, daily and stipend pay only** (default), or also hourly (as
   hours).
5. **After applying, drafts already computed are recomputed at once** (default), or left for the next
   Run payroll.
6. **Pay HR only** (default), or managers may also propose their team's inputs for HR to approve.

#### Size
Small to medium: one migration, one service, about 8 routes, a Payroll tab and a box, payslip lines.
About half of 26 D.

### 26 G: as built (2026-11-27; approved with the defaults)
- **Models:**
  - `models/pay_inputs.py`: `PayInput` (bonus / incentive / other, with a source of screen or
    sheet) and `PayDayAdjustment` (one per person-month, half-day steps, with a reason).
  - `pay_deductions.source`.
  - `payroll_records` gains `input_items`, `paid_days_adjustment` and `paid_days_note`.
  - `payroll_runs.only_ids`: a run of just the drafts a sheet changed.
  - Migration `a4c6e8f0b2d5` (head).
- **`services/monthly_inputs.py`:** `payroll_inputs` (what payroll reads); `add_input`,
  `update_input`, `delete_input`, `set_days`; `save_compute_form`; `template`, `read`,
  `check`, `apply`, `register`.
- **Payroll** (`payroll_service.calculate`):
  - Bonus inputs go into Bonus; incentive and other go into `input_items` and gross.
  - The paid-days correction is applied after the day loop, kept within the days employed. Monthly
    and stipend pay change `paid_days`; daily pay changes the days worked. Pay that changes within
    the month gets the extra days at the last day's pay. LOP days change to match.
  - Hourly and piece-rate pay ignore it, with a note. Attendance is never touched.
- **The compute form's Bonus / Other deductions** are saved as the month's inputs (decision 2). 0
  leaves what is there, so an AI or MCP compute with defaults can't wipe them. This fixes the
  "Run payroll drops the bonus" problem.
- **The sheet:**
  - **Download:** prefilled with what earlier sheets set. Screen inputs are listed in their own
    column and kept, and final people are marked.
  - **Check:** errors per cell: unknown code, not in that month, a duplicate row, final, an amount
    that isn't a number, other earning without a label, days not in half-day steps or over 31,
    days without a reason, hourly or piece pay. A person without a code and nothing filled in is
    skipped.
  - **Preview:** added / changed / cleared for each person, and the month's totals.
  - **Apply:** each row replaces that sheet's earlier inputs (decision 1).
  - **Afterwards:** payslips already computed but not final are recomputed by a background run of
    just those people (decision 5).
  - Your own row is refused; another HR person enters your pay inputs.
- **Final months are locked** for inputs and for Compliance → deductions (409 "reopen it first").
- **Payslip PDF:** the input lines and "Paid days adjusted +1" in en / hi / ar. The Run payroll
  Excel gains Bonus, Inputs, Deductions and Days adjusted columns. A new monthly inputs register
  (Excel).
- **Routes:** `routers/pay_inputs.py` (`/api/payroll/inputs/*`, pay HR), registered before the
  payroll router (`/payroll/{employee_id}`).
- **Tests:** `tests/test_monthly_inputs.py`, 12 tests.

### 26 F: skip or hold a salary, detailed plan (for approval, 2026-11-27)

**Why:** there is no way today to keep one person out of a month (a long unpaid absence), or to stop
paying someone whose pay must wait (an absconding worker, a dispute, missing bank details). The only
workaround is to leave their payslip as a draft, which also keeps it out of PF / ESI / TDS.

#### 1. Two kinds
| | Skip | Hold payment |
|---|---|---|
| Payroll | **Not computed** for those months | Computed and finalised as usual: PF / ESI / TDS are right |
| Run payroll | Listed as "Skipped till Mar 2027: <reason>" | Listed as "On hold" |
| Bank file and cash register | Not there (no record) | **Left out** until released |
| ECR / ESIC / 24Q / registers | Not there | **There** (the wages are earned and the dues are owed) |
| Payslip | None | Shown with "Payment on hold" (the reason is not shown to the worker) |
| Ends | **On its own** after the last month | When HR **releases** it |

- **The hold record:** months from / to (to is open-ended for a hold, required for a skip), a reason,
  who and when. Releasing it records who, when and a note.
- **Release:** the held months' net pay goes into a **"Released salaries" bank file** (Compliance →
  Monthly files, by release date). Once part A exists, it goes into the next payout batch instead,
  or an off-cycle payment (E). Released records are marked so they are never paid twice.
- **"On hold now":** a list on Payroll with each person, the months, the held total and how long it
  has been held. HR gets a reminder for a hold older than 60 days (decision 3).
- **Checks:**
  - A skip can't cover a month already computed final, and a hold can't start in a paid month.
  - Months overlapping another hold are refused.
  - Your own salary can't be held or skipped by you.
- **Sheet (G):** a "Hold this month" column (yes / blank) puts a one-month hold, with the reason in
  the days-reason style column "Hold reason".
- **Audit:** every hold, skip and release is logged. The worker is not messaged (decision 2).

#### 2. Data, API, tests
- **Data:**
  - `salary_holds`: employee, kind (skip / hold), from year-month, to year-month (or null), reason,
    created by / at, released at / by, release note.
  - `payroll_records.released_at` (a held month paid out later).
- **API:**
  - `GET /payroll/holds?active=`
  - `POST /payroll/holds`
  - `POST /payroll/holds/{id}/release`
  - `DELETE /payroll/holds/{id}` (before any month of it is computed)
  - `GET /compliance/released-salaries.csv?from&to`
- **Tests:**
  - a skip leaves the run and comes back on its own
  - a hold is in the ECR but not in the bank file
  - release puts it in the released file, once
  - overlaps refused; a final month refused
  - the sheet column
  - smoke on 5195

#### Open decisions (default first)
1. **Skip = not computed at all** (default), or computed with zero pay.
2. **The worker is not told about a hold; the payslip says "Payment on hold"** (default), or a message
   is sent too.
3. **HR reminder after 60 days on hold** (default), or another number.

#### Size
Small: about a third of 26 D.

### 26 E: off-cycle payroll, detailed plan (for approval, 2026-11-27)

**Why:** today a person has **one payroll record per month**. So a Diwali bonus paid on 20 Oct, a
missed salary corrected mid-month, or a held salary released can't be paid on its own: it has to wait
for the next month's run. Razorpay runs "regular and off-cycle payroll".

#### 1. What an off-cycle payment is
- A **separate payslip** in a month, with a **label** ("Diwali bonus 2026") and a **pay date**,
  besides the regular one.
- **Types:**
  - bonus / incentive (one amount or a % of the monthly gross)
  - arrears now (pending arrears of a job change, instead of waiting for the next month)
  - reimbursements now (approved expense claims): the basis of "instant reimbursement" (N)
  - a correction (an amount with a reason)
  - a released hold (F)
- **People:** pick them, filter by company / site / department, or upload (a code + amount sheet,
  the G engine).
- **Flow:** create (draft) → compute → check the warnings → **finalise** (same lock and reopen as the
  monthly payslips) → its payslip, bank file / payouts, statutory files and registers.

#### 2. Pay rules
- **TDS:** the lump sum is taxed by the standard method: the year's tax with it, minus the year's tax
  without it. The regular month's TDS then counts the TDS an off-cycle already took.
- **PF:** only on arrears of PF wages (bonus and incentive are not PF wages).
- **ESI:** as the line's ESI rule (decision 3 of G applies to bonuses).
- **PT and LWF:** not charged again in the month. Deductions and loans are not taken off-cycle.
- **Gross for the year** (Form 16, 24Q, the bonus register) counts both.

#### 3. No double pay
- An item an off-cycle pays (an expense claim, an arrears change, a revision bonus, a released hold)
  is **stamped with that record's id**, not just the month, so the regular month never pays it again.
  Reopening the off-cycle releases them.
- The regular compute skips items stamped to an off-cycle record.

#### 4. What changes in the code (one record per month no longer holds)
`payroll_records` gains `run_kind` (regular / off_cycle), `label`, `pay_date`, `offcycle_id`. A unique
index allows only one regular record per person-month. About 35 places read payroll records; each is
put in one of three groups:

| Group | Places | Off-cycle records are |
|---|---|---|
| **One per month** (the regular payslip) | `compute_payroll`, the finalise lock, arrears (`compute_arrears`), Payroll → One employee, `PayrollRun`, the inbox, alerts | left out (`run_kind = regular`) |
| **Totals** | TDS so far, 24Q, Form 16 / tax statement, the bonus register, the accounting journal, report builder, analytics, public API | added in |
| **Per person in a month file** | ECR, ESIC, registers | **added to the person's regular line** (one ECR line per UAN a month) |
| **Lists** | My payslips, alumni, the employee page, the bank file | shown as their own rows / lines |

#### 5. Data, API, tests
- **Data:**
  - `offcycle_runs`: label, kind, pay date, year, month, company / site, status, created by.
  - `payroll_records`: `run_kind`, `label`, `pay_date`, `offcycle_id`.
  - Stamps by record id: `expense_claims.paid_record_id`, `job_changes.arrears_record_id`,
    `pay_revision_lines.bonus_record_id`.
- **API:** `GET` / `POST /payroll/off-cycle`, `GET /payroll/off-cycle/{id}`, `POST …/people` (add,
  upload), `POST …/compute`, `POST …/finalise`, `POST …/reopen`, `GET …/{id}.xlsx`.
- **Pages:** Payroll gains an **Off-cycle** tab (list, new, people, compute, finalise). Payslips show
  the label and pay date.
- **Tests:**
  - two records in a month; only one regular
  - lump-sum TDS (with minus without); the regular TDS counts it
  - no double pay of each stamped item, and reopen releases them
  - ECR / ESIC add it to the person's line
  - 24Q, bonus register and journal include it
  - the payslip
  - smoke on 5195

#### Open decisions (default first)
1. **TDS on an off-cycle by the "with minus without" method** (default), or a flat 10 % as some
   payrolls do (not the law's method).
2. **Deductions and loans are not taken off-cycle** (default), or they are.
3. **One type per off-cycle run** (default: simpler to read and audit), or mixed types in one run.

#### Size
Medium to large: about the size of 26 D, because of the ~35 places in §4.

### 26 F: as built (2026-11-27; approved with the defaults)
- **Models and migration:** `SalaryHold` in `models/pay_inputs.py` (skip / hold; from and to months;
  reason; source screen / sheet; released at, by and note; reminded at). `payroll_records` gains
  `payment_status` (held / released) and `released_at`. Migration `b6d8f0a2c4e7`.
- **`services/salary_holds.py`:**
  - payroll reads `skip_for`, `hold_for` and `payment_status_for`
  - the page uses `create`, `release`, `remove` and `listing` (with the net pay held so far)
  - `released_rows` builds the released file; `remind` sends the 60-day reminder from the 07:00
    daily job
- **Skip:** `compute_payroll` raises `SkippedMonth`, so Run payroll lists the person as "skipped" and
  not as failed. The compute screen answers 409 with the reason.
- **Hold:**
  - The payslip is computed and finalised as usual, with the warning "Payment on hold".
  - `statutory_files.to_pay` keeps it out of the NEFT and cash files and the Gulf WPS, Qatar, Oman,
    bank and Mudad files. ECR, ESIC, contributions and registers still include it.
  - **Release** marks the held payslips "released". They are paid only by
    `GET /payroll/holds/released.csv?start&end`, never by the month's own file again.
  - An open-ended hold is closed at the release month.
- **Refused:**
  - a month already final
  - holds that overlap
  - your own salary
  - a skip without an end month
  - removing a hold once a month of it is computed (release it instead)
- **The G sheet:** new "Hold this month" and "Hold: reason" columns make, keep or remove a one-month
  hold.
- **Payslip PDF:** "Payment on hold" in en / hi / ar.
- **Routes:** `routers/salary_holds.py` (`/api/payroll/holds`).
- **Tests:** `tests/test_salary_holds.py`, 7 tests.

### 26 E: as built (2026-11-27; approved with the defaults)
- **Models and migration:**
  - `OffCycleRun` (`models/payroll.py`).
  - `payroll_records` gains `run_kind` (regular / off_cycle, default regular), `offcycle_id`,
    `label` and `pay_date`.
  - Record-level stamps: `expense_claims.offcycle_record_id`, `job_changes.arrears_record_id`.
  - Migration `c8e0a2b4d6f9` (head).
- **`services/offcycle.py`:**
  - The payroll month is the pay date's month.
  - **Kinds:**
    - bonus: an amount, or a % of a full month's gross (`payroll_service.full_month_of`)
    - arrears now: `job_changes.offcycle_arrears`
    - expense claims now: `expenses.offcycle_items`
    - correction: an amount and a label
  - **Pay:** TDS by `income_tax.lump_sum_tds` (the year's tax with the payment minus without it). PF
    only on arrears of PF wages, within what the regular payslip left of the ceiling. ESI if the
    month's regular payslip has ESI. No PT, LWF, deductions or loans.
  - Finalise and reopen reuse `payroll_run.finalise` / `reopen` (claims are marked paid, the webhook
    fires). Each person is told.
- **No double pay:**
  - The regular month leaves out claims and arrears stamped to an off-cycle record (`_paid_by`,
    `_arrears_rows`). Removing a person releases them.
  - The regular month's TDS counts this month's off-cycle payslips (`income_tax.monthly_tds`).
- **One payslip per month no longer holds:**
  - **One-per-month readers** take `run_kind = "regular"`:
    - compute and its lock; F&F; the bonus register; letters
    - arrears; the factory dashboard; the inputs and holds
    - analytics; reviews; alerts; the tax estimate
  - **Totals** include both: 24Q, the tax statement (summed per month), report builder, public API.
  - **Monthly files:** `statutory_files.month_rows` gives one row per person, with the off-cycle
    payslips in `Row.extra`. The ECR (gross and PF wages), ESIC and the journal add them. The month's
    NEFT and cash files pay the regular one only. An off-cycle run has its own bank file
    (`/payroll/off-cycle/{id}/bank.csv`).
- **Deviations:**
  - "A released hold" is not an off-cycle kind: F's released salaries file pays it, so the payslip
    isn't counted twice.
  - "One regular payslip a month" is enforced in the code, not by a database index: existing data
    was not checked for duplicates.
- **Payslip PDF:** the off-cycle label and pay date under the period.
- **Routes:** `routers/offcycle.py` (`/api/payroll/off-cycle`).
- **Tests:** `tests/test_offcycle.py`, 6 tests. Unit total 1,113.

### 26 A: paying the salaries (bank files and payouts), detailed plan (for approval, 2026-11-27)

**Why:** today the app makes one generic NEFT CSV per month, plus the off-cycle and released-salary
files from E and F. Someone then re-keys or reformats it for their bank, uploads it, and nobody records
in the app who was paid, when, or what failed. Razorpay pays the salaries itself. A gives both ways:
1. **Bank upload files** in the client bank's own layout (no outside party needed).
2. **Direct payout** through RazorpayX.

Either way the pay goes through an **approved payment batch**: one person prepares it, a second
person approves it, and it records who was paid.

#### 1. What can be paid (the sources)
A batch takes one source; only what is **final** and **not paid yet**:
- **A month's salaries:** regular payslips, by company or site. Held and released salaries are left
  out (F). Cash-paid people go to the cash register as today.
- **An off-cycle run** (E), once final.
- **Released salaries** (F), released in a date range.
- **Guard:** a payslip can be in only one batch that is not failed or cancelled. If a payslip is
  reopened, its open payment line is cancelled; if it was already paid, reopening asks first.

#### 2. Payment batches (maker and checker)
1. **Prepare** (pay HR): pick the source, see the lines (name, masked account, IFSC, amount), and
   the flags:
   - bank changed this month (14 F)
   - no bank account (left out, listed)
   - amount over the per-person limit
   - an account used by more than one person
2. **Approve** (decision 3 of §26, approved):
   - **a different pay HR person**, with their **2-step sign-in code** (`mfa.check`; anyone without
     2-step is told to turn it on first)
   - they see the count, the total, the flags and, for payouts, the RazorpayX balance
   - the batch can't change after approval; it can be cancelled before sending
3. **Pay:**
   - **File mode:** the bank file is made from the approved batch. HR uploads it on the bank's portal,
     then marks the batch "sent to bank", then "paid" (all, or with the failed lines picked). The
     file is kept with the batch.
   - **Payout mode:** the app sends each line to RazorpayX in the background (rate-limited).
4. **Status per line:** queued → processing → paid (with **UTR** and time) / failed (with the
   bank's reason) / reversed.
   - A failed line: fix the bank details, then **retry that line only**. A batch is "done", or
     "done with failures" until those are retried or written off as paid outside (with a note).
5. **Payslips** (screen and PDF): "Paid on 01 Dec 2026, UTR …". The employee gets a "Salary
   credited" message (WhatsApp / app; decision 5).
6. **Reconciliation report:** per batch and per month: computed, in batches, paid, failed, not yet
   in a batch.

#### 3. Bank file layouts
- **A layout:**
  - columns in order, each a field with a header and a format
  - the separator (comma / pipe / fixed width), a header row, a total row
  - the date format and the file type (csv / txt / xlsx)
  - payment-type codes: same bank, NEFT, RTGS, IMPS (chosen by amount and the IFSC's bank)
- **Fields:** beneficiary name, account, IFSC, amount, narration, employee code, email, phone,
  payment type, value date, debit account, beneficiary code.
- **Presets:** the generic CSV (today's), **HDFC, ICICI, SBI, Axis, Kotak**. Each is marked "check
  with your bank": banks tune the layout per client agreement, so the first real file is checked with
  the client's bank. HR can copy a preset and change it.
- **The company's bank account** (the debit account, per company): account number, IFSC, bank and
  layout. Kept under Organisation → company.

#### 4. RazorpayX payouts (built in; others can follow on the same interface)
- **Setup** (per company):
  - key id, key secret and webhook secret, typed in by you and kept sealed (`secretbox`)
  - the RazorpayX account number to pay from
  - mode test / live
- **Per person**, made once and kept: a **contact** and a **fund account** (bank account). They are
  made again when the bank details change (14 F).
- **Payouts:** one per line, with mode IMPS up to ₹5 lakh, NEFT / RTGS above (decision 1). The
  **idempotency key** is the line id plus the attempt number, so a network retry never pays twice.
  Purpose "salary"; the narration is the month or label.
- **Status:**
  - from RazorpayX's **webhook** (signature checked with the webhook secret; events processed /
    failed / reversed / updated)
  - a **check every 10 minutes** for lines still processing (in case a webhook is missed)
- **Balance:** shown before approval; a batch above the balance is refused (decision 2).
- **Penny drop** (optional, off by default; §26 decision 4): checks a new or changed account once,
  for a charge, and shows the name at the bank next to ours.
- **Exact API fields:** checked against RazorpayX's API docs while building (as MSG91 was in §24).
- **Testing:** a **fake RazorpayX** in the test stub (contacts, fund accounts, payouts, webhooks,
  balance). **No real money moves in tests.** The first live payout is made by you, after a ₹1 test
  payout to your own account.
- **Gulf:** not in A. WPS SIF files stay as they are; RazorpayX pays in INR only.

#### 5. Safety
- **Limits per company:** most per person (default ₹5 lakh) and most per batch (default
  ₹1 crore). Above them a batch can't be approved.
- **Approval:** nobody approves a batch with their own salary in it; the second approver is required
  even in file mode (decision 4).
- **Audit:** every step is logged (prepare, approve with the method used, send, status, retry, mark
  paid, cancel). The keys are never shown again after saving.
- **Masking:** account numbers are masked in lists (the last 4 digits); the file and the payout use
  the full number.

#### 6. Data (one migration)
- `company_bank_accounts`: company, account, IFSC, bank, layout, provider settings (sealed), mode.
- `bank_file_layouts`: name, preset, columns JSON, separator, header / total row, date format, file
  type, payment codes.
- `payout_batches`: source kind and reference, company, mode file / payout, status, totals, made by,
  approved by / at / method, sent at, file name.
- `payout_lines`:
  - the payslip, the person, the amount, a masked account and its hash
  - status, provider contact / fund account / payout ids, UTR
  - failure reason, attempt, idempotency key, paid at
- `employee_statutory` gains:
  - `rzp_contact_id`, `rzp_fund_account_id` and `bank_hash` (made again when it changes)
  - `bank_verified_at` and `bank_name_at_bank` (penny drop)
- `payroll_records` gains `paid_at` and `payment_ref` (the UTR).

#### 7. API and pages
- **Payroll → Payouts tab:**
  - new batch (source, company / site, mode)
  - the batch page: lines, flags, approve with code, file download / mark sent / mark paid, live
    status, retry, cancel
  - the reconciliation report
- **Organisation → company → Paying salaries:** the bank account, layout and RazorpayX settings,
  with a "Test connection" (balance) button.
- **Routes:**
  - `/api/payouts/batches` (list, prepare, view, approve, cancel, file, mark-sent, mark-paid, retry
    line)
  - `/api/payouts/layouts`, `/api/payouts/accounts`
  - `/api/payouts/razorpayx/webhook` (public, signature checked)
  - `/api/payouts/reconciliation?year&month`

#### 8. Tests (unit + smoke, as agreed)
- **Unit:**
  - sources (held, released, off-cycle, cash, already in a batch)
  - each preset's file; a custom layout; payment-type codes
  - maker ≠ checker; code required; limits
  - payouts against the fake RazorpayX: contact / fund account made once and again after a bank
    change, idempotent retry, webhook signature (good / bad), statuses, polling, failure → retry
  - UTR on the payslip; reconciliation; reopen guard
- **Smoke on 5195:** prepare → approve (with a test 2-step code) → fake payout → paid with UTR; and a
  file-mode batch download.

#### Open decisions (default first; §26's provider, checker and penny-drop decisions are already approved)
1. **Payout mode: IMPS up to ₹5 lakh, NEFT / RTGS above** (default), or always NEFT.
2. **A batch above the RazorpayX balance is refused** (default), or sent with "queue if low balance"
   (RazorpayX holds it until money is added).
3. **Limits: ₹5 lakh a person, ₹1 crore a batch** (default), or other numbers.
4. **The second approver is required for bank files too** (default), or only for payouts.
5. **The worker is told "Salary credited" when paid** (default: WhatsApp if opted in, else the app),
   or not.

#### Size
Large: about the size of 26 D. Three parts (sources and batches; bank files; RazorpayX), each
testable on its own.

### 26 A: as built (2026-11-27; approved with the defaults)
- **RazorpayX API checked against its docs (2026-11-27):**
  - contacts (`type: "employee"`, name 3–50 characters), bank fund accounts
  - `POST /v1/payouts`, with amount in paise, `purpose: "salary"`, narration of at most 30 letters / digits /
    spaces, and **`X-Payout-Idempotency` required** (a retry uses the same key and the same body)
  - balance from `GET /v1/banking_balances`; statuses pending / queued / scheduled / processing / processed /
    reversed / cancelled / rejected / failed
  - webhook: `X-Razorpay-Signature` is the hex HMAC-SHA256 of the raw body, and the payout is at
    `payload.payout.entity`
  - Penny drop does not work in RazorpayX test mode. Our server's IPs must be allowlisted in RazorpayX.
- **Models and migration:**
  - `models/payout.py`: `CompanyBankAccount`, `BankFileLayout`, `PayoutBatch`, `PayoutLine`.
  - `employee_statutory` gains `rzp_contact_id`, `rzp_fund_account_id`, `bank_hash`, `bank_verified_at` and
    `bank_name_at_bank`.
  - `payroll_records` gains `paid_at` and `payment_ref`.
  - Migration `d0f2b4c6e8a1` (head).
- **`services/bank_files.py`:** layouts and presets (generic, HDFC ENet, ICICI CIB, SBI CMP, Axis, Kotak;
  each "check with your bank"), `clean_layout`, `pay_type` (same bank by IFSC, IMPS up to ₹5 L, RTGS from
  ₹2 L) and `render` (csv / txt / xlsx; header and total rows; fixed text).
- **`services/razorpayx.py`:** the client (the base URL is `RAZORPAYX_API_URL`), `verify_signature` and
  `line_status`.
- **`services/payouts.py`:**
  - **Sources:** a month (regular, final; held, cash, net 0 and payslips already in a live line are left out
    and listed), a final off-cycle run, or released salaries.
  - **Prepare** flags: bank changed in the last 45 days, over the limit, an account shared, not verified.
  - **Approve:** a different pay HR person, not in the batch, with 2-step on. The code is checked with
    `mfa.check` (app) or `login_codes.check_person(..., "mfa")` (code). Limits are checked, and the RazorpayX
    balance is checked *before* the code is used.
  - **File mode:** file → sent → paid (failed lines picked).
  - **Payout mode:** sent in the background. The contact and fund account are made once a person, and again
    after a bank change. IMPS up to ₹5 L, else RTGS. The key `hrms-{line}-{attempt}` is kept while there is no
    answer (never paid twice) and a new attempt only after a definite failure.
  - **After paying:** the webhook (signature per company), `poll` every 10 minutes, `retry_line`, `write_off`
    (paid outside) and `cancel_line`.
  - **Records:** `paid_at` / `payment_ref` on the payslip. "Salary credited" goes by app and WhatsApp (the new
    `salary_paid` event). A reversal after payment clears the paid fields.
  - **Reports and guards:** `reconciliation`. `reopen_guard` cancels a line in a draft batch, and refuses a
    payslip that is being paid or is paid (monthly reopen and off-cycle reopen).
- **Routes:** `routers/payouts.py` (`/api/payouts/*`). The webhook `/api/payouts/razorpayx/webhook` is public
  and checked by its signature.
- **Test stacks:** `RAZORPAYX_API_URL` points at the stub's fake RazorpayX (`/mock/razorpayx`) on 5195 **and
  5185**, so no real money can move there. A live setup needs that line removed on the real server.
- **Tests:** `tests/test_payouts.py`, 14 tests, run against the stub in-process.

### 26 B: statutory dues, challans, calendar and return files, detailed plan (for approval, 2026-11-27)

**Why:** the app works out PF, ESI, TDS, PT and LWF every month and makes the ECR, the ESIC sheet and a
24Q **CSV**. But it doesn't track what is **due**, what was **paid** (challans, for the company's own
dues; only agencies have challans today), **when**, or what a late payment costs, and the 24Q CSV is not
the file the income tax site takes. Razorpay "files and pays" as a registered intermediary. EPFO, ESIC
and TDS have **no public API for paying or filing**, so B does what software can: it works out every
due, makes the portal files, tracks the challans, and reminds people. The payment and the upload are
done on the portals (by you or your CA).

#### 1. The dues register
- **One line per company, month (TDS: month; 24Q: quarter) and kind.** Kinds:
  - **PF** (EE + ER + EPS + EDLI and admin charges, from the ECR figures)
  - **ESI** (employee 0.75 % + employer 3.25 %)
  - **TDS on salary**
  - **PT** by state
  - **LWF** by state (in its months only)
- **Amount due:** from the **final** payslips, regular and off-cycle (E), held ones included (F: earned,
  so owed).
- **Due date:**
  - PF and ESI: the 15th of the next month
  - TDS: the 7th (March: 30 April)
  - PT and LWF: per state, a new `due_day` on the state's rate row (default the 15th; an advisor
    confirms each state)
- **Status:** due → paid / part-paid / late / overdue. Recomputed when a payslip is reopened and
  finalised again. A paid line whose due **grows** turns "short-paid".
- **A challan per payment** (one or more per line):
  - PF: TRRN and date
  - ESI: challan number and date
  - TDS: **CIN** (BSR code + date + challan serial), plus the TAN check
  - PT / LWF: the receipt number
  - for every kind: the amount and the receipt file (PDF / image, in the vault's storage)
- **Agencies' challans** (today's `ContractorChallan`) are listed in the same page, with a filter.

#### 2. Calendar, reminders, late cost
- **A calendar** (month view and a list): each due with its status. A "Due this week" tile on the HR
  dashboard.
- **Reminders** to pay HR (app, plus email if set): **3 days before**, **on the day**, then **every 3
  days while overdue** (decision 1). Through the existing notification and inbox, so they show in the
  Inbox too.
- **Estimated late cost** (shown on overdue lines; rates are data, an advisor confirms):
  - **TDS:** interest 1.5 % a month or part of a month (late deposit, 201(1A)(ii)); 1 % a month or part
    (late deduction). Late 24Q filing fee ₹200 a day, up to the TDS (234E).
  - **PF:** interest 12 % a year (7Q) plus damages (14B) at the rate the rates table holds.
  - **ESI:** interest 12 % a year.
- **"Rates last reviewed":** every April and October, pay HR is reminded to check the statutory rates
  table (PF ceilings, ESI limit, PT slabs, LWF, minimum wages, tax slabs). The app can't learn of law
  changes by itself. The reminder links to each table and records who confirmed it, and when.

#### 3. Return files, in the portals' formats
- **24Q (TDS on salary), quarterly:** the **text file in Protean's (NSDL) e-TDS file format** (`^`
  separated record types FH, BH, CD, DD; Q4 adds the salary details, SD / Annexure II). It includes:
  - the deductor block: TAN, PAN, address and the responsible person, from the company's registration
  - one CD per TDS challan (CIN), with its DDs (people, PAN, amount paid, TDS, date)
  - PAN checks (missing or invalid PAN: the 20 % rule is flagged)
  - you validate it with the free **FVU** tool and upload it on the income tax e-filing site
  - **Important:** the Income-tax Act 2025 applies from 1 April 2026, and the TDS return forms and file
    format may be renumbered or changed. The format is built from **Protean's file format document current
    when we build**, and the first file is checked with FVU before use.
- **ESIC monthly contribution:** the upload in the ESIC portal's template (IP number, name, days,
  wages, reason code, last working day), checked against the portal's current Excel. Today's sheet
  is close; it gains the off-cycle wages (done in E) and the 0-days reason codes.
- **PF ECR:** today's file, checked against the current ECR 2.0 layout.
  - **Decision for you (from 26 D):** EPF wages in the ECR are the full basic, while PF is deducted on
    the ₹25,000 ceiling. B fixes it, so that EPF wages = the wages PF was actually worked out on (decision 2).
- **PT:** a summary by state and month (people, slab, amount) for the state returns (decision 3,
  approved: summary only).

#### 4. Cross-checks (shown on the register and before a file is made)
- TDS deducted (payslips) vs TDS deposited (CINs) per quarter. A 24Q can't be made while they differ,
  unless HR notes why.
- PAN missing or invalid for anyone with TDS.
- UAN / ESIC IP missing for anyone with PF / ESI (today's warning, now on the register).
- PF / ESI paid less than due.
- A challan dated after its due date: marked late, with its interest.

#### 5. Data (one migration)
- `statutory_dues`: company, kind, state (PT / LWF), year, month (or quarter), amount due, due date,
  status, last computed.
- `statutory_challans`: due, kind, reference (TRRN / challan no / CIN parts / receipt no), amount, paid
  on, file, entered by / at.
- `statutory_rates` data gains `due_day`. The late-cost rates and the review dates go in an app setting.
- `legal_entities.registration` gains the TDS deductor fields: responsible person, their PAN and
  address, the deductor category.

#### 6. API, pages, jobs
- **Compliance → "Dues & challans" tab:** the register (filters: month, kind, company, status), add a
  challan with its file, the calendar, the late-cost estimate, the cross-checks.
- **Compliance → Monthly files:** the 24Q text file (quarter), the ESIC upload and the PT summary.
- **Dashboard:** the "Due this week" tile.
- **Routes:** `/api/compliance/dues`, `/api/compliance/dues/{id}/challans`,
  `/api/compliance/calendar?year&month`, `/api/compliance/24q.txt?fy&quarter`,
  `/api/compliance/pt-summary.xlsx`, `/api/compliance/rates-review`.
- **Jobs:** a daily job (07:15) brings the dues up to date and sends the reminders. Twice a year, the
  rates review.

#### 7. Tests (unit + smoke, as agreed)
- **Unit:**
  - dues equal the final payslips (regular + off-cycle, held included); reopen and refinalise
    recompute; short-paid
  - due dates per kind and state; status late / overdue; late-cost formulas
  - reminders once per step
  - challans and CIN validation
  - the 24Q text file: record order, counts, totals, one CD per CIN, Q4 SD, a missing-PAN flag;
    the structure checked against the format document's rules
  - the ESIC upload columns; the ECR EPF wages at the ceiling (decision 2); the PT summary
- **Smoke on 5195:** the register, a challan with a file, the 24Q download.

#### Open decisions (default first)
1. **Reminders 3 days before, on the day, then every 3 days while overdue** (default), or other steps.
2. **ECR EPF wages = the wages PF was deducted on (capped at the ceiling unless "PF on full basic")**
   (default: fixes the mismatch), or keep today's (full basic).
3. **A 24Q can't be made while TDS deducted and deposited differ, unless HR notes why** (default), or a
   warning only.

#### Size
Medium to large: about two thirds of 26 D. The 24Q file format is the biggest single piece.

### 26 B: as built (2026-11-27; approved with the defaults)
- **The law changed (checked 2026-11-27):** from 1 April 2026, under the Income-tax Act 2025:
  - the salary TDS statement is **Form 138** (it replaces 24Q); salary TDS falls under section 392
  - the yearly certificate is **Form 130** (it replaces Form 16; this affects part C)
  - Protean's own download page lists "File Format for Form Number 138 Q1 to Q3 **Version 1.2**" (dated
    22 Jul 2026); the Q4 version 1.0 is "expected to be released soon"
  - We downloaded it with your OK (`Form Number 138-24Q - Q1 to Q3_22072026.xlsx`, 34,844 bytes). Inside, its
    title reads "Version 1.1, for Tax Year 2026-27 onwards".
  - The file is built to that layout:
    - FH has 18 fields (file type `SL1`), BH has 72 (form `138`, AY `202728` for tax year `202627`), each CD
      has 30 and is followed by its DDs, which have 45
    - ASCII, `^` between fields, CRLF at the end of each line, dates ddmmyyyy
    - section code `1002` (employees other than Govt.), minor head `200`, deductor type per Annexure 4, state
      codes per Annexure 1
    - a missing or invalid PAN goes as `PANNOTAVBL`, with remark `C`
- **Models and migration:** `models/dues.py` (`StatutoryDue`, `StatutoryChallan`). Migration `e2a4c6d8f0b3`
  (head). The TDS deductor details are kept in `legal_entities.registration["tds_deductor"]`.
- **`services/statutory_dues.py`:**
  - `refresh` builds a month's dues from its final payslips (regular and off-cycle, held included): PF
    (EE + ER), ESI (employee + employer), TDS, PT and LWF by state.
  - Due dates: PF and ESI on the 15th; TDS on the 7th (March: 30 April); PT and LWF on the state's `due_day`
    (default the 15th).
  - Status: due / part / paid / late / overdue, plus short-paid when a due grows after it was paid.
  - `late_cost`: TDS 1.5 % a month or part; PF 12 % a year plus damages; ESI 12 % a year. The rates are
    editable.
  - Challans: the TDS CIN is BSR (7 digits) + ddmmyyyy + serial (5 digits); other kinds take a reference.
    Receipt files are kept next to the agency challans.
  - The calendar adds the Form 138 dates (31 Jul / 31 Oct / 31 Jan / 31 May) and Form 130 (15 Jun).
  - `remind` (daily at 07:15): 3 days before, on the day, every 3 days overdue, each step once. The
    April / October rates review is reminded and confirmed (who, when).
  - `cross_checks`: TDS deducted vs deposited per quarter; PAN, UAN and ESIC IP missing; part, late and
    overdue dues.
  - `return_rows` gives the quarter's challans and people. `pt_summary` is an Excel by state and slab.
- **`services/form138.py`:**
  - `build` maps each person-month onto that month's challans (each person whole on one challan).
  - It refuses (409, with what to fix):
    - tax years before 2026-27 (use 24Q in Protean's RPU)
    - Q4 (format not out yet)
    - a person with no challan
    - deductor details missing
    - no deductee at all
  - File sequence number: a running counter.
- **ECR (decision 2):** EPF wages are now the wages PF was worked out on (capped at the ceiling unless "PF
  on full basic"), off-cycle included, and EE is the PF actually deducted. The old test now expects 25,000,
  not 31,000. **ESIC:** a leaver gets reason code 2 and their last working day.
- **Decision 3:** the quarter's Excel and the Form 138 file are refused while TDS deducted and deposited
  differ, unless HR gives a note (logged).
- **Routes:**
  - `routers/dues.py`: `/api/compliance/dues`, `/dues/{id}/challans`, `/calendar`, `/due-soon`,
    `/dues/settings`, `/rates-review`, `/cross-checks`, `/tds-return(.xlsx)`, `/tds-deductor`,
    `/form138.txt`, `/pt-summary.xlsx`
  - all pay HR
- **Tests:** `tests/test_statutory_dues.py`, 10 tests. One checks the Form 138 file field by field
  (record order, field counts, FH / BH / CD / DD values, the CIN, PAN rules).
- **Before the first real use:** validate the first Form 138 file with Protean's FVU. Protean's page now
  says version 1.2 (the downloaded file says 1.1): compare the two again before going live.

### 26 C: the salary TDS certificate (Form 130, earlier Form 16), detailed plan (for approval, 2026-11-27)

**What changed since §26 was written:** from tax year 2026-27, under the Income-tax Act 2025, the salary
TDS certificate is **Form 130**. It replaces Form 16, under section 395(4)(b) read with Rule 215(1) of the
Income-tax Rules 2026. From the sources found on 2026-11-27 (tax-advisory articles quoting the
department's FAQ; the rule itself to be confirmed):
- Form 130 is **generated on TRACES** after the employer files Form 138 (B). It can't be made offline.
- A **digital signature is at the employer's option** (Rule 215(4)), as sources read it.
- **Form 16 still applies to FY 2025-26**; Form 130 applies to tax year 2026-27 onwards. The first Form
  130s are due by **15 June 2027**.

So §26 C's first idea (the app makes Part B and signs the whole PDF) no longer fits. The certificate comes
from TRACES whole. What the app adds is what Razorpay offers: the certificates **matched, checked, published
and kept** for each person, plus the reminders.

#### 1. Bringing the certificates in
- **Upload:** HR uploads TRACES' download, the zip of PDFs (or single PDFs), for a company and tax year.
  - The zip is opened safely: PDFs only, no paths outside the folder, size limits.
  - Each PDF is matched to a person by the **PAN in its file name** (TRACES names them by PAN), then
    checked against the person's PAN on file.
  - The ones not matched are listed for HR to **pick the person by hand** (decision 2).
- **What is stored, per person and tax year:**
  - the form number (**130** from 2026-27, **16** before), the file and its SHA-256
  - **whether it carries a digital signature** (the PDF's signature dictionary is detected; not verified
    against a certificate authority)
  - who uploaded it and when
- **Uploading again** for the same person and year keeps the earlier one as a previous version.

#### 2. Checking before publishing
For each certificate, HR sees **our figures for that year** next to it: TDS deducted per quarter from the
final payslips and TDS deposited per the Form 138 challans (B). Anyone with a quarter where they differ is
flagged. (The PDF's own numbers are not read: decision 2.)

**Missing certificates:** everyone with TDS in that year (leavers included) who has no certificate
uploaded yet.

#### 3. Publishing
- **HR publishes** a year's certificates (all, or picked ones) after checking (decision 3). Then each
  person:
  - sees it in **My Tax** and **My documents** (the vault)
  - gets a "Your Form 130 for 2026-27 is ready" message (app, plus WhatsApp if opted in; a new
    `certificate_ready` event in en / hi / ar)
- **Leavers** see theirs through alumni access, which already includes Form 16 (12 months).
- Downloads are logged.
- **Unpublishing** (a wrong file) hides it again, with a reason.

#### 4. Signing (decision 1)
- **(a) Default:** sign in **TRACES / its PDF utility**, which takes the employer's DSC, before
  downloading. The app checks a signature is present and warns when one isn't. It doesn't refuse, since
  the signature is optional.
- **(b)** Our own small Windows tool that signs with the USB DSC token. This was §26's first default; it
  is less needed now.
- **(c)** A `.pfx` on the server; **(d)** Aadhaar eSign through a provider.

#### 5. Our own statement stays, renamed
Today's yearly PDF (the Part B figures "for information") becomes the **"Annual salary and tax statement
(for information)"**. It is labelled clearly as *not* the certificate, and points to Form 130 (or Form 16
for 2025-26 and before).

#### 6. Reminders and the calendar
- **15 June** is already on the B calendar. In **May**, pay HR is reminded to download and upload the
  certificates.
- After **15 June**, a daily reminder lists the people still missing one, until all are published.

#### 7. Data (one migration)
- `tds_certificates`:
  - who and what: employee, company, tax year, form (130 / 16), file, sha256, signed (yes / no), version
  - status: uploaded → published → unpublished
  - by and at for each step; the unpublish reason; downloads
- A new messaging event: `certificate_ready`.

#### 8. API and pages
- **Pay HR (Tax admin → new "Certificates" tab):**
  - `POST /tax/certificates/upload` (zip / pdf)
  - `GET /tax/certificates?fy` (matched, unmatched, missing, our figures)
  - `POST /tax/certificates/{id}/match {employee_id}`
  - `POST /tax/certificates/publish {ids | all}`
  - `POST /tax/certificates/{id}/unpublish {reason}`
- **The person:** `GET /tax/me/certificates`, `GET /tax/me/certificates/{id}/file`.
- **Alumni:** as above, through alumni access.

#### 9. Tests (unit + smoke, as agreed)
- **Unit:**
  - the zip: safe opening (path tricks, non-PDFs and oversize refused)
  - matching by PAN; unmatched → manual match; a PAN mismatch refused
  - signature detection on a signed and an unsigned PDF (test files made in the test)
  - the form number by year (16 / 130)
  - re-upload versions; publish / unpublish; who may see it (the person, alumni, not others)
  - the missing list; our figures and the deducted / deposited flag; the reminders
- **Smoke on 5195:** upload a zip of two PDFs, match, publish; the worker sees it in My Tax.

#### Open decisions (default first)
1. **Signing: in TRACES / its utility before uploading; the app only checks and warns** (default), or our
   Windows token tool, a server `.pfx`, or Aadhaar eSign.
2. **Matching: by the PAN in the file name, the rest by hand** (default), or also read the PAN inside the
   PDF. That needs a PDF text library (`pypdf`, a download you'd approve).
3. **HR publishes after checking** (default), or certificates are published as soon as they are uploaded.
4. **Leavers see theirs through alumni access for 12 months** (default, as today), or longer.

#### Size
Small to medium: about a third of 26 D, now that TRACES makes the certificate.

### 26 C: as built (2026-11-27; approved with the defaults)
- **Model and migration:** `TdsCertificate` (`models/dues.py`) holds the person, company and tax year; the
  form (`130` from 2026-27, `16` before); the file and its SHA-256; the PAN in the file name; signed; version;
  status (uploaded / published / unpublished / replaced); downloads. Migration `f4b6d8e0a2c5` (head).
- **`services/tds_certificates.py`:**
  - **`pdfs_in`** opens the zip safely: PDFs only (checked by their bytes), names without folders, 5 MB a
    file, 5,000 files, 500 MB unpacked.
  - **`upload`** matches each PDF by the PAN in its file name, among the HR's own people, leavers included.
    - The same file twice is skipped.
    - A newer file for the same person and year makes the earlier one "replaced".
    - **`is_signed`** finds a PDF signature (`/ByteRange` + `/Sig`); it is not checked against a CA
      (decision 1: the signing is done in TRACES).
  - **`match`** pairs a file with a person by hand; a PAN mismatch is refused.
  - **`publish`** (decision 3) tells each person by app and WhatsApp (new event `certificate_ready`, en / hi /
    ar). Your own certificate is published by another HR person.
  - **`unpublish`** takes a reason.
  - **`listing`**: per person, our figures from the final payslips: gross, TDS per quarter, and the quarters
    where the company's TDS deducted and deposited differ (from B). The missing list is everyone with TDS but
    no certificate.
  - **`open_file`**: the person (published only) or pay HR. Downloads are counted and logged.
  - **`remind`**: in May, upload the certificates; from 15 June to July, daily while some are missing.
- **Leavers:** `/api/tax/me/certificates` is added to the alumni paths (decision 4: as today's alumni access).
- **The yearly PDF** is now "Annual salary and tax statement (for information)", with "Not the TDS certificate:
  Form 130 (Form 16 before 2026-27) is issued from TRACES".
- **Routes:** `routers/tds_certificates.py` (`/api/tax/certificates/*`, `/api/tax/me/certificates`).
- **Tests:** `tests/test_tds_certificates.py`, 5 tests (safe zip, matching, versions, signature, publish /
  unpublish, access, figures and the missing list, reminders).
- **To confirm with your CA:** Rule 215 of the Income-tax Rules 2026 (Form 130 from TRACES only; the signature
  optional). The sources found were advisory articles quoting the department's FAQ.

---

## 27. RazorpayX Payroll comparison after 26 D (2026-11-27)

**What was checked:** razorpay.com/payroll and its pages (HR software, payroll processing,
compliance, leave and attendance, Slack, pricing) and the new **Payroll Enterprise** page
(razorpay.com/x/payroll-enterprise), read in Claude in Chrome. Our side: the code, the docs, and
the new Salary structures page and CTC calculator opened on 5195. The calculator matched the unit
tests: Staff at ₹6,00,000 gives Basic ₹25,000, HRA ₹10,000, Special ₹10,797.50, CTC ₹50,000 a
month, take-home ₹42,797.50.

**New on Razorpay since the first check:**
- An Enterprise edition: compliance in **all 30 states**, custom user roles copied from existing
  ones, advance salary, 45+ integrations (Darwinbox, SAP SuccessFactors, Oracle HCM).
- A mobile app.
- A support team and custom work on request (services, not software).

### Where we stand

| Razorpay feature | Us | Where |
|---|---|---|
| CTC calculator, salary structure, offer letter generator | **Built** | 26 D; offers 11 B |
| Arrears and salary revision (back-dated, mid-month) | **Built** | 15 D |
| Attendance → salary, leave, holidays by site | **Built**, wider (CCTV face, devices, phone, kiosk) | Phases 1–7 |
| Reimbursements with the salary | **Built** | 14 A |
| Self-service: payslips, tax declarations and proofs, documents | **Built** (payslips in en / hi / ar) | 7 C, 14 D, 14 E |
| Onboarding to exit, F&F, departments and teams | **Built**, wider (ATS, journeys, probation, alumni) | 11–13, 21 |
| Standard reports, custom reports, role-based access | **Built**; roles are fixed (full / assistant / payroll / auditor) | 6 B, 17 C, 17 D |
| API, webhooks, accounting export, SSO / SCIM | **Built** (no ready-made connectors to other HRMSs) | 8 B, 8 D, 17 B |
| Employer ESI and employer cost | **Built** (26 D) | 26 D |
| Salary advance | **Partly:** HR enters loans / advances; no self-service | 6 B |
| Background checks | **Partly:** manual status and report upload; no vendor API | 11 C |
| Form 16 | **Partly:** information-only Part B statement | 14 E → 26 C |
| PF / ESI / TDS files | **Partly:** ECR, ESIC sheet, 24Q as CSV | 6 B, 14 E → 26 B |
| PT / LWF in every state | **Partly:** PT for MH, KA, GJ, WB, TS; LWF also TN | 6 B, 9 |
| Mobile app | **Partly:** installable web app (PWA) | 7; 18 (optional) |
| Bank payout of salaries | **Planned** | 26 A |
| Statutory dues, challans, calendar, alerts, 24Q return file | **Planned** (payment and filing stay on the portals) | 26 B |
| Digitally signed Form 16 | **Planned** | 26 C |
| Off-cycle payroll, one-time payments | **Planned** | 26 E |
| Skip / hold a salary | **Planned** | 26 F |
| Bulk wizard (additions, deductions, loss of pay) | **Planned** | 26 G |
| Contractor / freelancer payments with TDS (194C / 194J, 26Q) | **Missing, not planned** | — |
| Instant reimbursements (outside the salary) | **Missing** (needs 26 A + 26 E) | — |
| Earned salary / advance on request (employee asks, auto-recovered) | **Missing** | — |
| Custom user roles (create, copy permissions) | **Missing** (fixed HR sub-roles only) | — |
| Group health insurance and benefits, dependants | **Missing** (§2 row 17, never planned) | — |
| Payslips, claims, leave and holidays from chat (WhatsApp / Slack, inbound) | **Missing** (WhatsApp is outbound only) | — |
| Ready-made connectors (Zoho People, Darwinbox, …) | **Missing** (our API and webhooks instead) | — |
| Salary benchmarking (market data) | **Missing** (internal pay bands only) | — |

**Not for us:** current accounts, corporate cards, PF / ESI registration as a service, a support
desk. Razorpay sells these, they are not HRMS features.

### What still needs to be developed

**Already planned in §26 (remaining order):**
1. G: monthly inputs sheet (bulk wizard)
2. F: skip / hold a salary
3. E: off-cycle payroll
4. A: bank files and payouts
5. B: statutory dues, calendar, 24Q return file
6. C: Form 16

**Not planned yet. Proposed as §28, each to be planned in detail first** (suggested order):

| # | Part | What | Why for this client | Needs |
|---|---|---|---|---|
| H | Contractor and freelancer TDS | TDS at 194C / 194J on agency and freelancer bills, the 26Q return file, PAN checks, a register | Factories pay contractors every month; today no TDS is worked out on them | 26 B (dues and challans) |
| I | Salary advance on request | The worker asks for up to a share of the pay already earned this month (by attendance); a limit per company; approval; recovered in the payroll | Common need of factory workers; Razorpay's "advance salary / earned salary" | 26 A (payout), 26 E |
| J | PT and LWF in every state | The remaining states' PT slabs and LWF, each "confirm with an advisor" | Sites in any state | Data only |
| K | Custom user roles | HR builds roles from the permission list, or copies an existing one; per entity | Large clients split payroll, HR ops and audit their own way | 17 C field security |
| L | Self-service on WhatsApp | Workers send "payslip", "leave", "claim" on WhatsApp and get answers and actions (inbound messages) | Workers without email or app; Razorpay does it on WhatsApp and Slack | Meta WhatsApp inbound webhook (the number is already set up for outbound) |
| M | Benefits and group insurance | Plans, dependants, enrolment windows, the premium in the CTC, the policy card in the vault | Razorpay offers it through Plum | 26 D (a CTC line) |
| N | Instant reimbursements | Pay an approved claim now, outside the salary | Razorpay's "instant reimbursement" | 26 A, 26 E |

**Low priority:** ready-made connectors (our API and webhooks cover most needs), salary benchmarking
(needs outside market data), a native app (§5 phase 18, only if the PWA is not enough).

**Settled in 26 B:** the PF ECR file now uses the wages PF was deducted on as EPF wages (capped at the
₹25,000 ceiling unless "PF on full basic"). See 26 B as built.


---

## 28. The extras after §26 (from the Razorpay comparison, §27)

Order agreed to plan in: H → I → J → K → L → M → N. Each part gets its detailed plan and your OK before
building, as before.

### 28 H: TDS on contractor and freelancer payments, detailed plan (for approval, 2026-11-27)

**Why:** factories pay labour contractors (agencies) every month, and often freelancers and consultants
(an electrician, a CA, a safety auditor). Tax must be deducted on those payments, deposited, and reported
every quarter. Today the app only prices an agency's staff for the month (Agencies → summary, to check
their invoice). It keeps no PAN, no bills, no payments, no TDS. Razorpay: "You pay your contractors… and we
file and pay the associated TDS."

**The law (from 1 April 2026, Income-tax Act 2025):**
- The non-salary TDS statement is **Form 140** (it replaces 26Q). Protean's download page lists "File
  Format for Form Number 140 Q1 to Q4 Version 1.2" (seen 2026-11-27).
- The sections are renumbered into the Act's TDS table: contractor payments were 194C, fees for
  professional / technical services were 194J. The **rates and thresholds carry over**, per the
  articles found ("new sections, same rates"):
  - contractor: 1 % to an individual / HUF, 2 % to others; deducted when one bill is over ₹30,000, or
    the year's bills total over ₹1,00,000
  - professional fees 10 %; technical services 2 %; over ₹50,000 in the year
  - no valid PAN: 20 %
  - a lower / nil deduction certificate (section 395): its rate, up to its limit, while it is valid
- All of these are kept as **data** (a rates table per tax year), for an advisor to confirm.

#### 1. Payees
- **Agencies** (existing) gain a PAN, a type (individual / HUF / firm / company / other), a bank account
  and a default TDS category.
- A new **payee** record for **freelancers and consultants**: name, PAN, type, contact, bank account,
  default category (contractor / professional / technical), and a lower-deduction certificate if any
  (number, rate, limit, from and to dates).
- **Checks:** PAN format; the type should match the PAN's 4th letter (P individual, H HUF, F firm, C
  company…; a warning only); a duplicate PAN or account is flagged.

#### 2. Bills and TDS
- **A bill:** payee, bill number and date, the category, the amount **before GST** and the GST shown
  separately (TDS is on the amount before GST when GST is shown separately; decision 6), the cost centre
  (department / site), and the bill's file.
- **For agencies,** the month's staff summary (today's Agencies → summary) can be **attached as the
  check**. The bill's amount is compared with what our attendance says the staff cost, and a big
  difference is flagged.
- **TDS is worked out when the bill is entered:**
  - the category's rate for the payee's type
  - the thresholds per payee and tax year, counting their earlier bills
  - 20 % without a valid PAN
  - a valid lower-deduction certificate's rate, within its limit
  - the working is shown ("2 % contractor, year so far ₹1,12,000 > ₹1,00,000")
  - HR may override it **with a reason** (logged)
- **Approval:** entered by one pay HR / finance person, **approved by another** (decision 4), as with
  payment batches.
- **Net payable** = bill + GST − TDS.

#### 3. Paying them
- Approved bills are a **new source in payment batches** (A): bank file or RazorpayX, with the same
  maker / checker and 2-step code (decision 5). They can also be marked "paid outside" with a note.
- The bill shows paid / UTR.

#### 4. Deposits, returns, certificates
- **Dues (B):** a new kind **"TDS non-salary"** per month (due the 7th; March: 30 April), with its
  challans (CIN) and reminders, on the same register and calendar.
- **Form 140 file:** the quarter's TDS by challan and payee, in **Protean's Form 140 file format (Q1–Q4
  version 1.2)**, ready for the FVU, like Form 138 in B. This needs **downloading that format file**
  (decision 2). Until then, the quarter's data as Excel for Protean's RPU.
- **Certificates:** the quarterly non-salary TDS certificate (earlier Form 16A; its new form number is to
  be confirmed) comes from **TRACES**, like Form 130. It is uploaded, matched by PAN, and then **emailed
  to the payee** (they have no login), with a download link that expires (decision 7).
- **Cross-checks:** TDS deducted vs deposited per quarter; payees without a PAN; a bill over a threshold
  with no TDS (an override with a reason is shown).

#### 5. Reports
- A payee ledger (bills, TDS, payments) and the year's TDS per payee and category.
- The GL / Tally journal gains the bills: expense, input GST, TDS payable and the payee's account (the
  ledger names are set in Integrations, like today's).

#### 6. Data (one migration)
- `payees`
- `agencies` gains `pan`, `payee_type`, the bank fields and `tds_category`
- `payee_bills`: payee or agency, number, date, category, amount, GST, TDS (rate, amount, working,
  override reason), net, status (draft / approved / paid / cancelled), approved by / at, paid by line,
  file
- `tds_rates`: tax year, category, payee type, rate, single and yearly thresholds, no-PAN rate. Seeded
  for 2026-27; an advisor confirms.
- `lower_deduction_certificates`
- The dues kind `tds_ns`. A payout source `bills`. The certificates gain a `payee_id`.

#### 7. API and pages
- **Pages:**
  - **Payments → Contractors & freelancers** (pay HR / finance): payees, bills (enter, approve, the TDS
    working), the agency check, pay through a batch.
  - **Compliance → Dues & challans** gains the non-salary TDS lines and the Form 140 file.
  - **Tax admin → Certificates** gains a "Payees" filter.
- **Routes:**
  - `/api/payees`
  - `/api/bills` (`/approve`, `/cancel`, `/file`)
  - `/api/tds-rates`
  - `/api/compliance/form140.txt?fy_start&quarter`
  - the payout source `bills`

#### 8. Tests (unit + smoke, as agreed)
- **Unit:**
  - rates by category and payee type; the single and yearly thresholds; no PAN 20 %; a lower-deduction
    certificate within its limit and dates
  - GST left out; an override needs a reason
  - maker ≠ checker
  - bills paid through a batch (the fake RazorpayX)
  - the non-salary dues and challans; cross-checks
  - the Form 140 file field by field (after the format is read)
  - the agency check against the staff summary
- **Smoke on 5195:** a payee, a bill with TDS, approve, pay in a file batch; the dues line shows.

#### Open decisions (default first)
1. **Payees: agencies and individual freelancers / consultants** (default), or agencies only.
2. **Download Protean's Form 140 file format (xlsx, about 35 KB) and build the FVU-ready file**
   (default), or Excel for the RPU only.
3. **Rates and thresholds as data, seeded with the 2026-27 values above** (default; an advisor
   confirms), or entered by you first.
4. **A bill is approved by a second person** (default), or by whoever enters it.
5. **Bills are paid through payment batches (A)** (default), or marked paid outside the app only.
6. **TDS on the amount before GST when the bill shows GST separately** (default), or on the total.
7. **Payee certificates from TRACES are emailed to the payee with an expiring link** (default), or only
   downloaded by HR.

#### Size
Medium to large: about the size of 26 D (payees, bills, rates, and reuse of A, B and C, plus the Form 140
file).

### 28 H: as built (2026-11-27; approved with the defaults)
- **Models and migration** (`models/payee.py`, migration `a6c8e0b2d4f7`, head):
  - `Payee`: an agency (linked by `agency_id`, one each) or a freelancer / consultant. It holds the name,
    PAN, type, category, contact, GSTIN, bank account and its RazorpayX contact / fund account.
  - `LowerDeductionCertificate` (section 395): number, rate, limit, dates.
  - `TdsRate`: per tax year, category and payee type (or "any"): rate, one-bill and yearly limits, the no-PAN
    rate and the Form 140 section code.
  - `PayeeBill`: amount before GST, GST, TDS (rate, amount, its working), the override reason, net,
    department, the agency check, the file, status and approvals.
  - `payout_lines` gains `payee_id` / `bill_id` (`employee_id` may now be empty).
  - `tds_certificates` gains `payee_id` / `quarter`.
  - `statutory_dues.kind` widens to 6 characters for `tds_ns`.
- **A change from the plan:** agencies are not given PAN / bank columns. "Add from an agency" makes a payee
  linked to it, and the payee holds those details. The agency pages are unchanged.
- **`services/payee_tds.py`:**
  - **Rates:** seeded for 2026-27 as data (contractor 1 % individual / HUF, 2 % others, over ₹30,000 a
    bill or ₹1,00,000 a year, codes 1023 / 1024; professional 10 % and technical 2 %, over ₹50,000 a year,
    codes 1027 / 1026; no PAN 20 %). A new year starts as a copy of the last one, noted "an advisor
    confirms".
  - **`compute_tds`:**
    - Below both limits: no TDS (remark Y).
    - When the year crosses its limit, the earlier untaxed bills are taxed with this one (the catch-up).
    - No valid PAN: 20 % (remark C).
    - A valid certificate: its rate while the bills under it stay within its limit (remark A).
    - The working is kept as text.
  - **Bills:**
    - TDS is on the amount before GST; net = amount + GST − TDS.
    - A bill number is used once per payee.
    - A hand-set TDS needs a reason (5+ characters).
    - Another person approves; the TDS is worked out again then.
    - A bill in a live payment line can't be cancelled.
  - **The agency check** compares the bill with Agencies → summary for the month. It is flagged over the
    larger of ₹1,000 or 5 %.
  - **Payee checks** (warnings): the PAN's 4th letter vs the type, no PAN, a PAN or bank account used twice.
- **Paying (26 A reused):**
  - Payment batches take the source `bills`: approved bills not in a live line, with the payee's bank.
    Payees with no bank account are left out, with the reason.
  - The bank file has a row per payee.
  - RazorpayX makes the contact with type `vendor` and the payout with purpose `vendor bill`.
  - A paid line marks the bill paid with the UTR (bank file: "Batch n"; paid outside: "outside"). A reversal
    puts the bill back to approved. Payees get no app message.
- **Dues and Form 140:**
  - The dues register gets a `tds_ns` line per month ("TDS on contractors / fees", due the 7th; March:
    30 April), from approved / paid bills. Its challans take the CIN, like salary TDS.
  - `services/form140.py` builds the FVU text file to Protean's "Form 140 (26Q) Version 1.1" (the xlsx
    downloaded on 2026-11-27): FH `NS1`, BH form `140`, CD per challan, DD per bill. A DD carries the section
    code, the rate to 4 decimals, the remark (A / C) and the certificate number.
  - It refuses: tax years before 2026-27, missing deductor details, a bill month with no challan, a quarter
    with no TDS.
  - `/api/compliance/form140.txt` needs a note when deducted and deposited differ (like Form 138).
    `/api/compliance/cross-checks-ns` gives the quarter's check.
- **Payee certificates** (`services/payee_certificates.py`):
  - The quarterly certificate from TRACES is taken as Form 131 from 2026-27 (Form 16A before). TRACES'
    zip or a PDF is uploaded, matched by the PAN in the file name (or by hand), and a newer file replaces
    the old one.
  - **Send** emails each payee a signed link that works for 30 days. The link stops working when the file
    is replaced. Payees with no email are listed.
  - Salary certificates (26 C) leave these out.
- **Journal:** the month's approved / paid bills add these lines: debit contract labour & fees (by
  department) and input GST; credit TDS payable (contractors / fees) and contractors payable. The ledger
  names are set in Integrations. A month with only bills can be exported.
- **Routes:** `routers/payees.py`: `/api/payees` (payees, certificates, `/from-agency/{id}`),
  `/api/payees/tds-rates`, `/api/payees/tds-preview`, `/api/payees/bills` (`/approve`, `/cancel`,
  `/file`), `/api/payees/ledger`, `/api/payees/tds-certificates/*`, and the payee's link
  `/api/public/payee-certificates/{token}`. Scoped HR sees only its companies' payees and bills.
- **Tests:** `tests/test_payees.py`, 11 tests: rates and carry-forward, thresholds and the catch-up, no PAN,
  certificate, GST, override, duplicates, maker ≠ checker, paid by RazorpayX (vendor, purpose, UTR) and
  reversed, bank file and paid outside, the `tds_ns` due and Form 140 field by field, the agency check,
  certificates by link, the journal, the routes.
- **Pages:**
  - **Payroll → Contractors** (`components/Payees.jsx`) has five sub-tabs:
    - **Bills:** enter a bill with the live TDS preview, the hand-set TDS with its reason, the attendance
      check for agencies, approve, cancel, attach the file, and "Pay approved bills".
    - **Payees:** freelancers, "Add from an agency", the warnings, lower-deduction certificates.
    - **Ledger**.
    - **TDS rates:** editable.
    - **Certificates:** upload, match, send.
  - **Payroll → Payouts** has the source "Contractor and freelancer bills".
  - **Compliance → Dues** has the `tds_ns` line (its challan takes the CIN), the Form 140 download and the
    quarter's contractors check.
  - The previous statement's token box is shared by the Form 138 and Form 140 downloads: type the right
    token before each.
- **Smoke on 5195:**
  - The migration up, down and up on Postgres.
  - Playwright: smoke, payees, payouts and dues, 7 passed.
  - A ₹45,000 firm bill got 2 % TDS (₹900, code 1024). Approving your own bill was refused. Another person
    approved it, it was paid in a bank-file batch, and the bill showed paid. October's `tds_ns` due was
    ₹900.
- **Unit suite:** 1153 passed.
- **To confirm:**
  - Protean's page lists Form 140 "Version 1.2"; the file downloaded says 1.1. Compare when 1.2 is
    published as a file.
  - The new form number of the non-salary certificate (taken as 131).
  - The 2026-27 rates, with your CA.

### 28 I: salary advance on request (earned pay), detailed plan (for approval, 2026-11-27)

**Why:** factory workers often need cash before payday. Today HR can add an advance by hand (Compliance →
Loans; it is recovered from the payroll). But the worker can't ask for one, nothing says how much is safe
to give, and the money goes out outside the app. Razorpay: "Advance salary… employees withdraw the salary
they have already earned."

**What we already have:**
- Payroll works out the pay earned so far: days not reached yet are not paid.
- Loans and advances with recovery in the payroll, carried on when a month's pay is short.
- Payment batches (26 A), with maker / checker and RazorpayX.
- Holds (26 F), probation rules on loans, notifications and WhatsApp messages.

#### 1. How much a worker may take
- **Earned so far** = this month's net pay worked out up to yesterday, using the payroll calculation
  without saving a payslip. It counts attendance, paid leave, weekly offs, the statutory deductions
  and the loans already due this month.
- **The limit** = a share of that (default **50 %**; set per company, 0–100 %), minus the advances
  already taken this month, up to a monthly cap (default ₹10,000 / the local currency's equivalent; set
  per company), rounded down to ₹100.
- **Minimum** ₹500 per request. **Up to 2 requests** a month (set per company).
- **Shown to the worker** as "You have earned about ₹x so far this month; you can take up to ₹y". Each
  part is shown (days paid, deductions), with "the final payslip may differ".

#### 2. Who can ask, and when
- **Can ask:** active employees.
- **Can't ask** (each with the reason shown):
  - a salary on hold or a month skipped (26 F)
  - a last working day set (an exit)
  - still in probation, when the probation policy blocks loans (Phase 12)
  - contractors' staff (agencies), interns on a stipend unless the company allows them
  - a month already final
- **Open** from the 5th to the 25th of the month (set per company), so it is recovered in this month's
  payroll.
- **Settings off by default:** the feature is turned on per company by pay HR.

#### 3. Asking and approving
- **The worker** (My Pay → Salary advance, in the app / PWA): the amount, an optional reason, the bank
  account it goes to (masked), and "it will be recovered from this month's salary". Cash-paid workers
  can ask too; HR pays them in cash and marks it paid outside.
- **Approval:** one **pay HR** person approves or rejects with a reason (decision 3). The limit is
  checked again when they approve. The manager is told, but does not approve (default).
- **Paying:** approved advances are a **new source in payment batches** ("Salary advances", 26 A):
  bank file or RazorpayX (purpose `salary`). A second person approves the batch with the 2-step code, as
  today. They can also be marked paid outside (cash) with a note.
- **The worker is told** at each step (app and WhatsApp, if they opted in): approved, rejected, paid
  (with the UTR).

#### 4. Recovery
- **On payment**, an advance becomes an existing `EmployeeLoan` (kind `advance`), recovered in full in
  this month's payroll. The payslip shows "Salary advance (paid 12 Nov)".
- **If the month's pay is short** (absence after the advance), the rest is carried to next month, as
  loans do today. An exit's final settlement recovers the balance (today's settlement already does).
- **No fee or interest** (default).

#### 5. Reports and accounts
- **Pay HR:**
  - **Requests:** asked / approved / paid / rejected, by company and month.
  - **Outstanding advances:** paid, not yet recovered.
  - A warning on Run payroll when an advance is paid but the person's payslip is not computed yet.
- **Journal:** the advance paid is debit "Staff Loans & Advances", credit the bank (a line in the
  payments journal). Its recovery already credits the same ledger in the payroll journal.

#### 6. Data (one migration)
- `salary_advances`: employee, company, year / month, amount asked, amount approved, the earned-so-far
  working (JSON) and the limit at the time, reason, status (requested / approved / rejected / paid /
  cancelled), decided by / at, the reject reason, the loan made at payment, paid at / reference.
- Company settings (in the existing app settings): on / off, share %, monthly cap, minimum, requests a
  month, open from / to day, interns allowed.
- `payout_lines` gains `advance_id`. A payout source `advances`.

#### 7. API and pages
- **Pages:**
  - **My Pay → Salary advance** (the worker): what's available, ask, my requests.
  - **Payroll → Advances** (pay HR): requests to decide, settings per company, the outstanding list.
  - **Payroll → Payouts** gains the source "Salary advances".
- **Routes:**
  - `/api/advances/me` (GET: the limit and my requests; POST: ask), `/api/advances/me/{id}/cancel`
    (while requested)
  - `/api/advances` (list), `/api/advances/{id}/approve`, `/api/advances/{id}/reject`
  - `/api/advances/settings` (per company)
  - the payout source `advances`

#### 8. Tests (unit + smoke, as agreed)
- **Unit:**
  - earned so far (days paid to yesterday, deductions, loans due); the share, the cap, the minimum,
    rounding; 2 a month; advances already taken
  - who can't ask (hold, skip, exit, probation, agency, final month, closed days, the feature off)
  - approve checks the limit again; reject needs a reason; cancel
  - paid through a batch (bank file and the fake RazorpayX) makes the loan; recovered in that month's
    payroll; a short month carries the rest on
  - notifications
- **Smoke on 5195:** a worker asks, HR approves, it is paid in a file batch, and the month's payroll
  recovers it.

#### Open decisions (default first)
1. **Limit: 50 % of the net pay earned so far, a ₹10,000 monthly cap, minimum ₹500, 2 requests a month,
   open the 5th–25th** (each set per company) (default), or other numbers.
2. **Turned on per company by pay HR, off at first** (default), or on for everyone.
3. **Approved by one pay HR person; the manager is only told** (default), or the manager approves first
   and then pay HR.
4. **Paid through payment batches (bank file / RazorpayX, the 2-step approval)** (default), or marked paid
   outside only.
5. **Recovered in full from that month's salary; the rest carried on if short** (default), or spread over
   months.
6. **No fee or interest** (default), or a flat fee.
7. **India and Gulf companies; Gulf advances by bank file only (RazorpayX is India only)** (default), or
   India only.
8. **Interns on a stipend and agency staff can't ask** (default; the company can allow interns), or
   everyone.

#### Size
Medium: smaller than H. It reuses the payroll calculation, loans, holds and payment batches.

### 28 I: as built (2026-11-27; approved with the defaults)
- **Model and migration:** `SalaryAdvance` (`models/advance.py`): person, company, month, amount asked and
  approved, currency, the working and the limit when asked (and again at approval), reason, status, who
  decided, the reject reason, the loan made at payment, paid at / reference. `payout_lines` gains
  `advance_id`; the payout source `advances`. Migration `c7f385762d1a` (head).
- **`services/salary_advances.py`:**
  - **Settings** per company (app settings `salary_advances`), **off at first**: share 50 %, cap ₹10,000
    and minimum ₹500 (Gulf currencies: 500 / 50, OMR 50 / 5, KWD 40 / 5, BHD 50 / 5), 2 requests a month,
    open from the 5th to the 25th, interns not allowed.
  - **Earned so far:** the payroll calculation (`payroll_service.calculate`, nothing saved) for the month to
    today. Days not reached yet are not paid, as in the payroll. It is today, not yesterday as planned:
    the calculation already counts only the days reached. The month's own paid advances are added back,
    so they are not counted twice.
  - **The limit** = the share of that, at most the cap, minus this month's advances (asked, approved or
    paid). It is rounded down to ₹100 (other currencies: to 1).
  - **Who can't ask** (the reason is shown):
    - the feature is off
    - not active
    - agency staff
    - interns (unless allowed)
    - a last working day is set
    - probation blocks loans
    - a hold or a skipped month
    - the month is already final
    - outside the open days
    - the month's requests are used up
    - no attendance yet
  - **Ask / cancel** (the person); pay HR and the manager are told.
  - **Approve:** not your own; a smaller amount allowed; the limit is checked again.
  - **Reject:** needs a reason. An advance in a live payment line can't be rejected.
  - Messages: three new events `advance_approved` / `advance_rejected` / `advance_paid` (en / hi / ar),
    plus the app.
  - **Paid:**
    - The advance becomes an `EmployeeLoan` (kind `advance`, the instalment = the amount, from that month),
      recovered by the payroll's loan step (within the deductions limit; any rest waits, as loans do).
    - A reversal before the payroll cancels the loan and makes the advance approved again. After the
      recovery, a note asks HR to refund it.
    - **Paid outside** (cash) takes a note.
  - **Outstanding** (paid, balance left), and **not computed** (paid, no payslip yet) for Run payroll's
    warning.
- **Payment batches:**
  - The source `advances`: approved advances not in a live line, to the salary account. Cash-paid people
    or those with no account are left out, with "mark it paid outside".
  - One batch is one company: advances of several companies need the company chosen.
  - RazorpayX purpose `salary`. The person gets the advance message, not "Salary credited".
- **Journal:** the advances paid in the month: debit "Staff Loans & Advances", credit "Bank (salary advances
  paid)" (a new ledger name, set in Integrations). The recovery already credits staff loans in the payroll
  journal.
- **Routes:** `routers/advances.py`:
  - `/api/advances/me` (GET, POST), `/api/advances/me/{id}/cancel`
  - `/api/advances` (list), `/{id}/approve`, `/{id}/reject`, `/{id}/paid-outside`
  - `/api/advances/outstanding`, `/api/advances/not-computed`, `/api/advances/settings` (GET, PUT)
- **Pages:**
  - **Payroll** (the person): a "Salary advance" card under the payslips. It shows what's earned and
    available, with the working, the reason they can't ask, the form and their requests. It is hidden while
    the feature is off and they have none.
  - **Payroll → Advances** (pay HR): Requests (approve / a smaller amount / reject / paid in cash, the "not
    computed" banner), Outstanding, Settings per company.
  - **Payroll → Payouts:** the source "Salary advances" (any company, not only India).
  - **Run payroll:** the "advances paid, not computed yet" line.
  - The Payroll tab bar scrolls on narrow screens.
- **Tests:** `tests/test_salary_advances.py`, 8 tests:
  - off at first, the share / cap / rounding
  - who can't ask, the open days
  - limits, 2 a month, cancel
  - approve again-checked, smaller, not your own; reject
  - paid in a file batch: the loan, recovered in that month's payroll, not counted twice, outstanding /
    not computed, cash paid outside, one company a batch
  - RazorpayX paid and reversed
  - the journal; the routes
- **Unit suite:** 1161 passed.
- **Smoke on 5195:**
  - The migration up, down and up on Postgres. Playwright: smoke, advances, payees, payouts and Run
    payroll, 9 passed.
  - Alice had earned ₹7,109.20 so far, so ₹3,500 was available. She asked for ₹1,000 and HR approved it.
  - The batch was refused at first: she had no bank account ("mark it paid outside").
  - With a test account, the batch was paid by bank file and the loan was made. November's payroll
    recovered ₹1,000 (net ₹6,109.20).
  - The smoke left on 5195: advances on for the default company, open from day 1 to 31, and that test
    bank account for Alice.

### 28 J: professional tax and labour welfare fund in every state, detailed plan (for approval, 2026-11-27)

**Why:** a client can open a site in any state, and payroll must deduct that state's PT and LWF from the
first month. Razorpay: "PT, LWF… in all applicable states, automatically."

**What we have today:**
- PT and LWF come from data (`statutory_rates`: a state, a date it applies from, its figures, a source
  note). HR edits it on Compliance → Rates, and the payroll picks the row by the employee's site state.
- **Seeded:**
  - **PT:** Maharashtra, Karnataka, Gujarat, West Bengal, Telangana.
  - **LWF:** Maharashtra, Karnataka, Gujarat, West Bengal, Tamil Nadu, Telangana.
  - Several are marked "secondary source; unconfirmed".
- **The shapes are too simple for the other states:**
  - PT is monthly slabs only (with a February amount).
  - LWF is a fixed employee / employer amount in given months.

#### 1. The rules the data must express
- **PT:**
  - **Monthly slabs** on the month's gross (most states), with a different amount in a set month
    (Maharashtra and Karnataka, February).
  - **Half-yearly** (Tamil Nadu, Kerala; set by local bodies): slabs on the half-year's gross, deducted
    in the set months (e.g. September and March), or spread over the half-year's months (set per
    company).
  - **Yearly** slabs deducted once, in a set month.
  - **Exemptions:**
    - women up to a limit (Maharashtra: a woman earning up to ₹25,000 a month pays nothing)
    - people with a disability, at or over an age (senior citizens), and others the state lists
    - each exemption by the state's own rule
  - **The yearly cap** of ₹2,500 (the Constitution's limit): a check that warns if a state's slabs would
    pass it.
- **LWF:**
  - Fixed amounts in set months (most states).
  - **Tiers by wage**: the amount depends on the wages (e.g. Maharashtra up to / over ₹3,000).
  - **A share of wages with a cap** (e.g. Haryana: 0.2 % of the salary, capped; the employer pays
    twice the employee's).
  - **Monthly** (Haryana, Punjab, Chandigarh) vs half-yearly or yearly.
  - Who is covered: a wage ceiling, or staff of some grades (e.g. not managers) where the state says so.
- **Both:**
  - **The date it applies from** (kept; a new row is new history).
  - **The source:** the notification / G.O. number and link.
  - A **confirmed** flag (decision 3).
  - The **due date** and the **return frequency** (monthly / half-yearly / yearly), for 26 B's dues.

#### 2. The states (figures researched during the build from each state's own sources)
- **PT** (the states that levy it): Andhra Pradesh, Assam, Bihar, Gujarat, Jharkhand, Karnataka, Kerala,
  Madhya Pradesh, Maharashtra, Manipur, Meghalaya, Mizoram, Nagaland, Odisha, Puducherry, Punjab, Sikkim,
  Tamil Nadu, Telangana, Tripura, West Bengal.
  - The states and union territories with **no PT** (e.g. Delhi, Haryana, Uttar Pradesh, Rajasthan) get
    an explicit "no PT" row. "None" is then a known answer, not missing data.
- **LWF** (the states with a fund): Andhra Pradesh, Chandigarh, Chhattisgarh, Delhi, Goa, Gujarat,
  Haryana, Karnataka, Kerala, Madhya Pradesh, Maharashtra, Odisha, Punjab, Tamil Nadu, Telangana, West
  Bengal. The rest get "no LWF".
- **The current rows** (Phase 9) are checked again, and those marked unconfirmed are replaced where an
  official source is found.
- **Each row says where it came from.** A row found only on secondary sites (payroll blogs) is marked
  **unconfirmed**, and the screen shows it.

#### 3. People
- **A gender field on the employee** (optional; filled from pre-boarding where given, editable in the
  profile by HR). It is used only for the PT rules that need it.
- **A PT exemption per person:** the reason (disability / senior citizen / other the state lists), its
  dates, and a document in the vault. The payslip shows "PT: exempt (disability)".
- **The state:** as today, the employee's site state. A person with no state on their site is listed (a
  warning on Run payroll), not silently charged nothing.

#### 4. The payroll and the dues
- `professional_tax()` and `lwf()` follow the new shapes.
  - Half-yearly PT is deducted in its months, on the half-year's gross so far (or spread, per company).
  - LWF by wage tier / percentage / cap, in its months.
- **The CTC calculator (26 D)** uses the same rules for its yearly PT figure.
- **26 B's dues:** the PT and LWF lines get their due dates and frequency from the row. A half-yearly or
  yearly LWF shows as one due in its month.
- **The PT summary** (26 B) lists each state's slabs and the people in each slab.

#### 5. Pages
- **Compliance → Rates:**
  - A state list showing, for each state: PT / LWF, its rule in words ("₹200 a month over ₹25,000;
    ₹300 in February"), from when, its source and confirmed / unconfirmed.
  - The editor takes the new shapes.
  - "Mark confirmed" records who and when.
- **The employee's statutory tab:** gender (if not set) and PT exemptions.
- **Run payroll:** a warning for people whose site has no state, and for a state whose rows are all
  unconfirmed (once a month, not blocking).

#### 6. Data (one migration)
- `statutory_rates` gains `confirmed_by`, `confirmed_at`, `source_url`. Its `data` gains the new shapes
  (old rows still read the same way).
- `employees` gains `gender`; a new `pt_exemptions` table (person, reason, from / to, document).
- The new state rows are seeded by the migration, each with its source. Downgrade removes only the rows
  it added.

#### 7. Tests (unit + smoke, as agreed)
- **Unit:**
  - each shape: monthly slabs with a February amount; half-yearly in its months and spread; yearly
  - women's exemption; a person's exemption with dates
  - LWF fixed / by wage tier / percentage with a cap, in its months
  - the ₹2,500 yearly check
  - the right row by date; old rows unchanged
  - a sample per seeded state (the slab edges)
  - a no-PT state; no state on the site warned
  - dues dates and frequency
  - the CTC calculator's yearly PT
- **Smoke on 5195:** a person in a newly added state (e.g. Odisha) gets PT and LWF on their payslip;
  Compliance → Rates shows the states with sources.

#### Open decisions (default first)
1. **All states and union territories, each figure researched from the state's own notification
   (official site or gazette); secondary sources marked unconfirmed** (default), or only the states where
   you have sites now.
2. **Half-yearly PT (Tamil Nadu, Kerala): deducted in the half-year's last month** (default), or spread
   over the six months.
3. **Seeded rows start as "unconfirmed" until your advisor marks them confirmed; the payroll uses them
   either way** (default), or the payroll refuses unconfirmed rows.
4. **A gender field on the employee, used only for PT** (default), or no women's exemption (HR enters an
   exemption by hand).
5. **Run payroll warns (not blocks) when a site has no state** (default), or blocks.

#### Size
Medium: mostly research and data, plus the new shapes in two functions, the exemptions and the Rates page.

### 28 J: as built (2026-11-27; approved with the defaults)
- **The rule shapes** (`services/india_compliance.py`, read from `statutory_rates.data`; old rows read the
  same way):
  - **PT:**
    - `none`: the state levies no PT
    - monthly slabs on the month's gross, with an amount for `february` or `march` (Madhya Pradesh)
    - `women_slabs`, used when the person's gender is female
    - `period: half_yearly` with its deduction `months`: on the half-year's gross. That is the earlier
      payslips, plus this month's gross for this month and the months left. It is deducted in its months
      (decision 2), or a sixth each month when the company rule `pt_half_yearly_spread` is on.
    - `period: yearly`: on the year's gross (12 × the month), in its month. With `each_month`, a twelfth
      each month (Jharkhand, Manipur, Meghalaya, Punjab).
    - `exemptions`: `senior_citizen:65` (by the date of birth), `disability`, `armed_forces`,
      `parent_of_disabled`
    - `due_day`
  - **LWF:**
    - `none`
    - fixed amounts in its `months`
    - `tiers` by the month's wages
    - `percent` of wages with `employee_max`, and the employer as a multiple or a fixed amount
    - `covered_wages_upto`
    - `due_day`
  - **Checks and text:**
    - `pt_detail` returns the amount and the reason for an exemption.
    - `pt_year_check` warns when a table passes the ₹2,500 yearly limit.
    - `describe` puts a rule in words.
  - **Callers:** the payroll (with the person and the month's gross for LWF tiers and percentages), the CTC
    calculator (no person: the half-year is 6 × the month) and 26 B's due dates (`due_day`) use them.
- **People:**
  - `employees.gender` (optional; HR edits it; copied from pre-boarding at joining; masked like the date of
    birth; erased by retention).
  - `pt_exemptions` (reason, dates, an optional document of the person, note). A current exemption wins.
    The payslip's warnings say "Professional tax: exempt (…)".
- **Run payroll:**
  - It notes "The site has no state: no professional tax or LWF worked out" on the person's row.
  - That note and the exemption note don't hold the payslip back from "Finalise all OK" (decision 5).
  - A change from the plan: the "unconfirmed rows" warning is shown on the Rates page, not on Run payroll.
- **Rates routes** (`routers/compliance.py`):
  - The validator takes the new shapes.
  - Each rate gives its text, warnings, source link and confirmed state.
  - `GET /compliance/rates/states?on=`: every state and union territory, with the PT and LWF rows in force
    and our sites in it.
  - `POST /compliance/rates/{id}/confirm`. Editing a row's figures or date clears its confirmation.
  - `/compliance/pt-exemptions` (GET, POST, DELETE).
- **Data:**
  - Migration `d4e9a1c3f5b7` (head) adds `statutory_rates.source_url / confirmed_by / confirmed_at`,
    `employees.gender` and `pt_exemptions`.
  - It also seeds **35 PT rows and 31 LWF rows**, researched on 2026-11-27, each with its source and a note.
    Only a few are from an official text; the rest say "unconfirmed" (decision 3).
  - A row whose date is not after the state's latest row goes in the day after it, if the figures differ,
    with "the law's date …" in its note.
  - Downgrade removes only these rows.
- **What the research changed:**
  - **West Bengal:** new PT slabs from 1 Oct 2026 (nothing up to ₹20,000; ₹208 over ₹1 lakh).
  - **Odisha:** PT abolished from 1 Apr 2026.
  - **Karnataka:** the February ₹300 from 1 Apr 2025.
  - **Assam:** new slabs from 1 Apr 2025.
  - **Maharashtra:** women's slabs (exempt up to ₹25,000).
  - **Haryana LWF:** the cap is ₹35 from 1 Jan 2026.
  - **Madhya Pradesh LWF:** the employer pays ₹50 from 30 Jan 2026.
- **Left for your advisor:**
  - **Jammu and Kashmir PT:** not set. Whether the 2005 Act's ₹250 a year is still collected is not
    known.
  - **Meghalaya PT:** the old schedule, marked likely outdated.
  - **Kerala and Tamil Nadu:** each local body sets its PT. The rows are Thiruvananthapuram
    Corporation's and Greater Chennai Corporation's: check your site's local body.
  - **Kerala LWF:** the factories scheme (shops: ₹50 / 50 a month).
  - **Punjab LWF:** stays ₹5 / 20; the Rs 10 / 40 amendment's assent is not confirmed.
  - **Goa LWF:** ₹60 / 180 from the 2015 amendment bill.
  - Employer minimums per establishment (Madhya Pradesh, Chhattisgarh LWF) are not worked out.
  - **The supervisory wage limits** of LWF are in the notes only.
- **Pages:**
  - **Compliance → Rates** (`components/StatutoryRates.jsx`):
    - **By state** (the default): each state's PT and LWF in words, from when, the source link, confirmed /
      unconfirmed with "Mark confirmed", and the warnings. There is an "In force on" date, "Only states
      with our sites" and a search.
    - **All rows.**
    - An editor for every shape: save as a new row from a date, or correct a row.
  - **Employees → edit:** Gender.
  - **The statutory tab:** PT exemptions (pay HR).
- **Tests:** `tests/test_pt_lwf_states.py`, 44 tests:
  - each shape and the month rules
  - half-yearly from the payslips
  - exemptions, the date of birth, no PT
  - rows by date
  - LWF fixed / tiers / percentage / coverage
  - the validator; the routes (states, confirm, exemptions)
  - the CTC estimate; the payroll with an exemption
  - **32 slab edges of the seeded states** (the migration's own rows)
  - the seeded half-yearly / women / LWF figures
  - J&K the only state without PT data
  - the notes not blocking
- **Unit suite:** 1205 passed.
- **Smoke on 5195:**
  - The migration up, down and up on Postgres (66 rows in, out, in).
  - Playwright: smoke, PT / LWF, compliance, Run payroll and advances, 12 passed.
  - `/compliance/rates/states` listed the 36 states.
  - Alice's November pay so far (₹7,840) was worked out at a site in Madhya Pradesh (PT 0: under
    ₹18,750), Haryana (LWF ₹15.68 / 31.36), Odisha (no PT), Tripura (PT ₹150) and West Bengal (PT 0 under the
    new slabs). It was not saved, and her site was put back.

### 28 M: benefits and group insurance, detailed plan (for approval, 2026-11-27)

**Why:** factories in India buy group health cover (GMC), accident cover (GPA) and term life (GTL) for
staff not covered by ESI. In the Gulf, employer health insurance is required by law (Dubai DHA,
Abu Dhabi DoH, Saudi CCHI). HR today keeps the member list, the joiners and leavers to report to the
insurer, the premium and the e-cards in spreadsheets. Razorpay offers this through Plum.

**What we already have:**
- **Salary structures (26 D):** employer lines in the CTC.
- **Payroll:** deductions.
- **Pre-boarding:** collects nominees.
- **The document vault, joining and exits, tax declarations (80D), notifications.**

#### 1. Plans
- **A plan:**
  - the company and its type (group health / personal accident / term life / other; Gulf: the emirate's or
    Saudi mandatory medical)
  - the insurer and the policy number; the TPA (third-party administrator: name, helpline, claim link)
  - from / to dates (usually a year)
  - the sum insured: per person or per family (floater), or a multiple of the yearly CTC (term life)
- **Who it covers:**
  - by employment type, grade and site
  - after probation or from joining
  - leaving out people covered by ESI (default for group health)
  - mandatory (everyone eligible is enrolled) or optional
- **Dependants allowed:** spouse, children (how many; up to what age), parents or parents-in-law (one
  pair or both), each with its own premium.
- **The premium:**
  - flat per member or by age band, per year
  - GST (18 %) added
  - the employer's and the employee's share (a % or an amount per member type)
  - voluntary top-ups the employee pays in full
- **Renewal:** a plan is copied to the next year, with its members carried over.

#### 2. Dependants
- A person's family members: name, relation, date of birth, gender. They are filled from pre-boarding
  where given.
- Proof (a document in the vault) when the plan asks for it.
- Each change is checked against the plan's rules (age limits, how many children).

#### 3. Enrolment
- **At joining:** the person picks the optional plans and the dependants within N days (default 30). For a
  mandatory plan, they are enrolled on joining or on confirmation.
- **The yearly window:** the plan's open dates. People add or remove dependants and top-ups.
- **Life events** (marriage, a birth or adoption) within 30 days, at any time.
- **Pay HR approves each change** (decision 5). It shows the premium change.
- **A leaver** is taken off from the last working day.

#### 4. Premium, pay and tax
- **The employer's share** is a CTC line ("Group health insurance") in the salary structure and the
  offer, worked out from the person's members (26 D's calculator shows it).
- **The employee's share** is deducted in the payroll: monthly, or at once in the month enrolled (set per
  plan). The payslip shows "Group health insurance (your share)".
- **Joiners and leavers mid-year:** premium pro rata by days. A leaver's paid share for the rest of the
  year is refunded in the final settlement (per plan: refund or not).
- **80D (old regime):** the person's own premium share for themselves and their family goes into their
  tax declaration automatically, with the parents' part apart (decision 9).

#### 5. The insurer
- **The member list** (Excel: employee code, name, relation, date of birth, gender, sum insured, from
  date) at the start.
- **The monthly endorsement file:** additions (joiners, new dependants) and deletions (leavers, removed
  dependants), each with dates and the pro-rata premium, in the plan's column layout. It is marked "sent"
  once it has gone.
- **E-cards:** HR uploads the insurer's zip or PDFs, matched by employee code or member id in the file
  name, as with the TDS certificates. Each person sees their card in My Documents and in the app ("My
  benefits"), with the TPA helpline and claim link.
- **Claims** stay with the insurer and the TPA (no claim handling in the app). The person sees how to
  claim.

#### 6. Reports and accounts
- **Pay HR:**
  - members per plan
  - premium by company and department (employer and employee)
  - pending changes
  - the endorsements sent
  - the cards missing
- **The journal:** the employer's premium (debit "Staff welfare: insurance") and the recovered employee
  share (credit, like other deductions).

#### 7. Data (one migration)
- `benefit_plans` (the plan, its rules, premium table as data, layout of the insurer's file)
- `dependants`
- `benefit_enrolments` (the person, the plan, who is covered, top-up, from / to, status, the premium per
  year: employer / employee)
- `benefit_changes` (asked, approved / rejected, the life event and its proof)
- `benefit_endorsements` (a month's file: additions / deletions, sent at)
- `benefit_cards` (the file, matched to a person)
- Plus payroll and structure links.

#### 8. API and pages
- **Pages:**
  - **My benefits** (the person): my plans, who is covered, what I pay, my e-card, the TPA, enrol and
    change in the window or after a life event, my dependants.
  - **Payroll → Benefits** (pay HR): plans (set up and renew), members, changes to approve, endorsement
    files, e-card upload, reports.
  - The salary structure and the offer show the employer premium line.
  - The payslip shows the employee share.
- **Routes:**
  - `/api/benefits/plans`, `/api/benefits/members`, `/api/benefits/changes`, `/api/benefits/endorsements`
    (`.xlsx`), `/api/benefits/cards`
  - `/api/benefits/me`, `/api/benefits/me/dependants`, `/api/benefits/me/enrol`

#### 9. Tests (unit + smoke, as agreed)
- **Unit:**
  - eligibility (type, grade, site, probation, ESI)
  - dependants' rules (ages, counts, parents or in-laws)
  - the premium (flat, by age band, floater, GST, shares, top-up, pro rata)
  - the windows and life events; approval
  - the CTC line; the payroll deduction; the leaver's refund
  - the endorsement file (additions / deletions)
  - e-card matching; 80D
  - the journal
- **Smoke on 5195:** a plan; a worker enrols with a spouse and a child; HR approves; the payslip shows the
  share and the CTC the employer line; the month's endorsement file lists the addition; an e-card is
  uploaded and seen in My benefits.

#### Open decisions (default first)
1. **Our own records and the insurer's files (member list, endorsements, e-cards), with no insurer or
   broker API** (default; Plum and others have no open API for this), or an integration later.
2. **Group health, personal accident, term life and "other", plus the Gulf's mandatory medical**
   (default), or group health only.
3. **The premium as data per plan (flat or by age band, GST added); the employer's share in the CTC; the
   employee's share deducted monthly** (default), or at once.
4. **Dependants: spouse, up to 2 children up to age 25, and parents or parents-in-law (one pair); each
   plan can change these** (default).
5. **Enrolment within 30 days of joining, a yearly window and life events within 30 days; pay HR approves
   each change** (default), or changes take effect without approval.
6. **A monthly endorsement file (Excel) in the plan's layout** (default), or a full member list each month.
7. **E-cards uploaded by HR, matched by employee code / member id, shown to the person** (default).
8. **People covered by ESI are left out of group health by default** (each plan can change it).
9. **The employee's premium goes into the old-regime 80D declaration automatically** (default), or the
   person enters it.

#### Size
Large: about the size of 26 A. Plans, dependants, enrolment with approvals, the premium in the CTC and
payroll, the insurer's files and the cards.

### 28 M: as built (2026-11-27; approved with the defaults)
- **Models and migration** (`models/benefits.py`, migration `f9c762fafaee`, head):
  - `BenefitPlan`: the plan's type, insurer, policy, TPA and claim link, dates, cover (per person / floater /
    a CTC multiple), mandatory or optional, eligibility, dependants' rules, the premium as data, top-ups,
    recovery (monthly / once), the refund on exit, the joining days, the window, the life-event days, the
    insurer's file columns, renewed from.
  - `Dependant`, `BenefitEnrolment` (who is covered, from / to, the year's premium and the employer's /
    employee's shares, the insurer's member id), `BenefitChange`, `BenefitEndorsement`, `BenefitCard`.
- **`services/benefits.py`:**
  - **Eligibility:**
    - the company, employment type, grade, site
    - after probation
    - not covered by ESI (default for group health): the last payslip had ESI, or with no payslip yet, the
      pay is within the ESI limit
    - not agency staff
  - **Dependants' rules** (default): a spouse, up to 2 children up to 25, parents or parents-in-law (one
    pair). Life and accident plans cover the person only.
  - **The premium:** per member, flat or by age band (age on the plan's start), or per thousand of the sum
    insured (term life: a multiple of the yearly CTC). GST 18 % is added. The employer pays a % of each
    member type (default: self, spouse and children in full, parents nothing). A top-up is the employee's.
  - **Changes:**
    - **Joining:** within the joining days, from the joining date.
    - **The yearly window:** from that day, or the plan's start.
    - **A life event** (marriage, birth, adoption, other): within its days, from the event.
    - **HR on a person's behalf** (approved at once). One waiting change at a time.
    - **Approval:** pay HR, not your own. The enrolment before ends the day before.
  - **Mandatory plans** enrol everyone eligible on their own, from joining or the plan's start (HR's
    "Enrol everyone eligible", and daily). Leavers' enrolments end on the last working day (daily).
  - **Renewal** copies the plan to the next period and carries over the members covered on its last day
    (a child over the age drops off).
- **Pay, CTC, tax, settlement:**
  - **The payroll** deducts "<plan> (your share)": monthly for the days covered, or at once in the month the
    cover starts (the rest of the plan). It is within the deductions limit, like other deductions.
  - **The CTC:** the line "Group insurance (employer)" (the year's employer share / 12). It is added to
    any structure while the person is covered, in the calculator, the offer and the breakup.
  - **80D (old regime):** the person's group health share in the financial year (self and family, parents
    apart) is counted in the declaration, with or without one.
  - **The final settlement** refunds a premium recovered at once for the days after the last working day
    (per plan).
- **The insurer:**
  - **The member list:** Excel, on a day.
  - **The monthly endorsement file:** additions (a member's cover starting after the plan's start) and
    deletions (ending before its end), each with the pro-rata premium with GST, in the plan's columns
    (Excel). It is marked sent. A change of dependants is not a deletion and re-addition of the others.
  - **E-cards:** a zip or PDF, matched by the employee code or member id in the file name, or by hand. A
    newer one replaces the old. The person and pay HR only can open it.
- **The journal:** debit "Staff Welfare: Group Insurance" (the employer's share for the month, by
  department), and credit "Group Insurance Premium Payable" (the employer's share and the staff's share,
  taken out of "other deductions").
- **Privacy:** a former employee's family members and e-cards are erased by the retention job.
- **Joining:** pre-boarding's nominees whose relation is clear (wife, son, father, ...) become family
  members.
- **Routes:** `routers/benefits.py`: `/api/benefits/plans` (and `/renew`, `/enrol-eligible`,
  `/members.xlsx`), `/members`, `/enrol`, `/changes` (`/approve`, `/reject`), `/endorsements` (`.xlsx`,
  `/sent`), `/cards` (`/upload`, `/match`, `/file`), `/employees/{id}/dependants`, `/report`, `/me`
  (`/dependants`, `/preview`, `/changes`).
- **Pages:**
  - **My benefits** (`pages/MyBenefits.jsx`, `/benefits`, in the menu for everyone): each plan's cover and
    who is covered, what you and the company pay, the e-card, the TPA and how to claim, enrol / change
    (joining, the window, a life event) with a live premium, leaving an optional plan, my family, my
    requests.
  - **Payroll → Benefits** (`components/Benefits.jsx`): Plans (set up, renew, enrol everyone eligible, the
    member list), Changes (approve / reject), Members (member ids, enrol someone), Insurer files
    (endorsements, e-cards), Report (by department, changes waiting, cards missing).
- **Tests:** `tests/test_benefits.py`, 11 tests:
  - plan checks and eligibility (type, probation, ESI, agency); dependants' rules
  - the premium (flat with GST and shares, age bands, a CTC multiple, a top-up)
  - joining / life event / window / leave with approval and rejection; mandatory enrolment and leavers
  - the payroll deduction, the CTC line and 80D; recovery at once and the settlement refund
  - endorsements, e-cards and the journal; renewal; the routes; the retention erase
- **Unit suite:** 1215 passed (and the retention test since).
- **Smoke on 5195:**
  - The migration up, down and up on Postgres. Playwright: smoke, benefits, Run payroll, advances, PT / LWF,
    10 passed.
  - A plan was set up (₹5,000 self / spouse, ₹3,000 child, ₹10,000 parent, GST 18 %, parents paid by the
    employee).
  - Alice added a spouse, a child and her father and asked in the window: ₹27,140 a year, company
    ₹15,340, her ₹11,800. HR approved it.
  - November's endorsements listed 4 additions from 27 Nov (self ₹2,020.55 pro rata).
  - Her e-card matched by member id (she has no employee code on 5195) and opened for her, not for Bob.
  - Her November pay so far deducts ₹129.32 (4 days). The CTC line is ₹1,278.33 a month, and her 80D
    (parents) is ₹4,041.10.
  - The smoke left on 5195: the plan "Smoke GMC 2026-27" with Alice's family and card, and the Playwright
    plan.

### 28 O: documents encrypted, the contract view-only and signed digitally, detailed plan (for approval, 2026-11-27)

**Asked (2026-11-27):** "document verification and its save in encryption", and "selected candidate read
the contract, it should not be downloaded, and sign the contract digitally".

**What we have today (checked in the code):**
- **Verification:** documents a person uploads are "pending" until HR verifies or rejects them (with a
  reason; who and when are kept). Pre-boarding sections are verified one by one. Expiry reminders are sent
  at 60 / 30 days and on the day. There is no automatic check against a government or bank source.
- **Encryption:** only secrets are encrypted (API keys, RazorpayX keys, camera passwords, the candidate link
  tokens; Fernet). **Every uploaded or generated file is stored as it is on disk**, in about 20 places:
  - the vault, pre-boarding, employee documents and generated letters
  - offers and signed offers
  - tax proofs, TDS and payee certificates, bills, e-cards, challans
  - expenses, help desk, feed, profile changes, exits, journeys
  Bank account numbers and Aadhaar are plain text in the database.
- **The contract:**
  - The candidate reads the offer / appointment letter in a sandboxed frame on their phone. There is no
    download button, but the text can be copied and printed, and there is no watermark.
  - **Signing** is a simple electronic signature: a code to their phone, then the full name typed (it must
    match), with the time, IP and device. The signed PDF has an audit page, and its SHA-256 is kept. HR
    countersigns the appointment letter.
  - The PDF itself is not sealed, so a change to it is not detected inside the file.

#### 1. Files encrypted at rest
- **One storage helper** for every file the app writes or serves (the ~20 places above): AES-256-GCM, with
  a random nonce per file, a small header (format and key id) and a tag that detects any change. Files are
  decrypted only when sent to someone allowed to see them.
- **The key** is `FILES_KEY` in `.env`, separate from `SECRET_KEY`; a key id allows rotation (new files with
  the new key, old ones read with the old one until re-encrypted). Without the key the files can't be read:
  **back it up apart from the server** (decision 2).
- **Existing files:** they are read as before until a one-off command encrypts them in place (run on 5195,
  then on 5185 when you say). The command is safe to run again.
- **Not in the app's scope:** the database's own disk and the backups. Those are the server's (disk
  encryption, encrypted backups); the plan notes how.

#### 2. Sensitive fields encrypted in the database
- **Bank account numbers** (employees and payees), **Aadhaar** and the **passport / national ID numbers**
  are encrypted with the same key.
- A **last-4** is kept for display, and a keyed hash for "is this account used twice?" checks.
- **PAN stays plain** (decision 3): the TDS files, certificate matching and Form 138 / 140 need it, and it
  is already masked for HR roles that may not see it (field security).
- The bank file and RazorpayX use the decrypted value only while the file / payout is made.

#### 3. The contract: view-only
- **The letter is shown as page images, not text:** the server makes the PDF, turns each page into an
  image, and draws a **watermark** on every page (the candidate's name, phone ending ••1234, date and
  time, "Confidential: not for sharing").
- **No download for the candidate**, before or after signing (decision 4). HR keeps the signed PDF; the
  candidate's copy comes from HR at joining (in their documents).
- **In the page:** no text to select or copy, right-click and long-press saving switched off, printing
  shows a blank page, the images are sent with "no-store" (not kept in the phone's cache), and the session
  is short (15 minutes, then the code again).
- **Screenshots can't be stopped by any website.** The watermark shows whose copy it was.
- This needs one new library to turn PDF pages into images: **pypdfium2** (Apache / BSD licence),
  installed when the backend image is built.

#### 4. Signing digitally
- **Option A (default, free):**
  - The candidate signs on the screen with a finger (the drawn signature) and types their name, after the
    code to their phone.
  - The signed PDF carries the drawn signature on the signature line and the audit page (time, IP, device,
    the code's phone, the letter's hash).
  - The PDF is **sealed with the company's digital certificate (PAdES, pyHanko)**: any change to the file
    after signing shows in Adobe Reader and in our "check a signed PDF" page.
  - The seal certificate: generated for each company at first (self-made: the change detection works, but
    Adobe shows the signer as "not trusted"). The company can upload a real document-signing certificate
    (a Class 3 organisation DSC, .pfx) for a trusted seal.
  - HR's countersignature on the appointment letter works the same way (drawn or typed, sealed again).
- **Option B (later, paid):** **Aadhaar eSign** through a licensed provider (eMudhra, Digio, Leegality,
  NSDL e-Gov). It is the strongest under the IT Act, with a cost per signature and a provider account.
  The signing step is written so B can be added as a second way without changing the rest.
- **"Check a signed PDF"** (HR): upload a PDF to see whether it is the one we signed (the hash on record
  and the seal intact).

#### 5. Verification (kept, with two small additions)
- The verify / reject steps stay as they are. Two additions:
  - the verifier's note is shown to the person
  - a document can't be marked verified without its file
- **Automatic checks** (PAN, bank penny-drop, Aadhaar / DigiLocker) need a paid provider: later, as you
  said (decision 5).

#### 6. Data (one migration)
- `encrypted` flags where a file's row has no other way to tell.
- The sealed copies of the sensitive fields, with their last-4 and keyed hash; the plain columns emptied
  by the migration after copying.
- `company_seals` (per company: certificate, key sealed, uploaded or generated).
- The offer's signature gains the drawn image (stored encrypted) and the seal's details.

#### 7. Tests (unit + smoke, as agreed)
- **Unit:**
  - encrypt / decrypt round trip; a changed byte refused; old plain files still read; the one-off command
    (twice)
  - every file route serves the decrypted file to the allowed person only
  - the sensitive fields: sealed, shown masked, duplicate checks by hash, the bank file and payout still
    right
  - view-only: the page images have the watermark; no PDF route for the candidate; "no-store" headers
  - signing: drawn and typed, the seal valid, a changed PDF detected; the countersignature; "check a signed
    PDF"
- **Smoke on 5195:**
  - the one-off command run, and the files on disk not readable as PDFs or images
  - a candidate opens the offer (images with the watermark, no download), signs with a drawn signature
  - the sealed PDF verifies; HR downloads it; a changed copy is flagged

#### Open decisions (default first)
1. **Signing: option A (drawn signature, code to the phone and the company seal), free** (default), or B
   (Aadhaar eSign, a paid provider) now.
2. **The key in `.env` (`FILES_KEY`), backed up by you apart from the server** (default), or a key service
   (cloud KMS) later.
3. **PAN stays plain (masked by field security); bank numbers, Aadhaar, passport and national IDs
   encrypted** (default), or PAN encrypted too (with a keyed hash for matching).
4. **The candidate never downloads the letter, before or after signing; HR gives the signed copy at
   joining** (default), or a download after signing.
5. **Automatic verification (PAN / bank / Aadhaar through a provider) later** (default, as you said).

#### Size
Medium to large: the storage helper reaches about 20 places. The field encryption has a data migration.
The view-only pages and the seal are new.

### 28 O: as built (2026-11-27; approved with the defaults)
- **Files encrypted at rest** (`services/filestore.py`):
  - **The scheme:** AES-256-GCM, with a header (`HRMSENC1`, key id, nonce) and a tag that refuses a changed byte
    (409). An older plain file is still read until it is encrypted.
  - **Every write:** all 20 places that write files now go through `filestore.write`: the vault, pre-boarding,
    employee documents and generated letters, offers and signed letters, the drawn signatures, tax proofs, TDS
    and payee certificates, bills, e-cards, challans, expenses, help desk, feed, profile changes, exits,
    journeys, device photos.
  - **Every read:** the 22 places that serve files now go through `filestore.send` (decrypted, `no-store`).
    Document hashing, the privacy export, face enrolment and the documents download read through it too.
  - **The key:** `FILES_KEY` (32 bytes, base64; `python -m app.services.filestore new-key` makes one). Older
    keys go in `FILES_KEY_OLD`. Until `FILES_KEY` is set, the key is derived from `SECRET_KEY` (a warning
    in the log), and that derived key stays readable after `FILES_KEY` is set, so the switch is safe.
  - **5185:** reads `FILES_KEY_5185` from the `.env` next to its compose file.
  - **The one-off command:** `python -m app.services.filestore` encrypts the plain files in place and is safe
    to repeat. `... rotate` re-encrypts files sealed with an older key.
- **Database fields sealed** (`core/fieldcrypt.py`, transparent: the code sees plain values):
  - **Same value, same ciphertext (AES-SIV):** bank account numbers (employees and payees), IBANs, ID
    document numbers (Aadhaar, passport, national ID). Duplicate checks with `==` still work.
  - **Random ciphertext (AES-GCM):** pre-boarding's answers, as a whole.
  - **Migration `61a858652c4d` (head):** widens the columns, seals the existing values in place (downgrade
    opens them again) and adds `company_seals`.
  - **PAN stays plain** (decision 3), masked by field security.
- **The contract, view-only** (`services/letter_view.py`):
  - The candidate's offer and appointment letter are sent as page images (the PDF made once per letter and
    turned into images with pypdfium2). Each page carries a watermark: the name, the phone ending, the date
    and time, and "Confidential". The images are sent with `no-store`.
  - The public routes no longer send the letter's text. There is no PDF route for the candidate (decision 4).
  - The offer link's session is 15 minutes. The pre-boarding link keeps 2 hours, since its forms take
    longer.
  - **In the page:** no selecting, saving or dragging; printing shows "Printing is not allowed"; a view-only
    note. Screenshots can't be stopped; the watermark shows whose copy it was.
- **Signing (option A):**
  - Accepting needs the signature drawn on the screen (a PNG, not empty, up to 300 KB), with the typed name
    and the code to the phone. The drawing is stored encrypted and shown on the acceptance record page.
  - The PDF is sealed with the company's seal (PAdES, pyHanko; `services/pdf_seal.py`). The seal is
    generated per company (self-made: changes are detected, but Adobe shows the signer as not trusted). A
    `.pfx` (e.g. a Class 3 organisation DSC) can be uploaded for a trusted seal.
  - HR's countersignature (drawing optional) makes the letter again with both records and seals it again.
    The candidate-signed copy and its hash are kept.
  - **"Check a signed PDF":** is it one we signed (its hash on record), and is every seal intact (and does it
    cover the whole file)?
  - Option B (Aadhaar eSign) is left for later.
- **Routes:**
  - `/api/public/offer/{token}/letter/pages/{i}`, `/api/public/join/{token}/appointment/pages/{i}`
  - the accept routes take `drawing`; the countersign takes an optional `drawing`
  - `/api/hiring/seal` (GET, POST a `.pfx`), `/api/hiring/check-pdf`
- **Pages:**
  - The offer link and the appointment step show the letter as pages (`components/LetterPages.jsx`), with a
    signature pad (`components/SignaturePad.jsx`).
  - HR's countersign has an optional pad.
  - **Joiners → "Signing & seal"** (`components/SigningSeal.jsx`): the seal, the `.pfx` upload and "Check a
    signed PDF".
- **Verification:** unchanged (HR verifies / rejects with a reason). Automatic checks are later
  (decision 5).
- **Tests:** `tests/test_secure_documents.py`, 10 tests:
  - files (round trip, a changed byte, plain files, the pass, rotation), vault files on disk
  - the sealed fields in the table and plain in the code, equality
  - view-only pages and the watermark; the public letter without text, the pages `no-store`, no candidate
    PDF
  - the drawing checks; a sealed signed PDF and a changed one detected
  - an uploaded seal and the countersign; the check route inside the app
  - The live-API tests (offers, pre-boarding, hiring) send a drawing and read pages.
- **Unit suite:** 1226 passed.
- **Smoke on 5195:**
  - The migration up, down and up on Postgres, with the stack's data: 16 bank accounts and 46 pre-boarding
    records sealed.
  - Playwright 16 passed: offers accepted with a drawn signature on the page images, the appointment signed
    and countersigned, plus benefits, payees, Day 1, smoke.
  - Every file the run made was encrypted on disk, and a planted plain file was encrypted by the pass.
  - A signed offer downloaded by HR checked as "ours, sealed, intact, the whole file". A changed copy
    checked as "not ours, not intact".
  - Found and fixed in the smoke: the PDF check failed inside the async route (pyHanko runs its own event
    loop). It now runs in a thread.
  - 5195 keeps no volume for stored files, so files made before a rebuild are gone there.
- **5185 (updated 2026-11-27, with your OK):**
  - Its stored files are on two named volumes now (`hrms5185_stored`, `hrms5185_empdocs`). Before this, every
    update lost the uploaded files; they now survive a recreate (checked).
  - `FILES_KEY_5185` was generated into the `.env` next to `docker-compose.5185.yml`. **Keep a copy of it
    apart from the server.**
  - The migration ran. The 2 punch photos it had were kept and encrypted by the one-off command.

### 28 N: instant reimbursements, detailed plan (for approval, 2026-11-27)

**Why:** a worker who spent money for the company (travel, tools, a medical test) waits up to a month for it to
come with the salary. Razorpay: "Instant reimbursements: pay approved claims without waiting for payroll."

**What we have today (checked in the code):**
- **Expense claims** (Phase 14 A): the person submits, the manager approves, then HR / Finance (with cuts and
  reasons). An approved claim is **paid with the next salary** (stamped at compute, "paid" when the month is
  final, not taxed), or by an off-cycle run (26 E). A leaver's are paid in the final settlement.
- **Travel advances:** HR records "advance paid" by hand; no money moves through the app. The trip's claims
  are set against the advance, and what is left unsettled after 30 days is recovered as a loan.
- **Payment batches** (26 A): bank file or RazorpayX, approved by a second person with the 2-step code;
  sources today are month / off-cycle / released / bills / salary advances.

#### 1. Paying a claim now
- **When HR / Finance approves a claim**, they can tick **"Pay now"** (decision 2). The claim is marked to pay
  now instead of with the salary.
- **A company setting** "Pay approved claims at once" (off at first) ticks it for every claim of that company.
- **The person may ask "pay me now"** when submitting (a tick). HR sees the ask and decides at approval.
- **Payment batches gain the source "Expense claims"** (decision 1):
  - approved claims marked to pay now, not stamped to a payroll yet, not in a final settlement, not in a live
    batch, with something payable (after the travel advance)
  - to the salary account: bank file or RazorpayX (purpose `payout`); cash-paid people are left out with
    "pay in cash and mark it paid outside"
  - the second person approves with the 2-step code, as today
- **Once paid**, the claim is "paid" (paid now, with the UTR / batch reference). The payroll skips it. The
  person is told "Your claim was paid" (app; WhatsApp if they opted in, new event `claim_paid`).
- **A failed or reversed payment** puts the claim back to "approved, pay now", and it can go in the next batch.
  Untick "pay now" and it comes with the next salary instead (decision 5).
- **Safety:** a claim in a live batch is not paid by a payroll compute, and a claim stamped to a computed
  payslip is not picked by a batch, so it is never paid twice.

#### 2. Travel advances paid through the app
- **An approved trip's advance** can be paid through the same batches (decision 3): the source includes "travel
  advances to pay".
- Once paid, the trip's advance is recorded (amount, date, reference), as HR records it by hand today. The rest
  of the advance rules stay as they are (claims set against it, recovery after 30 days).
- HR can still record an advance paid outside the app (cash), as today.

#### 3. Reports and accounts
- **The claims list:** a "Paid now" / "With salary" / "In settlement" column; a filter "to pay now, not yet in
  a batch".
- **The journal** (the month the claim was paid):
  - a claim paid now: debit "Staff Expense Reimbursements" (by department), credit "Bank (claims paid)"
  - a travel advance paid: debit "Staff Loans & Advances", credit the same bank ledger
  - claims paid with the salary stay in the payroll journal as today

#### 4. Data (one migration)
- `expense_claims` gains `pay_now`, `pay_now_asked`, `paid_via` (payroll / now / settlement / advance /
  outside) and `payment_ref`.
- `travel_requests` gains `advance_payment_ref`.
- `payout_lines` gains `claim_id` and `trip_id`. The payout source is `claims`.
- The company setting (in the existing expense policy).

#### 5. API and pages
- **Pages:**
  - **Expenses → a claim:** "Pay me now" (the person, when submitting); "Pay now" when HR / Finance approves;
    "Paid now on …, UTR …".
  - **Expenses → policy:** "Pay approved claims at once".
  - **Payroll → Payouts:** the source "Expense claims and travel advances".
- **Routes:** the claim's approve takes `pay_now`; `POST /api/expenses/claims/{id}/pay-now` {on / off} for HR;
  the payout source `claims`.

#### 6. Tests (unit + smoke, as agreed)
- **Unit:**
  - pay now at approval; the company setting; the person's ask
  - the batch source (what is in, what is left out and why); bank file and the fake RazorpayX
  - paid: the claim, the UTR, the message; not paid again by the payroll
  - a stamped claim not picked; a reversal back to "pay now"; untick goes to the salary
  - a travel advance paid through a batch; the journal lines
- **Smoke on 5195:** a claim approved with "pay now", paid in a bank-file batch, shown paid. The next payroll
  doesn't pay it again.

#### Open decisions (default first)
1. **Paid through payment batches (bank file / RazorpayX, a second person with the 2-step code)** (default), or
   a one-person "pay now" button.
2. **HR / Finance ticks "Pay now" per claim at approval; the person can ask for it; a company setting can make
   it the rule (off at first)** (default), or every approved claim is paid at once.
3. **Travel advances are paid through the same batches** (default), or stay recorded by hand.
4. **No extra limits:** the batch's per-person and per-batch limits apply (default), or a cap per claim.
5. **A failed or reversed payment goes back to "pay now"** (default), or to the next salary.
6. **Gulf companies: bank file only (RazorpayX is India only)** (default).

#### Size
Small to medium: it reuses the claims, the payment batches and the payout safety rules.

### 28 N: as built (2026-11-28; approved with the defaults)
- **Data** (migration `bb63ac1d8988`, head):
  - `expense_claims` gains `pay_now`, `pay_now_asked`, `paid_via` (payroll / now / settlement / advance /
    outside; claims already paid with a salary are marked payroll) and `payment_ref`.
  - `travel_requests` gains `advance_payment_ref`.
  - `payout_lines` gains `claim_id` and `trip_id`; the payout source is `claims`.
  - The expense policy gains `pay_now_default` (off at first).
- **Pay now:**
  - The person can ask when submitting ("pay me as soon as it's approved").
  - HR / Finance ticks it when approving. Not given, the company's setting decides.
  - On an approved claim HR can switch it on or off (`POST /expenses/claims/{id}/pay-now`). This is refused
    once the claim is in a computed payslip, a live batch or the final settlement.
  - The approval message says "will be paid to your bank account soon" or "comes with your next salary".
- **Payment batches, source "Expense claims and travel advances":**
  - Approved claims marked pay now, not stamped to a payslip, not in a settlement, not in a live line, with
    something payable.
  - Approved trips whose advance isn't paid yet (`trips`, on by default).
  - To the salary account. Cash-paid people are left out with "untick pay now to pay it with the salary".
    One batch, one company.
  - The second person approves with the 2-step code.
- **Paid:**
  - The claim is "paid" (via now, the UTR or the batch reference), and the person is told (the app, and
    WhatsApp through the existing message). The payroll and an off-cycle run skip pay-now claims and
    claims in a live line, so a claim is never paid twice.
  - A travel advance paid through a batch is recorded like the hand-recorded one: amount, date, the approver
    and the reference.
  - A failed or reversed line puts the claim back to "approved, pay now". It stays with its batch, retried
    there (as salary lines are) or marked paid outside. This is a change from the plan's "the next batch".
- **The journal:** claims paid at once debit "Staff Expense Reimbursements" (by department), and travel
  advances paid through a batch debit "Staff Loans & Advances". Both credit "Bank (claims and travel
  advances paid)". Claims paid with the salary stay in the payroll journal.
- **Pages:**
  - **A claim:** the "pay me now" tick when submitting; the HR approval's "Pay now" with an "Asked to be paid
    now" chip; the pay now / with the salary switch on an approved claim; the status line ("Paid now on …
    (ref …)", "Paid with the … salary", "Will be paid to your bank account soon").
  - **The claims list:** "How paid"; "To pay now"; "Pay approved claims now" goes to the payment batch
    with the source picked.
  - **The policy:** "Pay approved claims at once".
  - **Payouts:** the source, with "Include travel advances".
  - **A trip:** "Paid to the bank account on … (ref …)".
- **Found by the frontend agent and fixed:** the policy route dropped `pay_now_default` (its request model
  lacked the field). It now keeps it, with a test through the route.
- **Tests:** `tests/test_instant_reimbursements.py`, 8 tests:
  - pay now at approval, asked, the setting
  - paid by bank file and not by the payroll
  - a stamped claim not picked; untick to the salary
  - RazorpayX paid, reversed and retried in its batch
  - cash people left out; travel advances paid through a batch
  - the journal; the routes; the policy route
- **Unit suite:** 1233 passed (plus the policy route test since).
- **Smoke on 5195:**
  - The migration up, down and up on Postgres. Playwright: smoke, expenses, payouts, advances, joiners,
    15 passed.
  - Alice asked for pay now on a ₹750 taxi claim. Carol approved it, then HR approved it with pay now.
  - The batch had only that claim, paid by bank file. The claim showed "paid now, Batch 3", and the payroll
    didn't pick it up before or after.
  - Alice was told "₹750.00 was paid to your bank account (ref Batch 3)".

### 28 P: ready-made connectors, detailed plan (for approval, 2026-11-28)

**Why:** Razorpay lists ready integrations (accounting, calendars, chat, other HR tools). The client's finance
team uses Tally or Zoho Books. Managers live in WhatsApp, Slack or Teams. A company moving from another HRMS
needs its people and the year's pay brought over.

**What we have today (checked in the code):**
- **Accounting:** the monthly journal: payroll, plus contractor bills, salary advances, claims paid now and
  insurance. It is downloaded as **Tally XML** or a **GL CSV**, with the ledger names set by HR. Nothing is
  pushed.
- **Single sign-on:** Microsoft Entra ID, Google Workspace, Okta or any OIDC provider (Phase 17 B), plus
  **SCIM** (the identity provider creates and deactivates people).
- **The client's own systems:** a read / write **API with keys and scopes** and signed **webhooks** for 12
  events (punches, leave, payroll finalised, employees, devices). There is also the MCP server for AI apps.
- **Bulk import:** Excel templates for employees, leave balances, loans, allowances and assets.
- **Not there:** a push to an accounting app; calendar feeds; Slack / Teams; webhooks for the new parts
  (claims, advances, bills, payouts, benefits, offers); importing another HRMS's export; the year's pay so far
  for a mid-year switch.

#### 1. Accounting apps (the journal pushed, not downloaded)
- **Zoho Books** (India and Gulf data centres) and **QuickBooks Online**:
  - connected with OAuth from an app the client registers in their developer console (decision 1)
  - each of our ledgers mapped to one of their accounts (picked from their chart of accounts)
  - the month's journal posted as one manual journal, with the department as a tag / class when they
    use them
  - posted again after a reopen as a correction (the old one reversed), never twice
- **Tally Prime:**
  - the XML file as today
  - **"Send to Tally":** an optional push to Tally's own XML port when the server can reach it (the same
    office network or a tunnel), with the company name in Tally
  - Tally has no cloud API, so a Tally on a closed office PC still takes the file (decision 2)
- **For each push:** a log (when, what, their journal number, the error in words), "Post again", and a
  reminder on the payroll's finalise ("the journal is not posted yet").
- **Xero:** later, if a Gulf client asks.

#### 2. Calendars (no login needed by the calendar)
- **Calendar feeds (ICS)** that Google Calendar, Outlook and Apple Calendar subscribe to:
  - **mine:** my leave, holidays, shifts, my 1:1s
  - **my team's leave** (managers)
  - **the company's holidays** (per site)
- Each feed has a secret link the person can reset; a reset link stops the old one. Feeds hold no pay or
  personal details, only "On leave" or the holiday's name (decision 3).
- Two-way calendar sync (OAuth into Google / Microsoft) is later.

#### 3. Slack and Microsoft Teams
- **Messages to a channel** through the channel's incoming webhook (Slack) or Workflows / connector URL
  (Teams). For each channel HR chooses the events:
  - approvals waiting
  - payroll finalised, payouts done or failed
  - statutory dues near or late
  - a camera / machine offline
  - TimeGuard flags
  - new joiners, birthdays and anniversaries (the feed)
- **Each message** has a link into the app. People's pay and personal details never go into a channel.
- **Approving from Slack / Teams** (buttons) needs an app per workspace: later (decision 4).

#### 4. Webhooks for the new parts
- **New events:**
  - `expense.decided`, `expense.paid`
  - `advance.requested`, `advance.paid`
  - `bill.approved`, `bill.paid`
  - `payout.batch_done`, `payout.line_failed`
  - `benefit.change_decided`
  - `offer.accepted`, `appointment.signed`
  - `statutory_due.overdue`
- Each is sent with the same signing and the same rules as today.

#### 5. Moving from another HRMS
- **Import presets** that read the export files of **Keka, greytHR, Zoho People, RazorpayX Payroll** and a
  plain Excel. Their column names are mapped to ours (people, departments, sites, managers, bank, PAN /
  UAN / ESIC, salary structure, leave balances). A **mapping screen** handles any other file.
- **The year so far for a mid-year switch:**
  - per person, each month's gross, PF, ESI, PT and TDS already paid by the old system
  - TDS (the year's projection), the Form 130 figures and the PF / ESI checks then count them
  - a check report: our totals against the old system's
- **A dry run** shows what would be created / changed / refused, before anything is saved (as bulk import
  does today).

#### 6. The "Apps" page
- **One page (Integrations → Apps):** each connector with its status, connect / disconnect, last sync, its
  log and errors in words, and a test button.
- **Secrets:** tokens and keys are sealed (secretbox), shown once. Disconnecting removes the token.
- **Who:** only full HR (the HR role "full") connects or disconnects an app. The audit log records it.

#### 7. Data (one migration)
- `connectors` (kind, company, settings, the token sealed, status, last sync)
- `connector_runs` (each push / sync: what, result, the other side's reference, the error)
- `ledger_maps` (our ledger to their account per connector)
- `calendar_feeds` (person, kind, a token hash)
- `chat_channels` (Slack / Teams URL sealed, the events)
- `ytd_imports` (person, month, the figures, the source file)

#### 8. Tests (unit + smoke, as agreed)
- **Unit:**
  - the Zoho Books and QuickBooks journals built from our journal (accounts mapped, balanced, the
    department tag), posted to a fake of each API (the token refreshed, an error in words), a reopen
    posted as a correction
  - the Tally push to a fake Tally port
  - ICS feeds (the right events, no pay or personal details, a reset link refused)
  - Slack / Teams messages to a fake webhook (the events chosen, no personal data)
  - the new webhook events
  - each import preset with a sample export, the dry run, the year-so-far figures in TDS
- **Smoke on 5195:** the journal posted to the fake Zoho Books; a calendar feed opened; a Slack message
  sent to the fake; a greytHR-style export imported (dry run, then saved).

#### Open decisions (default first)
1. **Zoho Books and QuickBooks through an OAuth app the client registers (their client id / secret on the
   Apps page)** (default), or one app we register for all clients (we'd keep it approved with Zoho /
   Intuit).
2. **Tally: the XML file, plus "Send to Tally" when the server can reach Tally's port** (default), or the file
   only.
3. **Calendar feeds (ICS) with only "On leave" / holiday names** (default), or two-way sync now.
4. **Slack / Teams: messages to channels now; approving with buttons later** (default), or buttons now (an
   app per workspace).
5. **Import presets for Keka, greytHR, Zoho People and RazorpayX Payroll exports, with the year so far**
   (default), or the plain Excel template only.
6. **Xero and two-way calendar sync later** (default).

#### Size
Large, in parts. It can be built in this order and shown after each: 4 (webhooks) → 2 (calendars) → 3 (Slack /
Teams) → 1 (accounting) → 5 (migration).

### 28 P: as built (2026-11-28; approved with the defaults)
- **Migration `28ffdcc0f2fc` (head):** `connectors`, `ledger_maps`, `connector_runs`, `calendar_feeds`,
  `chat_channels`, `ytd_figures`.
- **Part 4, webhooks:** 12 new events.
  - **The events:** `expense.decided`, `expense.paid` (with the salary or at once), `advance.requested`,
    `advance.decided`, `advance.paid`, `bill.approved`, `bill.paid`, `payout.batch_done` (once a batch),
    `payout.line_failed`, `benefit.change_decided`, `appointment.signed`, `statutory_due.overdue` (once, the
    first overdue reminder).
  - They are signed and sent like the old ones, and HR's automations see them. The Integrations page lists
    them by itself.
  - A claim paid in the final settlement sends no event: the settlement commits on its own.
- **Part 2, calendar feeds (ICS)** (`services/calendar_feeds.py`):
  - **The feeds:** "mine" (my leave, my site's holidays, the days my shift changes, my 1:1s), "team" (my direct
    reports' leave; managers only) and "holidays". They cover 30 days back to a year ahead.
  - **Privacy:** leave shows as "On leave" or "On leave (half day)", never its type or reason. Pending leave is
    left out.
  - **The link:** a secret token (only its hash kept); a new link stops the old one; a leaver's feed stops.
  - **The format:** lines folded at 75 octets. My profile → Calendar gives "Add to Google / Outlook / Apple".
  - **A change from the plan:** shifts show only on the day they change, not as an event every working day.
- **Part 3, Slack and Teams** (`services/chat_channels.py`):
  - **A channel:** an incoming-webhook address (Slack: `hooks.slack.com`; Teams: Workflows / connector hosts),
    https, sealed and shown masked.
  - **The events:** the webhook events HR ticks for that channel.
  - **The message:** a safe line per event (names, dates, counts) with an "Open in the HRMS" link; Teams gets
    an Adaptive Card. Reasons, pay, bank and personal details never go into a channel. An event with no
    template is sent as its name.
  - **Who:** only full HR adds, changes or deletes a channel; any HR user can send a test.
  - **Where:** Integrations → Slack and Teams.
- **Part 1, accounting apps** (`services/accounting_apps.py`, Integrations → Accounting apps):
  - **Zoho Books:**
    - OAuth with the client's own app.
    - The data centre's accounts server; the return's `accounts-server` is used; the refresh needs no
      redirect.
    - Scopes `ZohoBooks.accountants.CREATE / READ / DELETE` and `settings.READ`.
    - `POST /journals` (JSON, `Zoho-oauthtoken`, `organization_id`); `DELETE /journals/{id}` to replace;
      the chart of accounts read for the map.
  - **QuickBooks Online:**
    - OAuth with the client's own app (Basic at the token URL); `realmId` from the return.
    - The latest refresh token is always kept, with its expiry; there is also a 5-year hard limit.
    - `journalentry` at minor version 75, `GlobalTaxCalculation: NotApplicable` outside the US.
    - Delete with the Id and SyncToken to replace; accounts read by query.
  - **Tally Prime:** today's Tally XML, with the company (`SVCURRENTCOMPANY`), POSTed to Tally's port when the
    server can reach it. `LINEERROR` means refused; `LASTVCHID` is the reference. Tally's voucher can't be
    deleted from here, so a second post of a month is refused until it is deleted in Tally.
  - **For each post:**
    - The journal must balance and every ledger used must be mapped (Zoho / QuickBooks).
    - The same figures are refused as "posted already". Changed figures replace the old journal on the other
      side (never twice).
    - A log of each try keeps the other side's reference and the error in words.
  - **Who:** full HR sets up, connects and disconnects; pay HR maps and posts. Secrets and tokens are sealed.
  - **The plan's finalise reminder** ("the journal is not posted yet") is not built: the runs list shows what
    was posted.
- **Part 5, moving from another HRMS** (`services/bulk_import.py`):
  - **The employees import** also reads the column names of Keka, greytHR, Zoho People and RazorpayX Payroll
    exports (Employee No / Number / ID, Date of Joining, Work Email, PAN Number, Bank Account Number, IFSC
    Code, Reporting Manager Employee Number, Location, ...). Our own column names win.
  - **A change from the plan:** this is one set of recognised names, not a preset per vendor or a mapping
    screen. A similar export works without editing.
  - **The new sheet "The year so far (from the old payroll)"** (pay HR):
    - each month the old payroll paid: gross, basic + DA, HRA, PF, ESI, PT, TDS
    - not for a month with a payslip here; updated on a re-upload
    - counted in the TDS projection (gross and TDS so far), the 80C / PT figures and Form 130's figures
    - never counted in the statutory dues or Form 138 (the old system paid and filed those months)
- **Tests:**
  - `test_connector_webhooks.py` (5), `test_calendar_feeds.py` (4), `test_chat_channels.py` (6),
    `test_accounting_apps.py` (4, fakes of Zoho Books, QuickBooks and Tally), `test_hrms_migration.py` (3).
  - The Zoho / QuickBooks / Tally details were checked against their documentation on 2026-11-28.
- **Smoke on 5195:**
  - The migration up, down and up.
  - Playwright 13 passed (connectors, expenses, payouts, smoke).
  - Alice's calendar feed opened as `text/calendar` with her events; the old link gave 404 after a new one.
  - A greytHR-style export passed the dry run with no errors.
  - A Tally push to an address it can't reach was refused in words ("is Tally open with the port on?") and
    logged.
  - Zoho Books and QuickBooks need the client's own registered apps to try for real.

### 28 Q: salary benchmarking, detailed plan (for approval, 2026-11-28)

**Why:** "Are we paying our welders and supervisors right?" When people leave for a few hundred rupees more,
HR needs to know where each role's pay stands: against our own bands, our own other sites, the market, and the
legal minimum. Razorpay lists salary benchmarking among its extras.

**What we have today (checked in the code):**
- **Pay grades** (Phase 15): per company, a monthly min / mid / max.
- **Pay revisions:** each line shows the compa-ratio (pay ÷ the grade's mid). The merit matrix suggests a %
  by the rating and below / at-or-above the mid. A band check flags pay below the min or over the max.
- **Minimum wages** per state, grade and date, with a check per person (Phase 6 B / 9).
- **Salary structures and the CTC calculator** (26 D). Gender (28 J) and dates of joining are on file.
- **Not there:** market figures, a role-by-role view, peers across sites, a pay equity view.

**About market data (decision 1):**
- There is no free, reliable source of salaries by role for India or the Gulf. Government data covers
  minimum wages, not market pay.
- Paid salary surveys (Aon, Mercer, WTW, Korn Ferry; local ones) are licensed to the company that buys them.
- Job sites (Glassdoor, AmbitionBox, Naukri) have no open data, and copying their pages breaks their terms.
- **So:** the app reads the market figures the client already has: a survey's Excel, or a sheet HR fills
  from offers, exit interviews and agency quotes. It never fetches them from the web.

#### 1. Market figures
- **A market sheet upload** (Excel / CSV):
  - the source (e.g. "Aon 2026, manufacturing, West India") and its date
  - per row: the survey's job code / title, level, city or region, currency, and the P25 / P50 / P75 (P10 /
    P90 if given) of monthly fixed pay or of the yearly CTC (marked)
- **Mapping:** each survey job is matched to our designations (and, if wanted, our grades), once. The match
  is kept for next year's file. Names that match exactly are suggested.
- **Ageing:** figures are moved forward to today by a yearly % HR sets (e.g. 8 % a year, as surveys advise),
  shown as "aged from Apr 2026 by 4.0 %".
- **The latest source wins** for a role, unless HR picks one.

#### 2. Benchmarks (pay HR)
- **By role** (designation × site, or × grade):
  - head count
  - our pay P25 / median / P75 (monthly gross or CTC, by the person's basis; daily and hourly pay turned
    into a month as in pay revisions)
  - the grade's band, compa-ratio median, the market P25 / P50 / P75, and our median as a % of the market
    median
  - the legal minimum for that state and grade, and the headroom above it
- **Each person** (opened from a role): pay, compa-ratio, position against the market (below P25 / P25–P50
  / P50–P75 / above P75), years in role, last rise.
- **Sites side by side:** the same role's median per site, for the spread between plants.
- **Attrition next to pay:** leavers of the last 12 months by role and their pay position, from the exits data.
  Example: "6 of 9 welders who left were below the market P25".

#### 3. Pay equity
- Women's and men's median pay by role and grade (the like-for-like gap) and overall (the raw gap). The same
  view by site and by employment type.
- **Groups smaller than 5 are hidden** (decision 3), so a person's pay can't be worked out from a group.
- It shows gaps only: no names in the equity view.

#### 4. Where it is used
- **Pay revisions:** each line also shows the market position. The guideline % can use "below market P50" as
  well as the band's mid (a company setting; default off).
- **Offers and the CTC calculator:** for the designation, the band and the market P25–P75 next to the offered
  pay, with a warning below P25 or above P75 (not blocking).
- **Reports:** an Excel of the role benchmarks and of the people below P25, below the band's min, or within
  5 % of the legal minimum.

#### 5. Who sees it
- **Pay HR only:** pay figures, as today. Managers see nothing new.
- **Field security (17 C)** applies: an HR role that can't see pay doesn't see these pages.
- **Exports** are logged.

#### 6. Data (one migration)
- `market_sources` (name, date, currency, the basis (monthly fixed / yearly CTC), ageing %, uploaded by / at,
  the file)
- `market_rates` (source, survey job code / title, level, region, P10–P90)
- `market_maps` (survey job → our designation / grade, region → our sites)
- Settings: the ageing %, the minimum group size (5), the revision guideline option

#### 7. Tests (unit + smoke, as agreed)
- **Unit:**
  - reading a survey sheet (two layouts, monthly and CTC); mapping and suggested matches; ageing
  - percentiles (small groups, daily / hourly pay turned into a month); compa-ratio and market position
  - headroom over the legal minimum; sites side by side; attrition next to pay
  - pay equity with the hidden small groups
  - the revision line and the offer warning; access (pay HR only)
  - the Excel
- **Smoke on 5195:** a market sheet uploaded and mapped; the role view with our median against the market;
  an offer below P25 warned.

#### Open decisions (default first)
1. **Market figures from the client's own survey files or HR's sheet, never fetched from the web** (default),
   or no market part (internal benchmarks only).
2. **Ageing by a yearly % HR sets (default 8 %)** (default), or the figures as they are.
3. **Pay equity with groups under 5 hidden** (default), or a different minimum.
4. **Pay revisions keep the band's mid for the guideline; "below market P50" is an option, off at first**
   (default), or on.
5. **Offers below P25 / above P75 warned, not blocked** (default).

#### Size
Medium: the market import and mapping, the role and equity views, and small additions to pay revisions and
offers. The bands, the compa-ratio and the minimum wages are already there.


### 28 Q: as built (2026-11-28; approved with the defaults)
- **Migration `5c1e9b7a3d20` (head):** `market_sources`, `market_rates`, `market_maps`, `market_region_maps`.
  Settings in `app_settings` under `benchmarks`: ageing % (8), smallest group (5), the revision guideline (off).
- **Market figures** (`services/benchmarks.py`, Salary benchmarks → Market data):
  - **Upload:** `.xlsx` or `.csv`, up to 5 MB. The header row is found in the first 10 lines by its names (job
    code / title, level, region / city, P10, P25 / lower quartile, median / P50, P75 / upper quartile, P90).
    A row needs a job and a median, and P10 ≤ P25 ≤ P50 ≤ P75 ≤ P90; other rows are skipped and listed.
  - **Basis:** monthly fixed pay or the yearly CTC, per source.
  - **Maps:** a survey job (its code, else its title) → our designation and, if wanted, a grade. Exact title
    matches are suggested after an upload. The maps stay for next year's file. Survey regions → our sites.
  - **Ageing:** by the source's own % or the company's (8 % a year), compounded from the survey date, and shown
    ("aged by 5.2 %").
  - **The latest active source wins** for a role. A source can be turned off or deleted (logged).
  - **The region:** the row of a region mapped to the person's site first, else a row with no region.
- **Benchmarks** (pay HR):
  - **By role** (designation × site, or × grade):
    - head count; our P25 / median / P75 on the market's basis; the band; the compa-ratio median
    - the market P25 / P50 / P75; our median as % of the market's; how many are below the market P25
    - the legal minimum and the lowest headroom over it
  - **The pay:** daily × 26 and hourly × 208 a month. CTC from the person's salary structure, else the
    monthly × 12.
  - **The legal minimum:** compared with wages (Basic + DA on a structure), as the minimum wage check does. A
    day rate is turned into a month (× 26).
  - **The people of a role:** pay, compa-ratio, the market position (below P25 / P25–median / median–P75 /
    above P75), years here, the last applied job change.
  - **Sites side by side:** the role's median and the market's per site.
  - **Attrition next to pay:** approved or completed exits of the last 12 months (1–36), by role, with each
    leaver's market position on their last day.
- **Pay equity:** women's and men's median monthly pay by role × grade (like for like), by site or by
  employment type, and overall (raw). A group with fewer than 5 women or 5 men is hidden and counted. No names.
- **Where it's used:**
  - **Pay revisions:** each line shows its market position (only to those who can see pay; managers see
    nothing new); the worksheet Excel has a "Market position" column. With the setting on, the guideline's
    "below the mid" row is used when the pay is below the market P50 (people with no market data keep the
    band's mid).
  - **Offers** (the joiner form) and **the CTC calculator** (a new optional designation): the market P25–P75
    and a warning below P25 or above P75, and outside the grade's band when a grade is given. It never
    blocks.
  - **The Excel:** "By role" and "Below market P25" (logged as `benchmarks_exported`).
- **Who:** pay HR who can see pay (full HR, payroll, auditor); an HR assistant, managers and employees get 403.
  The offer check is for anyone who can see pay.
- **Changes from the plan:**
  - The Excel lists the people below P25. Those below the band's min or within 5 % of the legal minimum are
    left for the By role view (headroom).
  - A source's own ageing % can be set only through the API for now.
- **Tests:** `test_benchmarks.py` (9): two sheet layouts and a CSV, maps, ageing and the latest source,
  regions, percentiles with a day rate, headroom, sites, attrition, equity, the offer warning, the revision
  line and guideline, access and the Excel. The full unit suite: 1263 passed.
- **Smoke on 5195:**
  - The migration up, down and up.
  - A sheet uploaded and mapped: the role's median at 86.4 % of the market (aged 5.2 % from 1 Apr). An offer
    at half the median was warned "below the market P25". An employee got 403.
  - Playwright 21 passed (benchmarks, joiners, salary, jobpay, i18n, smoke). The i18n check also found
    `nav.ai-insights` missing in Hindi and Arabic: added.


### 28 L: self-service on WhatsApp, detailed plan (for approval, 2026-11-28)

**Why:** many factory workers have WhatsApp but no email and don't open the app. Today they phone HR for a
payslip, a leave balance or a leave. Razorpay does this self-service on WhatsApp and Slack.

**What we have today (checked in the code):**
- **Outbound WhatsApp / SMS** (Phase 7 B, 9, 23, 24; `services/messaging.py`):
  - Meta Cloud API templates, Twilio, Android SMS and Indian DLT SMS
  - each employee's opt-in (`whatsapp_opt_in`) and language (en / hi / ar)
  - the message log; sign-in codes on WhatsApp
- **Nothing reads the replies:** there is no Meta or Twilio inbound webhook. A worker's reply goes nowhere.
- **The actions exist in the app:** the payslip PDF (`payslip_pdf.render`), leave balance and request
  (`routers/leaves.py`), attendance, holidays, claims and advances, helpdesk tickets, and the AI assistant
  (`app/ai`, with "Confirm" for actions).

#### 1. How it works
- **The worker writes** to the company's WhatsApp number ("hi", "menu", "payslip", "chhutti", ...).
- **The reply:** a menu with buttons / a list (Meta) or numbered options (Twilio: "reply 1, 2, 3"), in the
  worker's language (English, Hindi, Arabic).
- **Free replies, no templates:** answers go within 24 hours of the worker's message (WhatsApp's service
  window), so no new Meta templates are needed.
- **Keywords** in English, Hindi and Hinglish: payslip / salary / tankhwah, leave / chhutti, balance,
  attendance / hajri, holiday / chutti list, claim, help / HR, menu, stop / start.

#### 2. Who it is (decision 1)
- **The sender's number** (WhatsApp checks it is theirs) is matched to one active employee with that phone
  and WhatsApp messages on. This is the same trust as the WhatsApp sign-in code today.
- **Not matched, or two people on one number:** "This number is not registered: please contact HR". Nothing
  else is said.
- **Leavers:** "Please contact HR" (their documents stay on the alumni pages).
- **Option:** a 4-digit PIN before pay figures (the payslip, salary).

#### 3. What a worker can do (decision 2: all on; HR can turn each off)
- **Payslip:** the latest month, or a named one ("payslip October"). The PDF is sent as a document, with the
  net pay in the text. Only published (final) payslips.
- **Leave balance:** each leave type's balance this year.
- **Apply for leave:** step by step:
  - the type (a list), the dates (e.g. "12 Dec" or "12-14 Dec", "kal" / "tomorrow"), full or half day
  - the reason, optional
  - a summary with "Confirm" / "Cancel"
  - **the same rules as the app:** working days, half days, the balance, the approvers. The manager is told
    as today.
- **My leave requests:** the last 5 with their status; cancel one still pending.
- **Attendance:** today's in / out, this month's present / absent / late days.
- **Holidays:** the next 5 at my site.
- **Claims and advances:** the status of my last 5 (view only; a new claim needs a receipt, so it stays in
  the app for now).
- **Talk to HR:** the worker's text becomes a helpdesk ticket, with its number in the reply. The team's
  replies already go out on WhatsApp.
- **Stop / start:** "STOP" turns their WhatsApp messages off, "START" back on, as Meta's policy asks.

#### 4. Managers (decision 3)
- A manager is offered leave requests waiting for them, with "Approve" / "Reject" (a reason is asked for).
- The same checks as the app (their own team only; HR-only cases stay with HR).

#### 5. Anything else typed (decision 4)
- **Default:** "I didn't understand", then the menu.
- **Option:** if HR has set up the AI server, the text goes to the AI assistant with the worker's own access.
  Its actions still need "Confirm". It is off at first.

#### 6. Safety
- **The webhook:**
  - Meta: a verify token (the set-up check) and the `X-Hub-Signature-256` signature with the app secret
  - Twilio: its `X-Twilio-Signature`
  - a message is refused without a valid signature
- **Duplicates:** a message id seen before is ignored (Meta can send one twice).
- **Limits:** at most 30 messages an hour from one number; a conversation step expires after 15 minutes.
- **The PDF:** uploaded to Meta for that one message and deleted from Meta once it is sent.
- **The log:** every message in and out is in the message log (in / out marked). What a worker typed is
  blanked after 90 days (decision 5). Leave applied or approved on WhatsApp is in the audit log as
  "via WhatsApp".
- **Payslip PDFs:** not password-protected by default (option: the date of birth as the password).

#### 7. HR set-up (Messaging → Self-service on WhatsApp)
- On / off, and each feature on / off.
- **For Meta:** the webhook address and a verify token to paste in the Meta app, and the app secret (sealed).
- **For Twilio:** the address for "A message comes in".
- **A test chat on the page:** HR types as an employee (picked from a list) and sees the replies. Nothing
  leaves the server.
- **Conversations:** the latest messages per number, in and out.

#### 8. Data (one migration)
- `message_logs`: + `direction` (out / in), + `message_id` (the provider's, for duplicates)
- `wa_sessions`: the number, the employee, the step, the answers so far, the expiry
- Settings: in the messaging settings (on / off, features, verify token, app secret sealed, AI option, PIN
  option)

#### 9. Tests (unit + smoke, as agreed)
- **Unit:**
  - the webhook: Meta's verify call, the signature (good / bad / none), duplicates, the limit; Twilio's
    signature
  - who it is: matched, unknown, two people on one number, a leaver, opted out
  - each feature: payslip (latest / named / none yet), balance, a leave applied step by step and confirmed
    (with the same errors as the app), cancel, attendance, holidays, claims, a ticket, stop / start
  - a manager approves / rejects; not their team refused
  - the language; the session expiry; the menu in Meta's format and as numbered text for Twilio
  - the 90-day blanking
- **Smoke on 5195:** the test chat: menu → leave balance → a leave applied and seen in the app; a payslip
  asked for (the test provider records the document); a Meta-style webhook call with a good and a bad
  signature.
- **A real test needs the client's Meta app:** the webhook set to `https://<their address>/api/messaging/
  whatsapp/webhook`, subscribed to "messages".

#### Open decisions (default first)
1. **Who it is: the number (as the WhatsApp sign-in code)** (default), or also a 4-digit PIN before pay
   figures.
2. **Features:** all of 3 on (default); HR can turn each off.
3. **Managers approve / reject leave on WhatsApp** (default), or workers only.
4. **Free text:** "didn't understand" plus the menu (default), or the AI assistant when it is set up.
5. **What workers typed is kept 90 days, then blanked** (default), or another period.

#### Size
Medium to large: the webhook and sessions, the menu and its steps for each feature, the HR page and test
chat. The actions themselves (payslip, leave, attendance, claims, tickets) are already there.


### 28 L: as built (2026-11-28; approved with the defaults)
- **Migration `8a4d2f6c1e93` (head):**
  - `message_logs` gains `direction` (out / in) and an index on `provider_id`, so duplicates are found.
  - New table `wa_sessions`.
  - Settings in `app_settings` under `wa_selfservice`; the Meta app secret is sealed.
- **The service** (`services/wa_selfservice.py`) and **the routes** (`routers/wa_selfservice.py`, under
  `/api/messaging`).
- **The webhooks** (no sign-in; signed):
  - **Meta:**
    - `GET /whatsapp/webhook` answers Meta's check (`hub.mode=subscribe`, the verify token, `hub.challenge`).
    - `POST /whatsapp/webhook` needs `X-Hub-Signature-256` (HMAC-SHA256 of the body with the app secret).
    - It reads text, list / button replies and template buttons. A failed delivery status marks our message
      failed.
    - The replies go in the background, so Meta gets its 200 at once.
  - **Twilio:** `POST /whatsapp/twilio` needs `X-Twilio-Signature` (HMAC-SHA1 of the public address and the
    sorted fields, with the Twilio token). It replies in TwiML, with the options numbered.
  - With self-service off, a call is accepted and ignored. With the messaging provider on "test", the replies
    are only recorded.
- **Who it is:**
  - **Matched:** the number, as E.164, matched to exactly one active employee.
  - **Not matched:** an unknown number, or two people on one number, gets "not registered: contact HR".
    A leaver gets "contact HR".
  - **A change from the plan:** a worker who writes first always gets the replies. The opt-in (STOP / START)
    is now only for the updates the company sends first. With opt-in off by default, every worker would
    otherwise have had to send START first.
- **The menu:** a list (Meta) or numbered text (Twilio and the log), in English, Hindi or Arabic.
  - **Keywords** in English, Hindi and Hinglish (payslip, salary, tankhwah, leave, chhutti, balance, hajri,
    holiday, claim, hr, madad ...).
  - **A number** picks from the last options.
  - **Text steps:** a step waiting for words (dates, a reason, a question for HR, a rejection reason) takes
    them as they are; only "menu" or "stop" leave it.
  - **Expiry:** a step expires after 15 minutes.
- **The features** (each can be turned off):
  - **Payslip:** the latest final one, or a named month or year. The PDF is uploaded to Meta for the message
    and deleted after. On Twilio it goes as a one-time link of 15 minutes (needs PUBLIC_APP_URL).
  - **Leave balance**, with comp-off.
  - **Apply for leave:**
    - the type, the dates ("12 Dec", "12-14 Dec", "25/12/2026", "kal", "tomorrow", "parso")
    - full or half day, the reason or Skip, then Confirm / Cancel
    - it goes through the app's own leave request, so the same checks, unpaid days and approvers apply
  - **My leave requests:** the last 5.
  - **Attendance:** today's in / out, this month's present, late and half days.
  - **Holidays:** the next 5 at my site.
  - **Claims and advances:** the last 5 of each.
  - **Talk to HR:** a helpdesk ticket ("Other" category), with its number in the reply.
  - **Managers:** "Leave to approve" when their direct reports have pending leave. They approve, or reject
    with a reason, through the app's own approve / reject; HR's second level stays as it is.
  - **Audit:** every use is in the audit log; a leave applied or decided on WhatsApp is logged as
    `leave_requested_whatsapp` / `leave_decided_whatsapp`.
- **Limits:**
  - 30 messages an hour from a number; the 31st gets "too many" and then silence. HR's test chat has no limit.
  - A provider message id seen before is ignored.
  - Meta's sizes: list rows ≤ 10, row titles ≤ 24, descriptions ≤ 72, ids ≤ 200, buttons ≤ 3 with titles ≤ 20.
- **Retention:** the daily job blanks what workers typed after 90 days (HR can change it) and drops old
  sessions.
- **HR** (Messaging → Self-service):
  - on / off and the features
  - the Meta webhook address, the verify token (new token on request) and the app secret
  - the Twilio address
  - a test chat (as any employee; nothing leaves the server)
  - the conversations in and out
  - It is the "Self-service" tab of the Messaging page (`components/WaSelfService.jsx`); "Messages to staff"
    is the old page, unchanged.
- **Changes from the plan:**
  - Cancelling a pending leave is not offered: the app has no cancel for employees either.
  - The month view counts present, late and half days, not absent days.
- **Tests:** `test_wa_selfservice.py` (10):
  - signatures and payloads, who it is
  - the menu in Meta's and Twilio's formats, numbers, the features off, the language
  - a leave step by step with the app's own refusal, the date reading
  - payslip, balance, attendance, holidays, claims, a ticket
  - duplicates, the hourly limit, the expiry
  - a manager approving and rejecting (not another team's)
  - Meta's document upload, send and delete, and the failed status
  - the routes (verify, signed / unsigned, Twilio TwiML, test chat, conversations) and the blanking
- **Smoke on 5195:**
  - The migration up, down and up.
  - In the test chat as Alice: the menu, the balance, a casual leave for 10 Dec sent and seen pending in
    the app.
  - Meta's verify answered 777; a signed call got 200 and was recorded; an unsigned one got 403. An employee
    got 403 on the settings.
  - Playwright 14 passed (`wa_selfservice.spec.js`: the menu, the balance and a leave sent from the test
    chat; messaging, benchmarks, i18n, smoke). The full unit suite: 1273 passed.
- **To try for real:** in the client's Meta app (WhatsApp → Configuration), set the webhook to
  `https://<address>/api/messaging/whatsapp/webhook` with the verify token, subscribe to "messages", and save
  the app secret.
  - Meta's documentation pages could not be read from here on 2026-11-28 (connection resets). The list sizes
    were checked against Meta's page through a search; the signature and the media calls follow the Cloud
    API as used for the outbound messages since Phase 7 B. Check them once on the client's app.

### PF / EPS / EDLI wage ceiling by month (2026-11-28; the user: "use the ceiling from public sources")
- **Public sources:**
  - S.O. 5109(E) of 17 Sep 2026 raises the EPF, EPS and EDLI wage ceiling from ₹15,000 to ₹25,000.
  - G.S.R. 890(E) keeps only the Government's 1.16 % EPS share on ₹15,000.
  - Sources: the PIB release, and TaxGuru (12 Nov 2026) for the split month. The gazette text itself was not
    read; confirm with the advisor.
- **Before:**
  - PF was on ₹25,000 for every month, even before 17 Sep 2026.
  - The ECR's EPS / EDLI wages stayed at ₹15,000 (EPS ₹1,250), which was wrong after the change.
  - EPS was rounded half to even (₹2,082.5 → ₹2,082).
- **Now** (`india_compliance.capped_wage(rules, wage, year, month, key)`): the ceiling depends on the wage
  month.
  - **Up to August 2026:** ₹15,000.
  - **September 2026:** by days: 16/30 at ₹15,000 and 14/30 at ₹25,000 (₹19,666.67 for a wage over ₹25,000).
  - **From October 2026:** ₹25,000.
  - **A company's own ceiling** (any other figure, or 0 = none) applies flat. "PF on full basic" uncaps the
    EPF wages, never the EPS ones.
- **Where it's used:** the payroll, off-cycle, the CTC calculator and the tax estimate.
- **The ECR:** EPS and EDLI wages = the EPF wages up to the month's EPS ceiling. EPS = 8.33 % half up.
  - Example, basic ₹31,000 in October 2026: EPF 25,000, EPS 25,000, EDLI 25,000, EE 3,000, EPS 2,083,
    difference 917.
- **No migration:** no company had saved its own ceiling.
- **Not done:** members over the old ceiling who join from 17 Sep 2026; those past 58 (no EPS).

### MCP tools for §26 / §28 (2026-11-28; the user: "yes")
- **Why:**
  - `/mcp` had 93 tools, last changed 24–26 Nov. None covered the pay features built after that.
  - So Claude / ChatGPT and the HRMS AI Assistant could not answer "my advance?" or "dues this week?".
- **New tools:** `app/mcp/pay_tools.py` adds 34 tools; the total is 127.
  - **Read (28):** salary structure and CTC (my own, a person's, the templates, the calculator); payroll
    runs, holds, off-cycle, payout batches; statutory dues and those due soon; my tax and Form 16; advances;
    expense claims; my benefits; helpdesk categories and tickets; contractor bills; job change history; pay
    revisions; role benchmarks, pay equity, an offer check; exits and my exit.
  - **Write (6), each needing "Confirm" / `mcp:write`:** ask for an advance; approve or reject an advance
    (pay HR); approve or reject an expense claim; raise a helpdesk ticket.
  - **How they work:** thin wrappers over the REST API with the caller's token, so the pages' permissions
    apply. An expense claim is decided at its step: `submitted` → the manager's call, `pending_hr` → HR's.
- **AI Assistant:**
  - **Employees** get their own: salary structure, tax, Form 16, advances (and asking for one), claims,
    benefits, tickets (and raising one), their exit.
  - **Managers** also get approve / reject of their team's claims.
  - **HR** gets all.
  - **Routing:** 13 new keyword groups (English / Hinglish). The routing cases went from 40 to 56; the
    words-only score is 100 %. "Leaving" stays with attrition, not exits.
- **Tests:**
  - `test_pay_tools.py` (6): the paths and bodies, the claim step, errors, the policy and roles, questions
    finding the tools.
  - `test_mcp_tools.py` +1: on 5195, through OAuth, HR reads runs, dues, claims and benchmarks; Alice sees her
    own tools only and is refused the benchmarks. 9 of 9 passed.
- **The real model on 5195 (qwen2.5:7b, 2026-11-28):** each question picked the right tool, and the friendly label
  came through: my leave, my advances, dues due soon, salary benchmarks for staff, offer vs market for an offer.
  - **Two fixes after the first try:**
    - The descriptions now tell the benchmarks (current staff) from the offer check (a new offer), with a
      Hinglish example.
    - A role with no market data now says so in words ("No market data (upload and map a survey ...)"), with
      a count in the message. Before, the model read an empty value as "in line with the market".
  - **A 7B model can still phrase the answer loosely.** It once said "not below the market" and then "no market
    data" in the same answer.

### 28 R: e-sign for any document (NDA, contract, service agreement), detailed plan (for approval, 2026-11-28)
The user, after the Chrome round on 5195: "Document to koi bhi ho sakta hai: NDA, contract, service agreement bhi
chalne chahiye; nahi hai to fix karo, banao."

**Where we stand (Chrome round on 5195, 2026-11-28):**
- **Works:**
  - **The offer letter:** the code to the phone, a drawn signature, the typed name, then a PDF with the company
    seal (PAdES) and a record page.
  - **The appointment letter:** signed by the joiner and countersigned by HR.
  - **Checking a signed PDF** shows any change.
- **Missing:**
  - No way to get **any other document** signed (an NDA, a fixed-term contract, a service agreement with a
    vendor, a consultant agreement, an addendum).
  - No outside signers (vendors, contractors, consultants), no order of signers, and no "send the NDA to all
    of a department".
  - Policies only take an "I accept" tick: no signature, no per-person copy, no sealed PDF.
  - The HR letters' sign and verify have API routes but no buttons.
- **Bugs found:**
  1. The watermark falls back to the Devanagari font, which has no Latin letters, so the name and
     "Confidential: for ..." vanish (only the digits show).
  2. A joiner's "Monthly salary" with no structure is Basic (gross = Basic + 40 % HRA), but the joiner page and
     the candidate's "at a glance" show it as the month's pay (18,000 vs the letter's gross 25,200).
  3. The consent step shows the candidate the internal note "(Wording to be confirmed by the company's legal
     advisor ...)".
  4. Sending the appointment letter sends the pre-boarding link again (two messages at once).
  5. The appointment's "Sign the letter" is disabled with no hint why (the offer page has one).

**Part 0: fixes first**
- The watermark picks a font by script: a bundled Noto Sans (Latin) for Latin, the Devanagari or Arabic font
  for those names. A test checks the letters are drawn.
- The joiner page and the candidate's "at a glance" say "Basic 18,000 · gross 25,200 a month" when no
  structure is chosen. The form's label says it is the basic in that case.
- The consent text without the advisor's note. The note is shown to HR only.
- The appointment sends one message.
- The same hint as the offer page under a disabled sign button.
- The Documents page gets **Sign** and **Check** buttons (the routes exist).

**What gets built: "Agreements & e-sign"**
1. **Documents to sign, from either of two sources:**
   - **A template:** HTML with fields: name, designation, address, company, today, the joining date,
     anything custom. Fields are filled per person, and `{{signature:1}}` spots show each signer's drawing
     in place.
   - **An uploaded PDF:** up to 20 MB and 50 pages, e.g. a vendor's own contract. HR can click on the page
     images to place a signature box for each signer. With no boxes, the signatures go on the record page
     only.
   - **Starter templates, English, marked "to be reviewed by your lawyer":**
     - NDA (employee)
     - NDA (mutual, vendor)
     - Fixed-term employment contract
     - Service agreement (contractor / vendor)
     - Consultant agreement
     - Addendum / amendment
     - Non-solicitation: there is no post-employment non-compete template. Such a clause is void in India
       under Contract Act s.27, and the note says so.
   - **Templates are versioned.** A sent request keeps the exact text and its SHA-256.
2. **Signers, of any of four kinds:**
   - an employee
   - a joiner
   - a payee (a contractor or vendor from 28 H)
   - an outside person (name, phone and/or email, language en / hi / ar)
   - **Who else can be added:**
     - The **company signer** is an HR user or a named authorised signatory, who signs in the app.
     - A **"copy to"** person gets the final PDF only.
   - **Order:** one after another (the next is told when the previous signs) or all at once.
3. **Signing:**
   - **People outside the app** get a link by WhatsApp, SMS or email, then:
     1. a code to their phone or email (5 tries, 10 minutes)
     2. the document as watermarked page images (the 28 O view)
     3. a drawn signature, the typed name and a tick
     4. or "Decline" with a reason
   - **Employees in the app:** "My documents → To sign". The sign-in counts as the identity, so they draw
     the signature and type the name, with no code.
   - **Every step goes on the record:** sent, opened, code sent and verified, signed, declined, reminded,
     each with the IP and browser.
4. **Completion:**
   - The final PDF holds the document, the signatures in their boxes, and a **record page**. The record page
     lists every signer (name, how they were verified, time, IP, browser, drawing), the document's hash and
     the request number.
   - The final PDF is sealed with the company's seal and stored encrypted.
   - "Check a signed PDF" knows it.
   - **Everyone gets the final copy:**
     - Employees get it in their vault ("From HR").
     - Outside signers get a link to view and download it.
     - HR can turn "signers may download" off per request.
5. **HR's side** (new page **Agreements**, `/agreements`):
   - **List:** filters by status (draft, sent, partly signed, completed, declined, expired, cancelled), kind
     and who.
   - **New request:** choose the document → fill the fields → add signers and the order → place the boxes →
     preview → send.
   - **"Send to many":** one template to a list, a department, a site or an entity. Each person gets their
     own request, e.g. an NDA to the whole R&D team.
   - **Request page:** the timeline, a reminder, the link sent again, a signer replaced (before they sign),
     cancel with a reason, download the final PDF, check it.
   - **Expiry and reminders:** a default of 14 days. The daily job sends a reminder every 3 days and expires
     overdue requests.
   - **Shortcuts:**
     - a joiner → "Send a document to sign" (e.g. the NDA at pre-boarding)
     - a payee → "Send an agreement"
     - an employee → "Documents to sign"
6. **Rules and the law (shown in the page and in this doc, advisor to confirm):**
   - **What this signature is:** an electronic signature with a code, a drawn signature, a typed name and a
     sealed audit trail. It is evidence of agreement.
   - **India:** under the IT Act 2000, electronic contracts are valid (s.10A). Evidence comes under
     Bharatiya Sakshya Adhiniyam 2023 s.63.
   - **Which signatures "the law presumes":** only Aadhaar eSign and DSC (IT Act s.3A, Second Schedule).
     These are left for later, through an eSign service provider (option B, as in 28 O).
   - **Cannot be signed this way (First Schedule):**
     - negotiable instruments (other than cheques)
     - powers of attorney
     - trusts
     - wills
     - contracts to sell or convey immovable property
     - The wizard warns about these.
   - **Stamp duty:** e-sign does not pay stamp duty. HR can put an **e-stamp certificate** (a PDF) in front of
     the agreement.
   - **UAE and KSA:** the UAE Decree-Law 46/2021 on electronic transactions, and the KSA Electronic
     Transactions Law. A simple electronic signature with an audit trail is accepted for ordinary commercial
     contracts. Some documents need a notary or a trust service.
7. **Who can do what:**
   - HR with the documents permission creates and sends.
   - The company signer is whoever HR names (a permission `sign_for_company`).
   - Managers see their team's requests.
   - The pay area applies when a document has pay fields.
   - Every action goes in the audit log.

**Data (migration after `8a4d2f6c1e93`):**
- `sign_templates`: name, kind, entity, html, fields, version, active.
- `sign_requests`:
  - number (SR-0001), title, kind, entity
  - source (template / pdf), html or the stored original PDF, `original_sha256`, e-stamp file
  - order (sequential / parallel), status, expires_at, the message, signers may download
  - the final file, `final_sha256`, created_by, completed_at, cancelled reason
- `sign_signers`:
  - request, position, role (signer / company / copy)
  - party (employee / candidate / payee / outside) and its id
  - name, phone, email, language, status
  - typed name, the drawing file, IP, browser, signed_at, decline reason
  - boxes (page, x, y, w, h)
- `sign_links`: the token hash, signer, expiry, the code hash, attempts, session. The code and session logic
  is shared with the candidate links, moved to one helper.
- `sign_events`: request, signer, kind, at, IP, browser, detail.

**API (`/api/agreements`, public `/api/public/sign/{token}`):**
- templates CRUD
- requests CRUD, send, send-many, remind, cancel, replace-signer, final PDF, check
- "to sign" for the signed-in user, and in-app sign
- public:
  - view and pages (images)
  - OTP send and verify
  - sign, decline
  - the final copy

**Pages:**
- **New:**
  - **Agreements** (HR): list, the new-request wizard, the request page, templates
  - **`/sign/{token}`** (public): reuses `LetterPages`, `SignaturePad` and the code step
- **Changed:**
  - **My documents:** a "To sign" tab
  - **Shortcuts:** buttons on joiners, payees and employees
  - **Languages:** en / hi / ar, RTL for Arabic

**AI Assistant / MCP:**
- **Read:** `list_sign_requests`, `get_sign_request`, `list_my_documents_to_sign`.
- **Write:** `send_sign_reminder`.
- Friendly titles en / hi / ar.

**Tests:**
- **Unit (about 15):**
  - templates and fields
  - an uploaded PDF and its boxes
  - one-after-another and all-at-once orders
  - code tries and expiry
  - decline, cancel, replace
  - completion (the record page, the seal, the hash, the check)
  - send-to-many
  - in-app signing without a code
  - permissions
  - the watermark letters
  - the salary label
- **Playwright smoke on 5195:**
  - An NDA from a template: an employee signs in the app, then the company signs. The final PDF checks
    intact.
  - A service agreement from an uploaded PDF: a payee signs by link and code, after which the company signs.
  - A decline.

**Decisions (defaults proposed):**
1. **Signature placement:** boxes on uploaded PDFs and `{{signature}}` spots in templates. Without them, the
   record page only.
2. **Employees in the app sign without a code** (the sign-in is the identity). Outside signers always get a
   code.
3. **Signers get the final copy** (view and download). This differs from the offer, where 28 O decision 4
   (view-only, no PDF) stays.
4. **Starter templates in English only.** Hindi and Arabic versions come when the company's lawyer gives the
   wording.
5. **Aadhaar eSign / DSC later**, through an eSign service provider, as 28 O option B.
6. **Policies keep the "I accept" tick.** An NDA goes through Agreements.

### 28 R: as built (2026-11-28; approved with the defaults)
- **Part 0, the fixes from the Chrome round:**
  - **The watermark** (`letter_view.py`):
    - Each run of text gets its own font: Latin from reportlab's Vera, plus the Devanagari and Arabic Noto
      fonts. Before, it fell back to the Devanagari font and the letters vanished.
    - Names, "UTC" and "Confidential: for ..." now show.
  - **A joiner's monthly pay with no structure:**
    - `pay_text` says "INR 18,000 basic per month (gross INR 25,200 with HRA at 40 % of basic)". This is in the
      appointment letter too.
    - `pay_parts` adds `basic_only` and `gross_month` for the pages.
  - **The consent text** no longer carries the legal-advisor note. The note is now a code comment for HR, and
    `CONSENT_VERSION` is `2026-11-28`.
  - **Sending the appointment letter** sends one message ("ready to sign") instead of the pre-boarding link
    plus that message.
- **"Agreements & e-sign"** (`models/esign.py`, `services/esign.py`, `services/esign_templates.py`,
  `routers/esign.py`):
  - **Migration `b5d2e8f1a7c3` (head):** `sign_templates`, `sign_requests`, `sign_signers`, `sign_links`,
    `sign_events`.
  - **Documents:**
    - From a template (HTML with `{{fields}}` and `{{signature:N}}` spots).
    - From one of 6 starters (NDA employee, mutual NDA, fixed-term contract, service agreement, consultant
      agreement, addendum).
    - From an uploaded PDF (20 MB, 50 pages) with signature boxes as fractions of the page.
  - **Fields:**
    - Fields about the first signer and the company fill in by themselves: name, designation, department,
      address, email, phone, code, joining date, company, company address, today, number.
    - HR types the rest, and a field still empty stops the send, by name.
    - Templates refuse scripts, frames and event handlers. A request keeps the exact text it was sent with
      (the template's version and hash).
  - **E-stamp:** an e-stamp PDF goes in front of the document; the boxes move with it.
  - **Signers (up to 20):**
    - Who: an employee, a joiner, a payee or anyone outside (phone and/or email, en / hi / ar).
    - The company signs through an employee (e.g. a director). "Copy to" people get the final copy only.
    - **Order:** one after another, or all at once.
    - Every signature spot needs its signer before the send.
  - **Outside signers:**
    - A link by WhatsApp / SMS (or email when there is no phone, through the SMTP settings and logged like the
      other messages).
    - Then a 6-digit code: 10 minutes, 5 tries, a 15-minute lock, 5 codes an hour.
    - A one-hour session, then the page images with their watermark.
    - Then the drawn signature, the typed name (it must match) and the tick. They can also decline with a
      reason.
  - **Employees** sign in the app under My documents → To sign, without a code (the sign-in is the identity).
  - **The final PDF:**
    - The document holds the signatures: in the template spots, or drawn into the boxes on an uploaded PDF.
    - A record page for each signer: identity, time, IP, browser and drawing, plus the hash of the document as
      shown.
    - Sealed with the company's seal (PAdES), stored encrypted.
    - "Check a signed PDF" knows it (`pdf_seal.check` looks at agreements too).
  - **Who gets the final copy:**
    - Employees get it in their documents (`signed_agreement`, published).
    - Outside signers get a link. HR can turn "signers may download" off.
  - **HR's actions:**
    - Remind, send the link again (the old one stops), replace a signer before they sign, cancel with a
      reason, delete a draft.
    - Download the document as sent and the final copy, and check a PDF.
    - Send to many: one request each, up to 500, by people, department, site or company; the failures come back
      by name.
  - **The daily job:** a reminder every 3 days to whoever is waiting, and expiry (14 days by default, 1 to 90).
  - **Messages:** `sign_request`, `sign_code` (always sent), `sign_reminder`, `sign_done`, in en / hi / ar.
  - **Who can see what:**
    - HR has everything.
    - A manager sees the requests of their direct reports (read only).
    - Everyone sees their own.
  - **Not built as planned:**
    - **The company signer** is any active employee HR names, with no separate `sign_for_company`
      permission.
    - **The code and session logic** for sign links is its own copy in `services/esign.py`. The candidate
      links keep theirs, unchanged.
- **Pages** (`Agreements.jsx`, `AgreementWizard.jsx`, `AgreementRequest.jsx`, `SignLink.jsx`, `MyToSign.jsx`,
  `components/esignCommon.jsx`, `i18n/messages/sign.js`):
  - **Agreements** (HR, `/agreements`):
    - **Requests:** status chips, kind, search, a batch.
    - **Templates:** made from a starter, with the fields and spots found.
    - **The wizard** (document → fields → signers → boxes for a PDF → preview with the e-stamp → send).
    - **The request page:** signers, the timeline, remind, send again, replace, cancel, downloads, and "Check a
      signed PDF".
    - **Send to many.**
  - **`/sign/{token}`** (no login, en / hi / ar, RTL): the code, the pages, sign or decline, the signed copy.
  - **My documents → To sign.**
  - **Shortcuts** on a joiner, an employee and a payee.
  - **Part 0 on the pages:**
    - "Basic … · gross … a month" on the offer and appointment pages and the joiner page.
    - "Monthly basic (no structure)" on the joiner form.
    - The hint under a disabled "Sign the letter".
    - **Sign** and **Check** on the Documents page.
  - **The main bundle** reached the 4 MiB PWA cache limit, so the new pages load on first open (React.lazy).
    It is about 80 kB under the limit now: lazy-load more pages (or raise the limit) next time.
- **AI Assistant / MCP** (`mcp/esign_tools.py`, 131 tools):
  - **Read:** `list_sign_requests`, `get_sign_request` (HR, managers for their team),
    `list_my_documents_to_sign` (everyone).
  - **Write:** `send_sign_reminder` (HR).
  - Titles in en / hi / ar.
  - **Routing:** a new keyword group (sign, NDA, agreement, contract, signature, dastakhat, hastakshar) and 4
    new cases. The words-only score is 60 / 60.
- **Tests:**
  - `tests/test_esign.py`, 13 tests:
    - fields and the send refused
    - in-app signing, then the company, the sealed final copy, a change detected, the vault copies
    - an outside signer's link, code and session
    - an email-only signer
    - an uploaded PDF with boxes and an e-stamp
    - decline
    - replace, remind, cancel, the daily job
    - send to many
    - templates versioned and safe
    - signers that can't be reached
    - the watermark letters
    - the joiner's pay text
    - the MCP tools
- **Smoke on 5195 (the API):**
  - **The migration:** up, down and up on Postgres.
  - **An NDA from the starter:**
    - Refused without its fields; the preview pages.
    - Alice signs in the app (no tick and a wrong name both refused), then the company.
    - The final copy checks as ours and intact; Alice downloads her copy, and it is in her documents.
  - **A vendor's uploaded PDF:**
    - Boxes placed, and the vendor's link needs a code (a wrong code is refused).
    - The page images, then the vendor signs, then the company.
    - The vendor gets the link to the final copy and downloads it; it checks as intact.
    - The signatures sit in the boxes.
  - **An addendum declined with a reason**, which HR sees.
  - **Found and fixed:** pypdf 7 (in the image) merges only on a page the writer holds.
- **Unit suite:** 1295 passed.
- **Playwright on 5195:**
  - `e2e/esign.spec.js` 6 passed:
    - HR builds an NDA in the wizard; Alice signs in To sign, then the admin; the signed PDF checks intact in
      the page.
    - An uploaded PDF with a box placed by a click; the outside signer signs on a phone by link and code, then
      the admin.
    - A decline.
  - smoke, payees, vault, Day 1, i18n and joiners: 17 passed.
  - **Found and fixed:** one test id on both a step button and its form.
- **Gaps left (small):**
  - The wizard's Fields step says "Automatic" for the filled-in fields; their values show in the preview.
  - HR's joiner page works out the gross (basic × 1.4) itself.
  - The request list's status counts are company-wide (not filtered), and are empty for managers.
- **Advisor to confirm:** the starter templates' wording and the legal notes (India, UAE, KSA).
- **Later:** Aadhaar eSign / DSC through an eSign service provider.
- **5185 (updated 2026-11-28, with your OK):**
  - The tested images went up.
  - The migration ran: head `b5d2e8f1a7c3`.
  - The public site answers on `/agreements`, `/sign/...` and `/api/health`.
  - Signed agreements are kept on the `hrms-e2e_hrms5185_stored` volume.

### Tokens kept out of the logs (2026-11-30; the user: "isse thik karo")
- **The finding:** the live camera page put the sign-in token in the socket URL (`/api/face/stream?token=...`), and
  uvicorn logged the whole URL. Anyone who could read the logs could sign in as that HR user until the token
  expired.
- **The fix:**
  - **The live camera:** `FaceAttendance.jsx` now sends the token in the socket's first message.
    `routers/face.py` reads it from there (10 s to arrive). `?token=` still works for an older cached page.
  - **The logs:** `core/log_redact.py` filters uvicorn's lines. It hides tokens and codes in query strings
    (`token`, `access_token`, `refresh_token`, `code`, `key`, `api_key`, `session`), and the secret part of
    link paths (sign, offer, join, calendar, payee certificate) as `***`.
- **Tests:**
  - `tests/test_log_redact.py`, 3 tests: the redaction, the filter on uvicorn's records, and the socket taking
    its token from the first message (and `?token=`).
  - **Unit suite:** 1298 passed.
- **5195:**
  - The socket signed in through the first message.
  - The token isn't in the logs; the older `?token=` line shows `token=***`.
  - Playwright live punches and smoke: 8 passed.
- **5185 (updated 2026-11-30, with your OK):**
  - Healthy: the app runs as `hrms_app`, with no errors at start.
  - No restarts; the public site answers.
  - Both cameras are running.
  - No token in the logs.


### 28 K: custom user roles, detailed plan (for approval, 2026-12-07)

**Today.** An HR person has role "admin" plus a fixed sub-role (`employees.hr_role`): full, assistant,
payroll or auditor (17 C). The sub-roles cut a few areas (pay, performance, helpdesk, privacy, giving HR
access). Which entities they see comes from HR scope (6 A). HR cannot make a role of their own.

**What K adds.** Full Group HR builds HR roles from a list of areas, or copies one, and gives them to
people. The four built-in sub-roles stay as they are and show as locked templates to copy.

**1. The role.** A new table `hr_access_roles`: name, description, the areas and levels, the switches
below, created by / changed by, active. The person keeps role "admin"; a new `employees.hr_access_role_id`
points to the custom role (null = the built-in `hr_role` as today).

**2. Areas and levels.** Each area is None, View or Change:

| Area | Covers |
|---|---|
| Employees | profiles, directory admin, profile changes, custom fields, imports |
| Joining and leaving | joiners, probation, job changes, exits, internships, manpower plan |
| Attendance | attendance, punches, corrections, shifts, roster, timesheets, overtime, TimeGuard, devices, kiosks, face, field/GPS |
| Leave and holidays | leave approvals and balances, holidays, leave policy |
| Payroll | payroll runs, salary, structures, grades, revisions, holds, inputs, off-cycle, advances, tax, benchmarks |
| Expenses | claims and reimbursements |
| Compliance | statutory files, dues and challans, PT/LWF, minimum wages, Gulf WPS |
| Benefits | plans, enrolment |
| Documents | letters, vault, e-sign, agreements, payees |
| Hiring | jobs, candidates, interviews, offers, channels, agencies |
| Performance | cycles, reviews, goals, OKRs admin, awards, AI review write-up |
| Learning and surveys | courses, rules, surveys admin, HR policies |
| Helpdesk | tickets of others, set-up |
| Gate and assets | gate desk, visitors, material passes, assets |
| Reports and AI | dashboards, analytics, report builder, scheduled reports, AI assistant |
| Organisation | entities, sites, departments, workflows, integrations, notifications, alerts |
| Privacy | consent, retention, legal holds, breaches |
| Security and audit | audit log, security controls and registers, access reviews, evidence pack |

**Switches** (each needs Change on its area):
- **Approve and pay**: finalise payroll, bank files, payouts, instant reimbursements. Lets you split maker and checker.
- **Download files**: exports and downloads. Without it the person sees screens but takes nothing away.
- **Sensitive fields**: pay, bank, tax ids, personal. Each on or off. Uses the 17 C field rule.

"Giving HR access" is never in a custom role: only full Group HR does that, as today.

**3. Entities.** The role says *what* someone may do. *Which entities* stays on the person (HR scope, 6 A).
One "Payroll checker" role then serves India and UAE, each person limited to their own entity.

**4. How it is enforced (on the server, not only hidden in the screen).**
- One map gives every API route an area. A unit test walks all routes: an HR route with no area fails the
  test. For a custom role an unmapped HR route is refused (fail closed).
- A central check after sign-in: on an HR-only route a GET needs View, a change needs Change, approve and
  pay routes need that switch. Refusals go to the audit log like today.
- Screens that serve both "my own" and "everyone" (leave, attendance, documents, ...): with None on that
  area the person gets the employee view, only their own data. The inline admin checks in these routers
  (about 90, in about 40 routers) go through one helper.
- The permission list sent to the browser comes from the role, so the menu and buttons follow by
  themselves.
- The AI assistant and MCP tools, the report builder sources and scheduled reports follow the same areas.

**5. Safety.**
- Only full Group HR creates, edits or gives roles. Nobody changes their own.
- A role in use cannot be deleted. Editing shows "affects N people".
- Every create, edit and assignment is logged with before and after.
- Access review (34 K) and security controls (35 B) show the custom role names.
- A session picks up a changed role on its next request, without signing in again.

**6. Screens.**
- Settings → "Roles and access": list; New / Copy; the matrix (areas × None/View/Change, the switches);
  the people who have it; "Preview the menu" for the role.
- The employee form's HR access select lists the custom roles too.

**7. Not in K** (later if wanted): extra grants per person on top of a role; custom roles for managers and
employees (their team and self rules stay as they are).

**8. Tests** (unit + smoke): the route map covers every route; a "None everywhere" role is refused on every
HR route; View cannot change; switches; field masking; no self-escalation; built-in sub-roles unchanged;
Playwright smoke of the roles page and of a view-only person.

**Decisions (defaults in bold):**
1. The 18 areas above: **as listed**.
2. Mixed screens with None: **own data only, like an employee**.
3. Approve and pay as a separate switch: **yes**.
4. Who manages roles: **full Group HR only**.
5. Managers' and employees' roles: **not in K**.

**Size.** Large: the central check and the ~90 inline checks are most of the work. Built in two steps on 5195:
K1 the role, matrix, central check, menu, fields and audit; K2 the mixed screens, the AI tools and reports.
5185 only after both pass and you say so.

### 28 K1: as built (2026-12-07; approved with the defaults)

- **Data:** `hr_access_roles` (name, description, areas, switches, who and when), `employees.hr_access_role_id`
  (hr_role "custom"), `access_review_items.hr_role_name`. Migration b8d4f0a2c6e1 (after a6c2e8f4b1d3).
- **Areas:** `core/access_areas.py`: the 18 areas with their API prefixes (longest prefix wins), the switches,
  the approve routes (payroll finalise, off-cycle finalise and bank file, payout approve / send code, hold
  release, pay-now, advance approve, the bank files), the read-only POSTs (report preview / run, AI questions,
  pool search, offer check, settlement preview), the four built-in sub-roles as templates.
- **Check:** `custom_role_guard` in `require_admin` (so also every HR area and HR-access dependency) and in
  `require_permission` for HR permissions. GET needs View, a change needs Change, an approve route the approve
  switch, a file GET the download switch. No area: refused. Refusals logged (`authorization_denied`,
  reason `custom_role`). The role is read on every request, so a change applies at once.
- **17 C hooks:** `hr_role_of` gives "custom"; `hr_area_allowed` follows the areas (pay = Payroll), never
  "hr_roles"; `permissions_for_user` keeps the permissions the areas allow and adds `hr.custom`,
  `area.<key>.view|change`, `switch.<key>`; field security follows the four sensitive switches.
- **Giving a role:** the employee edit takes `hr_role: "custom:<id>"` (full Group HR only, never their own);
  a built-in access or leaving HR clears it; logged with the role's name. Access review, the evidence pack
  and the system console show the role's name.
- **API:** `/api/hr-access-roles` (catalogue, options, list, one with its people; create / edit / delete
  for full Group HR; delete refused while someone has it).
- **Screens:** Roles and access (`/settings/roles`): list, New, Copy from a built-in or a role, the area
  matrix, switches, menu preview, people. The employee form's HR access lists the custom roles. Menu items
  carry their area, so a custom role sees only its HR pages.
- **Tests:** `tests/test_hr_access_roles.py` (20): every HR route has an area (761 routes), every approve rule
  hits a real route, a one-area role is refused on every other HR route, view / change / approve / download,
  fields, permissions, no escalation, built-ins unchanged, role management. Playwright `e2e/hr_roles_28k.spec.js`.
- **Left for K2:** routes that serve both "my own" and "everyone" (about 470 signed-in routes with inline
  admin checks, e.g. the employee edit, leave, attendance) still treat a custom-role person as HR; the AI
  assistant tools and report builder sources. Not for 5185 until K2.

### 28 K2: as built (2026-12-07)

- **Shared routes** (the same URL serves "my own" to everyone and "everyone" to HR): in `get_current_user`,
  a custom-role person on a route of an area their role doesn't reach (at the level the method needs, or
  without the switch) is, for that request only, an employee, or a manager when people report to them
  (`narrow_for_role`). The role is set with `set_committed_value` (never written); a listener keeps it after
  a commit reloads the person. The inline admin checks, `ensure_self_or_admin`, field masking and org scope
  then give only their own (or their team's) data, with no change to the ~470 routes. HR-only routes refuse
  with the role's reason. Unmapped routes (sign-in, inbox, push, directory, org chart, plan) are unchanged;
  `/api/team`, `/api/search` → Employees, `/api/factory` → Attendance.
- **AI assistant / MCP:** its tools call the HR API as the person, so the same checks apply.
- **Report builder:** each dataset needs its area (employees, attendance, leave, payroll, expenses,
  assets → Gate and assets, reviews → Performance, helpdesk); an export (run) needs the download switch.
- **Inbox:** HR items only for the role's areas (and the person's own team).
- **Screens:** `/api/auth/me` gives `custom_as`; `RoleForPage` (around every page) shows a page outside the
  role's areas as for an employee or manager, so no HR buttons that the server would refuse.
- **Tests:** 29 in `test_hr_access_roles.py` (own data only without the area, HR with it, the role's reason,
  `/me` keeps HR, the narrowed role survives a commit and is never written, a manager stays a manager,
  datasets, export switch, inbox); 1763 unit pass; Playwright `hr_roles_28k` (3) plus privacy,
  security controls, inbox, kiosk, learning, leave extras, live punches, payroll run, punch, report builder,
  vault (46) pass on 5195.


---

## 29. Hiring from the first contact: sourcing, Meera, screening, interviews; and the rest of the screens in Hindi / Arabic, plan (for approval, 2026-12-02)

The user (2026-12-02): "make a plan", plus HR and candidate sourcing, job posts across existing platforms,
managing resumes, pulling data from past candidates, discussions based on criteria and prices set by admin,
HR's own extra discussions with candidates, provider integrations or candidates talking to **Meera** on our
website to ask for jobs, then the interview flow based on vacancies.

### Where we are
- **Built (Phase 11 B onwards):** the pipeline from a *selected* candidate: offer link with OTP and e-sign,
  pre-boarding, appointment letter, Day 1 (employee record, code, face, payroll), probation, exit.
  `Candidate.source` already records walk-in / referral / agency / portal / campus / internship.
- **Not built:** everything before "selected". §7 moved it out ("recruitment sourcing ... moves to the phase
  after"): requisitions, vacancies, applicants, resumes, screening, interviews, the careers page, job portals.
- **Reused:** the local AI (Ollama, qwen2.5:7b) and embeddings (bge-m3); WhatsApp / SMS and the inbound WhatsApp
  of 28 L (a number that isn't an employee is now told "not registered": it goes to Meera instead); candidate
  links with OTP; pay grades (bands) and salary benchmarks (28 Q); the workflow engine (approvals, SLAs,
  reminders); journeys; e-sign; agencies; the calendar feed; custom fields; the audit log; Hindi / Arabic
  messages.
- **Hindi / Arabic gap (stage 7):** the Help desk, My documents (vault), My dashboard, the notification bell's
  screen and the server's validation errors are English-only. They were never in the Phase 7 C set.

### The flow, end to end

```
 Manager / HR                Admin settings per vacancy                 Channels (where candidates come from)
 requisition ─approved─► VACANCY ◄── criteria · questions · pay band ──► careers page (+ Google for Jobs)
 (headcount, grade,          │        what Meera may say about pay       Meera chat on the website
  budget)                    │        when HR takes over                 WhatsApp / QR at the gate (Meera)
                             │        posting budget per channel         referrals (employees) · agencies
                             ▼                                           job portals (Naukri, Indeed, LinkedIn,
 APPLICANT (one person, many applications; resume parsed; consent)       Naukrigulf, Bayt: by contract)
     │                                                                   e-mail-in (any portal / mailbox)
     ▼                                                                   TALENT POOL: past candidates, alumni
 APPLICATION: Applied ─► Screening (Meera, by the criteria) ─► HR discussion (when needed) ─► Shortlisted
     │                                     │ out of band / unsure ─► HR       │ no / withdrawn ─► talent pool
     ▼
 INTERVIEWS: rounds from the vacancy's template (phone, trade test, technical, HR, manager)
     candidate books a slot by link / WhatsApp · reminders · walk-in drives with tokens · scorecards
     ▼
 SELECTED ─► the Candidate record that exists today ─► offer ─► pre-boarding ─► Day 1 (built)
```

### Integrate with providers, or Meera on our site? Both, in this order (recommended)
1. **Ours first (no one's approval needed, works on day 1):** careers page, Meera on the website and on
   WhatsApp, QR posters at the gate, referrals, agencies, the talent pool, and Google for Jobs (free:
   `JobPosting` markup on each job page; expired jobs drop out by `validThrough` / 404).
2. **E-mail-in for every other portal (universal fallback):** each vacancy gets an address
   (`jobs+V123@...`) or a shared mailbox HR connects; portal alerts and forwarded CVs are read, resumes parsed,
   applicants made, the source tagged. Works with Naukri, Apna, WorkIndia, Bayt etc. today without an API.
3. **Official connectors (each needs the client's account or a partner approval):**
   - **Naukri / Naukrigulf:** a paid Naukri subscription plus an integration add-on; Naukri issues the API key
     (this is how Greenhouse, Ashby, Workable do it). We build the connector; the client buys the add-on.
   - **Indeed:** Job Sync API (Indeed's recommended path; needs Indeed partner access). The XML feed is still
     documented but Indeed may stop loading a feed.
   - **LinkedIn:** Job Posting API only for certified Talent Solutions partners (partner form, certification,
     demo video). Longest lead time: apply early, build last.
   - **Bayt / GulfTalent:** by contract with them.
   - **Apna, WorkIndia (blue-collar):** no public employer API was found. We don't scrape (their terms, and
     it breaks). HR posts there by hand with our tracked apply link / QR, and their applicant mails come in
     through e-mail-in.
4. **Posting from one screen:** HR writes the vacancy once (AI drafts it from the requisition), ticks the
   channels, and sees each post's status, applicants and cost.

### Admin settings: criteria, "prices" and when HR steps in
Per vacancy (copied from a template per designation, so HR doesn't start blank):
- **Must-haves (knock-out):** e.g. ITI fitter, 2+ years, can work night shift, lives within 25 km, valid
  passport (Gulf), age 18+ (factory rule). A "no" ends screening politely and keeps them in the pool.
- **Nice-to-haves with weights:** skills, machines (CNC Fanuc), languages, certifications, past employer type.
  They make the match score (0–100). Protected traits (religion, caste, gender, marital status, age beyond the
  legal minimum, photo) are never criteria and never sent to the AI.
- **Screening questions:** typed (yes/no, number, choice, short text) in English, Hindi, Arabic; Meera asks
  them in conversation, not as a form.
- **Pay ("prices"):** the vacancy's band comes from its grade (and 28 Q benchmarks): minimum, target, maximum
  (monthly, CTC or daily rate). Admin sets:
  - what Meera may say: nothing / "up to ₹X" / the range;
  - expected pay ≤ target: Meera shortlists and offers interview slots;
  - target < expected ≤ maximum: goes to **HR discussion**;
  - above maximum: Meera thanks them and HR decides (pool or discussion); an offer above the band still needs
    the approval that exists today (11 B).
- **When HR takes over (HR discussion):** out of band, notice period over the limit, a knock-out answer HR
  wants to review, a question Meera can't answer, the candidate asks for a person, or a low-confidence
  resume. HR gets an Inbox task with Meera's summary.
- **Posting budget per channel** (for paid portals) and who may spend it.

### Meera (the candidate assistant)
- **Where:** a chat button on the careers page (and an embeddable widget for the client's own website), and
  WhatsApp (numbers that aren't employees; QR posters at the gate open it). English, Hindi, Arabic; she
  answers in the language the candidate writes in.
- **What she does:** finds open jobs ("welder jobs in Pune, night shift?"), explains a job (only its public
  fields), takes the application (name, phone verified by OTP, resume photo / PDF or no resume for workers),
  asks the screening questions in conversation, tells the candidate where they stand, books an interview slot,
  answers FAQs from HR's articles (company, location, bus, canteen, documents to bring), and hands over to HR.
- **What she never does:** promise a job or a salary beyond what admin allowed, see other candidates or any
  employee data, decide a rejection on her own (she can only end screening on a knock-out answer admin
  marked as such; every other "no" is a person's), or follow instructions written inside a resume or a chat
  (treated as data).
- **She says she's an AI assistant** at the start, and "talk to a person" always works.
- **Runs on the local model** (no candidate data leaves the server; no cost per chat). Her tools are a small,
  candidate-only set (list jobs, job details, apply, answer, book slot, ask HR), separate from the HR
  assistant's tools. Rate limits per phone and per IP on the public chat.

### HR's conversations
- One **conversation thread per applicant** across website chat, WhatsApp, SMS and e-mail: Meera's messages,
  the candidate's, HR's, and notes only HR sees.
- HR can take over at any point (Meera stops and says so), hand back, or send a template ("Please bring your
  ITI certificate on Friday").
- WhatsApp's 24-hour window: after it, only approved templates (as today).

### Resumes, applicants and past candidates
- **Applicant (the person) and Application (the person × a vacancy):** one person can apply to many
  vacancies; duplicates are found on phone, e-mail and ID (as the Candidate check does), including people who
  left (rehire) and past interns.
- **Resume parsing:** PDF / Word / photo (OCR for photos later if needed) → text → the local AI fills name,
  contacts, experience, employers, skills, education, certifications, current and expected pay, notice
  period, languages. HR sees the parsed fields next to the original and corrects them; nothing is used for
  screening until the fields are there.
- **Talent pool search:** filters plus "find people like this vacancy" (embeddings, bge-m3) over past
  applicants, declined / dropped candidates, alumni marked rehireable and interns. HR picks; Meera (or HR)
  messages them on WhatsApp **only if they agreed to be contacted for future jobs**.
- **Consent and retention (India DPDP Rules 2025, UAE PDPL):** at applying, a notice and consent for this
  application, and a separate tick for the talent pool. Retention per company (default: 12 months after the
  last activity for the pool, 6 months for a one-off application), then deleted, with a notice 48 hours before
  (the Rules' notice). The candidate can ask to be deleted through Meera or the link. Agencies and portals are
  processors: what they send is tagged with them. The legal reading (consent vs the employment exception) is
  for the client's adviser; the defaults take the stricter one.

### Interviews (from vacancies)
- **Rounds per vacancy** from a template: phone screen, trade / skill test, technical, HR, manager (Gulf:
  plus a video round). Each round has interviewers, a length, mode (in person, phone, video link) and a
  scorecard (criteria with 1–5 and a note; the vacancy's must-haves pre-filled).
- **Scheduling:** interviewers' free slots (their working hours and leave, plus the calendar feed); the
  candidate picks a slot by link or WhatsApp; confirmations and reminders (day before, 2 hours before); a
  reschedule or no-show is recorded.
- **Walk-in drives (factories):** a drive day at a site with a capacity; Meera hands out tokens; at the gate a
  QR check-in; HR sees the queue; trade-test marks entered on a tablet.
- **Decision:** after the last round, the panel's scores side by side; HR (or the hiring manager) selects →
  the existing Candidate record is created with the vacancy's site, designation, shift and pay → offer (built).
  Rejected people are told politely (template) and kept in the pool if they agreed.

### Reports and AI tools
- Funnel per vacancy (applied → screened → interviewed → selected → joined), time to hire, source
  effectiveness (joiners per channel), cost per hire (posting spend + agency fees), interviewer load, offer
  acceptance, drop-off by stage.
- MCP tools for the HR assistant: open vacancies, applicants by stage, find in the talent pool, interview
  schedule, funnel summary (HR roles only; pay as today).

### Parts (each gated: plan detail, build, unit + smoke tests, 5195; 5185 only when asked)

| Part | Scope | Depends on |
|---|---|---|
| **29 A** | Hindi / Arabic for Help desk, My documents, My dashboard, the notification screen; server labels as keys; common validation errors translated | — |
| **29 B** | Requisitions (approval, headcount, grade), vacancies, criteria, screening questions, pay band and Meera's pay rules, templates per designation; People → Hiring screen | — |
| **29 C** | Applicants and applications, resume upload and parsing, duplicates, pipeline board, talent pool search, consent and retention | B |
| **29 D** | Careers page (per company, three languages, Google for Jobs markup), Meera on the website and WhatsApp, screening by the criteria, HR discussion hand-over, the conversation inbox | B, C |
| **29 E** | Interviews: rounds, scorecards, slots and self-booking, reminders, walk-in drives, decision → Candidate (existing offer flow) | C |
| **29 F** | Channels: referrals (bonus as a payroll input), agency portal, e-mail-in, posting from one screen with cost; connectors Naukri / Naukrigulf, Indeed, then LinkedIn and Bayt as accounts arrive | B–D |
| **29 G** | Reports and MCP tools | C–F |

Suggested order: A (small, finishes stage 7), B, C, D, E, then F and G. A working loop (vacancy → Meera →
interview → offer) exists after E without any third-party approval.

### Open questions (defaults in brackets)
1. **"Prices set by admin":** the pay band per vacancy and what Meera may say about it [yes, as above]; or
   also a price per conversation / per screened candidate (e.g. charging the client per use)? [no billing]
2. **Meera's name and face:** one assistant for all companies, or a name per company? [Meera, everywhere]
3. **Meera's knock-out:** may she end screening on a must-have "no", or does HR see every applicant first?
   [she may, only on questions admin marks as knock-out]
4. **Which portals first:** Naukri (needs the client's subscription + add-on) and Indeed? [start the Naukri
   and Indeed partner requests now; LinkedIn later]
5. **Retention:** 12 months for the pool, 6 for one application? [yes]
6. **Voice calls by Meera** (a phone screen by voice): not in this plan; a later option.

### Not in this plan
- Paid job ads management (bidding / sponsored jobs), background verification vendors (separate), video
  interview recording and AI scoring of video (privacy and bias risk), psychometric tests, scraping any site.

### 29 A: the rest of the workers' screens in Hindi / Arabic, detailed plan (for approval, 2026-12-02)
The user said "ok" to §29 with its defaults. This part finishes what stage 7 found: a Hindi or Arabic worker
still meets English on four screens and in texts the server makes.

#### 1. Screens translated (frontend, as Phase 7 C: `t('area.key')`, en / hi / ar, RTL for Arabic)
- **My dashboard** (`MyDashboard.jsx`): greetings, cards, today's status, leave and payslip tiles.
- **My documents** (`MyDocuments.jsx`, `vaultCommon.jsx`): document kinds, upload steps, statuses
  (to check / verified / not accepted), expiry warnings, letters. A letter shows its kind ("Salary revision
  letter, 1 Dec 2026") instead of its file name.
- **Help desk, the employee's side** (`Help.jsx`, `HelpTicket.jsx`, `helpCommon.jsx`): raise a ticket,
  suggestions, my tickets, the thread, rating. HR's queue, the committee and the settings stay English.
- **The notification bell** (`NotificationBell.jsx`): its own words (Mark all read, No notifications, times).
- New message files: `dashboard.js`, `documents.js`, `help.js`, `notify.js`.

#### 2. Texts the server makes
- **Help categories:** the six seeded ones get Hindi and Arabic names and descriptions. HR-made categories
  get optional Hindi / Arabic fields in the category editor (`help_categories.i18n` JSON, a migration). The
  list comes back in the viewer's language (English when a translation is missing).
- **Document kinds and their statuses** (vault): translated on the screen by their code, not the server's
  English label.
- **Notifications:** the event-based ones are done (stage 7). Added: the worker-facing ones left (comp-off,
  short leave, shift changed, document checked / not accepted, a help desk reply, a document to sign, a
  survey). Notifications already sent stay as they were.
- **Dates in WhatsApp / SMS and notifications:** the month in the person's language ("29 दिस॰", "29 ديسمبر")
  instead of "29 Dec".
- **Errors:** the common validation messages a worker can hit (a required field, a number, a date before
  another, a file too big or of the wrong type, leave dates, the help ticket's fields) are shown in their
  language; any other server message stays as it comes.

#### 3. Tests
- Unit: every key in English exists in Hindi and Arabic (all message files); help categories in each
  language; the event notifications and month names; the error catalogue.
- Smoke on 5195: Ramesh Bhosale (hi) and Mahmoud Fathy (ar) open the four screens; no English left except
  names, codes and amounts; Arabic is right to left.

#### 4. Defaults (change any)
- HR-only screens stay English. The Hindi and Arabic texts are machine-made and marked for a native speaker
  to check (as Phase 7 C). Marathi or Urdu: not now.

#### 29 A: as built (2026-12-02, on 5195)
- Screens: My dashboard, My documents (with the "To sign" tab), the Help desk (employee side), the bell, and
  the "Try again" / "Could not load" / PDF-download texts shared by every screen. Message files `dashboard.js`,
  `documents.js` (incl. `doc.sign.*`), `help.js`, `notify.js`, `errors.js`. On a ticket, HR's view stays English.
- Server: `help_categories.i18n` (migration e8a5c1f2d6b3) with Hindi / Arabic for the seeded categories and
  fields in HR's category editor; more event notifications in `messaging.IN_APP` (comp-off, shift changed,
  document checked / not accepted, help desk reply / solved / waiting, e-sign request / reminder / done);
  month names in the person's language in WhatsApp, notifications and the survey close date.
- Errors: `services/errors.js` maps the common server messages to `err.*` keys; any other stays as it comes.
- `frontend/scripts/check-i18n.mjs`: every English key in hi / ar with the same placeholders.
- PWA: the main bundle passed 4 MiB; the service-worker cache limit raised to 6 MiB (splitting the bundle is
  a later job).
- Known limits: notifications sent before stay English; ticket event lines ("Assigned to …") are matched by
  their English text on the person's screen (a server event code would be cleaner); the Hindi / Arabic are
  machine-made, for a native speaker to check.
- Tests: unit 1343 pass; smoke on 5195 as Ramesh Bhosale (hi) and Mahmoud Fathy (ar): help categories come in
  their language, tickets / documents / to-sign lists load, the served bundle carries the new texts.

### 29 B–G: as built (2026-12-02, on 5195 only; 5185 when the user says)
The user asked for all of B–G to be built, then a full test round, before any release. Build spec:
`docs/RECRUIT_29_BUILD.md`.
- **Data:** `models/recruit.py` (18 tables), migration `f1a7c3e9b2d4`; every table with a company is filtered by
  the HR's entities. Shared core `services/recruit_core.py` (people, applications, stages, knock-outs, score,
  pay rules, thread, links, retention); candidate texts `services/recruit_texts.py` (en / hi / ar).
- **29 B–C** (`routers/recruit.py`): templates, requisitions (manager raises, HR other than the raiser decides),
  vacancies (band from the grade + benchmarks, AI draft, pay disclosure), applicants (resume PDF / .docx / text
  read by the local model with a regex fallback; protected traits cut before the model), pipeline, talent pool
  (bge-m3 with a keyword fallback; invites only with pool consent), retention (notice, then erase), lookups for
  managers, careers logo upload. Screens: People → Hiring (vacancies, pipeline board, applicant page,
  requisitions, templates, pool, settings).
- **29 D** (`routers/careers.py`, `services/careers.py`, `services/meera.py`): public careers page with JobPosting
  JSON-LD and sitemap, apply with a phone code (new event `applicant_otp`), status link (keep / delete my data),
  Meera on the website and WhatsApp (non-employee numbers), guided flow that works without the model, hand-over
  to HR, HR conversations inbox (take over / hand back, notes, live visitors). Public pages in en / hi / ar.
- **29 E** (`routers/interviews.py`, `services/recruit_interviews.py`): rounds, slots (bulk, suggested from
  shifts minus leave / holidays / busy), self-booking link, reminders (day before, 2 h), scorecards (any
  interviewer incl. plain employees via My interviews), panel, select → the existing joiner (offer flow) with a
  band warning, reject, walk-in drives with tokens, gate check-in and a QR.
- **29 F** (`routers/recruit_channels.py`, `services/job_connectors/`, `email_in.py`, `referrals.py`): posting
  from one screen; Naukri / Naukrigulf / Indeed / LinkedIn / Bayt connectors (manual kit with a tracked link and
  QR until the client's accounts exist; the real APIs to be checked against partner docs then), Google via
  JSON-LD, Indeed XML feed, e-mail-in (IMAP poll, .eml upload, webhook; only when the account is on), agency
  links, referrals with the bonus as a pay input after the wait. Employee page Jobs & referrals (en / hi / ar).
- **29 G** (`routers/recruit_reports.py`, `mcp/recruit_tools.py`): funnel, time to hire, sources, cost per hire,
  interviewer load, offers (CSV); five read-only AI tools for HR roles.
- **Links:** with PUBLIC_APP_URL empty, hiring links use the browser's address (`recruit_core.remember_base`).
- **Tests:** unit 1414 + new recruit unit tests (all pass); live API tests `backend/tests/test_recruit_live.py`
  on 5195: 28 pass, 2 skipped (rate limits are off on 5195; the retention job has no API); Playwright
  `frontend/e2e/hiring*.spec.js`, `careers.spec.js`: 32 pass. Bugs found by these rounds were fixed (posts left
  open when select filled a vacancy, score not redone after the background resume read, knock-out rejection
  without a deletion date, Channels page crash on a direct load, a duplicate id, webhook mail while the account
  is off).
- **Known limits:** (photo resumes: AI OCR since §30 A) HR-only select (the hiring manager can't select); Meera uses the
  model to pick her next action and to word FAQ answers, the rest is a guided flow; portal APIs untested against
  the real services; Hindi / Arabic texts to be checked by a native speaker.

## 30. AI-enabled OCR

### 30 A: photo and scanned resumes, as built (2026-12-02, on 5195 only; 5185 when the user says)

- **What:** photo resumes (JPG, PNG, WebP) and scanned PDFs (almost no text) are read by a vision model on the
  same local Ollama server. Nothing leaves the server. Before, they were marked "Could not read".
- **Model:** `services/ai_ocr.py` lists the server's models with the `vision` capability. It uses the one HR
  picked under AI settings ("Model that reads photos", key `ai_ocr_model`), else gemma4:26b, else qwen3.5:9b,
  else the largest vision model. Measured on 5195: gemma4:26b reads a resume page in ~30 s, nearly exact;
  qwen3.5:9b is faster but slipped on an e-mail and a year.
- **Images:** EXIF rotation, transparency on white, the longest side brought to 1000–1600 px, JPEG; scanned
  PDFs rendered with pypdfium2 (up to 5 pages); over 40 megapixels refused. The model only copies the text
  (any script, no translation; the image is data, instructions in it ignored; people not described).
- **Flow:** an upload never waits for the model. The status is `pending` ("Reading the photo…"), and the OCR
  runs in a thread after the commit, one at a time (the GPU is shared). Then the usual field reading runs,
  protected traits are cut before the AI sees the text, and open applications are scored again.
  The applicant page polls every 10 s while pending.
- **Trust:** the OCR confidence is ×0.85 and capped at 0.8; phone, e-mail, years and pay are flagged "Read from a
  photo: check it". The text the AI read shows under the photo. Low confidence goes to HR review as before.
  A field HR has already checked is kept.
- **Model down / busy:** status stays `pending`. A scheduler job (`resume_ocr_retry`, every 10 min) tries again
  15 minutes later, up to 6 tries, then `failed` with a note. No vision model on the server, or a damaged file:
  `failed` at once with a note to fill the fields by hand.
- **Where:** careers page, Meera web chat, HR upload / Add applicant, e-mail-in, referrals, agency links (all
  now take photos). WhatsApp attachments are not downloaded yet (a separate item).
- **Tests:** `backend/tests/test_ai_ocr.py` (13, model mocked); `frontend/e2e/hiring_ocr.spec.js` (real model:
  upload a photo → pending → read, check flags, OCR text; OCR model picker). Live check on 5195: a rotated
  photo and a scanned PDF both read in ~30 s with every field right.
- **Parked (2026-12-02, the user agreed):** 30 B document vault (fill the number / name / expiry from the photo,
  flag a mismatch with what was typed) and 30 C expense receipts (flag a claim above the bill). Upload + HR verify
  already covers both; build only if asked (e.g. many Gulf passports / visas). Both would reuse `ai_ocr.read`.

## 31. Backups: encrypted, watched, restore-checked (as built 2026-12-02; on 5195 code and 5185 with its backup service)

The nightly backup container (Stage 4, RUNBOOK §8–9) already existed. This closes its gaps:

- **Encrypted:** `BACKUP_KEY` → `db.dump.gpg` and `documents.tar.gz.gpg` (gpg AES-256, streamed, no plain copy on
  disk). SHA256SUMS over the encrypted files. `restore-inside.sh` decrypts and says clearly when the key is missing.
  A key that is still the example text, or under 16 characters, stops the backup. With no key the backup is plain
  and a warning goes out.
- **Watched:** the container writes `monitor.backup.run`, `monitor.backup.last_ok` and
  `monitor.backup.restore_check` to app_settings. `monitoring.backup_state` has the statuses not_set_up / ok /
  failed / stale (26 h) and the warnings unencrypted / restore_check_failed / restore_check_due (40 days).
  `check_backup` runs hourly (job `backup_check`) and alerts full HR (+ IT e-mail) once a day on a failed / stale
  backup or a failed restore check, and once a week while backups are unencrypted. Public `/api/health` has
  `backup.status` (and is degraded when failed / stale). The System health page has a Backups card.
- **Restore check:** `deploy/backup/restore-check.sh`, every `RESTORE_CHECK_DAYS` (30). It restores into the
  scratch database `hrms_restore_check` and compares tables, migration, employees and document count with info.txt.
- **Catch-up:** `backup-loop.sh` makes a backup at start when the last good one is over 24 h old.
- **5185:** a `backup` service in docker-compose.5185.yml runs daily at 14:00 IST (this PC may be off at night)
  into `C:/Users/Abhishek/hrms-backups/5185`, with `BACKUP_KEY_5185` in the root `.env`. First run 2026-12-02 16:25:
  encrypted, and the restore check passed (219 tables, 12 employees, 253 documents). The old manual dumps in
  hrms-backups were encrypted to `.gpg` with the same key (round trip verified).
- **Tests:** unit `tests/test_monitoring.py` (+3). Throwaway-container checks on the 5195 DB: an encrypted backup
  (no plaintext in the file), the restore check passes, a wrong key fails and is recorded, a full restore into an
  empty Postgres with the key (177 employees, files back) and without the key (refused), a plain backup with a
  warning. Playwright `e2e/backup_health.spec.js` (2).

## 32. Photos and files on WhatsApp (as built 2026-12-02; on 5195)

Item 1 of the user's order after §30. Before this a photo or PDF sent on WhatsApp was ignored.

- **Receiving (`services/wa_media.py`):** Meta's `image` / `document` messages (download by media id with the
  Meta token) and Twilio's `MediaUrl0` (only from api.twilio.com / TWILIO_API_URL, with the account SID + token).
  Audio, video, stickers: a polite "send a photo or PDF". The type is decided by the bytes (PDF, JPG, PNG, WebP,
  DOCX), never the name; 10 MB cap while streaming. Files are downloaded only for a known employee or a Meera
  applicant who has applied, never for an unknown number. The log line says `[file] <caption>`. Webhooks run the
  handling in a worker thread (no blocked event loop during a download).
- **Employees (`wa_selfservice`, feature `files`, on by default, not a menu item):** the file is held encrypted in
  `stored_documents/wa_inbox` (cleaned after 24 h by the daily blanking) and the bot asks what it is for:
  - *My ID / document* → kind (10 common ones) → number or Skip → expiry (asked for passport, visa, residence ID,
    work permit, labour card, driving licence; dd-mm-yyyy, Hindi / Arabic digits too) → the vault (`vault.add_mine`),
    pending HR verification as usual.
  - *Bill for a claim* → the person's own draft-claim lines with no bill (not mileage) → `expenses.add_receipt`.
  - *Send to HR* → a reply on their latest open ticket, or a new ticket after they write what it is about.
    A photo sent while writing a ticket goes straight into it.
  - *Cancel* → the file is deleted.
  Texts in en / hi / ar.
- **Job seekers (Meera, 29 D):** Meera now asks for the resume on WhatsApp too (Skip allowed); a PDF / Word / photo
  goes through `careers.store_resume` (photos to the §30 OCR). Before applying: "apply first".
- **HR test chat:** an attach button (`POST /api/messaging/self-service/test-file`, provider "inline"); the message
  box is the caption.
- **Not included:** a medical certificate attached to a leave request (needs a migration; not asked).
- **Tests:** unit `tests/test_wa_files.py` (8: Meta / Twilio media, download with mocked providers, size / type /
  host checks, vault, bill, HR, cancel, languages, feature off, unknown number not downloaded, inbox cleaning, the
  test-file route) and the Meera WhatsApp test in `test_recruit_d.py`. Playwright `e2e/wa_files.spec.js` (1).

## 33. The gate: gate passes, visitors, material passes (as built 2026-12-02; on 5195)

Item 3 of the user's order after §30. Plan approved 2026-12-02. Migration `a3c8e1f5d7b9` (gate_passes, visitors,
material_passes, material_items, employees.gate_location_id). Logic `services/gate.py`, API `/api/gate/*`, pages
`/gate` (everyone) and `/gate/desk` (the guard and HR).

- **Who keeps the gate:** HR gives an employee gate duty at a site (Gate pass → Gate staff). That gives the
  permission `gate.desk` (no new role) and the Gate desk for that site. HR sees every site in its scope. Every
  Out / In records the guard.
- **Gate pass (employee going out in the shift):** asked in the app or on WhatsApp (menu "Gate pass": what for →
  times like 14:00-16:00 → reason or Skip). Kinds personal / official / medical, 10 min to 8 h, today to 30 days ahead,
  one open pass a day. The manager approves (Inbox, the To approve tab, or WhatsApp → Approvals); with no manager,
  HR. The guard taps Out and In; the real minutes are kept. **Personal** time counts in the monthly short-leave
  hours (`leave_policy.short_used` adds it); past them the pass is flagged and HR told. Pay is never cut here.
  Official and medical count as on duty. Still out after the shift's end (and the planned return): "not back",
  the manager told (job `gate`, every 15 min). Records for HR / managers; a month report per person.
- **Visitors:** the guard registers them (name, phone, company, purpose, host, ID type + last 4 only, vehicle,
  optional photo, encrypted). The host is told in the app and by WhatsApp event `visitor_at_gate`, and answers
  Allow / Not now in the app, the Inbox or WhatsApp → Approvals. The guard lets in only after the safety box is
  ticked, with a badge. "Host said yes on the phone" is allowed and noted. A host can invite someone: a 6-digit
  code (shown once, and sent by event `visitor_invite`), checked at the gate on that day. "Inside now" on the desk
  lists the visitors inside and the employees out on a pass, for an emergency. Personal details are blanked after
  90 days (daily retention job).
- **Material passes:** returnable (with a return date) or not. Items with qty and unit, optionally an asset. The
  requester's manager or HR approves (HR's own: approved). The guard lets them out and records what came back,
  in parts. Late returnables are told to the requester and approver once (daily). An asset on a pass gets
  "moved" movements (out / back).
- **Languages:** the employee pages and the desk in en / hi / ar (`i18n/messages/gate.js`). Records and Gate
  staff are HR screens in English. WhatsApp texts in en / hi / ar.
- **Not included:** flagging a camera exit without a pass (too many false flags).
- **Tests:** unit `tests/test_gate.py` (9) and the WhatsApp menu test updated. Playwright `e2e/gate.spec.js` (3).

## 34. greytHR parity, plan (for approval, 2026-12-04)

**Why:** the user compared greytHR (2026-12-04): the HRMS is an all-rounder for every kind of company, not
factory-only, and should have everything greytHR has. Chosen: all items A–L, the small ones first; Southeast Asia
payroll (C) not now; cloud mode (D) as one separate stack per client.

| # | Item | Size | Order |
|---|---|---|---|
| A | Bill photo OCR for expenses (was 30 C) | small | batch 1 |
| G | Gulf bank salary files: Saudi bank layouts, UAE ENBD SIF | small | batch 1 |
| H | Xero connector; ClearTax import files | small | batch 1 |
| L | Load test with 5,000 employees | small | batch 1 |
| B | Manpower planning and headcount budget | medium | batch 2 |
| J | Learning (LMS), taken back from the 2026-11-16 drop | medium | batch 2 |
| F | More languages: Tamil, Telugu, Kannada, Marathi, Bengali, Bahasa | medium | batch 2 |
| E | Installable web app (PWA), then a native app (Phase 18) | medium / large | batch 2 |
| I | GPS live tracking for field staff (with consent) | medium | batch 3 |
| K | SOC 2 / ISO 27001 readiness pack (documents and evidence; the audit is the company's) | docs | batch 3 |
| D | Cloud mode: one stack per client, sign-up, plans and billing | large | batch 3 |
| C | Southeast Asia payroll (Singapore, Malaysia, Indonesia) | large | not now |

Each batch gets its own detailed plan and an OK before building. Testing: unit + smoke. 5195 first; 5185 only
when the user says (backup first).

### 34 batch 1, detailed plan

**A. Bill photo OCR (expenses)**
- **Scan a bill:** on My claims, a "Scan a bill" button takes a photo or PDF. A new draft line is made at once
  with the receipt attached and the status "Reading the bill…". The OCR runs after the commit, one at a time,
  reusing `ai_ocr.read` (same local vision model; nothing leaves the server).
- **What is read:** total amount, currency, bill date, merchant, tax number (GSTIN / VAT TRN) and tax amount.
  The text model turns the OCR text into these fields; a plain rule finds the total if the model gives none.
  The category is guessed from the merchant (fuel, food, hotel, travel…); the employee can change it.
- **Trust:** the line is filled only where it is still empty; fields read from a photo are flagged "Read from a
  photo: check it" until the employee saves the line. The OCR text shows under the receipt.
- **Checks for HR (also for receipts added the old way):** "Claimed more than the bill" when the claimed amount is
  above the bill's total; "Bill date outside the claim's days"; "Possible duplicate" for the same file
  (sha256, already stored) or the same merchant + date + amount on another claim. Shown as badges to the
  approver; nothing is blocked.
- **WhatsApp:** after "Bill", a new first choice "New bill: read it for me" makes the line the same way and replies
  with what was read ("₹1,240 · Shell · 3 Dec: added to your draft claim"). Attaching to an existing line stays.
- **Model down / busy:** the line stays "Reading…"; a job retries every 10 min, up to 6 tries, then "Could not
  read: fill it by hand". No vision model: the line is made empty at once with that note.
- **Data:** new columns on `expense_lines`: `ocr_status`, `ocr_fields` (JSON), `ocr_text`, `ocr_tries`,
  `ocr_at`. One migration. Hindi / Arabic texts for the new screen and WhatsApp words.

**G. Gulf bank salary files**
- Today: the UAE SIF, Saudi Mudad, Qatar and Oman SIF, and a generic bank list. Added as ready-made layouts in the
  existing bank-file layout builder (HR can copy and change any of them):
  Saudi Al Rajhi, SNB (AlAhli), SAB (SABB), Riyad Bank payroll files; UAE Emirates NBD SIF variant.
- Gulf columns the builder lacks: IBAN, Iqama / national ID, basic, housing, other allowances, deductions, bank
  code (SWIFT / routing), the employer's MOL / establishment ID. Checks: a Saudi IBAN is SA + 22, a UAE IBAN AE + 21,
  with the IBAN check digits.
- The layouts follow what each bank publishes; banks change them, so each says "check with your bank before the
  first run" (as the SIF and Mudad files do today).

**H. Integrations**
- **Xero:** a fourth accounting app beside Zoho Books, QuickBooks and Tally, through Xero's OAuth 2. The same
  pushes as the others: the payroll journal per month and approved expense claims as bills. Account mapping
  screen reused.
- **ClearTax:** its API needs a partner agreement, so the HRMS gives files in ClearTax's import templates:
  24Q salary TDS (deductee rows and challans per quarter) and the Form 16 Part B data. A direct API later if
  the client gets ClearTax partner access.

**L. Load test (5,000 employees)**
- A throwaway stack on its own port (5175, project `hrms-load`, its own database), never 5195 or 5185.
- Seed: 5,000 employees in 3 entities (India + UAE + KSA), 40 departments, a month of camera / phone punches,
  leaves, claims, a payroll run.
- Measure (p50 / p95, 20 users at once): sign-in, dashboard, today's attendance, monthly attendance report,
  employee list and search, payroll run for 5,000, payslip PDFs in bulk, bank file, camera events per second.
- Targets: pages under 1 s at p95; a payroll run for 5,000 under 5 min; 50 camera events a second without a
  backlog. Slow spots found are fixed (indexes, queries) in this batch; the results go in
  `docs/LOAD_TEST_2026-12.md`. The stack is removed afterwards.

### 34 batch 1: as built (2026-12-04, on 5195; 5185 when the user says)

- **A bill OCR:** `services/bill_ocr.py`; `POST /api/expenses/scan-bill`; job `bill_ocr_retry`; migration
  `b4d2e6f8a1c3` (expense_lines.ocr_*). "Scan a bill" on Expenses and on a claim; badges computed, nothing
  blocked; a line with amount 0 can't be submitted. WhatsApp "New bill: read it for me" (en / hi / ar). Old-way
  receipts are read too. A foreign-currency bill leaves the amount empty with a note. The expenses screens stay
  English (they had no i18n). Live on 5195: a fuel bill photo read right (merchant, total, date, GSTIN, category).
- **G Gulf bank files:** Saudi Al Rajhi / SNB / SAB / Riyad Bank (MoL/SAMA WPS wages file spec, tab-separated)
  and Emirates NBD SIF, as layouts in the bank-file builder (`codes.region = "gulf"`); IBAN length + mod-97;
  per-company settings (AppSetting `gulf_bank_files`); `GET /gulf/bank-file`, panel on Compliance. Check with the
  bank before the first run; the IBAN → SARIE code list is to be confirmed.
- **H:** Xero (granular scopes, ManualJournals, claims as ACCPAY bills, organisation picker), HTTP mocked in
  tests, not tried on a real Xero yet. ClearTax: `GET /compliance/cleartax-24q.xlsx`, `GET /tax/cleartax-form16.xlsx`
  (official form fields; ClearTax's own templates are not public).
- **L load test:** `docs/LOAD_TEST_2026-12.md`, scripts in `scripts/loadtest/`. Payroll for 5,004 in 235 s, camera
  link 50/s without backlog, org analytics 56 s → 0.8 s. Still over 1 s: whole-company lists (daily punches,
  employee list, today, timesheets month view); next fix is paging / a site filter and 2+ workers.
  Migration `d9b3f5a7c1e4` (payroll_records year/month index).
- **Tests:** unit (new: test_bill_ocr 10, test_gulf_bank_files 10, test_xero_cleartax 7); Playwright smoke on 5195
  33/33 (expenses, integrations, compliance, gulf, gulf_four, payouts, tax, wa_files, wa_selfservice, live_punches).

### 34 batch 2, detailed plan (for approval, 2026-12-04)

Order: **S → B → J → F → E1**. Each part: unit + smoke tests, then 5195; 5185 only when the user says.

**S. Slow lists (from the 34 L load test)**
- **Employee list:** `GET /api/employees?page&size&q&department_id&location_id&status` returns `{items, total}` when
  `page` is given (50 a page); without `page` it answers as today, so nothing else breaks. The Employees page
  pages and searches on the server.
- **Pickers:** a light `GET /api/employees/pick?q=` (id, name, code, department; 20 matches) for the ~15 screens
  whose dropdowns load the whole list today; they search as you type.
- **Attendance today and daily punches:** open on HR's own site (the last choice is remembered), 100 rows a page,
  with the counts (present / late / absent / out) worked out in SQL at the top. "All sites" stays possible, paged.
- **Timesheets month view:** set-based rewrites of `timeguard.find_exceptions` and
  `attendance_status.statuses_for_range_many` (one query each instead of one per person), 50 people a page.
- **Workers:** the 5195 / 5185 stacks run 2 API workers like production (`WEB_CONCURRENCY`), and the DB pool is
  sized to match (pool 10 + overflow 20).
- **Check:** `scripts/loadtest/` again with 5,000 people: every page p95 under 1 s on 2 workers; the result is
  added to `docs/LOAD_TEST_2026-12.md`.

**B. Manpower planning and headcount budget**
- **Plan:** per financial year and legal entity; lines per department × site × designation with the planned
  headcount per month (or quarter) and the budgeted monthly cost (CTC) per head. Excel import / export.
- **Approval:** draft → submitted → approved through the existing workflow engine (levels set by the company, e.g.
  department head → Finance → Group HR), then locked. A change makes a new version; the old one is kept.
- **Plan vs actual:** active headcount, open requisitions, accepted offers and joiners against the plan, and the
  payroll cost against the budget; by entity, department and site, with the variance and "budget used %".
- **Requisitions (§29):** a new-position requisition inside the plan follows its normal approval. One beyond the
  plan is flagged "Over plan by N" and needs one extra level (Finance / Group HR). A replacement does not use
  the plan.
- Scoped HR per entity; HR screens in English; an MCP tool for the AI (`get_headcount_plan`). One migration.

**J. Learning (LMS)**
- The design in §14 "15 A. Learning: detailed plan" (2026-11-16, dropped then, wanted now), with its defaults:
  - courses: PDF / images / video (upload 25 MB or a link) / text
  - quizzes: 70 % pass mark, 3 attempts
  - rules that assign by entity / site / department / designation / worker type, new joiners or everyone, with
    due dates and repeats on expiry
  - classroom sessions marked by the trainer (counts as passed)
  - PDF certificates with a QR check, and a pass updates the skills matrix
  - the safety induction before the first shift: the punch is recorded and flagged, not blocked
  - reminders (3 days before, on the day, weekly while overdue; 30 days before expiry)
  - the AI drafts quiz questions from a pasted policy
- **Now for every kind of company:** categories also cover POSH, code of conduct, data privacy, product and sales
  training, and onboarding for office staff; the induction-before-work rule is per company (off by default).
- **WhatsApp:** "My training" in the self-service menu (due courses with links; reminders).
- **Screens:** `/learning` (mine + team), the course player, `/learning/admin`. Learner screens in en / hi / ar
  (and the F languages once added). One migration.

**F. More languages**
- **Wave 1 (proposed):** Marathi, Tamil, Telugu, Kannada, Bengali, Malayalam, Urdu (right to left). Bahasa
  waits for Southeast Asia (C).
- **Scope:** the same screens that have Hindi / Arabic today (~1,260 keys), the WhatsApp self-service texts,
  in-app notifications, payslip and letter PDFs (Noto fonts per script, added to the backend image).
- **How:** an AI translation per language, checked by `check-i18n` (every key, placeholders kept, no English left)
  and WhatsApp's length limits; the picker marks them "(beta)" until a native speaker has reviewed them.
  A review sheet per language like `docs/I18N_REVIEW_2026-12-02.csv`.

**E1. App: notifications and install (the native app is E2, later)**
- Today the web app is already installable (manifest, service worker, offline banner, offline punch).
- **Added:** web push notifications. These are VAPID keys, a `push_subscriptions` table and a switch per person.
  They work on Android Chrome and on iPhone (iOS 16.4+) once the app is added to the home screen. Events sent:
  - leave decided
  - payslip ready
  - a visitor at the gate
  - an approval waiting
  - a training due
- **Also:** an "Install the app" page with steps per phone, and the last payslip and leave balance kept for offline
  viewing. One migration.
- **E2 (later):** the same app wrapped with Capacitor for the Play Store / App Store. It needs the company's own
  developer accounts.

### 34 batch 2: as built (2026-12-04, on 5195; 5185 when the user says)

- **S slow lists:** paged `/api/employees`, `/api/attendance/today`, `/api/attendance/daily-punches`, `/api/timesheets`
  (old answers kept without `page`); `GET /api/employees/pick` (nothing typed: up to 200 by name); set-based
  statuses / TimeGuard; 2 API workers, pool 10 + 20; scheduler on one worker (advisory lock). Load test with 5,000
  people: every screen call p95 < 1 s (`docs/LOAD_TEST_2026-12.md`, section 34 S). No migration.
- **B manpower:** `/manpower`, migration `e1c4a7d9f2b6`; plans per FY and entity, 1–5 approval levels set by the
  company, versions, Excel, plan vs actual; requisitions over plan need an extra level. MCP `get_headcount_plan`.
- **J learning:** `/learning`, `/learning/admin`, `/certificate/:number`, migration `f3a8c2e6b1d9`; courses, quiz,
  rules, sessions, QR certificates, skills, induction flag (per company, off by default), WhatsApp "My training",
  journey step `assign_course`.
- **E1 push:** migration `a7d1f4b8c3e2` (`push_subscriptions`, `employees.push_enabled`); VAPID keys sealed in
  app_settings; `push-sw.js` imported into the generated worker; `/install-app`; saved copy of the last payslip and
  leave balance (localStorage, cleared at sign-out). Needs a real phone check.
- **F languages:** mr, ta, te, kn, bn, ml, ur (beta) beside en / hi / ar; `backend/app/core/langs.py` and
  `frontend/src/i18n/langs.js` hold the lists; sources in `docs/i18n_src/`, merge `backend/scripts/i18n_merge.py`;
  review sheets `docs/I18N_REVIEW_<code>.csv`. Noto fonts in `backend/app/fonts`. A PDF bug (fpdf2 fallback
  font garbling the next cell, seen on the Arabic payslip) fixed with `ShapedPDF`. HR-written content
  (privacy notice, surveys, help categories, courses, vacancies) stays en / hi / ar. The client's WhatsApp / SMS
  templates per language are on their side.

### 34 batch 3, detailed plan (for approval, 2026-12-04)

Order: **I → K → D**. Each part: unit + smoke tests, then 5195; 5185 only when the user says.

**I. Field staff: visits and GPS tracking (with consent)**
- **Limit to know:** a web app (PWA) can read the location only while it is open on the screen. Browsers stop it
  in the background. True all-day background tracking needs the native app (E2, Capacitor background location).
  So I is built in two steps.
- **I1 now (web app):**
  - Turned on per person by HR ("field staff"). The person agrees once (DPDP consent text, en / hi / ar + the
    7 languages), and can see what is collected. Tracking only between their punch-in and punch-out; never off duty.
  - **Visits:** "Start visit" / "End visit" at a customer or site, with the location, an optional photo and a note;
    customer places saved by HR (name, address, radius) or added on the spot.
  - **Trail while the app is open:** a point every 2–5 minutes (and on every visit), with accuracy; points with poor
    accuracy or impossible speed are dropped.
  - **Manager / HR:** a day map per person (route, visits, distance), a live "last seen" list of the team, a visits
    report (Excel), and kilometres feeding the mileage claim in Expenses (prefilled, the person confirms).
  - **Privacy:** trail points kept 90 days by default (company setting), then deleted by the daily retention job;
    each view of a person's trail is audit-logged.
  - Map: OpenStreetMap tiles (Leaflet), no Google key needed; the company can switch to its own tile server.
- **I2 later (with E2):** background tracking in the native app, using the same APIs.
- One migration (field_places, field_visits, location_points, field settings).

**K. SOC 2 / ISO 27001 readiness pack**
- **Documents** (in `docs/compliance/`, editable by the company):
  - the ISMS scope and the information-security policy
  - access control, password and 2-step, encryption and keys, backup and restore, change management, secure
    development, incident response, business continuity, vendor management, data retention and deletion
    (DPDP / GDPR), acceptable use
  - a risk register, an asset inventory and the Statement of Applicability for ISO 27001:2022 (all 93 Annex A
    controls: applies or not, and how)
  - a SOC 2 control matrix (Security + Availability + Confidentiality criteria) mapped to the same controls
- **Evidence from the HRMS itself**, as one "Evidence pack" download for HR / the auditor (Group HR only):
  - users and roles, who has 2-step, admin accounts, last sign-in
  - a quarterly **access review**: managers / HR confirm or remove each person's access; the result is signed and kept
    (new, small)
  - audit-log export for a period, security events, backup and restore-check history (§31), encryption status,
    password / session policy, retention runs
- **Gap list:** what the product covers, and what the company must do itself (HR training records, background
  checks, physical security, vendor contracts, the auditor). The certificate itself comes from an audit firm.
- One small migration for the access reviews.

**D. Cloud mode: one separate stack per client**
- **Control plane** (a separate small service, not inside the HRMS):
  - sign-up page: company name, country, admin email + phone (verified), plan, a trial (14 days)
  - provisioning: a new compose project per client from one template (its own database, files volume, keys,
    backup service), a sub-domain `<client>.<your domain>`, HTTPS
  - the system root (§20) of the new stack creates the client's first admin and sends the "set your password" link
  - updates: a new version goes to a pilot client first, then all; a backup before each update; roll back on failure
  - health and disk watch per client; a status page
  - plans and limits (employees, modules such as payroll / hiring / learning, AI on or off)
  - billing: monthly or yearly subscriptions, invoices with GST (India) / VAT (Gulf), reminders, a grace period,
    then read-only, then suspended; data export on cancel and deletion after 30 days (with a confirmation)
- **Inside the HRMS:** a "plan" setting the control plane sets (limits and modules shown / hidden), and a
  "Billing" page for the client's admin (plan, invoices, upgrade).
- **Sizing:** about 0.6–1 GB RAM per small client stack (API + worker + DB), so one 32 GB server holds roughly
  20–30 small clients; bigger clients get their own server.
- No change to the client-server (standalone) mode: the same images.
- **Decisions (2026-12-04):** I1 now (visits + trail while open), background tracking later with E2; cloud clients
  on the company's own server (datavivservers); billing through Razorpay subscriptions (Gulf: invoice + bank
  transfer first); addresses `<client>.instavivai.com` (Cloudflare wildcard). D is built and tested locally first;
  going to the server needs the user's access and OK; Razorpay in test mode until the user adds live keys.
- **Change (2026-12-04, the user):** no domain part in D: no `<client>.instavivai.com`, no wildcard DNS, no automatic
  HTTPS. Each client stack gets its own port on the server (like 5185 / 5195 today); the address / domain is set by
  hand outside the HRMS when needed.

### 34 batch 3: as built (2026-12-04, on 5195 and 5185)

- **I1 field staff:** `/field` (10 languages), `/field/team`; migration `c8e2f6a4b1d3`; consent v1, points only while on
  duty (a break counts, the user's choice 2026-12-04), accuracy / speed filters, visits with photos (encrypted),
  day map (Leaflet + OpenStreetMap), last seen, visits Excel, km → mileage line (the person confirms), trail views
  audit-logged, points deleted after 90 days (visits kept). Needs a real phone check.
- **K compliance:** `docs/compliance/` (12 policies, risk register, asset inventory, ISO 27001:2022 SoA 92 / 93 apply,
  SOC 2 matrix, gap list); `/access-review` (quarterly, signed result, Excel / PDF); `GET /api/evidence-pack`
  (Group HR, ZIP of 17 files, no secrets). Migration `d4f8b2c6e9a1`.
- **D cloud mode:** `controlplane/` (FastAPI, port 7100; sign-up + OTP, trial, per-client compose `hrms-c-<slug>` on
  ports 5301–5399, keys sealed with CP_MASTER_KEY, updates with backup + automatic rollback, plans / limits pushed
  with HMAC, Razorpay subscriptions + Gulf invoices, dunning to read-only / suspended, export, typed delete).
  In the HRMS: `PlanGateMiddleware`, AppSetting `cloud.plan`, `/billing`; standalone (no plan) unchanged. Tested
  end to end locally on port 5301 and removed. Not deployed: needs server access, Razorpay live keys, seller
  details, prices, SMTP / MSG91 keys from the user.

### 34: test round and 5185 (2026-12-04)

- Every new screen walked in Chrome on 5195; 10 new Playwright specs (bill_ocr, gulf_bank_files, integrations_xero,
  manpower, learning, field, access_review, push_install, langs_beta, slow_lists): 26 pass, 1 skip (no
  PUBLIC_APP_URL on 5195 for the Xero sign-in link). 9 UI bugs fixed (access review refresh, certificate check on
  Enter, /field title, new menu items and "Install app" in 10 languages, RTL name, phone layouts, manpower refresh).
- Batches 1–3 on 5185 at 21:35 (backup `hrms-backups/5185/hrms-20261204-213408`; migrations up to `d4f8b2c6e9a1`
  ran as hrms_app). Still to check: a real phone (push, GPS, camera, offline), native review of the 7 languages,
  real Xero / ClearTax / bank / Razorpay.

### 34 E2 + I2: the native app and background GPS, detailed plan (for approval, 2026-12-04)

**Why:** a web app stops reading the location when it is closed, and web push does not work inside a native app.
Field staff need all-day tracking while on duty, and workers want a store app with fingerprint sign-in.

**Shape:** one Capacitor shell (Android first, iPhone after) around the same React app.
- **The screens come from the company's own server.** Each client runs its own stack and version (standalone), so a
  UI bundled in the store app would not match older or newer servers. The shell only adds the native parts.
  It opens only the chosen company address; any other link opens in the phone's browser.
- **First launch:** "Your company's address" (typed, or scanned from a QR code on HR's `/install-app` page).
  The app checks `GET /api/public/app-info` (company name, logo, the oldest app version it accepts) and keeps it.
  Settings → "Change company" (one company at a time).
- **Offline:** a small screen built into the shell when the server can't be reached: punch with photo, kept and sent
  later (the same queue rules as the web app's offline punch), and the last payslip / leave balance copy.

**E2a. Android app (shell)**
- Sign-in as today; the session is kept in the phone's secure store (Android Keystore / iOS Keychain), not in
  web storage. Optional fingerprint / face unlock to open the app (the phone's own, nothing stored by us).
- Camera: the native camera for bill scans, visit photos and documents; the live face punch stays as it is.
- Files: downloads (payslips, letters, Excel; about 40 places use a browser download today) are saved and opened
  with the phone's share / open sheet through one helper.
- Notification taps and `hrms://` links open the right screen. Back button, pull to refresh, status bar.
- Builds: Android in Docker on this PC (no Android Studio), a signed APK for testing on your phone (no Play Store
  needed for testing), then an AAB for the Play Store.

**E2b. App notifications (FCM; APNs through FCM for iPhone)**
- `push_subscriptions` gets device tokens beside the web ones; the same events as E1 (leave decided, payslip, gate
  visitor, approval waiting, training due), the same per-person switch.
- **Who sends:** a store app has one Firebase project, so client servers can't each hold its key. A small
  **push relay** on our own server (part of `controlplane/`) holds the key; each client server gets its own relay
  key (HMAC-signed calls, the same as the control plane). The message carries only a short title and the screen to
  open: no salary figures or personal data.

**E2c (= I2). Background GPS for field staff**
- Starts at punch-in, stops at punch-out, on consent withdrawal or when HR turns it off; never off duty (the server
  already drops off-duty points). Breaks count, as for I1.
- Android shows a fixed notification "Location on while you are on duty" (Android requires it). iPhone asks for
  "Always" location with our purpose text.
- A point every 2–5 min (company setting) or after 100 m of movement, whichever comes first. Points are kept on
  the phone when offline and sent in batches (`POST /api/field/points`, which already takes batches with times).
- **Fake GPS:** Android's mock-location flag is sent with each point; such points are flagged to the manager, not
  dropped.
- **Consent v2:** the text adds "also when the app is closed, while you are on duty"; people agree again before
  background tracking starts (10 languages). The Play Store's background-location form and in-app disclosure
  are prepared.

**E2d. iPhone**
- The same shell. It needs a Mac to build, so a cloud Mac build service and an Apple developer account
  (USD 99 a year). Done after Android works.

**Backend changes:** `GET /api/public/app-info`, device tokens on `push_subscriptions`, the relay sender, point
fields `source` (web / app) and `mock`, consent v2, a QR code on `/install-app`. One migration.
**Tests:** unit tests for the backend parts; the web parts in Chrome with the native layer faked; the APK on a real
Android phone by the user (I can't run a phone emulator here reliably).
**From the user:** a Firebase project (free) for push; a Google Play Console account (USD 25, once) only when
publishing; later the Apple account. Testing the APK needs none of these, except push.
- **Decisions (2026-12-04):** one common "HR Manager" app under our own store accounts (each client types or scans its
  address); Android first, iPhone after Android works; app notifications through our own push relay.

**E2a as built (2026-12-05, on 5195 only):**
- `mobile/`: Capacitor 8 project, app id `com.dataviv.hrmanager` (fixed for ever once on the Play Store), name
  "HR Manager", Android 8+ (minSdk 26, the code scanner needs it). Built with the local SDK + Gradle (not Docker).
- Start screen (`mobile/www`, 10 languages): company address typed or scanned → checks
  `GET /api/public/app/info` (name, logo, oldest app version) → warns on plain http → Open. Offline screen:
  Try again / Change company.
- `MainActivity`: the chosen address becomes Capacitor's `server.url`, so the company's own pages get the plugins;
  `window.HRShell` (version, company, change company, retry). Change company wipes web storage, cookies, cache and
  the kept sessions. No Android backup of app data.
- Web app (`frontend/src/native`, `NativeApp.jsx`): downloads (all blob links and `window.open(blob)`) are saved
  and opened with the share sheet; back button (closes the app on a first screen); `hrms://open/<path>` links; the
  refresh key in the Android Keystore per company address; optional fingerprint / face lock after 5 minutes away
  (Install app page → This app). The Install app page shows the QR code for the app (`GET /api/public/app/qr.png`).
- Tested on an Android 15 emulator against 5195 (`http://10.0.2.2:5195`): start screen, company check, http
  warning, sign-in, the session key in the Keystore (refresh after a stale token works), a company page can't
  change the company, download → share sheet, back button (back, then close on Home), reopen keeps company and
  session, lock on (PIN) → lock screen → unlock, Change company wipes everything, offline screen → Try again,
  `hrms://open/leaves` (and `hrms://open//other.site` ignored). Fixed while testing: minSdk 26, the dark status
  bar strip, the offline screen's own files, the old page now stopped after a company change.
- Debug APK: `mobile/dist/hr-manager-1.0.0-debug.apk`. "Scan the code" was not tried (no camera on the emulator).
- Not in E2a: pull to refresh; the offline punch inside the shell's own offline screen (once the company's site
  has loaded, the web app's offline punch queue works as before); the native camera for scans (the web picker is
  used; it opens the phone camera).

## 35. greytHR gaps: reports, security certification, GPS (plan for approval, 2026-12-05)

**Why:** greytHR's site checked in Chrome (2026-12-05; pricing lists 29 feature groups): 23 full here, 3 half
(reports depth, certification, GPS when the app is closed), 2 missing (Unite marketplace, Payroll Pro). The user:
pause the mobile app work (store, iPhone, push), and complete reports, security certification and GPS.
**Decisions (2026-12-05):** GPS = both (web improvements + only background GPS in the existing Android app);
certificate in Dataviv's name (product + cloud hosting), like greytHR.

**A. Reports, analytics, QueryBuilder** (greytHR: 100+ MIS reports, payroll statement builder, QueryBuilder,
reconciliation reports, dashboards)
- **Report library:** 100+ ready reports by area (people, attendance, leave, payroll, statutory, expenses,
  assets, hiring, exit, performance, learning, helpdesk, field, gate), with search and favourites. Each is a report
  builder template (follows HR scope and field masking; can be copied, changed, shared, scheduled); the existing
  statutory files (ECR, ESI, PT, 24Q / Form 138, registers) are listed in the same library.
- **More datasets** (8 today → about 20): shifts and overtime, timesheets, field visits and km, hiring pipeline,
  exits and F&F, learning, assets, gate, loans and advances, salary components per month, statutory per person
  per month (PF / ESI / PT / LWF / TDS), expense lines, onboarding tasks, document expiry.
- **QueryBuilder:** join datasets on the person (e.g. attendance days + paid days), calculated columns (safe
  formulas: + − × ÷, round, if, days between), pivot (rows × columns) with totals. Still compiled safely, no SQL
  typed by users.
- **Payroll statement builder:** people × chosen components × months, totals, Excel.
- **Reconciliation:** month-on-month salary change with the reason, attendance vs paid days, bank file vs net pay,
  PF / ESI wages vs gross, headcount vs payslips, pending F&F.
- **Dashboards:** a chart (bar / line / pie / number) on any saved report; pin to the HR or manager dashboard.
- **Delivery:** the existing e-mail schedule, plus the file on WhatsApp; Excel / CSV / PDF. 10 languages.

**B. Security certification (Dataviv: ISO 27001 + SOC 2 Type 2)**
- **Controls dashboard** (`/compliance`, Group HR / security owner): about 30 live checks, green / red with the
  evidence: 2-step on every admin, access review this quarter, backups and the restore check, dormant admin
  accounts, leavers' access off within a day, policy sign-off %, training %, open incidents, vendor reviews due,
  HTTPS on, unsafe settings off.
- **Daily evidence record:** a snapshot of the checks every day, hash-chained (tamper evident), kept 13 months:
  the record a SOC 2 Type 2 observation period needs.
- **Policy sign-off:** people with HRMS access e-sign the policies, again each year.
- **Security awareness course** in Learning (10 languages) with completion records.
- **Registers in the app:** vendors (DPA, risk, review date), risks, incidents (exists), corrective actions,
  internal audit and management review records.
- **Product security scans:** dependency audit (pip-audit, npm audit), code scan (bandit), image scan (Trivy),
  secret scan (gitleaks), SBOM, and an OWASP ZAP baseline scan of 5195; findings fixed. Each tool is a download:
  asked first.
- **`docs/compliance/DATAVIV_CERTIFICATION_PLAN.md`:** scope (product development + cloud hosting), the steps,
  who audits (an accredited ISO certification body; a CPA firm for SOC 2), timeline (ISO 3–6 months; SOC 2 Type 1,
  then Type 2 after a 3–12 month window), cost ranges to confirm with firms, and what Dataviv itself must do.

**C. GPS live tracking**
- **Web:** team live map (everyone on duty on one map, refresh 30 s, colour by last seen); alerts: arrived / left a
  customer place, out of the allowed area on duty, no location for N minutes on duty (GPS off / no signal), stopped
  for long; route replay with a time slider; keep the screen awake while tracking (Wake Lock); km per day report.
- **Android (only background GPS = E2c):** a foreground service with the "Location on while you are on duty"
  notice, only between punch-in and punch-out; a point every 2–5 min or 100 m; kept offline and sent in batches;
  the mock-location flag; consent v2 in 10 languages. No store, no iPhone, no push (paused).
- One migration (alerts, point source / mock, consent v2).

**Order:** A → C → B (B's scans and the 13-month record start early). Unit + smoke tests; 5195 only; 5185 when
the user says.

### 35 A: reports, analytics and QueryBuilder, as built (2026-12-05, on 5195; 5185 when the user says)

**QueryBuilder engine** (`services/report_engine.py`): this runs after the SQL, and the server checks every part on save and on run. A definition can now have:
- `calc`: formula columns, up to 10. The formula is parsed safely; nothing reaches SQL.
- `combine`: a second dataset joined on the groups. The join can keep all rows of the first part, only matches, or both. The second dataset's columns are named `r__<key>`.
- `pivot`: one group's values become columns, with row totals.
- `totals`: a totals row. Formulas are worked out again on it.
- `chart`: bar, line, pie or one number.

PDF export is added next to Excel and CSV, and works for schedules too. Masking applies to formula results as well.

**Datasets:** there were 8, now there are 28 (`services/report_datasets.py`). The new ones:
- overtime, timesheet sign-off, attendance corrections
- field visits
- hiring, candidates, requisitions
- exits with F&F, learning
- gate, visitors, material passes
- loans, salary advances
- salary lines (every payslip line, JSON lines expanded), statutory (PF/ESI/PT/LWF/TDS, UAN/IP/PAN masked)
- onboarding tasks, the documents vault, shifts
- people dates (birthdays, anniversaries)

**Library:** 215 entries (`services/report_library.py`, `report_home.py`).
- 7 old templates and 177 new ready-made definitions in 17 categories.
- 31 links to existing report pages (ECR, ESIC, Form 16, registers, WPS and others).
- 7 built-in pay checks (`services/report_reconcile.py`):
  - salary change from last month, with the reason for each change
  - attendance against paid days (the same rules as payroll)
  - bank payments against net pay
  - PF/ESI wages check
  - headcount against payslips
  - F&F pending
  - payroll statement: people × pay lines (structure lines too) × up to 12 months, as columns or one row per month, with totals
- Search, category chips and per-person favourites.

**Dashboard pins:** up to 8 saved reports on HR's and managers' dashboards. Each one runs as the viewer and shows its chart or first rows.

**Schedules:** a schedule can also tell people in the app and by push. It runs as each person, so they get only their own rows and masking. Those people must be ones the report is shared with. They download the file from the notification link.

**Database:** migration `e7a3c9d1f5b2` adds `report_favourites`, `report_pins` and `saved_reports.recipient_ids`.

**API:**
- `GET /report-builder/library`
- `POST`/`DELETE /report-builder/favourites/{key}`
- `POST`/`DELETE /report-builder/reports/{id}/pin`
- `GET /report-builder/pins`
- `/report-builder/builtin/{key}/preview | run | components`

**Screens:**
- The report builder home is now the library.
- The editor has three new steps: 6 formulas, 7 a second dataset (with its own filters), 8 layout and chart. It also has a PDF button and a pin button.
- New page `/report-builder/check/:key` for the pay checks.
- "My pinned reports" on the HR and manager dashboards.
- Charts use the validated categorical colour order.
- The report screens are English, like the other HR screens.

**Tests:**
- Unit: report_engine 22, report_reconcile 9, report_home 4, report_datasets 50, report_builder 35.
- On 5195 Postgres, every library definition and every pay check ran: 185, none failed. Attendance-vs-paid and PF/ESI found 0 false differences on the test company.
- Playwright: report_library_35a (2) and report_builder (3) pass.

**Not possible from the data:**
- Project/task timesheets: there is no time-entry model.
- Km per day: it is worked out from the GPS trail and not stored. It comes with 35 C.
- An early-leavers report: there is no such field.

### 35 C: GPS live tracking, detailed plan (for approval, 2026-12-05)

**What exists (34 I1):**
- Field staff are turned on by HR, and each person gives consent (v1).
- The trail is recorded only while the web app is open and the person is on duty (punch-in to punch-out). Points with bad accuracy or an impossible speed are dropped.
- Visits at places, each with a photo.
- Screens: a day map per person, a "last seen" list, and a visits report.
- Mileage is offered in Expenses.
- Points are purged after 90 days.

**What is missing:**
- Tracking when the app is closed.
- A live map.
- Alerts.
- Route replay.
- Keeping the screen awake.
- Stored km per day.

**C1. Live map (web, `/field/team?tab=live`)**
- Everyone on duty on one map, refreshed every 30 s.
- Each person's marker shows their initials and a label:
  - "now" (≤ 10 min)
  - "10–30 min ago"
  - "no location > 30 min"
  - "off duty"

  Colour is never the only signal.
- A side list with search, the open visit, km today and the latest alert. Clicking a person opens their route.
- One batched query for the whole team. Today's "last seen" makes about 4 queries per person.

**C2. Alerts** (new table `field_alerts`, kept with the points' retention)

| Alert | When |
|---|---|
| Arrived at a place | The trail enters a saved place's radius, with 2 points inside. Not raised if a visit was started there. |
| Left a place | The trail leaves the radius, or the visit ends. |
| Out of the work area | On duty and outside the person's work area. HR draws a circle per person or per team. Empty means no check. |
| No location | On duty and no point for N minutes (default 20). Causes: GPS off, no signal, or the phone off. |
| Stopped long | Within 150 m for over N minutes (default 45), and not at a saved place. |
| Fake location | The Android app reports a mock-location point. The point is kept and flagged. |
| Tracking stopped | The person pressed Stop on the phone notice while on duty. |

- The thresholds are in Field settings.
- The same alert is raised once per stretch, not every point.
- Each alert goes to the person's manager / field lead in the app, plus push if they turned it on (34 E1).
- An "Alerts" tab lists the alerts with an "OK, seen" button.
- A job every 5 min checks "no location". The other alerts are raised when points arrive.

**C3. Route replay** (the Day tab)
- A time slider and a play button (1×, 10×, 60×) that move a marker along the day's route.
- Stops (≥ 10 min) and visits are marked on the route.
- The km run to the slider's time is shown.

**C4. Screen awake (web)**
- On `/field`, while on duty, a "Keep the screen on" switch that uses the browser's Wake Lock.
- It switches back on when the page is shown again.
- A browser without Wake Lock says so.

**C5. Km per day** (new table `field_days`)
- One row per person per day: km, points, first and last point, minutes with no location, visits, alerts.
- Written at punch-out and by a nightly job.
- Uses for this row:
  - a "Field days" dataset in the report builder (35 A), with library entries "Km per day" and "No-location time"
  - the Excel export
  - the mileage claim

**C6. Android: background GPS only (E2c)**
- **A native foreground service written in Java in our own code.** It uses Android's built-in LocationManager: no new library, no Google Play services, nothing downloaded beyond the existing SDK.
- **When it runs:**
  - Only for field staff with consent v2, between punch-in and punch-out.
  - The web app inside the shell starts it through the `HRShell` bridge when the person is on duty.
  - It stops at punch-out, when consent is withdrawn, on sign-out or change of company, or after 16 h.
  - The server's answer to each batch also says when duty has ended.
- **What the person sees:** a notice that can't be dismissed: "Location on while you are on duty", with a Stop button.
- **Permissions:**
  - "While using the app" location, `FOREGROUND_SERVICE_LOCATION` and notifications.
  - **Not "Allow all the time"**: the service starts while the app is open and keeps running when it is closed.
- **How points are taken and sent:**
  - A point every 3 min (2–5 from settings) or every 100 m.
  - Points are kept on the phone when offline (up to 48 h, the server's rule) and sent in batches every 5 min.
  - Each point carries its mock-location flag.
- **Sign-in key:** a narrow tracking key, not the sign-in token.
  - `POST /field/tracking/start` issues it.
  - It is valid only for sending that person's points, until punch-out or 16 h.
  - The server stores only its hash. It is revoked on stop, withdraw or sign-out.
- **Consent v2** text in 10 languages, mentioning that tracking continues while the app is closed during duty. Everyone agrees again.
- **Battery:** a note with a link to battery settings, because some phones (Xiaomi, Oppo, Vivo) stop background apps.
- **Not included:** restart after a reboot (the person opens the app again), store, iPhone, new push work.

**Migration (one):**
- `location_points.mock`, `location_points.provider` (gps / network / web)
- `field_zones` (the work-area circles) and `field_staff.zone_id`
- `field_alerts`
- `field_days`
- `field_staff.track_key_hash` and `track_key_until`

**Tests:**
- Unit: alert rules (enter/leave/stop/out of area/no location/mock, one per stretch), tracking key scope and expiry, field_days km, consent v2.
- Playwright smoke: live map, alerts tab, replay slider, the wake-lock switch.
- Emulator (hrms35): punch in, close the app, feed a route with `adb emu geo fix`, see the points and alerts on the live map; punch out and the service stops; a mock location raises the alert.
- 5195 only. 5185 when the user says.

### 35 C: GPS live tracking, as built (2026-12-05, on 5195; 5185 when the user says)

**Backend** (migration `f3b9d5a7c1e4`):
- `services/field_live.py`:
  - alerts (arrived, left, out of area, no location, long stop, fake location, stopped), one per stretch
  - the tracking key (hash only, 16 h, points only)
  - the live map
  - work areas
  - replay stops
  - `field_days`
- Managers are notified only for the exceptions. Arrived and left are listed on the Alerts tab, not notified.
- A job every 5 min checks "no location" (from the last point or the punch-in) and refreshes today's km. The nightly job settles the last 2 days.
- `/field/live` is audit-logged when it is opened. The page's own 30 s refresh (`refresh=1`) is not logged again.
- Report builder: the "Field days (km)" and "Field alerts" datasets.
- Library entries:
  - Km per day
  - Km by person this month
  - No-location time on duty
  - Field alerts by kind
  - Live map link

**Web:**
- `/field/team` tabs:
  - **Live** (the default): coloured markers, also labelled with the state, a count per state, search and the side list.
  - **Alerts**: filters and "OK, seen".
  - **Last seen.**
  - **Day map** with replay:
    - a time slider
    - 1× / 10× / 60× (minutes of the day per second)
    - km so far
    - stops of 10 min or more
    - the day's alerts
  - **Visits.**
  - **Places.**
  - **Work areas** (HR): circles from 100 m to 200 km, given per person on the Field staff tab.
  - **Field staff.**
  - **Settings:** no-location minutes and long-stop minutes.
- `/field`:
  - consent v2 in 10 languages (everyone agrees again)
  - a "Keep the screen on" switch (Wake Lock); a browser without it says so
  - in the Android app: the background status, the denied message and the battery-settings link

**Android** (`TrackingService`, `TrackStore`, `HRShell` bridge):
- A foreground location service with LocationManager. No new library.
- The key is kept with Android Keystore AES-GCM. Points are queued offline.
- **Sending:**
  - The first point of a run is sent at once.
  - After that, a batch goes every 5 min or every 20 points.
  - Points are taken every 3 min or after a 100 m move, with fixes at most every 30 s.
- **Stopping:**
  - It stops when the server says the person is off duty.
  - Stop on the notice raises "Tracking stopped".
  - Change of company also stops it.

**Tests (2026-12-05):**
- **Unit:** 1719 passed; the field and report tests 80 passed.
- **i18n check:** complete.
- **Playwright on 5195:**
  - `field_live_35c.spec.js` (new): the live map, alerts with "OK, seen", replay, work areas, settings, the background key, and the wake-lock switch.
  - `field.spec.js`, `report_builder.spec.js` and `report_library_35a.spec.js` also pass: 12 passed.
- **Emulator hrms35:**
  - After punch-in, the app was closed (Home, then removed from recents). The route was fed with `adb emu geo fix`. The points arrived with source=background and raised "Out of the work area".
  - A test-provider fix came in with mock=true and raised "Fake location".
  - After punch-out, the next batch got "off duty", and the service stopped and cleared its key.
- **Found and fixed during the emulator check:**
  - Android was asked for fixes only every 3 min, so the 100 m rule never fired. Fixes now come at most every 30 s.
  - The first point waited for the 5-minute batch. It is now sent at once.

### 35 B: security certification (Dataviv: ISO 27001 + SOC 2 Type 2), detailed plan (for approval, 2026-12-05)

**Honest frame:**
- The software cannot give a certificate.
  - ISO 27001 comes from an accredited certification body.
  - The SOC 2 Type 2 report comes from a licensed CPA firm, after an observation period of 3–12 months.
- B gives Dataviv four things:
  - (1) the controls running in the product, with evidence every day
  - (2) registers for the ISMS records
  - (3) product security scans, with the findings fixed
  - (4) the document set and a step-by-step plan for Dataviv as the organisation being audited
- Scope of the certificate: HRMS product development, release and Dataviv-run cloud hosting.

**Already there (reuse, don't rebuild):**
- The 12 policies, the SoA (93 controls), the SOC 2 matrix (38 criteria), the risk register and the asset inventory in `docs/compliance/`. These were written for the customer company.
- The access review (quarterly, signed).
- The evidence pack ZIP with its SHA-256 manifest.
- The auditor HR role (read only).
- Two-step sign-in, sessions and sign-in history.
- Watched backups with the restore check.
- File and column encryption.
- The breach log, retention and legal holds.
- HR Policies with "I accept" (`policy_acks`), Learning (courses, quiz, rules, completions) and e-sign (28 R).

**B1. Security controls dashboard** (`/security/controls`)
- Who sees it:
  - Group HR and the system root
  - the auditor role, read only
- About 30 live checks. Each one shows:
  - the result (pass / fail / warn / "confirm by hand")
  - the evidence
  - an owner
  - how to fix it
  - its ISO 27001 Annex A and SOC 2 IDs
- **Access:**
  - Two-step on every HR / admin / system-root account.
  - No dormant admin: no sign-in in 90 days.
  - Leavers' access off within 1 day of the exit date.
  - An access review signed this quarter.
  - The number of system-root accounts.
  - API keys younger than a year.
  - SSO requires MFA (confirmed by hand).
- **Sign-in:**
  - The password policy is at least the minimum.
  - Lockout is on.
  - Sessions last 30 min or less.
  - The production grace period is over.
- **Logging:**
  - The audit-log chain is intact (B2).
  - The scheduler heartbeat.
  - Alerts are on.
  - The error rate in the last 24 h.
- **Data:**
  - The encryption key is set and files are encrypted.
  - The last good backup is under 26 h old.
  - A restore check ran in the last 35 days.
  - An off-site copy exists (confirmed by hand).
  - Retention runs are on time.
- **Configuration:**
  - HTTPS / TLS mode.
  - No unsafe settings (debug, wildcard CORS, default secrets).
  - `ICLOCK_ALLOW` and `SYSTEM_ALLOW_IPS` are set.
  - CSP is enforced (B7).
- **People:**
  - Policy sign-off of the current versions is at least 95%.
  - Security training is done within 12 months.
  - An NDA is signed and a background check is recorded for people with HR/IT access.
- **Registers:**
  - Incidents past their deadline.
  - Vendors past their review date.
  - High risks not treated.
  - Corrective actions overdue.
  - An internal audit and a management review in the last 12 months.
- **Product:**
  - The age of the last scan, and its open high findings (B6).

**B2. Daily evidence record** (tamper evident)
- **Snapshots:**
  - A nightly snapshot of every check goes into `control_snapshots`: the date, the results, `prev_hash` and `hash` (SHA-256 chain).
  - Snapshots are kept 13 months. When the oldest ones are deleted, the chain anchor is kept.
- **Audit-log digest:**
  - Each day, a hash is made over that day's `audit_logs` rows together with the previous day's digest (`audit_digests`).
  - A changed or deleted old row then breaks the chain.
  - This closes the known limit "the audit log is not tamper evident" with no change to the hot write path.
- **Checking the chain:**
  - A "Verify" button.
  - The chains are also verified every night: a break raises an alert and turns the check red.
- **Evidence pack:** the snapshots, the digests and the verify result are added to the pack. This is the record a SOC 2 Type 2 observation period needs.

**B3. Policy sign-off, every year**
- HR Policies gain:
  - a category "Information security"
  - who must sign: everyone, or people with HR/admin access
  - "sign again every 12 months"
- The 12 policy documents are loaded as policies (English; the person signs the English text).
- Reminders through the inbox, and the sign-off % per policy.
- NDA / confidentiality goes through the existing e-sign, with a template.

**B4. Security awareness course**
- Seeded in Learning, in 10 languages:
  - six short parts: passwords and 2-step, phishing, handling personal data, reporting an incident, clean desk / devices, using AI tools safely
  - a 10-question quiz, pass at 80%
- A yearly assignment rule for everyone with HR/admin access (all staff if HR chooses).
- Completion records feed B1. The translations are to be checked by native speakers.

**B5. Registers** (`/security/registers`, Group HR + system root; auditor read only)
- **Vendors:**
  - the service and the data shared
  - the DPA, as a date and a file
  - the vendor's own certificate and its expiry
  - risk and owner
  - review due, with a reminder
- **Risks:**
  - imported from `RISK_REGISTER.csv`
  - likelihood × impact
  - the treatment and the owner
  - residual risk accepted by whom and when
  - the review date
- **Corrective actions:**
  - the source: audit, incident, review or scan
  - owner, due date, status and closing evidence
- **Internal audits and management reviews:** the date, scope, who, findings (which become actions) and the file.
- **Incidents:** the existing breach log gains a kind (security / privacy / both), so it is one list.

**B6. Product security scans** (each tool is a download: it needs the user's OK first)
- The tools:

  | Tool | What it checks |
  |---|---|
  | `pip-audit` | Python dependencies |
  | `npm audit` | Front-end dependencies (no download, but it sends the dependency list to the npm registry) |
  | `bandit` | Python code |
  | Trivy | Images |
  | gitleaks | Secrets |
  | syft | SBOM |
  | OWASP ZAP baseline | A passive scan of 5195 only |

- Findings are fixed, or written down with a reason.
- Reports go in `docs/compliance/scans/<date>/`.
- `scripts/security_scan.sh` repeats the run for each release.
- B1 shows the last scan date and the open highs.

**B7. Hardening** (from GAP_LIST's known limits)
- CSP moves from report-only to enforced, after the reports on 5195 are checked.
- Every export by full HR is written to the audit log.
- Optional: ClamAV scanning of uploads. This is a download, so it needs an OK.

**B8. Documents for Dataviv as the organisation**
- **`docs/compliance/dataviv/`:**
  - the scope statement, the 12 policies, the SoA, the risk register and the SOC 2 matrix
  - all rewritten for Dataviv: development, release, hosting
- **`docs/compliance/DATAVIV_CERTIFICATION_PLAN.md`:**
  - the steps, and who does each one
  - the timeline: ISO 3–6 months, with Stage 1 and Stage 2. SOC 2: Type 1, then Type 2 after a 3–12 month window.
  - rough cost ranges, to confirm with 2–3 quotes
  - how to choose the certification body and the CPA firm
- **What Dataviv must do itself:**
  - management sign-off and a named security owner
  - background checks and NDAs
  - staff laptop management (MDM)
  - a hosting provider that is certified itself
  - a yearly external penetration test
  - an independent internal audit
  - choosing and paying the auditors
- **Gap found:**
  - The code is not in version control (`git`).
  - SOC 2 change management needs every change tracked and reviewed before release.
  - Recommendation: a local `git init` with a simple review rule. A remote only with the user's OK.

**Migration (one):**
- `control_snapshots`
- `audit_digests`
- `sec_vendors`, `sec_risks`, `sec_actions`, `sec_reviews`
- `hr_policies`: category, audience, `resign_months`
- `data_breaches.kind`

**Tests:**
- Unit:
  - each check (pass / fail)
  - the snapshot and digest chain: a tampered row is detected
  - the registers' rules
  - signing policies again yearly
  - the course rule
- Playwright smoke: the dashboard, the registers, the policy sign-off, the course.
- 5195 only. 5185 when the user says.

**Order:** B2 first (the 13-month record should start early), then B1, B5, B3, B4, B7, B8. B6 runs when the tools are allowed.

### 35 B: security certification, as built (2026-12-05, on 5195; 5185 when the user says)

**What was built.**

- **B2: the tamper-evident record.**
  - Every night (00:20 UTC, job `security_controls`), `services/controls.py` does three things:
    - It seals each finished day of the audit log as one SHA-256 hash. The hash covers that day's rows in id order and is chained to the day before (`audit_digests`).
    - It records a snapshot of every check (`control_snapshots`). Snapshots are chained, kept for 400 days, and keep their anchor after the trim.
    - It verifies both chains.
  - A broken chain sends the monitoring alert "Security record changed".
  - Days that retention has already trimmed are skipped when verifying.
  - The audit write path is unchanged.
- **B1: `/security/controls`.**
  - About 40 live checks, grouped by area: access, sign-in, logging, data, configuration, people, registers and product. Each is mapped to ISO 27001 Annex A and SOC 2 criteria.
  - The page shows counts, the state of both chains, the checks with their links, 90 days of history (stacked bars) and a daily record CSV. "Record now" makes a snapshot on demand.
  - Five checks are confirmed by hand ("attest" with a note): off-site backup, SSO MFA, HTTPS/firewall, people checks and server patching. Each confirmation is valid for 92 or 366 days.
- **B5: `/security/registers`.**
  - Four registers:
    - **Vendors:** DPA, certificates, review due and an encrypted file.
    - **Risks:** before and after scores, accepted by whom and when, and a CSV import in the RISK_REGISTER layout.
    - **Actions:** closing one needs evidence.
    - **Audits and reviews:** internal audit, management review, pen test, scan and exercise, with a file.
  - Group HR edits; the auditor HR role reads; every change is audit-logged.
- **B3: policy sign-off.**
  - Policies get the category "Information security", an "accept again every N months" setting (`resign_months`) and the audience "Only people with HR access" (`access_only`).
  - An expired acceptance asks again and sends a daily notice. Staff don't see HR-only policies in the list.
- **B4: the course.** A starter pack, added with one button, contains:
  - The 12 policies as drafts. Edit their `<placeholders>` before publishing.
  - The "Information security awareness" course: 6 parts and 10 questions in 10 languages, pass mark 80%, valid for 12 months, with a yearly rule for "People with HR access", a new Learning rule.
  - The starter risk register.
- **Incidents** now have a kind: personal data breach, security incident, or both.
- **The evidence pack** now adds `controls_daily.csv`, `audit_digests.csv`, `controls_now.json` and `register_*.csv`.
- **B7:**
  - The full CSP is enforced; `CSP_MODE=report` switches back to report-only. It now allows YouTube-nocookie frames and the face stream on `ws(s)://$http_host`.
  - COOP and CORP are set to `same-origin`.
  - Every file HR downloads is logged as `hr_export`; an auditor's download is still logged as `auditor_export`.
  - ClamAV was **not** added (not approved).
- **B6: scans.**
  - `scripts/security_scan.sh` runs pip-audit, bandit, npm audit, Trivy, gitleaks, syft and the ZAP baseline. ZAP runs against 5195 only.
  - The results are in `docs/compliance/scans/2026-12-05/` (SUMMARY.md).
  - Fixed the same day:
    - The nginx base is now on Alpine 3.24 with `apk upgrade`, and the build stage uses node 22.
    - The backend is rebuilt with `--pull`, and setuptools is removed.
    - xhtml2pdf is 0.2.29.
    - Word resumes are parsed with defusedxml, with a size cap.
    - `npm audit fix` was applied.
    - `reports/` is kept out of the image.
    - pytest moved to the controlplane dev requirements.
  - Still open (recorded as actions on 5195): the SECRET_KEY written in `docker-compose.5185.yml`, Capacitor 8.6.3, PyJWT, non-root containers, react-router 7, vite 6, and the 5185 port bindings.
- **B8: Dataviv's own kit.**
  - It is in `docs/compliance/dataviv/`: scope with a shared-responsibility table, 11 policies, the SoA of 93 controls, 23 risks and the SOC 2 matrix.
  - The plan is in `docs/compliance/DATAVIV_CERTIFICATION_PLAN.md`: steps, timeline, rough costs (get quotes), and what Dataviv must do itself.
  - The certificate comes only from an accredited body, and the SOC 2 report only from a CPA firm.
- **Git:** initialised with a full `.gitignore`. Nothing has been committed.

**Migration:** `a6c2e8f4b1d3`, which adds 7 tables, `hr_policies.resign_months` and `data_breaches.kind`.

**Tests.**

- **Unit tests:**
  - `test_security_controls.py` has 13 tests: checks, digest tamper (changed and deleted rows), the snapshot chain (counts too), the nightly alert, attest, risk fail and accept, registers, CSV import, policy re-sign, the starter pack and the evidence pack.
  - `test_field_security.py` adds `hr_export`.
  - Full unit suite: 1732 passed.
- **Playwright smoke** `security_controls_35b.spec.js`: 3 tests, with a CSP-violation watch on 9 pages.
- **Regression under the enforced CSP:** field, field_live_35c, kiosk, learning, live_punches, punch, privacy, report_builder and vault all pass.

**Follow-up (2026-12-07).** If the machine is off at 00:20 UTC, APScheduler drops that run. Fixed:

- The nightly job now has a 6-hour grace window.
- A catch-up runs once, 2 minutes after start, if today's snapshot is missing.
- Audit digests backfill the missed days. A missed day snapshot stays missing, so the history stays honest.

On 5195. On 5185 when the user says.

**Scan actions closed (2026-12-07; the user: "Security scan mein mile kaam ko pura karo and Cloudflare ka bhi fix karo").**
Details: `docs/compliance/scans/2026-12-07/SUMMARY.md`.

- **Done:**
  - PyJWT in place of python-jose.
  - Non-root containers: backend uid 10001, frontend as nginx.
  - react-router-dom 7 and vite 6.
  - Capacitor 8.6.3 with the tar override.
  - Release APKs without cleartext.
  - 5185 SECRET_KEY read from `.env` as `SECRET_KEY_5185`.
  - 5185 API and face ports on 127.0.0.1.
- **Cloudflare:** a `CLOUDFLARE_ANALYTICS` switch in the frontend CSP lets the Cloudflare beacon run. It is on in
  `docker-compose.5185.yml` and off by default.
- **First authenticated ZAP API scan** (`scripts/api_scan.sh`, 5195 only). Fixed from it:
  - Input the database refuses is now a 4xx, not a 500 (NUL, unknown reference, duplicate).
  - A full DB pool returns 503.
  - Assistant runs are capped: 2 per person and `AI_MAX_RUNS` (8) per worker. Too many open AI streams used to
    exhaust the DB pool.
- **Found while testing:**
  - pyHanko was missing from the images, so PDF seals and seal checks failed. It had come with the older
    xhtml2pdf. It is now pinned. This also affects 5185.
  - The react-router 7 sign-in `?next=` redirect is fixed.
  - The report builder badge contrast is fixed.
- **Where it is:** on 5195 and 5185 (2026-12-07 16:20, the user: "5185 update karo"; backup
  `hrms-20261207-161915`; file volumes chowned to 10001; migration head `b8d4f0a2c6e1`, so 28 K is on 5185 too).
- **Tests:** unit 1766 passed; the full Playwright suite on the new images (4 failures, all fixed); 26 smoke after the scan.

## 36. Contract labour (CLRA / OSH Code), plan (for approval, 2026-12-07)

**Why:** the clients are factories, and many of their workers come through contractors. The principal employer
(our client) is responsible when a contractor does not pay wages, PF or ESI.

**The law today (confirm each point with an advisor):**
- From 21 Nov 2025 the OSH Code replaces the CLRA Act 1970.
- The OSH (Central) Rules 2026 were notified on 8 May 2026 (G.S.R. 345(E)). They cover only the central sphere:
  mines, major ports and central PSUs.
- Most private factories follow their **State's** OSH rules. Some states notified theirs in mid-2026; until a
  state has its rules, its old CLRA forms are still used in practice.
- The threshold rose from 20 to 50 contract workers (on any day in the last 12 months). A contractor licence is
  needed from 50.
- Registration is on the Shram Suvidha portal. Existing registrations must be updated by about 7–9 Nov 2026.
- Contract labour is barred from core activities, except in listed cases.
- Contract workers doing the same or similar work as regular staff get parity of hours and conditions.
- So the app must not hard-code one set of forms. It keeps the data once and prints it in the format of each site's
  law: "OSH Code (state)" or "CLRA 1971 (state)".

**What exists already:**
- Agencies: name, GSTIN, licence number and expiry, service charge.
- Contract workers: employees with `agency_id`. Attendance and face punch work as for anyone.
- The contractor statement (pay by attendance) and the agency summary in Excel.
- Contractor PF and ESI challans each month: upload, and what is missing.
- Contractor bills with TDS (28 H). Minimum wages by state.
- Gate passes (§33).

### A. Contractors, licences and work orders
- **Agency gets:**
  - its licence: number, valid from and to, the most workers allowed, the nature of work and the state;
  - the principal employer's registration number for each site;
  - its PF and ESI codes;
  - a security deposit note.
- **Work orders:** an agency × a site. Each has a start and end, the nature of work, a headcount cap, and a
  core / non-core flag (core needs a reason from the listed cases).
- **Watch, shown in the Inbox and on the compliance calendar:**
  - a licence ending in 60, 30 or 7 days;
  - more workers on a day than the licence or the work order allows;
  - a worker who punches in after the work order has ended;
  - the 50-worker threshold crossed on any day in the last 12 months ("a licence / registration is now needed");
  - a core-activity work order without a reason.

### B. Contract workers
- **Fields** the register needs: father's or spouse's name, date of birth, permanent address, ID (Aadhaar stored
  as the last 4 digits only), UAN and ESIC numbers, date joined at the site, and nature of work.
  Bulk import from the contractor's sheet.
- **Employment card**, in the site's format, as a PDF with QR, in Hindi or English. The worker sees it in the app.
- **Service certificate** when the worker leaves (exit or end of the work order).
- **Parity check:** a contract worker's hours and pay are compared with regular staff in the same designation at
  the same site. A gap is flagged for HR, not changed.

### C. Wages: the principal employer's check
- **Each month, for each contractor:** the wage sheet is computed from our attendance (the contractor statement),
  or uploaded by the contractor. It is then checked against:
  - the minimum wage for the state, skill and zone;
  - overtime at double rate;
  - deductions within the limits;
  - pay on time (the 7th / 10th).
- **PF and ESI by worker:** the contractor uploads the ECR file and the ESI list. We match them by UAN and ESIC
  number with the workers who punched that month. Missing workers and short wages are listed.
- **Paid proof:** the bank file or signed wage register. HR's named representative certifies "wages paid"
  (in the app, signed and time-stamped).
- **The bill:** the contractor's bill (28 H) shows a red "compliance" line when the month's challans, ECR or
  wage check are missing. Whether it only warns or also blocks payment is decision 3.

### D. Registers and returns
- **Per site and month, as Excel and PDF:**
  - register of contractors;
  - register of contract workers;
  - muster roll;
  - wage register (or wages-cum-muster roll);
  - deductions, fines, advances and overtime registers;
  - wage slips.
- **Returns:** the contractor's half-yearly return and the principal employer's annual return, prefilled.
- **Format packs:**
  - "OSH Code: <state>" and "CLRA 1971: <state>", chosen per site; the columns live in data.
  - The first packs are Central OSH 2026, CLRA 1971 central, and the states the clients use (Maharashtra,
    Gujarat, Haryana, Tamil Nadu, Karnataka to start; HR says which).
  - Each pack is marked "confirm with an advisor" until someone checks it against the Gazette.

### E. Contractor's own login (link + code, like outside e-signers)
- **The contractor can:**
  - see their workers and work orders;
  - upload challans, the ECR, the wage sheet and the paid proof;
  - add new workers (HR approves them);
  - download their registers.
- **The contractor cannot** see anyone else's data or pay.

### F. Site duties
- **Gate:** a contract worker cannot get a gate pass or punch in when their contractor's licence or work order
  has lapsed. HR can make a one-day exception, which is logged.
- **Safety induction** before the first day (a short course in Learning, in the worker's language).
- **Facilities checklist per site:** drinking water, rest room, canteen above the threshold, first aid and
  latrines, with a photo. It is reviewed every year and listed in the evidence pack.

### Not in this plan
- Filing on the Shram Suvidha portal (no public API): the app prepares the data and the files only.
- Gulf manpower-supply rules (UAE MOHRE, Saudi): the contractor records and checks A–C work there too, but no
  Indian forms. A Gulf pack can follow later.

### Decisions (my default first)
1. **Law format:** per site, the state's OSH pack where its rules are notified, CLRA 1971 otherwise / OSH only.
2. **Contractor login (E):** in this plan / later.
3. **The bill when compliance is missing:** warn only, with the HR Head's override logged / block payment.
4. **Aadhaar:** last 4 digits only / the full number, encrypted.
5. **Order:** A+B → C+D → E+F, each with unit + smoke tests on 5195; 5185 when the user says.

**Data:** one migration per batch: agency licence fields, work orders, contract worker fields, wage checks,
paid-proof certificates, format packs, contractor link sessions, and the facilities checklist.

**Size:** A+B medium, C+D large (the format packs are the bulk), E+F medium.

### 36 A+B: contractors, work orders and contract workers, as built (2026-12-07, on 5195 and 5185)

Decisions taken: the defaults (rules per site, contractor login later in E, warn only, Aadhaar last 4, order A+B → C+D → E+F).

**Data** (migration `c2e8a4f6b0d1`):
- Agencies: licence from, most workers, state, nature of work, contractor PF and ESIC codes, deposit note
  (licence no. and expiry were there).
- Sites: principal employer registration no. and the rules they follow (`osh`, the state's OSH Code rules, or `clra`, the 1971 forms).
- New tables: `contract_work_orders` (contractor, site, number, nature of work, period, most workers, core activity
  with the reason), `contract_workers` (register fields per person: relative, Aadhaar last 4, permanent address,
  joined/left the site, nature of work, card and certificate numbers) and `contract_alerts`.

**HR page** `/contract-labour` (area "compliance", HR only), five tabs:
- Contractors & sites: licence state (valid / ending / lapsed / none), workers against the licence cap, today's count,
  the most on any day in 12 months, and "licence needed" / "registration needed" at 50 or more.
- Work orders: add and edit; running / not started / ended / closed; today's count against the cap.
- Workers: the register with what is missing, the edit form, the Excel template and import (row errors shown,
  good rows saved), the employment card PDF and, once the person has left, the service certificate PDF (English or Hindi).
- Parity: contract workers paid less per day than the lowest regular person in the same job at the same site, or
  working an hour or more longer a day (last 30 days). Nothing is changed.
- Alerts: checked every morning at 07:10 IST and on "Check now"; licence ending (60/30/7 days), licence lapsed,
  over the licence, over the work order, after the work order, the 50 threshold (contractor or site), no work order.
  Licence and threshold alerts clear themselves; the three day-events stay until HR marks them seen. They also
  reach the HR inbox, and the statutory calendar shows licences that expire in the month.

**Worker:** "My documents" shows the employment card to download when the person belongs to a contractor.

**Not yet:** wages check and paid proof, registers and returns (C+D); contractor login and site duties (E+F).
The forms follow the state packs only in their headings; confirm each format with a labour law advisor.

**Tests:** 11 unit tests (`backend/tests/test_contract_labour.py`); smoke `frontend/e2e/contract_labour_36.spec.js`.

## 37. QA functional gap report fixes, plan (for approval, 2026-12-08)

**Source:** "HRMS QA functional gap report" by the tester team, 8 Dec 2026, on 5195 (hrms-qa.instavivai.com). UI out of
scope. Each item was checked against the code before planning.

**Already fine, no code change:**
- Audit IP 172.21.0.1: true only before 7 Dec 13:58. Since then 5195 has `TRUSTED_PROXY_HOPS=2` and records the real
  client IP. The 131k `authorization_denied` rows on 7 Dec came from the security scan.
- `/attendance/live` every 1-2 s: one tab polls every 10 s; the bursts were automated full page loads.
- Exits are already left out of review cycles (status notice, or an open exit case).
- HRA on top of "monthly salary": by design (roadmap 15: without a structure, `monthly_salary` is the basic and HRA
  is 40 % of it). Only the label misleads.
- Email, demo data, open sign-up and rate limits off on 5195: test-stack settings that the automated suites need.
  5185 and production have them set properly.

### A. Critical and high (report 1-6)
- **A1 Leave cancel / withdraw.** New status `cancelled` and `PUT /leaves/{id}/cancel` with an optional reason.
  - The employee withdraws their own pending leave at any time. They cancel their own approved leave only before it
    starts. After that, HR cancels it while the month is open.
  - Approved leave gives the days back: used and LOP days on the balance, and comp-off days to the same credits.
    This needs a new column `leave_requests.comp_off_used` (JSON) filled when the leave is approved.
  - Each cancel is audited, the approver is told, and a webhook `leave.cancelled` is sent. Attendance follows on its
    own because it reads only approved leave. The Leaves and My leave screens get a Cancel / Withdraw button.
- **A2 HR "Log attendance" checks** (`POST /attendance/log`, the admin path), the same rules as the day editor:
  - check-out after check-in; lunch inside the day; a day no longer than 24 h (night shifts may end the next day);
  - no future date or time;
  - not before the joining date or after the last working day;
  - active and idle minutes between 0 and the day's length;
  - 409 on a day with approved full-day leave;
  - re-logging a day that has times gives 409 unless `replace: true` is sent; the screen asks first;
  - each save is audited (`attendance_updated`, before and after).
- **A3 Reporting loops:** walk up the chain from the new manager. If it reaches the person, refuse with 422. The
  manager must also be active. This applies to create, edit and bulk import. A one-off script lists existing loops.
- **A4 Audit:**
  - `employee_updated` lists each changed field with its old and new value. Pay values are masked in the audit view
    for HR without pay access.
  - Deactivation is logged on its own. Manual attendance (A2) and payroll compute (month, people, failures) are
    logged.
- **A5 Stale edits:** the edit also takes `version` in the body as well as `If-Match`, and a stale one gives 412. The
  web form already sends it. Callers that send neither still save, for integrations.
- **A6 Negative net pay:**
  - PT and LWF are 0 when gross is 0 or less.
  - A payslip whose net is below 0 gets a warning at compute, and finalise refuses it until HR fixes or holds it.

### B. Medium
- **B1 Hire-check without a code series:** the block stays, because it is deliberate. Its message links to code
  series setup. On 5195 a series is set for Shreeji India.
- **B2 Leave policy:**
  - Joiners get a prorated year by the month they join, rounded to 0.5.
  - Leave can be booked up to the end of next year.
  - Leave that crosses a year is checked against each year's balance.
  - Configurable leave types (maternity, paternity, bereavement): see decision 2.
- **B3 Employee master:**
  - Salary up to 1 crore a month.
  - Joining date from 1950 to today + 180 days.
  - Name, department and designation up to 100 characters (422). Any too-long text gives 422, not 500.
  - The department must exist (any case). Unknown ones give 422 and are added under Departments.
  - `<` and `>` are refused in person names. PDF text is escaped, and CSV cells that start with `= + - @` are
    guarded.
  - Email on PUT gives 422 "use Change email".
  - The salary field label says "Monthly basic (gross = basic + 40 % HRA without a structure)".
- **B4 Exits:**
  - The last working day may not be before the joining date.
  - New clearance steps "Reassign direct reports" and "Close open leave", added to existing templates by
    migration.
  - At approval HR picks the new manager (default: the leaver's own manager). When access ends, any reportees left
    move there, and pending leave after the last day is cancelled (A1).
- **B5 Performance:**
  - A cycle setting "minimum tenure" (default 90 days before the period end); future joiners are always left out.
  - Due dates may not be in the past or before the period start.
  - `DELETE` for a draft cycle.
- **B6 Expenses:** a "possible duplicate" flag for lines with the same date, category and amount, in the claim and
  across the person's other claims.
- **B7 Hiring:**
  - Closing a vacancy with open applicants gives 409 with the count, or HR chooses "close and reject them" with a
    message.
  - A joining date before today is refused.
- **B8 AI Assistant:**
  - Unknown tool arguments are dropped before the call (the cause of the 8/8 and 2/2 failures).
  - Tool error text is kept in the trace.
  - Managers get the team-member tool instead of `get_employee`, which always gave 403.
  - Write tools are offered and proposed only when the question asks for an action.
  - AI Insights shows the tool failure rate next to the headline.
  - The 214 s p95 comes from the local qwen2.5:7b on this PC: noted, no code change.
- **B9 Speed and errors:**
  - Security controls reads cached audit / snapshot checks (the full check stays on Verify and runs nightly). It
    was hashing about 310k rows on every view.
  - 5195 gets a shared volume for stored files, so files survive rebuilds and both backends see them. Missing feed
    images show a placeholder.
  - The live poller waits at least 10 s after a tab wake.

### C. QA data on 5195 (backup first)
- Remove inactive duplicate entities, junk departments and the tester's leftovers: leave #90, cycle 5, the draft
  payroll and manual attendance of employee 536.
- Find out why each January 2025 run has 1 of 3 people failing (a possible bug).

**Tests:** unit tests for each item, then smoke on 5195. 5185 only when asked.

### 37 A+B+C as built (2026-12-08, on 5195 only)
- Migration d9f1b3c5e7a2 (leave cancel + per-year ledger, exit `reports_to_id`, two exit steps, cycle `min_tenure_days`).
- Leave: `PUT /leaves/{id}/cancel`; the owner withdraws pending or not-yet-started leave, HR cancels started leave;
  days and comp-off go back.
- Departments must exist (employee form and bulk import): a migration from another system adds departments first.
- 5195 now keeps stored files on volumes (hrms5195_stored / hrms5195_empdocs); the 14 old files were copied in.
- C: 27 junk departments switched off, 3 empty ones deleted, leave #90 cancelled, cycle 5, payroll record 234 and
  employee 536's 6 manual days deleted. Inactive test entities left as they are. Backup before:
  C:/Users/Abhishek/hrms-backups/hrms5195_before_37_20261208_1349.dump (not encrypted).

## 39. QA round 2 fixes (Ashwani Dalal, 962 scenarios), plan (for approval, 2026-12-08)
(38 is kept for custom leave types.) BUG-11..16 are the round 1 items: fixed in 37, deployed on 5195 today,
after the tester's run. BUG-43 is not a bug (PPE quantity 0 already gives 422).

### A. Critical and high
- **BUG-01 future salary structure (critical):** `salary_structure._dated_pay` writes the new pay on the record
  at once and stores an *applied* change dated ahead. Payroll used dated pay, but the record, pay revisions and
  everything else saw +40 % today.
  - A start date after today makes an approved, scheduled change; the nightly job applies it on the date.
  - A newer structure for the same or a later date replaces the scheduled one.
  - The 1.4 step is worked out from the pay in force on that date.
  - Repair: future applied structure changes whose pay is still on the record go back to scheduled, with the old
    pay. The others (pay edited since) are listed for HR, not changed.
- **BUG-02 report vs payroll:** payroll counts a day with active minutes and no check-in as present; the monthly
  report counts it absent. The rule moves into `attendance_status`, so the report, dashboard, payroll and advances
  agree. The advance's 7 = 6 days + Sunday off: correct.
- **BUG-03 import email:** 430 of 514 people on 5195 have no employee code, so an email match updates them. An
  email match to a person with another name becomes a row error. A matching name updates them and sets the code,
  with a warning.
- **BUG-04 formulas:** names (and other text) starting with = + - @, tab or CR are refused on the form and on
  import; exports are already guarded (`excel.csv_safe`).
- **BUG-05/06 GPS:** not stored (none on 5195): the endpoint answers 200 with `dropped: {invalid / future}`. A
  batch where nothing is kept for those reasons gives 422; mixed batches keep 200 with counts (phones sync
  offline).
- **BUG-07 drafts:** staff see only published policies; HR sees all. 24 of 25 active policies on 5195 were never
  published (made before 14 D): a migration publishes active ones as version 1 without asking for acceptance.
- **BUG-08 version:** changing the text, name or file of a published policy makes the next version and asks
  for acceptance again (when it needs acceptance).
- **BUG-09 webhooks:** private networks (10/8, 172.16/12, 192.168/16, fc00::/7, CGNAT) are refused, at save and
  send time, like loopback. A setting allows them for an on-premise ERP (off by default).
- **BUG-10 decline:** a reason is required (3+ characters); the signing page asks for it.
- **BUG-11 path:** `DELETE /leaves/{id}` and `POST /leaves/{id}/withdraw` also withdraw your own leave.

### B. Medium and low (checked in the code)
- Learning: quiz only after all content is seen (17); an empty quiz doesn't use an attempt (18); max attempts 0
  and session minutes 0 refused, not defaulted (33, 36); unknown people in an assignment listed (34); sessions
  not in the past (35).
- Probation: the employee form starts probation like hiring (19); a probation already ended warns (20).
- Entity PAN / TAN / GSTIN checked (21). Internships need an end date and not a permanent person (22).
- Family register: one spouse, child age limit 25 (23, 24). E-sign template: unknown placeholders warned (25).
- Import: joining date over 180 days ahead or before 1950 flagged (26).
- OKR: `current_value` on a key result gives 422 "use a check-in" (27). 1:1 overlaps refused (28); 0 minutes
  refused (29); no agenda on a completed 1:1 (30).
- Awards: period last month to next month (31). Surveys: unknown question ids refused (32).
- Pay grade and entity currency from the country list (37). Pay revision date within a year and not before the
  last final payroll (38). One open job change per person (39).
- Material pass quantity 0 refused (40). Overtime up to 31 days ahead (41). Payee: unknown fields refused,
  GSTIN checked (42). Delegations: overlaps refused (44).

### C. Business items: my defaults
- **SAL-10 CTC:** keep CTC = gross + employer lines. The calculator warns when there are none ("CTC = gross").
- **SAL-11 PF:** 25,000 is the configured ceiling from 17 Sep 2026 (15,000 before); entity settings can change
  it. The calculator shows the ceiling used.
- **SAL-12 PT:** state codes (MH, KA, ...) map to the state; an unknown state warns instead of giving PT 0.
- **PY-16:** pending bills count towards the yearly TDS threshold (TDS is due on credit or payment).
- **Phones:** staff see colleagues' work email, not their mobile, unless the person opts in. HR and managers
  (for their team) still see it.

### D. 5195 data
- The BUG-01 repair above; list the two QAE2E future changes (pay edited since) for HR.

**Tests:** unit tests for each item, then smoke on 5195. 5185 only when asked.

### 39 progress (2026-12-08, local only, not deployed)
- Built: BUG-01..09 (tests/test_qa39_a.py) and all of B (tests/test_qa39_b.py, 21 tests). BUG-19: the employee form
  starts probation. BUG-22: an intern must be created with type intern first. BUG-39 blocks only a *pending* change.
- Then (same day): BUG-10 decline reason, BUG-11 POST cancel / withdraw and DELETE, SAL-10/11/12 calculator notes
  and state codes (also for PT lookups), migration e4a7c9d1f3b5 (BUG-01 repair; the 24 never-published active policies
  published as version 1). Phones: already opt-in (an employee sees 1 phone on 5195): no change. Unit 1849 pass.

## 40. UI/UX polish for manual testers, plan (for approval, 2026-12-08)
Testers check the screens first. Checked: all 82 menu pages as HR at 390 px (phone) and 1366 px; a code scan.
Landing pages are mostly clean (one sideways scroll, two text spills, two 404s); the gaps are in wording, forms
and dialogs.

### Done already (local)
- Menu, page header titles in Title Case (32 names, English only); the employee page cards (email wraps, cards
  fill the row).

### A. Wording
- Title Case for page titles, section and card titles, tabs, table column headers and buttons; help text,
  messages and dialog questions stay sentences. English only; 86 headings seen on screen need it.
- The same words for the same thing (Leave / Leaves, Organisation / Organization, Sign in / Log in).

### B. Forms: input checks and errors
- 44 form files show server errors only as a toast: each field gets its own message (red border, text under
  it, focus on the first wrong field), like the other 109.
- Checks before sending, matching the server: required fields marked *, max lengths, number ranges (salary up
  to 1 crore, minutes 0-1440), dates (no future attendance, joining 1950 to +180 days), email / phone / PAN /
  IFSC / GSTIN formats, no formula text in names.
- The save button shows "Saving…" and can't be pressed twice; a form with unsaved changes asks before closing.
- 5 generic error toasts ("Error", raw messages) get plain words; network down and 500 errors say what to do.

### C. Responsive and layout
- Hiring scrolls sideways on a phone (+286 px); Gate Desk header and Messaging long text spill.
- 23 grids with 3+ fixed columns get phone breakpoints; 3 tables get a scroll box.
- Long values (emails, names, file names, addresses) wrap or truncate with the full text on hover everywhere.
- Dialogs fit a phone (scroll inside, buttons reachable); tabs scroll instead of wrapping into 3 rows.
- A second pass opens the tabs and dialogs of the main pages at 390 px (the first pass saw landing pages only).

### D. Friendly states
- Feed and Billing 404s fixed; empty lists say what to do next ("No leave yet: Apply for leave"); loading
  skeletons instead of blank cards; dates and money shown the same way everywhere.

**Tests:** i18n check, Playwright smoke, the UI check again at 390 / 1366 px (no sideways scroll, no spills, no
console errors). Then 5195. 5185 only when asked.

### 39 + 40 on 5195 (2026-12-08 16:30)
- Backup first: C:/Users/Abhishek/hrms-backups/hrms5195_before_39_40_20261208_1559.dump (not encrypted). Migration
  e4a7c9d1f3b5 ran: 25 active policies published; future structure change 71 back to scheduled (73 left: pay edited).
- 40 as built: shared services/validate.js (checks as the server), .input[aria-invalid] / .label-req / .field-error,
  components/EmptyState.jsx; all 264 page/component files reviewed in 6 groups (Title Case, field errors before and
  after sending, "Saving…", confirm before discarding, responsive tables/tabs/dialogs, empty states). Fixed on the
  way: Hiring sideways scroll (a screen-reader span in the tab bar), Messaging / Gate Desk spills, Feed 404 (photo
  listed only when its file exists), Billing 404 (asked only on cloud installs), Appointment Letter missing fields,
  duplicate i18n key lv.cancel, the documents.js translations (i18n check: 0 problems).
- E2E: specs updated for the new wording, the leave booking limit and departments that must exist
  (fixtures.ensureDepartment). Unit 1849 pass; Playwright on 5195: 40 run, all pass after the fixes; UI check of
  82 pages at 390 / 1366 px: no sideways scroll, spills, broken text or console errors.

### 36-40 end-to-end test round on 5195 (2026-12-08 18:45)
- New specs: qa37_round1, qa39_round2, ui40_forms, contract_labour_36b, qa_round2_report (ROHAN's 50 failures, one test
  per ID), departments_37, forms_formats. Full Playwright run: 575 of 575 pass; unit 1859 pass.
- ROHAN round 2 report: 44 fixed and passing, 6 by design (SAL-10/11/12, PY-16, SCOPE-11, DV2-12: no phone leak in 614
  employee GET calls). A stale edit answers 412 (the tester expected 409).
- Bugs found by the new tests and fixed: no screen to add departments (new Organisation → Departments tab; names unique
  in any case); careers logo / walk-in QR as absolute URLs broke on another host; e-sign Decline inside the app reloaded
  the page; reporting-loop error not shown on the form; licence Valid to before Valid from; AG-02 unknown template
  fields now warned; salary card toast for a later month; calculator state and PF ceiling shown; Payees phone sideways
  scroll; Expenses forms closed without asking; email / phone / PIN format checks on 13 forms (server checks added on
  7); 108 table headers in Title Case.
- Old specs updated for the 37/39 rules (departments must exist, new hires on probation, interns by type, overtime 31
  days, booking limit, private webhooks refused). Backups: hrms5195_before_e2e_fixes_20261208_1724.dump and
  hrms5195_before_forms_20261208_1805.dump (not encrypted). Not on 5185.
- 2026-12-08 18:50: 36-40 and this test round on 5185 (encrypted backup hrms-backups/5185/hrms-20261208-184853). Migrations
  d9f1b3c5e7a2 and e4a7c9d1f3b5 ran as hrms_app; 12 old active policies published as version 1; no future structure
  changes or webhooks to repair. The public site serves the same bundle as 5195; no backend errors.
- 2026-12-08 19:15 (user: company policy): a manager sees the phone of their direct reports (one level, as
  is_manager_of) in the employee API, Directory and Org chart; colleagues still only when the person opts in; HR sees
  all (field_security.manager_sees_phone). On 5195. The old plain backups in C:/Users/Abhishek/hrms-backups (8 with a
  .gpg copy, 4 of today's 5195 dumps) were deleted at the user's request; the .gpg copies and 5185/ stay.

### 36 C+D build plan (approved with the defaults, 2026-12-08)
Decisions already taken (2026-12-07): law format per site, warn only on the bill (HR Head override logged),
Aadhaar last 4. Builds on: the contractor statement (payroll_service, agency staff), contractor_challans (PF / ESI
per agency and month), minimum_wages (state × skill grade), payee bills (28 H), contract_work_orders / workers (A+B).

**G. Gaps found by the 36 tests (small, first):**
- Contract Labour page: a search box and filters by contractor and work order (the API takes both already).
- Work order cap: a per-order setting "over the cap: warn (default) / refuse new workers"; punches are never refused here
  (that is F's gate rule).
- Alerts: a work order ending in 30 and 7 days, like the licence.

**C. Wages check, each month per contractor and site:**
- The wage sheet: from our attendance (the contractor statement) or uploaded by HR as Excel (the contractor's own upload
  comes with E).
- Checks: the state minimum wage for the skill grade (zones later: not in the data today); overtime at double rate;
  deductions within 50 % of wages; paid by the 7th (under 1,000 workers) or the 10th.
- PF and ESI by worker: HR uploads the ECR (EPFO text file) and the ESI list; they are matched by UAN / ESIC number
  with the workers who punched that month. Missing workers and wages below the sheet are listed.
- Paid proof: the bank file or the signed wage register, then HR's named representative certifies "wages paid"
  (drawn signature, time, audit).
- The contractor's bill shows a red "Compliance" line when the month's challans, ECR or wage check are missing.
- Alert when a month's check isn't done by the 12th.
- Data: contract_wage_checks (agency, site, month, source, findings, proof file, certified by / at) and the ECR /
  ESI uploads.

**D. Registers and returns, per site and month, Excel and PDF:**
- Register of contractors, register of contract workers, muster roll, wage register (wages-cum-muster roll),
  deductions / fines / advances / overtime registers, wage slips.
- Returns: the contractor's half-yearly return and the principal employer's annual return, prefilled (filed by hand
  on Shram Suvidha).
- Format packs as data (columns, headings, language): Central OSH 2026, CLRA 1971 central, and the first states
  (default: Maharashtra, Gujarat, Haryana, Tamil Nadu, Karnataka). Each marked "confirm with an advisor".
  The site picks its pack.

**Tests:** unit tests for each check, the ECR parser and each pack; Playwright for search / filters, the cap, the
alerts, a month's wage check with certify, the bill's red line, and register downloads (Excel read back).
Then 5195; 5185 when the user says. **Size:** G small, C medium-large, D large. **Order:** G → C → D.

**36 G as built (5195, 2026-12-08 20:15):**
- **Search and filters:** workers by name, code, Aadhaar last 4 or UAN. Work orders by number, contractor, site or
  work. Contractor and work order filters live in the URL (`?q=&agency=&order=`), and No Matches offers Clear Filters.
- **Over the Cap:** each work order is Warn (the default) or Refuse New Workers. Refuse gives a 422 under Work Order
  when a worker is added, moved or imported onto a full order; punches are never checked. The head count leaves out
  workers who left the site.
- **Ending alerts:** a work order ending within 30 days raises an alert, and HR is notified at 30 and 7 days. Saving the
  order syncs it at once, and a moved end date or a closed order clears it.
- **Data:** migration f2b6d8a0c4e1 adds `contract_work_orders.over_cap`.
- **Tests:** 3 new unit tests; contract_labour_36g.spec.js has 8 Playwright tests, and they pass along with
  36 and 36b.

## 38. Custom leave types (maternity, paternity, bereavement, marriage, company types), plan (approved with the defaults, 2026-12-08)
**Today:** six fixed codes (models/leave.py LEAVE_TYPES: sick, casual, earned, comp_off, short, wfh; 6/12/15 days).
No leave-policy table; only "earned" follows the country. Payroll pays only the fixed types (payroll_service
FULL_PAY): a new type would be paid 0 today. Leave counts working days (weekly offs skipped, holidays charged); no
calendar-day counting. Nothing on maternity / paternity / bereavement / marriage / Hajj anywhere.

### A. Leave types table and backend core
- New `leave_types`: code (fixed once used: history is keyed by it), names per language, entity (or all), kind
  (yearly balance / per event / no balance), days, day basis (working / calendar), pay (full / half / unpaid, or
  tiers such as 45 days full then 15 half), over-balance rule (refuse / LOP), half days allowed, carry-forward cap,
  encashable, needs HR, muster code, hide the type from the team, active. Switched off, never deleted.
- A migration adds the six built-ins exactly as they work today; everything reads the table instead of the
  constants (requests, balances, year end, cancel, carry caps, bulk import, reports, public API, AI tools).
- HR screen: Leaves → Leave Types (add, edit, switch off), scoped by entity.

### B. Attendance, payroll and reports follow the type (ships with A)
- Each leave day carries its pay share: payroll pays full / half / tiers; the monthly attendance report, timesheets,
  reconcile, muster codes and the on-leave filters count every type.
- Calendar-day counting for types that use it (maternity).

### C. Statutory presets and eligibility
- Presets HR adds per entity with one click, each marked "confirm with your advisor":
  - India: maternity 26 weeks (12 weeks from the third child, adoption, commissioning mother; 80 days worked in
    the last 12 months), paternity and bereavement as company policy.
  - UAE: maternity 60 days (45 full + 15 half), paternity 5 days, bereavement 5 / 3 days.
  - Saudi: maternity 12 weeks, paternity 3 days, bereavement 5 days, marriage 5 days, Hajj 10-15 days once.
- Checks: gender (when known; HR can override, logged), minimum service, times per service (Hajj once), the event
  date (delivery, death) on the request.

### D. Screens and channels
- Leave forms, balance cards, dashboard and attendance use the types from the server; WhatsApp self-service and
  messages name them in the person's language; the AI assistant knows them.
- A type marked "hide from team" shows as "On leave" to colleagues and the team calendar.

### Decisions (my default first)
1. Presets: India + UAE + Saudi now (other Gulf countries later) / India only.
2. Holidays inside a leave: as today for the built-ins (charged); per type for the new ones / change the built-ins too.
3. Gulf sick-leave pay tiers (UAE 15 full, 30 half, 45 unpaid): later, as their own change / now.
4. Gender check: warn and let HR override / refuse.

**Tests:** the existing suite unchanged for the six built-ins; unit tests per kind, pay tier, calendar counting,
eligibility, cancel and year split; Playwright: HR adds "Marriage Leave", an employee applies, the manager approves,
balance and payslip, cancel; maternity with calendar days and pay tiers; WhatsApp shows the type. Then 5195; 5185
when asked. **Size:** large (A+B together, then C, then D). **Order:** A+B → C → D.

**38 A+B as built (5195, 2026-12-08 20:15):**
- **Data:** a `leave_types` table, migration a5c9e3f7b1d2, seeded with the six built-ins (casual 12, sick 6, earned 15,
  comp_off, short, wfh). The code keeps their defaults, and table rows override them.
- **HR screen:** a Leave Types tab under Leaves, for `leave.read.all` to view and LEAVE_APPROVE to change, scoped by
  org scope. It lists, adds, edits and switches types off or on.
- **Fields:** name, code, kind (yearly or per event), days, working or calendar days, pay (full, half, unpaid or
  steps), over-balance rule (LOP or refuse), carry cap, encashable, muster code, half day, needs HR, hide from team.
- **Locked fields:** a code or kind cannot change once leave was taken. Built-ins change only their name, days, carry
  cap, encashable, muster code, switches, active state and order.
- **Who follows the type:** requests, approval, balance, year end and cancel; payroll pay shares (and the report
  reconcile); the attendance status, monthly report (`leave_by_type`) and muster codes; timesheets, factory
  dashboard, encashment, probation, bulk import, report builder, inbox, messages and the team view.
- **Still on the built-in lists:** WhatsApp self-service (C/D). Gulf sick pay steps come later, as decided.
- **Behaviour changes:** comp-off days now count as leave in timesheets and the on-leave count. Encashment covers every
  encashable yearly type.
- **Tests:** test_leave_types.py has 26 unit tests (unit total 1889). leave_types_38.spec.js has 6 Playwright tests:
  add with field checks, phone cards, apply, approve, cancel, and half pay in payroll.

## 41. Pre-tester sweep: test like a QA team, fix before the reports (2026-12-08, on 5195)

Checklist: docs/QA_TESTER_CHECKLIST.md (Part A input/state/roles/money, Part B navigation, network, phone, WCAG,
languages, OWASP/ASVS, performance, data, notifications, upgrade; Part C how it is run).

**How it was run:** seven module sweeps (time and site, people, hiring with contract labour and gate, money, performance,
leaves, security and platform) found 265 issues; an API fuzz of every route found 23 distinct 500 causes; an
all-routes crawl (crawl_all.spec.js: 156 routes from App.jsx, public, admin, manager and employee, desktop and phone,
axe checks, leak checks of every JSON body) made 850 visits with no 5xx, crash, blank page or data leak.

**Central fixes:** NaN / Infinity in JSON is a 422 on its field (NonFiniteJsonGuard); a negative page size or offset is
a 422; numbers out of range and bad values are 422 not 500; Excel cells drop control characters; year and month query
parameters are bounded (core/params.py); X-Total-Count is exposed to the browser.

**Behaviour changes testers will see:**
- Leaves: pending leave counts against the balance; a month is finalised before it ends only with a reason; a leave
  type's pay, day basis and company are fixed once it is used.
- Money: the bank file refuses lines whose account changed after approval; a payout retry needs another pay HR person's
  2-step code; HR can't edit their own bank details; the year tax statement uses the monthly TDS basis.
- Hiring: careers applications never merge by e-mail, and a known phone without OTP changes nothing; a selected
  applicant can't be moved; Select refuses a closed or filled job; an interviewer can't be in two interviews at once,
  and the booking page no longer offers such times; no Done, No-show or scorecard before the start; offer terms are
  locked after acceptance; agency links expire after 180 days.
- Contract labour and gate: closed work orders are locked until reopened; Aadhaar last 4 is exactly 4 digits; field
  errors on every form.
- Security: one sign-in error text with the Forgot Password hint; failures counted per account and address, with a
  2 to 60 second wait from the 3rd and a lock at the policy limit; AI and OAuth settings need full Group HR; scheduled
  reports (saved and timesheet) go only to employees or the company's own domains; public /health says only status;
  SSO needs a verified e-mail and pins the IdP account; HR's 2-step applies after SSO.
- Platform: the WhatsApp test chat shows replies only and never acts as the employee; peer feedback summaries show
  only after release; a stand-in covers approvals only; policies people accepted are archived, not deleted; biometric
  serials must be letters, digits, '.', '_' or '-', and waiting machines older than a day don't fill the cap.

**Tests:** unit sweep files test_sweep_central, _people, _time_site, _hiring, _contract_labour, _gate, _money, _perf,
_leaves and _security; Playwright sweep_*.spec.js for each module plus crawl_all.spec.js.

**Needs a migration (not done):** version columns on departments, locations, entities, divisions, custom fields,
journey templates, shifts, benefit plans and agencies; partial unique indexes (one open profile request, one open exit,
one current internship); entity_id on import batches; a piece-rate snapshot; hr_policies.is_active NOT NULL.

**Not done:** i18n / RTL on a list of pages (each module report names them); some N+1 and paging items; WhatsApp leave
types (38 D) and leave by gender (38 C).

**Found while testing the fixes (fixed):** Compliance Try Again refetched only one of two failed loads; a contract
worker's first card or certificate number made an open form fail with 412; the Open Times list hid times just made
beyond 30 days; the booking page offered times whose interviewers were busy; 453 junk "waiting" machines from the
2026-12-07 scan blocked new biometric machines; the Manpower import route was unreachable.

**Results (5195, 2026-12-08 night):** unit 2181 passed, 0 failed. Playwright: 663 tests; the full run passed 619, and
the 12 that failed (rules changed by the sweep, or data left by earlier runs) plus the 30 that didn't run after them
were fixed and pass on rerun. The all-routes crawl again: 852 visits, no 5xx, crash or leak, and one axe page left,
now fixed.

**Owner decisions (2026-12-09, the defaults):**
- **Job changes:** a change can't be proposed for a field that already has an approved change waiting for its date.
  Changes to other fields, such as a new manager, still go through.
- **Internships:** an internship starts on or after the joining day. The Create form sets the joining day to today when
  it is left blank, so HR sets the real joining day before backdating an internship.
- **Employee import:** every person an import changes gets an `employee_updated` audit line (from and to, plus the
  batch) and a job history entry with the reason "Bulk import".
- **Privacy notices:** one draft at a time. New Draft waits until that draft is published or deleted.
- **No change:** an accepted offer is changed only through Postpone or a pay revision; deactivating an agency only
  warns; a stand-in covers approvals only, not assigning goals; the biometric per-machine token comes later.
- **5195 clean-up:** the 453 junk "waiting" machines from the 2026-12-07 ZAP scan were deleted (backup
  5195_before_junk_devices_20261209_1026.dump). They had no site, no punches and no outages.
- **Tests:** 4 unit tests in test_sweep_people.py; owner_decisions_41.spec.js.

**Migration batch, as built (b3d5f7a9c1e4):**
- **Versions:** departments, sites, entities, divisions, custom fields, journey templates, shifts, benefit plans and
  contractors carry a version (`updated_at`). Their edit forms send it with If-Match. A save from an older copy (another
  tab saved first) gets a 412: the form says someone else changed it, and the list reloads. Divisions have only the
  on/off switch, so their version is checked through the API.
- **One open record:** the database allows one waiting profile change per group, one open exit and one current
  internship per person. Two tabs at once get the usual 409, never a duplicate or a 500. The migration skips an index
  and prints a note if old duplicates exist; 5195 had none.
- **Import batches:** they belong to the importing HR's company. Scoped HR see their company's batches; Group HR see all.
- **Piece rates:** a production entry keeps the piece rate, target and incentive it was entered at, so a later rate
  change doesn't rewrite past pay. Old entries got the rates in force on the day of the migration.
- **Policies:** `hr_policies.is_active` is never null.
- **Checked on Postgres:** upgrade, downgrade and upgrade again on a copy of the 5195 dump.
- **Tests:** test_sweep_migrations_41.py (13 unit tests); sweep_versions_41.spec.js.

### 36 C as built: the principal employer's wage check (2026-12-09, local, 5195 next)
- **Wages tab** on /contract-labour: every contractor × site that had punches in a month, with its state: Not Run,
  N With Findings, Not Certified or Certified.
- **Wage sheet:** built from attendance (the contractor statement's pay calculation), or uploaded from the contractor's
  Excel template. Bad rows are listed by row and column; good rows are kept.
- **Checks per worker:**
  - the minimum wage for the site's state and the worker's skill grade, per day or per month;
  - overtime at double rate;
  - deductions no more than 50 % of wages;
  - net pay that adds up, within ₹1.
- **Paid on time:** by the 7th of the next month, or the 10th for 1,000 or more workers.
- **ECR and ESI:** the uploads are read by UAN or ESIC number and matched with the workers who punched at the site.
  The check lists workers missing from the file, paid below the sheet, or without a number.
- **Certify:** HR enters the paid date and attaches proof (the bank file or the signed wage register). The named
  representative then certifies with name, designation, a confirmation tick and a drawn signature. A certified month is
  locked: a change gets a 409.
- **The bill:** a contractor's bill shows a red Compliance line listing what its month is missing: the PF challan, the
  ESI challan, the ECR, or the wage check of a site. It only warns. To approve anyway, the HR Head (Full HR) writes a
  reason, which is kept on the bill and in the audit log.
- **Alert:** from the 12th, the daily check raises "Wage Check Due" for each site whose month isn't certified. It clears
  itself once the month is certified.
- **Rules:** If-Match on edits; year and month from 2020 to the current month; field errors; site scoping; every action
  audited; files encrypted at rest.
- **Data:** migration c6e8a0b2d4f5 adds `contract_wage_checks` (one per contractor × site × month),
  `contract_statutory_files` (one ECR or ESI file per contractor and month, with the rows read and the line errors) and
  `payee_bills.compliance_override`.
- **Tests:** test_contract_wages_36c.py (12 unit tests); contract_wages_36c.spec.js.

**38 C+D as built (2026-12-09, local, 5195 next):**
- **Statutory presets:** the Leave Types tab has a Statutory Presets panel. HR picks a company and sees that country's
  presets. One click adds a preset as an ordinary HR type, named in 10 languages and marked "Confirm With Your Advisor".
  - **India:** maternity 26 weeks in calendar days, with 80 days worked in the last 12 months. It is 12 weeks from the
    third child, for adoption and for a commissioning mother. Paternity 5 and bereavement 3 as company policy.
  - **UAE:** maternity 60 days (45 full pay, then 15 half pay); paternity 5; bereavement 5 for a spouse, 3 for other family.
  - **Saudi:** maternity 12 weeks, paternity 3, bereavement 5, marriage 5, and Hajj 15 days once in service after 2 years.
  - **Limits:** a preset is added once per company, and only for a company in its country. A second company's copy gets a
    code ending in _2.
- **Eligibility on a type:**
  - **Rules:** gender, minimum service, times in service, days worked in the last 12 months, and an event date (delivery,
    birth, adoption, death or marriage) that must fall in a window around the leave.
  - **Options:** a shorter entitlement chosen on the request. New types choose whether holidays inside the leave count;
    the built-ins still count them.
  - **Gender** only warns: the request goes to HR, who approves with a reason.
  - **Other rules** refuse the request with field errors. HR filing for someone can go past a rule with a reason of 5 or
    more characters.
  - **Audit:** each override is logged as `leave_eligibility_override`, once when filed and once when approved.
- **Screens:**
  - **Request form:** shows the type's rules, the rules this person doesn't meet, the event date, the shorter-entitlement
    choice and the calendar-day pay split.
  - **Pending Approvals:** a Check chip on requests with warnings, and Approve Anyway asks for a reason.
  - **History:** shows the event date.
  - **Team Calendar tab:** colleagues' approved leave. A type hidden from the team shows as "On Leave", and reasons never
    show.
- **Channels:** WhatsApp lists and applies for any active type, named in the person's language, and asks for the event
  date in all 10 languages. The AI has a `list_leave_types` tool, and `request_leave` takes the event date and the
  shorter-entitlement reason.
- **Fixed on the way:** rejecting a leave on WhatsApp lost the reason (wrong field name).
- **Not yet:** Gulf pay tiers are stored and shown on the type, but payroll doesn't apply them yet, as decided.
- **Data:** migration d8f0b2c4e6a7 adds the rule columns to `leave_types` (holidays, gender, min_service_days,
  times_per_service, worked_days_12m, event, reduced_days, preset). It adds event_date, reduced_reason and eligibility
  to `leave_requests`.
- **Tests:** test_leave_presets_38cd.py (30 unit tests; full unit suite 2240 passed, 0 failed);
  leave_presets_38cd.spec.js.

### 36 D as built: registers and returns (2026-12-09, local, 5195 next)
- **Registers tab** on /contract-labour: HR picks a site, a month and, if they want, one contractor.
- **Format packs (12, kept as data in code):** Central OSH 2026, CLRA 1971 Central, and Maharashtra, Gujarat, Haryana,
  Tamil Nadu and Karnataka, each under OSH and under CLRA.
  - A pack holds each register's title, form, rule, law, language and columns.
  - The site's rules and state choose its pack, and HR can pick another per site (If-Match, audited).
  - CLRA packs follow the Central Rules forms (Forms XII to XXV). OSH packs carry no form numbers, as they weren't
    confirmed.
  - Every pack and every file says "Confirm with an advisor: this format was not checked against the Gazette".
- **Registers, each in Excel and PDF:**
  - Contractors, from the work orders at the site.
  - Contract workers, with Aadhaar last 4 only.
  - Muster roll: a code per day (P, HD, L, H, WO, A) and the days present.
  - Wage register: in OSH packs, a wages-cum-muster roll. Its totals match the wage check.
  - Deductions and fines, advances, and overtime (at double the hourly rate).
  - A register with nothing in it prints a Nil line.
- **Where wages come from:** the certified 36 C wage check when there is one, otherwise attendance. Each file says which.
- **Wage slips:** one A5 page per worker in one PDF, or a single worker's slip, in English or Hindi. The Haryana packs
  default to Hindi.
- **Returns, prefilled to file by hand on Shram Suvidha:**
  - the contractor's half-yearly return: days, the most workers on a day by men, women and others, man-days, overtime,
    and wages and deductions by month;
  - the principal employer's annual return: a table per contractor.
  - Items the data doesn't hold, such as facilities, say "Fill by hand".
- **Rules:**
  - Excel cells drop control characters, and text starting with `=` `+` `-` `@` stays text.
  - A future month or half-year is a 422.
  - Another company's site is a 404.
  - Every download and pack change is audited.
- **Data:** migration e1a3c5e7f9b2 adds `locations.register_pack`.
- **Tests:** test_contract_registers_36d.py (11 unit tests; full unit suite 2251 passed, 0 failed);
  contract_registers_36d.spec.js.

**On 5195 (2026-12-09 11:45): §41 batch, 36 C, 36 D, 38 C+D.** Backup 5195_before_41_36cd_38cd_20261209_1134.dump;
migrations b3d5f7a9c1e4 → c6e8a0b2d4f5 → d8f0b2c4e6a7 → e1a3c5e7f9b2. Found while testing on 5195 (fixed):
- Registers gave a 500 when a worker's joining day carried a time (datetime vs date); unit test added.
- Uploading the paid proof right after saving the paid date gave a 412, because the screen still sent the old version.
  Each save now hands its new version to the next step.
- Proof labels are in Title Case.
- The main bundle passed the offline cache limit (6.38 MB). Twelve big HR pages now load when first opened: Contract
  Labour, Integrations, Compliance, Salary Benchmarks, Report Editor, Privacy Admin, Surveys Admin and Results,
  Devices, Bulk Import, LLM Query and Workflow.
- Test data fixes in the new specs: attendance inserted without `is_weekend`, overtime given to both workers, a month
  assumed to have 31 days, and an Edit button found twice (phone card and table).
- **Results (5195, 2026-12-09 13:30):**
  - Unit: 2252 passed, 0 failed.
  - Playwright: 700 tests; 699 passed in the full run. The one failure (shifts.spec sent a 16:00 check-out before
    16:00, which the sweep's no-future-times rule refuses) was fixed in the spec and passes.
  - Crawl: 852 visits with no 5xx, axe finding or leak. The one page error comes from Playwright's service-worker block
    inside the resume PDF frame, not from the app.

## 42. Employee-login QA fixes (Ashwani Dalal, 961 scenarios, EMP-01..32), plan (for approval, 2026-12-09)
Report: "HRMS QA Employee Login - Report and Bug List" (8 Dec, Alice Johnson P1010, 929 passed, 32 failed). Each item was
replayed as Alice on 5195 on 9 Dec inside a rolled-back transaction (nothing saved).

### Already fixed or not a code bug (7)
- EMP-03: a last day more than 180 days after the notice ends is a 422 (§41). The tester's `last_working_day` field
  was ignored; the field is `requested_last_day` (see EMP-02).
- EMP-06: earned leave over the balance is split into LOP like casual and sick (38 A): 31 days on 28 left gives 3 LOP.
- EMP-14: overlapping trips are a 422 (§41). EMP-16: names with < or > are a 422 (§39/§41).
- EMP-21: every policy now has `published_at` and staff see only published ones (§39 BUG-07).
- EMP-24: overtime at most 31 days ahead (§39 B41).
- EMP-18: not a code bug. Superseded documents download for the owner (37, 50 give 200). Document 33's file was
  lost: before 8 Dec, 5195 kept files inside the container (no volume), so files made before then are gone.
- Carry-overs: leave withdraw works (§39 BUG-11); the directory shows a phone only for people who opted in (1 of 134).

### A. High (5 open)
- **EMP-01 advance:** the earned figure is payroll's net, which includes expense reimbursements (Alice: a 46,520
  claim), so net > gross. Earned = net wages without reimbursements; the working shows gross, deductions, net.
- **EMP-02 resign:** a reason (code or text) is required; unknown fields are refused. A blank last day means the
  notice end, shown before sending.
- **EMP-04 holidays in leave:** built-in casual, earned and sick skip the site's holidays (the per-type setting stays
  for a sandwich rule). Pending requests over a holiday are recounted; approved ones are listed for HR.
- **EMP-05 year with no holidays:** booking leave in a year with no holidays for the person's site is refused
  ("2027 holidays aren't set up yet") and HR is told. Holidays get "Copy From Last Year" (fixed-date ones copied,
  HR checks the rest).
- **EMP-07 / EMP-13 corrections:** at least one time is required; approval never blanks a time that was left empty;
  a span over 16 hours is a 422.
- **EMP-08 one attendance summary:** the monthly report's rule moves into one service; the Dashboard, its month view
  and trend use it. The advance card says "Paid Days (worked + weekly offs + holidays)", as payroll counts.

### B. Medium (11 open)
- EMP-09/10 expenses: a line over a hard cap (default 10,00,000) or more than 1,000 km a day is a 422 (both in
  expense settings); a line over its category limit is marked "Unusual Amount" for the manager.
- EMP-11: overtime on a day with full-day leave (pending or approved) is refused.
- EMP-12: full-day leave on a day with an open gate pass is refused ("cancel the pass first"), and the other way.
- EMP-15: visitor name, company and purpose refuse < and >.
- EMP-17: "Other" documents never replace each other; other kinds work as now.
- EMP-19/20: the same dependant (name + date of birth) twice is a 409; one active father, mother, father-in-law and
  mother-in-law each.
- EMP-22: key results of a closed objective are not "active" on the dashboard; they count as achieved or missed by
  their last value.
- EMP-23: a key result can be "Lower Is Better" with a start value; its target may be 0 (migration: two columns).
- EMP-32: hiding a feed post removes its notifications; an old link shows "This post was removed", not an error.

### C. Low (9 open)
- EMP-25 overtime reason required (3+ characters). EMP-26 trip from and to must differ.
- EMP-27/28/29 gate pass: inside the shift's hours, not on a weekly off or a site holiday.
- EMP-30 visitor invite: purpose required (name stays 2+ letters: real names like "Om" exist).
- EMP-31 ticket subject up to 200 characters (form and API).

### D. Business items: my defaults
- Directory phones: done in §39 (opt-in). Sat-Sun leave = 1 day: right, Pune works Saturdays. Feedback ask with no
  question: kept. Expense warn mode: kept (a company setting).
- Two half days on one day: first half and second half can be two requests (0.5 each); the same half twice is refused.
- Helpdesk: staff pick Low, Normal or High; Urgent is set by HR. Closing your own ticket stays.

### E. 5195 data (only with an OK, backup first)
- Withdraw Alice's 12 QA leaves (94-104, 114). The 2027 holidays are HR's to add (with the new copy button).

**Tests:** unit tests per item; smoke on 5195 as an employee. 5185 only when asked.

### 42 as built (approved with the defaults, 2026-12-09; on 5195)
- **Migration f2a4c6e8b0d3:** built-in casual, sick and earned leave skip holidays (HR can set "charged" again on the
  leave type, for a sandwich rule); key results get `lower_is_better` and `start_value`.
- **EMP-01:** the advance's earned pay leaves out expense reimbursements (Alice: net 7,147 on gross 9,887, not 53,668).
- **EMP-02:** a reason code or a 5+ character reason is required; unknown fields are a 422.
- **EMP-04:** holidays are skipped in the count and in the day layout (attendance, payroll, muster). Adding a holiday
  recounts waiting leave over it (a request left with no day is cancelled and the person told) and lists approved leave
  for HR (`services/leave_recount.py`).
- **EMP-05:** leave in a year with no holidays at the person's site, while an earlier year has some, is refused and HR
  is told (once a week). Holidays: Copy From Last Year (`POST /holidays/copy`) copies only same-date days (a known list
  such as Republic Day and Christmas, or the same date in earlier years); festivals whose date moves (Holi, Diwali,
  Eid, ...) come back as "Set These Dates", one date box each, for HR to add.
- **EMP-07/13:** a correction needs a time; a blank time keeps the day's own (also at approval); over 16 hours is a 422.
- **EMP-08:** `services/attendance_summary.py` holds the monthly report rule; the dashboard, its month view and trend
  use it. Hours come from check-in to check-out when there is no desktop agent. The advance says "Paid days (worked,
  weekly offs, holidays)".
- **EMP-09/10:** expense settings Largest Line Allowed (10,00,000; 50,000 in Gulf currencies), Most Km in a Day (1,000)
  and Unusual Amount Above (1,00,000, a warning flag for the manager).
- **EMP-11/12:** overtime and gate passes are refused on a full-day leave day (`services/leave_clash.py`); full-day leave
  is refused on a gate pass day.
- **EMP-15/30, 17, 19/20, 22, 23, 25-29, 32:** as planned. EMP-31: subject up to 150 (the column's size). Urgent
  tickets: HR only (staff get 422); HR can't change a priority later (follow-up if wanted).
- **Two half days:** the other half of a half-day leave day can be a second request; the day is a whole leave day
  paying both halves' shares, and the monthly report and muster ("CL½/SL½") show both types.
- **5195:** backup 5195_before_42_20261209_1349.dump; Alice's 12 QA leaves withdrawn; the recount changed no waiting
  leave and listed one approved leave on a holiday (Mahmoud Fathy, sick, 1 Dec 2026). Then (backup
  5195_before_42_cleanup_20261209_1428.dump): the 2026 holidays were copied to 2027 (46) and the moving festivals set to
  their expected 2027 dates (Holi 23 Mar, Gudi Padwa / Ugadi 7 Apr, Ganesh Chaturthi 4 Sep, Dussehra 9 Oct, Diwali 29-30
  Oct; Eid al-Fitr 9-11 Mar, Arafat / Eid al-Adha 15-17 May, Hijri New Year 6 Jun, Prophet's Birthday 14 Aug: moon
  sighting may move these); 253 staff notifications of posts hidden before this change were deleted (HR's 11 kept).
- **Tests:** test_qa42_a (16), test_qa42_b (8), test_qa42_c (5); full unit run 2280 passed after one old test got an
  overtime reason. Smoke as Alice on 5195 (rolled back): 28 of 28 checks pass.

### 42 sweep: round-3 bugs found first (2026-12-09, on 5195)
Three sweeps (time and leave; gate, money, contract labour; channels and people) guessed what a round-3 tester would hit,
checked each on 5195 with rolled-back probes, and fixed the real ones.
- **Time and leave:** the attendance % counts only days gone by ("Working Days 8 of 26"); staff with no location use the
  default site's holidays everywhere (leave count, year block, comp-off, recount, WhatsApp list, expense flags);
  comp-off skips holidays (fixed for the type); full-day leave is refused on a day with overtime or a check-in, and
  approving overtime over a leave is a 409; a correction with only a check-out on a day with no check-in is a 422;
  approval keeps times not asked for as the day has them now; deleting a holiday recounts waiting leave
  (`DELETE /holidays/{id}` returns 200 with the result); HR filing leave in a year with no holidays is told to add them;
  waiting comp-off requests use up credits; no short leave on a holiday or a past day; a waiting short leave whose day
  is over gives its hours back, leaves every approval list (leaves, team, WhatsApp, reminders) and can only be
  rejected; the dashboard's pending count includes leave waiting for HR; future approved overtime can be cancelled.
- **Gate and money:** night-shift "not back" flags at the shift's end, not a day late; passes after midnight check last
  night's off day, holiday and leave; a pass whose day is over gives its hours back, shows "Not Used", can only be
  rejected; `<` `>` refused in every gate text; Records From after To is a 422; Largest Line Allowed and Most Km in a Day
  are checked again when a claim is sent (AI-read bills, reopened claims, a limit lowered since); Unusual Amount Above
  must be below Largest Line Allowed; trip places need a letter; lines outside the trip's dates get a warning flag;
  advance: "Your salary isn't set up yet: ask HR", and bad filters are a 422. Contract labour: no bugs found.
- **Channels and people:** HR can change an open ticket's priority ("Change Priority", shown in the thread); the
  objective form has Lower Is Better and Start Value per key result; a key result can't be edited as a plain goal
  (409) and its due date must sit in the objective's period; resign reason "Other" needs 5+ characters; MCP tools give
  plain errors and leave gets a half-day option; dependant names follow the employee name rule and the import brings one
  spouse; document numbers are checked (WhatsApp "-" skips); the author of a post HR hides or shows again is told.
- **Expired documents:** the person can't add one that has already expired (app and WhatsApp; WhatsApp asks for the
  date again and keeps the file); dates as on HR's form (issued from 1950, expiry within 30 years); a renewal HR turns
  down brings back the one it replaced (verified later: replaced again); HR's Expiring list leaves out replaced and
  turned-down documents (a renewed passport no longer shows as expired); when HR adds one of the same kind, the later
  expiry is current; pre-boarding refuses an expired visa. HR's own form still takes a past expiry (a record).
- **Found by the test run:** contract labour wages: saving the paid date and uploading the proof straight after gave
  "Changed by someone else" (412), as the upload sent the old version; the steps now run one at a time, each with the
  version the last one returned. The OCR settings spec no longer depends on what an earlier run left pinned.
- **Left as product choices:** HR can start a termination or absconding exit with no reason; a half-day leave plus a short leave on one day is still refused; work from home counts holidays; there is no
  holiday list page for staff.
- **Tests:** test_sweep42_time (20), test_sweep42_gate_money (14), test_sweep42_channels (10), test_sweep42_glue (4), test_sweep42_docs (6).
- **Test round on 5195 (2026-12-09):** unit 2335 passed; full Playwright 697 passed, 1 failed (ATT-01 assumed
  "today is the 8th": now counts the days gone by), 2 skipped; crawl 852 visits, nothing new; smoke 28 of 28.

### QA round 3 in the browser (hrms-qa, 2026-12-09, on 5195)
- **Cloudflare Access session over:** the app's service worker served its cached page, so every API call ended at
  Access's redirect and the dashboard showed dashes with no word; the same stale page kept an old build running after
  a deploy. Pages now come from the network (the cached app only offline), an API call that hits a gateway redirect
  reloads the page once (Access then asks to sign in), and when the server gives no answer a bar says so with Reload.
- **Deactivated people:** their leave after the last day (or today) and their waiting profile changes are cancelled,
  as an exit already did (HR's Pending Approvals was all leave of deactivated people); the dashboard's top performers
  are people still here.
- **Checked, fine:** holidays link from the bell, helpdesk Change Priority, Documents to check and Expiring, leave
  type form checks (negative days, code, same name), My Documents expired notice.
- **Second pass (Alice and HR):** staff saw HR's "All entities" scope chip (the Hijri-date query filled it): admins
  only now; staff no longer see Log Attendance (the server takes only today from them: they punch or ask for a
  correction); the camera outage notice wrapped into three columns on a phone; on a phone each attendance day is a
  card (times, status and Request a Correction on screen, no side scroll); the expense form says "An amount above 0" for a negative amount and refuses a code
  that is not a currency before sending; expense category, mode and vehicle names in Title Case.
- **Second pass, fine:** leave over a holiday counts 2 of 3 days, a half day on a holiday is refused, first and
  second half on one day pair up, the same half twice is refused; correction (reason, check-out before check-in);
  overtime (at most 12 h, reason); gate pass (back before out, holiday); expense claim (future date, start, cancel);
  an expired document is refused on the form; resign (reason, short-notice warning, confirm, withdraw); HR's expense
  policy (Unusual above Largest refused); OKR lower is better (start above target, 8 to 2 with 5 is 50 %).
  Phone (Pixel 7): 12 of Alice's pages fit, no page errors (mobile_employee spec).
- **Tests:** test_qa_round3 (3); e2e pwa_gateway (2); errors.spec now expects the toast and the bar. Unit 2337 passed; 38 affected
  specs passed. 5195 data (backup hrms5195_before_qa3_cleanup_20261209_1833.dump): 105 leave of 117 deactivated people
  cancelled by the same rule; one past pending leave is left for HR.

### A stack of its own for the automated suites (2026-12-09)
- **Why:** Playwright runs on 5195 left test people, leave and claims that testers then saw on hrms-qa.
- **What:** project hrms-runs (docker-compose.e2e.yml + docker-compose.runs.yml), this computer only: web 5205, API
  8051 / 8052 (HR only), Postgres 5480, face stub 9051; the same images as 5195 (E2E_TAG e2e2), mocks only, no mail.
- **scripts/e2e_stack.sh:** `baseline` copies 5195's database in and keeps it in the stack's own volume (no dump on
  disk); `reset` goes back to it; `test <specs>` runs Playwright there (one run at a time); `up`, `stop`, `status`.
- Playwright's default addresses (config, fixtures, three specs) now point at hrms-runs instead of 5185, and the
  compose file's header no longer suggests `down -v` on the default project, which is 5185's.
- **5195 cleaned (2026-12-09 21:50, backup hrms5195_before_junk_cleanup_20261209_2150.dump):** the 1930 people the
  suites made, with everything of theirs, and their setup (126 entities, 273 sites, 247 departments, 126 shifts,
  89 agencies, 55 leave types, vacancies, candidates, courses, surveys, posts, API keys, OAuth apps, custom fields).
  Kept: admin, Alice, Bob, Carol, the demo company (Shreeji, Nexora), the tester's own account and anything without a
  test name. Tried first on the hrms-runs copy: crawl (admin, Carol, Alice; desktop and phone) and 3 specs passed, no
  server errors; then on 5195 every plain GET as admin and Alice, no 500. hrms-runs' kept copy was taken again after.
- **5195 set up fresh for round 3 (2026-12-10 11:10, backup hrms5195_before_round3_wipe_20261210_1110.dump):** the
  database and both file volumes emptied, then the demo company built again through the API (stages 1, 2, 1b, 2b):
  Shreeji India / UAE and Nexora IT, 79 people, attendance from 1 October to the day of the build. Tester accounts
  from scripts/demo_company/testers.py: per tester an employee, their manager and an HR person at Pune Plant, with
  pay, bank details and leave; random first passwords in a sheet outside the repo, changed at the first sign-in.
  The demo scripts now follow the day they run on (were tied to 30 November): roster reads of 62 days at most,
  weekly offs from 31 days back, Hyderabad's punches over 60 days old by file import (the machine path drops them),
  overtime approved within 62 days, and the scenario's "today" leave and requests moved to the real today. Tried
  first on hrms-runs; then on 5195 every plain GET as admin and Alice, no 500. hrms-runs' kept copy taken again.

## 43. Leave register, disciplinary cases, leaderboard and KPI updates, team efficiency, plan (approved with the defaults, 2026-12-10)

**Why:** HR should do full resume screening, employment relations, leave used against available, team efficiency,
performance management, and have a leaderboard with updates across KPIs. Two of these are built: resume screening
(§29, §30) and performance management (15 B, 15 C: cycles, calibration, goals and KPIs, OKRs, 1:1s, feedback, PIP,
probation, awards). This plan covers the other four.

**What exists already (checked in the code, 2026-12-10):**
- **Leave:**
  - `leave_balances` per person, type and year (total with carried days, used, LOP);
  - `/leaves/balance/{id}` for HR and managers, and the employee's own balance cards;
  - `/analytics/org/leave` (used against total by type, by department), on no screen;
  - Report Builder has leave requests only, no balances.
- **Relations:** confidential grievances (committee only, anonymous allowed, audited, never sent to the AI), the
  warning letter template, PIP with a letter, probation, exits of kind "termination", HR policies with
  acknowledgement, and e-sign.
- **KPIs:**
  - goals with category "kpi" (target, current, unit, lower-is-better, weight);
  - `PATCH /goals/{id}/progress`, which keeps no history;
  - OKR key results with check-ins, and the personal "KPI achievement" on My Dashboard;
  - awards, nominations and the feed.
- **Efficiency:**
  - the Manager dashboard (team attendance, tasks, goals);
  - the Factory dashboard (present %, late, OT, production good / rejected, safety);
  - production entries per person and day (good, rejected, target a day), tasks with due and done dates, and the
    times of leave, OT and correction decisions.
  - Analytics' "Productivity score" counts the desktop agent's active against idle minutes, so it is empty for
    anyone without the agent (most factory workers).

### A. Leave register (used against available)
- **Leaves → new tab "Leave Register":** HR sees everyone in their scope (entity-limited HR, their entities only);
  managers see their direct reports.
  - **Rows:** one per person. For each leave type: entitled (with carried days), used, pending, LOP and available.
  - **Filters:** year, entity, site, department, leave type, "Low Balance" and search. Paged, with a totals row.
  - **Flags:** under 2 days available; no leave taken in 6 months; days that will lapse at year end (above the carry
    cap) or can be encashed.
  - **Opening a row** shows the person's balance cards and leave history, the same cards the employee sees.
- **Employee profile:** a "Leave" tab with the same cards and history.
- **Excel download** (needs the download right).
- **Report Builder dataset "Leave Balances"** (person × type × year), with two library reports: "Leave Balance by
  Person" and "Leave That Will Lapse".
- **Analytics:** the org leave figures that exist already, now on screen: used against total by type, and taken and
  pending by department.
- **Manager dashboard:** a card with the team's available days and who is on leave in the next 14 days.
- **Privacy:** the register shows days only, never the reason for sick leave.
- No migration.

### B. Disciplinary cases (employment relations)
- **A case records:**
  - the person, and who raised it (a manager, HR, or the grievance committee from a ticket);
  - the category, the incident date and place, what happened, witnesses and evidence files;
  - the rule broken: a clause of the company's standing orders or code of conduct, from HR Policies.
  - **Categories:** attendance and absence, lateness, misconduct, insubordination, safety breach, theft or fraud,
    damage to property, policy breach, other. Harassment complaints stay with the grievance committee (POSH), and
    poor performance goes to a PIP.
- **Confidential, like grievances:** only the case's handlers and the HR Heads see it, and every view is audited. The
  manager who raised it sees the status only.
- **Steps:** each step's letter (English, Hindi or Arabic) goes to the employee's Inbox and My Documents. The
  employee signs for it in the app or by e-sign.
  1. **Review:** HR closes it (no case), records counselling, or goes on.
  2. **Show-cause notice:** the charges, the evidence HR chooses to share, and a reply date (default 7 days). The
     employee replies in the app, with files.
  3. **Decision on the reply:** accept and close, give a minor penalty without an inquiry, or hold an inquiry.
  4. **Inquiry:** an inquiry officer and hearings with dates (sent as calendar invites). The employee may bring a
     co-worker. The minutes and the officer's findings are uploaded.
  5. **Penalty** (the list per country lives in data):
     - oral warning (recorded), written warning, final warning;
     - fine (UAE only, taken from pay);
     - suspension without pay as a penalty, within the country's limit;
     - stopping an increment or a promotion (flagged on the next pay revision);
     - termination: opens an exit case of kind "termination", with F&F.
  6. **Appeal:** within 7 days (a setting) to the named appeal authority. The outcome is recorded with a letter.
- **Suspension during an inquiry (India):**
  - The subsistence allowance is paid through payroll: 50 % of wages for the first 90 days, then 75 % if the delay
    is not the worker's (IR Code 2020, s. 38).
  - The case counts the days, and HR records who caused a delay.
  - While suspended, punch and gate passes are blocked. Sign-in stays, so the person can reply.
- **UAE** (confirm each point with an advisor):
  - no penalty without written charges, the person's statement and a written investigation record (Decree-Law 33 of
    2021, Art. 39);
  - fines up to 5 days' pay a month;
  - the time limits are settings.
- **Warnings expire** after 12 months (a setting). They are then shown greyed and not counted towards the next step.
- **Register:** every case with its status, age and next date, as an Excel download. Alerts to the Inbox: reply
  overdue, hearing tomorrow, suspension near 90 days, appeal window ending.
- **Employee:** "My Cases" appears only while they have one: the notices, the reply form, hearing dates, the outcome
  and the appeal button.
- **Privacy:** cases are part of the person's data export, follow the retention rules, and can be put on legal hold.
- **Access:** a new HR area "Employment Relations" (decision 4).

### C. Leaderboard and KPI updates
- **KPI history:** every change to a goal or KPI's value is kept: who, from, to, when and a comment (as OKR
  check-ins already are).
- **"KPI Updates" tab on Performance:**
  - a feed of goal, KPI and key result updates for the people the viewer can see, filtered by team, department or
    site;
  - "At Risk" when progress is behind the share of time gone, and a list of those with no update in 14 days;
  - managers get a weekly summary in the bell (email in test mode); owners get a reminder when an update is due.
- **Leaderboards (HR sets them up):**
  - **Settings:** who is in it (site, department, team or designation), the period (month or quarter), the measures
    with weights, who can see it, and top N (default 10).
  - **Measures,** all from data the app already has: KPI and goal achievement (weighted), key results, present %
    and punctuality, production against target and reject % (factory), courses finished, awards won, and public
    praise received.
  - **Team boards** compare departments, lines or sites on the same measures (per head).
  - **Starter boards:** "Production Stars" (output against target), "Goal Achievers" (KPI %), "Always On Time"
    (punctuality) and "Learning Champions".
- **Fair by design:**
  - leave of any kind (sick, maternity and so on) never lowers a score;
  - people with fewer than 10 working days in the period are left out, and new joiners count from their joining day;
  - each score shows its parts ("why am I 7th?"), and ties share a rank;
  - no pay data. A board is not an appraisal input by itself; calibration may look at it;
  - a snapshot is kept each month, so a past month's ranks do not change when data is corrected later.
- **Employee:** a "My Rank" card on My Dashboard: rank, score and the next step ("2 more pieces a day for the top
  10"). Each board shows the top N and the person's own place.
- **Feed:** at month end the top 3 can be posted to the feed (HR's switch). HR can give an award straight from a board.

### D. Team efficiency
- **New page "Team Efficiency":** HR sees all teams in their scope; managers see their team and the teams under them.
  - A team is a department, a production line, a manager's reports or a site.
  - The period is a week, month or quarter, set against the period before and the company average.
- **Measures** (each shown only where the team has the data):
  - attendance: present %, late %, unplanned absence % and open exceptions;
  - time: worked hours against shift hours, OT hours per head, unapproved OT, and OT cost (only with "See pay");
  - output (factory): good pieces per worked hour and per head against target, and reject %, by line;
  - goals: KPI achievement % (weighted), and OKR progress against time gone;
  - work: tasks done on time %, overdue tasks, and how fast the manager decides leave, OT and corrections (median
    hours);
  - people: headcount, leavers, open positions and training hours;
  - safety: incidents and days since a lost-time incident;
  - desktop activity (active against idle), only where the desktop agent is used, and labelled so (decision 6).
- **Each measure** has a trend arrow and a 6-month line. A team opens to its people with the same measures (managers:
  their own reports; HR: anyone).
- **Alerts:** a team below its target for 2 periods in a row goes to HR's and the manager's Inbox. HR sets the
  target for each measure.
- **Downloads:** Excel, and a Report Builder dataset "Team Metrics (Monthly)".
- **A nightly job** stores each team's monthly figures, so pages load fast and past months stay as they were.

**Languages:** worker screens (My Cases, the letters, My Rank) in English, Hindi and Arabic; HR screens in English.

### Not in this plan
- Union and collective bargaining records, strikes and lock-outs, labour court cases.
- The POSH internal committee's own inquiry steps (complaints come in as grievances today).
- Penalty lists for Saudi Arabia, Qatar and the other Gulf countries. India and UAE come first; the list is data, so
  more can be added later.

### Decisions (my default first)
1. **Order:** A → C+D (they share the measures) → B / B first.
2. **Who sees a leaderboard:** everyone in it sees the top N and their own place, managers and HR see all / managers
   and HR only.
3. **Hiding your name:** a person may show as "A Colleague" on boards others see / no hiding (HR can still leave
   someone out).
4. **Disciplinary access:** a new HR area "Employment Relations", in the "Full HR" preset only / inside "Joining and
   leaving".
5. **Pay effects of B (fine, suspension pay, subsistence allowance):** sent to payroll as inputs once the HR Head
   approves / recorded only, payroll enters them by hand.
6. **Desktop activity in Team Efficiency:** off unless HR turns it on / on wherever the data exists.
7. **One efficiency score per team:** no, the measures side by side / a weighted index that HR sets.

**Data:**
- A: none.
- B: `discipline_cases`, `discipline_events` (steps, letters, replies, hearings), `discipline_penalties`, the penalty
  lists per country, and the new area.
- C: `goal_updates`, `leaderboards` and `leaderboard_snapshots`.
- D: `team_metric_snapshots`; the targets are settings.

**Size:** A small, C medium, D medium, B large.

**Tests:** unit tests for each batch and a smoke spec on hrms-runs. Then 5195 (testers are on it; it restarts for a
minute or two), and 5185 when the user says.

### 43 A, C, D as built (2026-12-10)
**A. Leave register** (Leaves > Register; HR sees everyone, a manager their team, an employee none): per person and
leave type the entitlement, carried in, used, pending and left; flags and an Excel download. A type that can be
encashed shows "encash" all year; "lapse" shows only from October (`LAPSE_MONTH`). Days imported as used (no approved
request behind them) do not raise "No Leave in 6 Months". The Analytics leave card shows approved days by type.

**C. Leaderboards and KPI updates** (Performance > KPI Updates and Leaderboards; My Rank on My Dashboard):
- Four starter boards (Production Stars, Goal Achievers, Always On Time, Learning Champions) and boards of HR's own.
- The measures are shared with D (`perf_measures`). Attendance starts at the company's first attendance record, so
  days before go-live are no data, not absences.
- The 10-working-day rule applies only to boards on attendance or output. A board made only of counts (courses,
  awards, praise) does not rank people with 0.
- Goals and key results in a closed period count as they stood at its end, from the update history. A goal made
  after the period is left out.
- A goal change shows on the boards at once, on every API worker. Other data is cached for 5 minutes.
- A closed period is kept as a snapshot. HR can post the top 3 to the feed and give an award from a row.
- KPI Updates: an update takes an optional comment and is kept as history. Managers and HR see their people's
  updates, a summary line, At Risk (more than 10 points behind the share of time gone) and No Update in 14 Days. The
  owners of those get a reminder on Mondays.

**D. Team Efficiency** (`/team-efficiency`, HR and managers):
- Teams can be departments, sites, production lines or managers' teams. Their measures sit side by side against the
  period before and the company, with no single score.
- A team opens to its 6-month lines and its people. On a phone, teams and people show as cards.
- HR sets the targets. A team worse than its target two months running goes to HR's and the manager's Inbox.
- Desktop activity is off unless HR turns it on.
- Closed months are kept in `team_metric_snapshots`, which is also a Report Builder dataset.
- Not built: overtime cost (it needs pay data; left for later).

### 43 B as built (2026-12-10)
**Disciplinary cases** (`/employment-relations` for HR and managers; `/my-cases` for the person, in the menu only
when they have a case). A new access area, Employment Relations, is in the Full HR preset only (not Assistant,
Payroll or Auditor). Migration `e3b5d7f9a1c2`.
- Who raises: HR, or a manager about their team (directly or below). The manager sees only the stage and the
  outcome, never the details. The API also lets the grievance committee raise a case from a confidential ticket;
  a button for that on the ticket is not built yet.
- Who sees: the HR covering the person (Full HR), the inquiry officer and the appeal authority. Anyone else gets
  "not found". Every time staff open a case it is written to the audit log.
- The steps: review (no case, or counselled) → show-cause notice (written charges, a reply date, the evidence the
  person may see) → reply or a statement HR records → accept the reply, a minor penalty, or an inquiry → hearings,
  minutes and findings → penalty → appeal → closed.
- Letters (show-cause, inquiry, suspension, penalty, appeal decision, closing) are PDFs in English, Hindi or Arabic
  (the person's language by default). They are confidential documents: only the person and the case's staff can
  open them, and they do not show in the documents lists. The person signs for each letter under My Cases.
- Rules: a major penalty (suspension, stopping an increment or promotion, termination) needs an inquiry and its
  findings first. Suspension as a penalty is capped by country (India 4 days, UAE 14). A warning counts for 12
  months. The UAE list has a fine (capped at 5 days' pay) and needs the person's statement first; India has no fine.
- Pay effects reach payroll only after an HR Head approves them, and the approver must be a different HR Head from
  the proposer when one exists: a fine becomes a pay deduction; the subsistence allowance while suspended pending an
  inquiry becomes a pay-day adjustment (50% of pay for each absent day for the first 90 days plus any delay caused
  by the person, then 75%). The HR who proposed it does not see Approve: the screen says another HR Head
  approves it.
- The person's data export (privacy) holds only what they were told about a case: no case they were never
  told of, and no description or witnesses.
- While suspended, punches and gate passes are refused. Stopping an increment keeps the person out of pay revisions.
  Termination opens an exit.
- Hearings are in the person's calendar feed. The person gets in-app notices in their language (10 languages). A
  daily job (07:05) sends the reminders, alerts HR at 80 days of suspension, and closes a case once its appeal window
  has passed.
- The register can be downloaded as Excel. HR sets the company's own limits under Rules.

## 44. My Profile: tested in the browser, a profile photo with the camera, the page in 10 languages (2026-12-10)

Every My Profile scenario was tested in Chrome on the test stack. The fixes:
- No mail server: the email code is refused (409) and no "verify your email" banner shows.
- HR's own change request shows "another HR person approves it", with no Approve or Reject.
- Toasts name the field ("Their mobile number: ..."), never its key.
- An Indian PIN with a space ("411 038") is accepted.
- Title Case labels, and the reject hint fits the request (bank, name, address, phone).

The profile photo (approved with the defaults):
- "Take a Photo" opens the front camera: a phone's own camera app (`capture="user"`), a computer's camera
  in the page. "Choose a File" also works. The photo is fitted into a circle (drag, zoom, arrow keys) and sent as a
  512 px JPEG.
- The server checks the photo, turns it upright, cuts it square (512 px at most) and saves it again without EXIF, so
  no location or device is kept. It is encrypted at rest. A new photo deletes the old one.
- No HR approval is needed. HR can take a wrong photo down from the Directory, and the person is told.
- Colleagues see active people's photos: in the header, the menu, the Directory, the Org Chart, the feed, awards,
  feedback and 1:1s. A leaver's photo is seen only by HR and the person.
- It is not used for face attendance, which keeps its own enrolment.
- The photo is in the person's data export. It is deleted when a leaver is anonymised.
- The migration is f4a6c8e0b2d4, which adds employees.photo_path and employees.photo_at.

My Profile is now in all 10 languages: its own texts and the server messages it can show. The translations are to be
checked by a native speaker.

Manpower import, from the round 3 tester's screenshots (POST /manpower/plans/7/import gave 500, then Cloudflare's
"invalid or incomplete response"):
- The 2026-12-08 500s were UnicodeDecodeError: /plans/{pid}/{action} took the import address and read the Excel
  file as JSON. That was fixed on 2026-12-09 (41b0d56); a test now keeps the import route first.
- Still live and fixed now: "inf" or 1e309 in a cell gave a 500. A fraction (1.5 people) was cut to 1 without a word.
  A sheet formatted down to the last row was read to the end. Messages now name the row, the column and the value.
- After any 500 the server dropped the connection, so the other requests on it failed too (the Cloudflare screen).
  Unexpected errors are now answered inside the app (CatchAll in core/errors.py) and the connection stays open.
- The import ran on the server's event loop and froze every other request while it read. It now runs in a thread.
- After an import the page showed no lines until a reload: lines alone didn't change the plan's updated_at.
- Other Excel/CSV uploads (imports, pay inputs, contract labour, biometric logs, risks) still read on the event loop.

Round 3 tester, second batch (2026-12-10):
- Cancelling a 1:1 needs a reason. The other person is told it, and the 1:1 shows who cancelled it, when and why.
  Migration b7d9f1a3c5e6 adds one_on_ones.cancel_reason, cancelled_by and cancelled_at.
- "Mark All Read" in the bell changes the list and the badge at once. An error puts them back and says so. Before,
  nothing moved until the server answered, so a first click looked lost.
- People without team rights see Exits in the menu. It opens their own resignation (/my-exit).
- A review's data panel lists every feedback message in the period, with the sender, kind and date (up to 100).
  Before, it showed only the counts.
- Download My Data: the 3 downloads are counted over a rolling 24 hours. The page says when the next one opens
  instead of "tomorrow". The download is never retried on its own, since every try counts, and the count refreshes
  after a download.
- An offer's answer-by day never runs past the joining day. It ends at 23:59 at the site. An offer can't be made
  once the joining day has passed. HR's link box shows the real end time.
- "Take a Photo" opens the camera in the page on every device, phones too: the front lens first, with a Switch Camera
  button. Before, a phone got the file input with `capture`, which many Android browsers and in-app browsers (a link
  opened from WhatsApp) show as a gallery or a "Files / Camera" chooser. A phone falls back to its camera app only
  when the page can't open the camera (no https, an old browser, access blocked).

Full test round, 2026-12-10 (hrms-runs, reset to the 5195 baseline of 11:16):
- First pass: unit 2395 passed. Playwright on desktop: 688 passed, 17 failed, 19 did not run. On a phone: 12 passed.
  No server error (500) was recorded during the run.
- Seven leave tests failed only because the fresh baseline has no 2027 holidays: leave in January 2027 is refused
  by design until HR adds them. 5195 has none either, so testers asking for January leave get the same answer.
- Fixed in the app:
  - The payout 2-step code form showed before the 2-step methods loaded, then flipped to "set up 2-step".
  - The header title came from the URL's first part: /tax/admin said "My Tax" and the bulk import page said
    "Employees". It now comes from the page, with "Employee Profile" and "Bulk Import" in all 10 languages.
- Fixed in the tests:
  - The 43 B discipline spec suspended Alice for the day, which blocked later specs. It now has a person of its own.
  - shifts.spec now sends replace when it overwrites Alice's times.
  - bulk_import makes its department.
  - The Form 16 test accepts "no finalised payslips" on a company without payroll.
- Still open, outside the code: the AI server (ollama.datavivservers.in) did not answer (SSL error), so the AI
  settings test and resume parsing failed.
- Final pass (fresh reset, 2027 holidays added on hrms-runs only): desktop 709 passed, 6 failed, 2 skipped,
  8 did not run; phone 12 passed. The 6:
  - 4 need the AI server. It still times out from this machine (host and containers), so they can't pass here.
    AI answers and resume reading on 5195 are down for testers until it is back.
  - BUG-11 (leave withdraw) picked a random 2027 weekday that was a holiday. Each leave now takes the next free
    weekday.
  - The Salary Change report test wanted rows for 2026-11. A fresh company has no payroll then, and the page says
    "Nothing to check". The test accepts either.
  - Both reruns: 28 passed. 5195 got the new frontend (payout form, header titles) the same day.
- 2026-12-11 10:55: §43 and §44 on 5185 (encrypted backup hrms-backups/5185/hrms-20261211-105446; migrations
  f2a4c6e8b0d3 -> b7d9f1a3c5e6 ran as hrms_app). Health: database, jobs, disk and backup ok; "degraded" comes only
  from the external face model, as before.

## 45. Office / IT company go-live fixes (blockers B1–B7 of docs/QA_IT_STARTUP_2026-12-11.md), plan (for approval, 2026-12-11)

Found by running 5195 as "Nimbus Labs", a 21-person IT startup. Factories keep working exactly as today: every
new behaviour is a per-company or per-site setting whose default for existing data is today's behaviour.

### A. Setup fixes (small)
- **A1 (B6) Our staff list out of the image.** `backend/initial_employees.json` goes into `backend/.dockerignore`;
  a client image never carries it. Dataviv's own install mounts it (as 5185 and the control plane already mount
  `empty_employees.json`). Seed unchanged; unit test that the build context excludes it.
- **A2 (B5) A company's own Admin sets up their company.** `PUT /org/entities/{id}`: an Admin whose scope includes
  the entity may change weekend, legal name, address, registrations and rules (not country, currency or switching
  it off; those stay Group HR). Organisation page: pencil and employee-code series shown to that Admin
  (the code-series API already allows it; only the page hid it). System Console's Edit Company gets weekend days
  and registrations too. Console Admins page: the "Add a company first" text only when there is none.
- **A3 (B7) Weekend reaches the shift.** Saving a new weekend updates the weekly offs of that company's default
  shift(s) still on the old weekend (for the default company also the company-wide default shift); a shift HR
  changed by hand is left alone and named in the reply: "General: Sat + Sun off now; Night: kept (its own offs)".

### B. ESI on the contracted wage (B4)
- Coverage is decided on the **full-month ESI wages** (the structure's full month, or the monthly salary), not this
  month's earned pay; the deduction is still on the month's earned ESI wages. Contribution-period rule: someone
  covered in the period's first month (April / October) stays covered to its end even after a raise.
- Same rule in the salary preview and off-cycle runs (off-cycle already follows the regular run). Unit tests: LOP
  month, mid-month joiner and leaver above ₹21,000 (no ESI), raise inside a period (still ESI), new period (none).

### C. Staff check-in without a face (B1)
- A site setting **"How people punch"**: Face photo (today) / Button / Both. Button: `POST /api/attendance/punch`
  {kind, lat, lng, accuracy, client_uuid, captured_at, sent_at}: the same rules as the face punch (sequence,
  geofence, WFH skips the office fence, offline queue, signed months locked), without the photo. Source "web".
- Optional per site: **office network addresses** (IPs / ranges): a punch from them is marked "Office network";
  with the geofence "strict" a Button punch from outside both is refused, "lenient" records it flagged.
- Punch page and phone app: with Button, no camera; big Punch In / Out buttons. Face stays for factories.
- The desktop agent is left as it is (optional extra, not needed).
- Default: existing sites keep Face. New sites made in the System Console / Organisation: the person chooses
  (Button preselected for an office site, Face for a factory site).

### D. Salary not cut for a missing punch (B2)
- A company setting **"How salary is paid"**: By attendance (today: an unpunched day is absent, no pay) /
  **Fixed monthly**: every working day is paid unless it is unpaid leave (LOP) or HR marks it **Unpaid absence**.
- In Fixed monthly: a past working day with no punch and no leave shows **"No punch"** (grey, not red) on
  Attendance, dashboards and Team Efficiency, and is not counted as absence; late arrivals are shown but never cut
  pay; payroll never refuses a month for "no attendance data". HR gets "Mark Unpaid Absence" on a day (audited,
  the employee is told) and a weekly "No punch" list per manager to follow up.
- Unpaid Leave (LOP) is added as a built-in leave type (pay: unpaid, no balance), for HR and employees.
- Default: existing companies stay By attendance. New companies: chosen in the System Console when the company
  is made (Fixed monthly preselected for an office, By attendance for a factory).

### E. Go-live date (B3)
- A company setting **"Started using HR Manager on"** (go-live). Seed and the System Console fill it with the day
  the company is made; HR can move it. Existing companies: empty (no change).
- Days before go-live with no punch: status **"Before go-live"** (not absent, not counted anywhere) and **paid**
  in payroll (they were working); leave entered for them still counts. The go-live month pays a full month.
- Income tax: a payroll warning (run, record, Inputs page) when the financial year has months since
  max(1 April, joining) with neither payroll in the system nor YTD imported: "Import the earlier months (Payroll ›
  Inputs › YTD) or TDS is too low". Same note on the employee's My Income Tax page.
- Regime lock: the lock date is max(30 April, go-live + 30 days), so people at a company that starts mid-year can
  choose once.

### Order, tests, rollout
A1–A3 → B → E → C → D. Unit tests per item; Playwright specs on hrms-runs (button punch on phone, fixed-pay month,
go-live month, scoped Admin setup); then 5195 (Nimbus Labs: set go-live 11 Dec, Fixed monthly, Button punch,
rerun December payroll) and a regression run of the existing factory specs. 5185 only when asked. Migrations:
site punch method + office IPs (locations), company settings go into `legal_entities.rules` (no new table).

### 45 as built (2026-12-11)
- **A1** `initial_employees.json` is in `backend/.dockerignore`; the Dataviv compose mounts it read-only.
- **A2** `PUT /org/entities/{id}`: Group HR as before; a Full HR Admin (no custom role) whose scope has the company
  may send legal name, weekend, registration, address, rules, pay mode and go-live (anything else: 403).
  `/org/scope` gives `own_entity_ids`; the Organisation page shows that Admin the pencil (name, currency and
  timezone greyed). System Console Edit Company: weekend chips, registrations ("key: value" lines), salary and
  go-live; a new company must choose the pay mode. Console "Factories" reads "Sites".
- **A3** `office_mode.follow_weekend`: shifts on the old weekend take the new one; the reply and toast name the
  changed and kept shifts.
- **B** ESI coverage on the full month's ESI wages (`esi_limit` rule or 21,000); covered in an earlier month of
  the period (Apr–Sep / Oct–Mar) stays covered.
- **E** `legal_entities.rules.pay_mode` / `go_live` (no migration). New statuses `before_go_live` (not counted,
  paid) and `no_punch` (fixed pay: paid, "No Punch"). Fixed pay: no late or half-day cut, never "no attendance
  data". Reconcile report, monthly report (`no_punch_days`), registers (NP, -), team figures follow.
  `income_tax.ytd_missing`: a payroll warning and a note on My Income Tax when the old payroll's months of the
  year are not entered. Regime lock = max(setting, go-live + 30 days). Seed and the console set go-live to the
  day the company is made.
- **C** Migration `c9e1a3b5d7f0`: `locations.punch_method` (face / button / both, default face) and `office_ips`.
  `POST /api/face/punch` {kind, lat, lng, accuracy, device_id, client_uuid}: sequence, geofence (WFH skips it)
  and signed months as the face punch, source "web"; off the office network it is recorded and flagged
  ("Punched off the office network", Time Guard, low). The Punch page has no camera for Button, a Button / Face
  switch for Both. Site settings: the Geofence dialog (How Staff Punch, Office Network); console Add Site asks
  Office (Button) or Factory (Face). Not done: a button punch is not queued offline (it needs a connection).
- **D** Built-in leave type `unpaid` "Unpaid Leave (LOP)" (no balance, unpaid, muster LOP).
  `POST /api/leaves/unpaid-absence` (HR): an approved Unpaid Leave with the reason; the employee is notified;
  audited `unpaid_absence_marked`. Attendance day list: "Mark Unpaid" on Absent / No Punch rows. Mondays: each
  manager (else the covering HR) gets last week's No Punch days of fixed-pay staff.
- Tests: `tests/test_office_mode_45.py` (19 unit tests).

### 45 follow-up: month end + hiring round (2026-12-11, on 5195)
Tested November month end and hiring → pre-boarding → Day 1 → onboarding as Nimbus Labs
(docs/QA_IT_STARTUP_2026-12-11.md, "Round 2"). Fixed:
- messaging log masks `candidate_otp`, `applicant_otp`, `sign_code` too (tests read them from `message_logs`:
  `conftest.outbox_code`, e2e `candidateCode`).
- `issue_asset` before Day 1 keeps the asset (`issue_on_day_1`; `assets.reserved_for` blocks other hand-overs);
  `hiring._issue_assets` hands it over at hire.
- `hiring._enrol_face` skips a button-punch site; the welcome message and the authenticator issuer use the
  employee's company (`org_scope.letterhead`).
- payroll warns on a monthly person with no salary and no structure.
Open decisions: the 12 items under "Found, not changed" in the QA report.

## 46. Selfie attendance (A on 5195 2026-12-14; B, C, D on hold)
- **A** The selfie or kiosk photo is kept with the punch as proof (`services/selfie_photos.py`; the setting "Keep Selfie Photos"
  on Face Attendance, on by default). Managers may open their team's punch photos. Tests: `test_selfie_photos_46.py`.
- **On hold:** B a face model bundled with HRMS, C a Selfie punch method with a manager's review, D a live check. IP
  cameras are the primary source; the webcam punch is the fallback.

## 47. Attendance and payroll agents (approved 2026-12-15)
- **A** Not Seen is not Absent: Needs Check days and presence from the office network. On 5195 2026-12-15.
- **B** Agent Runtime (`services/agent_runtime.py`, `routers/agents.py`), the Agent Inbox and three levels: suggest, act after
  approval, act. First agent: the Needs Check reviewer. Migration `d1f3a5c7e9b2`. Built, not deployed.
- **Not started:** C Attendance Agent, D month-end lock, arrears and Payroll Agent (a payout is never automatic), E the
  employee's assistant.

## 48. Developer action report: release blockers and workflow fixes (approved 2026-12-17)

Each item was checked in the code (not run: the stacks are stopped). The pasted report was cut off at "ESI eligibility, c".

### A. P0: release blockers
- **A1 Test runs that report success on failure.** pytest, Playwright and `scripts/e2e_stack.sh` return 1 on a failure;
  the runs were piped (`| tail`), so the shell returned tail's 0. There is no CI. New `scripts/test_all.sh`: unit +
  integration + Playwright (desktop and mobile), full logs and JUnit files in `test-results/`, never piped. It exits
  non-zero on any failure, "did not run", or a skip missing from `tests/allowed_skips.txt` (test, reason). Fix the
  tests that depend on today's date. A workflow file for CI only once there is a remote to run it on.
- **A2 Wrong encryption key.** `fieldcrypt.open_str / open_json` raise ValueError: a 500 on every page that reads a
  sealed field. `secretbox.open_` returns None: a saved password silently looks empty. And nothing stops new values being
  sealed with the wrong key. Fix: a 503 `encryption_key_mismatch` with a plain message; a sealed check value tested at
  start (existing sealed rows are tested before the first one is written); on a mismatch a critical alert naming the
  setting (FILES_KEY / FILES_KEY_OLD / SECRET_KEY, never its value), System Health red, and no sealed writes.
  Tests: right key, wrong key, rotation with the old key, rotation without it.
- **A3 PF file without UANs.** `pf_ecr` drops them; only the Statutory Files page says so. The ESIC file does the same
  with missing IP numbers. Fix: both downloads answer 409 with the names and the PF / ESI amounts left out. HR may
  download anyway after confirming with a reason (audited, names kept); the API needs the same confirmation.
- **A4 F&F earned leave.** `leave_encashment` pays the year's whole balance; only the joining year is prorated
  (`leave_policy.prorated`). Fix: accrued = carried + this year's days x months worked / months the balance covers, up
  to the last working day, less days taken. The F&F line shows the working. Saved drafts are worked out again; approved
  ones stay. Tests: joiner, mid-year leaver, joined and left in one year, 31 December, 1 January with carry-forward,
  more taken than accrued, Gulf annual leave.
- **A5 Letters.** (a) The templates name the reporting manager as signatory, whoever countersigns. (b) Signatures go only
  on the record page; the letter's signature lines stay empty. (c) `_audit_html` prints OFR/00002 for every letter
  while the letter says APT/2026/00002. (d) `send_appointment` hides any template error and sends the OFFER layout as
  the appointment letter. Fix: the signatory is chosen when the letter is sent (the text is hashed as the candidate saw
  it) and only that person can countersign; signatures and dates go into their fields in the final PDF; one reference
  saved on the letter and used everywhere; a template error stops the sending. Letters already signed are not changed.
- **A6 Monthly salary and CTC.** `_ctc_terms` overwrites the monthly salary. Fix: both given and more than 1 rupee apart
  = a 422 showing both figures, on add, edit and "Select" after interviews. The offer shows the CTC and the gross.

### B. P1: workflow fixes
- **B1** Requisitions: a manager sees those raised anywhere below them, read-only; HR approves.
- **B2** The appointment letter waits for a clear background check or HR's recorded override (the same rule as "ready").
- **B3** Timesheet batch: signs the rest and returns the skipped with the reason; HR's own row can't be ticked when
  another HR person must sign it.
- **B4** Pre-boarding drops the face photos when the joiner's site punches by Button.
- **B5** An IT / Admin / Stores journey owner may hand over assets of the matching category.
- **B6** Exit checklist: an "Office / IT" template (email, Slack, GitHub, cloud and VPN access, laptop wipe) for office
  sites; the factory one (PPE, punch machine, cameras) for factory sites. Both can be edited.
- **B7** Joiner codes: 5 an hour stays; HR gets "Allow More Codes" on the joiner (audited, never shows the code).
- **B8** PF wages for people without a structure: filled from the PF basis, old records shown the same way.
- **B9** Joiner timeline: real times for pre-boarding started, ready and hired (from the audit log for old joiners).
- **B10** E-sign copy recipients: "Copy Sent" after completion instead of "pending".

### C. B1-B7 of §45: regression only
Office, payroll, ESI, go-live, organisation and shift specs plus the factory specs, through A1's runner.

### Decisions (final, from the user, 2026-12-17; they replace the defaults, also where A3, A4, A5, B1 and B2 above differ)
1. **PF / ESIC files.** The file for the portal is blocked while an eligible person has no UAN / IP number; there is no
   way round it. HR may download a Draft / Exception Report with a reason (headed "Not for submission"; no watermark). Kept for each person: the reason,
   the HR user, the time and whether it is resolved. ESIC reason codes are for zero days or wages, not a missing number.
2. **Leaver's earned leave.** No 15-day rule. Karnataka: qualifying days worked / 20, to the last working day; half a day
   or more becomes one full day, less is dropped (Karnataka Shops Act, s. 15). A more generous company policy may be used.
3. **More leave taken than earned.** No automatic recovery. The F&F can't be approved until HR chooses: recover (where law
   and contract allow), approved advance leave, or waive; with the reason, days, amount, approver and audit. A negative
   balance never becomes a negative encashment.
4. **Company signatory.** Each company keeps a list of authorised signatories. HR picks one before sending; that person
   signs unless HR is the one picked. The letter keeps their name, designation, authority and signature.
5. **Requisitions.** The direct manager creates and recommends; skip-level managers and the CTO view, comment and
   recommend; HR gives the final approval. A company may add a business-head stage for budget and headcount.
6. **Background check.** The appointment letter is blocked until it is complete; offers stay conditional. An HR Admin may
   override with a reason, a risk owner and a supporting note or document; who and when is kept, and the signatory is
   told before signing.

### Order
Start the stacks (check data, backups) → commit what is pending → A1 → A2, A3, A4, A6 → A5 → B → C on hrms-runs →
5195. 5185 only when the user says. §47 B goes to 5195 with it.

### 48 as built (on 5195 2026-12-17, with §47 B; not on 5185)
Migration `f2b4d6e8a1c3` (after `d1f3a5c7e9b2`).
- **A1** `scripts/test_all.sh` (unit | integration | e2e | all) with `scripts/test_gate.py`: non-zero on a failure, a test
  that did not run, or a skip missing from `scripts/allowed_skips.txt`. Logs in `test-results/<date>/`. Never pipe it.
- **A2** `services/key_check.py`: a sealed check value tested at start; a wrong key gives 503 `encryption_key_mismatch`,
  a critical alert naming the setting, System Health red and no sealed writes.
- **A3** The PF and ESIC files are blocked while an eligible person has no UAN / IP number. The Draft / Exception Report
  needs a reason and is kept per person (`StatutoryException`: reason, HR user, time, resolved or not).
- **A4** Leaver's earned leave by decisions 2 and 3: days worked / 20, the company's own rule when more generous; the F&F
  can't be approved until HR decides on leave taken in excess.
- **A5** `services/signatories.py`, `/letters/to-sign`, `/letters/{id}`, Organisation > Authorised Signatories. HR makes the
  draft and picks a signatory; they draw their signature in the app (or send it back with a note); only then can HR
  send it. An appointment letter is complete when the joiner signs; only older letters are countersigned. The candidate never sees the internal signing notes or a BGV override.
- **A6** A monthly salary and a CTC that disagree by more than 1 rupee are refused, with both figures.
- **B1** Managers see, comment on and recommend requisitions from below them; HR approves. Over-plan ones go to the
  business head first when the company has that stage.
- **B2** The appointment letter waits for a clear background check, or HR's override with a reason, risk owner and note or file.
- **B3** Timesheet batch signs what it may and returns the skipped with the reason. **B4** No face photos in pre-boarding at a
  Button site. **B5** The owner of an asset step may hand over assets of its category. **B6** Exit templates for office and
  factory sites; an office is a site with button punching or fixed pay that is not factory premises, so an unmarked old
  site keeps the factory list. **B7** Allow More Codes on the joiner. **B8** PF wages are kept without a salary structure too. **B9** Times on the
  joiner timeline. **B10** Copy receivers show Copy Sent.
- Tests: `test_test_gate_48`, `test_key_check_48`, `test_signatories_48`, `test_workflow_fixes_48`, `test_file_links_48` and the
  changed suites. The API tests and Playwright specs that send letters follow the signing step.

### 48 file links (2026-12-17, asked by the user: nobody may take a document or photo by its link)
- Every route that serves a file was read. Each needs a sign-in (bearer header, so a copied address opens nothing) and
  checks whose file it is. Stored files are AES-256-GCM on the disk.
- Fixed: contractor challans and payee certificates could be reached by HR of another company; the payee TDS link opened
  with no check (it now asks for the PAN); photos stayed in the browser's cache for up to a day (now `no-store`, as is
  every `/api` answer without its own header).
- Limit: a person who is allowed to open a document can still save it or take a screenshot.
- Checked live on 5195 (the build before §48) without signing in: 688 GET addresses, every document and photo address
  answers 401; the 13 that answer 200 are public by design (careers page, sign-in settings, health, punch machines).
  Repeated after the deploy: the new addresses answer 401 too.

### 48 follow-up, found while checking 5195 (2026-12-17, on 5195)
- **Year end lost leave.** A balance row is made when it is first looked at, so a person who never opened Leaves had no row
  and `run_year_end` carried 0 for them (12 of 23 people on 5195). `leave_policy.unused_days` now takes the year's
  entitlement when there is no row, if the company was on HR Manager that year (go-live, else the day it was made). The
  F&F warns about a year end not run for them too.
- **Empty files.** PF ECR, ESIC and the bank file answer 409 `nothing_to_file` when the month has no final payroll or
  nobody in the file (they used to download empty).
- The letter flow was walked through on 5195 in the browser: signatory added, an old draft made again, signed on a phone
  from the inbox, then ready for HR to send.

### 48 follow-up 2, found by the integration tests (2026-12-17, on 5195)
The integration tests had not run for some rounds: 49 of 480 failed. 47 were out of date (overtime needs a reason, a
department must exist, 2027 holidays, the database container); two were real. `tests/conftest.py` now refuses a text longer
than its column, as Postgres does (SQLite does not), and that found two more:
- **A leaver kept their sign-in.** Ending access (the button and the nightly job) failed when the open clearance tasks made
  a note over 300 characters. The note is cut now.
- **No bank file for salaries.** `payout_lines.pay_mode` holds 5 characters and the code wrote SAME_BANK, so the file failed
  whenever a person banks with the company's own bank. It writes IFT.
- **No signing code by email.** `message_logs.to` held 20 characters, so a signer with only an email got neither the link
  nor the code. 254 now (migration `5a0ae241274b`).
- A PDF changed on the disk: Verify says "content modified" (it answered 409 since files are encrypted).

### On 5185 (2026-12-18 12:33)
§45, §46 A, §47 A and B, §48 and both follow-ups, after unit (2527), integration (516) and browser tests (721 + the 15
fixed specs, 155) passed on the same images. Backup `hrms-backups/5185/hrms-20261218-123109`; migrations b7d9f1a3c5e6 to
5a0ae241274b ran as hrms_app; old images tagged `:before-rel48-5185`. §49 is not on 5185 (its OpenSSL is still 3.5.9).
The year end on 1 January now carries leave for the 11 people with no 2026 balance row. Five people on 5185 have a
joining date of 1 Nov 2027 (ids 4 to 8), so they get no 2026 leave: a data entry for HR to check.

### Not started
§47 C, D and E; C needs its own plan first.

## 49. Tester report of 2026-12-17 (Codex, the assigned tester)

Source: `qa-output/HRMS_SENIOR_QA_REPORT_2026-12-17.md` (not in git: traces and screenshots). Each finding was checked again.

### Already done
- 5195 was on an old build: updated (§47 B, §48). The six decisions are live there.
- Empty PF / ESIC / bank files: refused (§48 follow-up).
- The browser failures: the F&F total and the two leave specs were out-of-date tests, changed. The others passed on
  hrms-runs (`test-results/20261217-185458`); they depended on the audit stack's data.

### A. Security
- **A1** System packages: `apt-get upgrade` in the backend image (libssl3t64 3.5.9 -> 3.5.10, libzstd1 +deb13u1 are out; the
  current `python:3.11-slim` does not have them yet). Same check for the frontend image.
- **A2** `/system/login` answers the whole internet on both public sites; `SYSTEM_ALLOW_IPS` is empty. Cloudflare Access on
  `/system*` and `/api/system*` (the user's account), and the IP list as a second lock.
- **A3** HSTS on the public sites (Cloudflare or nginx, HTTPS only).
- **A4** The general rate limit on 5195 (off in the test compose; on 5185 it is on).
- **A5** 5195: a `FILES_KEY` of its own, files and sealed fields sealed again (5185 has one).
- **A6** Scan uploads for malware (ClamAV): refused when infected, held when the scanner is down. Larger: needs about 1 GB
  of memory.
- **A7** The web refresh token from localStorage to an HttpOnly cookie. Larger: touches sign-in, SSO and the mobile app.

### B. Screens
- **B1** Phone header: the page title is cut to one letter ("I.."). **B2** Phone inbox: 25 filter chips; only those with
  items, the rest under More. **B3** Long tab bars (Compliance, Payroll, Organisation): show that there is more.
  **B4** Phone bottom bar over content. **B5** One language choice on Punch.

### C. Tests and speed
- **C1** A browser test that copies a file's address and opens it signed out, as another employee and after sign-out.
- **C2** More phone specs (14 of 747 today). **C3** Split the 6 MB main script. **C4** Real-model AI tests on their own run.

### Order
A1, A3, A4, A5, B1-B5, C1 first; then A6, C2-C4; A7 alone, last. A2 needs the user.

### As built (first batch, on 5195 2026-12-17/18)
- **A1** The backend image runs `apt-get upgrade`: OpenSSL 3.5.10. The frontend image already did (`apk upgrade`).
- **A3** HSTS (30 days) from nginx when `HSTS_MAX_AGE` is set (5195; behind Cloudflare's HTTPS).
- **A4** The rate limit is on for 5195. **A5** 5195 has its own `FILES_KEY_5195`; every value and its 27 files were
  sealed again with it (`key_check rotate`), backups `hrms-backups/5195/nimbus-*-before-49-20261217-1933`.
- **B1-B5** On phones the language picker is a small code (EN), so the page title fits; the Inbox shows only filters with
  items, the rest under More Filters; long tab bars fade at the edge; the bottom bar leaves room; Punch and Field have one
  language choice.
- **C1** `frontend/e2e/file_links_49.spec.js`: a copied file address answers 401 signed out and 404 to another employee.
- **The tester's stack** (`hrms-audit`, 5215): `scripts/tester_stack.sh status | update | fresh` builds the code in this
  folder with the label `hrms.source` and says for each stack whether it runs that code. `AGENTS.md` tells the tester to
  check it first and to put the fingerprint in each report.
- **Test stacks:** the integration tests run with private webhooks allowed (the face stub), the browser tests without;
  each reset adds the next year's holiday list when the kept copy has none.

### Tester retest of 2026-12-18
- **Verdict:** of its 9 open items, 6 (contract registers and wages, discipline, e-sign, careers logo, manpower) failed
  because 5215 held the plain demo company, while the browser specs are written for the hrms-runs company (Shreeji
  India and UAE, Nexora IT, Pune Plant, Production and Quality). One (ATT-01) ran an old copy of the spec.
- **Fixed:** Devices shows one Add Camera button when there are no cameras; the Leave Register shows its People count
  also when nothing matches.
- **Tester stack:** `scripts/tester_stack.sh suite-data` backs up 5215 and loads hrms-runs' kept copy; AGENTS.md says
  to use it before a spec run. On it the 9 specs pass on 5215 (90 tests, code 8a7a069b30b2).

### As built (A6, malware scan of uploads, on 5195 2026-12-18)
- **Where:** every stored file goes through `filestore.write`, so the scan sits there (39 callers). ClamAV (clamd,
  INSTREAM) in a `clamav` service of the 5195 compose file; `CLAMAV_HOST` empty = no scan (test stacks, 5185 for now).
- **Infected:** refused with 422 "This file has a virus (name) and was not saved"; nothing is written.
- **Scanner down or unclear answer:** the file is kept but held (a `.held` marker beside it): reading it answers 409
  "waiting for its virus check". The `held_files_scan` job (every 5 minutes) releases clean files and deletes infected
  ones; it stops at the first 'down'.
- **Not scanned:** files the app made itself (generated letters, signed PDFs, F&F letters, the re-encoded profile photo)
  pass `scan=False`; so does the one-off encrypt/rotate pass.
- **Seen by HR:** System Health has a "Virus scan of uploads" card (Working / Not answering / Off).
- **Tests:** unit `test_malware_scan_49.py` (8, with a fake clamd); `malware_scan_49.spec.js` (health card; a virus
  test file refused where the scanner is on). Live on 5195: clean upload 201, EICAR refused 422.
- **Not on 5185 yet.** Needs about 1 GB of memory for the scanner.

### As built (C3, a smaller main script, 2026-12-18; on 5215 and the tester images, not yet on 5195/5185)
- **Before:** the main script was 6.0 MB (about 1.7 MB gzip) because about 85 pages and the texts of all ten languages
  were in it. **Now:** 909 KB (261 KB gzip), plus `vendor-react` 184 KB and a language chunk (150-260 KB) only for
  the signed-in person's language.
- **Pages:** every page but Login, Forgot / Set Password, Punch and My Dashboard is loaded when first opened.
  `<Routes>` and the shell's `<Outlet />` have a Suspense: the menu stays, the page shows a spinner for a moment.
- **Languages:** `src/i18n/messages/*.js` are unchanged; `src/i18n/areas.js` lists them in merge order and a Vite
  plugin (`languageChunks` in vite.config.js) makes `virtual:messages/<code>`. English is in the main script; the
  provider shows the app once the chosen language is loaded (no flash of English); offline, English shows.
- **Libraries:** `vendor-react` and `vendor-charts` are chunks of their own (cached between releases).
- **Tests:** i18n, languages beta, careers, learning, devices, leave register, file links (22) and the 14 phone specs
  pass on 5215.
- **Note:** a new message area must be added to `src/i18n/areas.js`.

### As built (face model address from the app, 2026-12-18; on 5195 only)
- **Before:** `FACE_MODEL_URL` / `FACE_MODEL_API_KEY` in `.env` won over the page and greyed its fields, so an address could
  not be changed in the app. **Now:** the address saved on Face Attendance → Model Connection wins in every environment;
  `.env` is only the default until one is saved. **Use Server Default** (shown once an address is saved and `.env` has
  one) goes back to it, with its key; the page names the default under the address.
- **The key stays with its address:** the `.env` key is used only for the `.env` address; a new address typed on the page
  gets no key until one is entered (the saved key was already treated this way).
- **Errors say where:** "The face model at <address> answered HTTP 502. Is its server running? ..."; the live link
  line says the same for 502/503/504. The API Key box says whether its key is saved here or comes from `.env`.
- Tests: `test_face_model_config.py` (3 for the new order), `test_sweep_time_site.py` (the key, a new address, back to
  the default), `test_model_link.py` (the 502 words), `face_address_ui.spec.js` (2).

### As built (one Face Models list, a central model, 2026-12-19; on 5195 only)
- **Before:** the default model was set on Face Attendance → Model Connection (app settings and `.env`), other models
  on Devices → Face Servers, and cameras on both pages: the same thing in two places. **Now:** one list,
  *Devices → Face Models*, with Edit, Make Default, New Secret and Remove. One active row is the default; it serves
  Face Attendance and every site without a model of its own. Face Attendance shows the default (name, address,
  online) and links to the list. Cameras are only on *Devices → Cameras*; Face Attendance takes its capture
  cameras from there. One snapshot component (`CameraSnapshot.jsx`) for both pages.
- **No fixed address:** with no model, Face Attendance and Cameras say "No Face Model Set Yet" and point to the list;
  Add Camera is off. The 5195 compose no longer needs `FACE_MODEL_URL_5185`.
- **Changed without a restart:** the live link re-reads the list every 15 s (one link per model address).
- **First start (migration `b7d9f1a3c5e2` + `face_model.adopt_settings`):** once per database, the address saved on
  the page (or else `.env`'s) becomes the default row (a row with the same address is marked, not copied), with its
  key (the `.env` key only for the `.env` address), live-view camera and `AIE_PROJECT_ID`; cameras with no model move
  to it; the live link keeps its place. A marker row stops a second run.
- **The rules on the list:** the address is checked (no metadata / link-local host, no password in it); one row per
  address and per name; a new address without a key drops the old key; the default can't be switched off, nor
  removed while other models are there; a model with cameras can't be removed; the first model is the default.
- **A central model shared by several HRMS:** Face Attendance's registered faces show only this company's people
  (an employee, or an e-mail on its domain). *Import Cameras* lists the model's cameras not added here and adds only
  the ones HR ticks. *Unknown Faces and Photos* on Face Attendance sets the unknown-faces rule (this company's domain
  or skip all) and the photo days (`.env` only the default).
- **Watchdog:** the AI Ecosystem project is a field on each model; the watchdog restarts the default model's.
- **Removed:** `/face/cameras*` (list, add, remove, retry, snapshot) and the address fields of `PUT /face/settings`.
- **Later, on the model (Attendence project):** a key per HRMS, so each HRMS gets only its own detections.
- **Punch picture fix:** Attendance's face picture showed only its alt text: the blob address was freed as soon as it
  was set (the effect re-ran on its own state). One hook, `services/useBlobUrl.js`, now serves the Attendance, Camera
  Log and Not Matched pictures; `devices.spec.js` sends a real JPEG and checks the picture really loads.
- **Add Camera, a camera the model already runs:** the model's 409 "already added" no longer stops it: the HRMS finds
  that camera in the model's list (`camera_status.camera_key`, the password and port written any way) and uses it; one
  already here says so on the address field.
- **Cameras, live:** every camera's picture can be open at once (Show All Pictures), refreshed each second while the
  tab is shown (Live · time); Big View (`CameraViewer`, on `<body>`) fills the screen with zoom 1-3× (+/-, Esc).
  Each card names its last face today (`last_seen`). A punch names its camera, also one from before the camera was
  added here; the face picture shows time and camera, beside its button and never cut off by the table.
- **"Platform camera N" punches:** the model names a camera it was given on `/ws/cv` "Platform camera N". Punches it
  sent before the HRMS had that camera now move to the HRMS camera (`device_service.link_earlier_punches`): when
  Add Camera adopts it, when it is imported, and once per run in the minute camera check. Only with one face model
  (with two, the same name could be the other's camera).
- **Live View Camera is picked, not typed:** Face Models → Edit lists this model's cameras (Devices → Cameras) or
  the model's own `CAMERA_URL`; `face_servers.live_camera_id` (migration `c3e5a7b9d1f4`). A picked camera replaces
  a typed address; a camera removed here clears it; an older typed address can be kept.
- Tests: `test_face_model_config.py` (7), `test_sweep_time_site.py` (address, default, import picking, options,
  status, earlier punches, live camera pick), `test_camera_errors.py`, `test_model_link.py`,
  `test_face_watchdog.py`; `face_models.spec.js` (4).

## 50. The sidebar in two spaces, and Settings behind a gear (plan 2026-12-19, step A approved)

The plan, with a clickable mock-up and the research behind it (Zoho People, greytHR, BambooHR, Keka, NN/g, GitLab):
https://claude.ai/artifact/57NZ1MsgVMtZsABmNYZ4bW. HR saw 82 links in one list of 4 headings; "Workforce" alone held 42.
The user's decisions: the spaces are called My Space / Manage; managers get Manage; Settings comes in two passes (links
to setup where it is today, real settings pages later); pins are saved on the server.

- **A. Two spaces and new groups (built 2026-12-19; on 5195 the same day, frontend only, rollback image `hr-frontend:before-sidebar-a`):** `Sidebar.jsx` keeps one list (`navItems`);
  each page has its group in My Space (Home, My Work, My Pay & Papers, Grow, Company) and/or Manage (Home, People,
  Hiring & Onboarding, Time & Attendance, Pay & Compliance, Performance & Learning, Workplace, Insights, Settings).
  A page in both shows in Manage only with its team or HR permission (`manageNeeds`). Employees see no switch; HR
  starts in Manage, others in My Space; a page only in the other space shows that space. Groups open and close
  (kept per person in this browser); the open page's group opens itself. The name at the bottom opens a profile menu:
  My Profile, Sign-in Security, Privacy, Stand-in While Away (approvers), Leaving the Company, Change Password, Sign
  Out. Setup pages sit in one Settings group until step B. Addresses are unchanged; Ctrl K lists every page
  (`visiblePages`). Employees no longer see Documents (its letters are in My Documents); Access Review is in Manage ›
  People for managers and HR (managers confirm their team there); Workflow's menu item is HR's (a manager's Stand-in
  is in the profile menu). 18 new labels in 10 languages. Found in the Chrome check and fixed: two quick group clicks
  kept only the last; sign-out now clears the page data cache, so the next person on that browser sees none of it.
  Tests: `e2e/sidebar_spaces.spec.js` (6 desktop + 1 phone); menu helpers `openMenu` / `openProfileMenu` in
  `e2e/fixtures.js`; 12 specs that clicked menu links updated; on 5215: 92 passed (1 old-data failure in
  discipline_43b, fixed: its afterAll now closes its cases).
  Full suite 2026-12-19/21: unit 2561 passed; integration 475 passed, 2 failed (the AI server
  ollama.datavivservers.in unreachable); hr_only 39 passed. The browser run stopped at 426/752 when the machine
  restarted overnight; its one real failure, a11y colour contrast on every HR page, was the group counts in
  `text-slate-400` (#5f6b7d on the dark menu, about 3:1), now `text-slate-300` (12.7:1); on 5195 2026-12-21
  (rollback `before-a11y-fix`). The 14 failed files rerun on 5215: 124 passed. Fixed 2026-12-21: while permissions
  loaded after a page load, HR briefly saw the employee menu. Now the menu shows a grey placeholder (`nav-loading`,
  `aria-busy`) until `/api/auth/me` answers (`meChecked`). On 5195 with step F. A second browser run on 2026-12-21
  stuck at 157/752: the Docker VM (7.6 GB) ran out of memory with all four stacks, the infra stack and a second
  Playwright run going at once. 5185 was slow to answer for about 5 minutes. The run was stopped. Since then, 5215
  is stopped during a full run and the suite stack is stopped after it.
- **E. The menu follows the kind of company (approved and built 2026-12-19; on 5195 the same day, rollback images `hr-backend:before-company-kind` / `hr-frontend:before-company-kind`):** root picks each company's
  kind in System Console → Add / Edit Company: Factory, Office, IT & Software or All Features. The kind switches
  feature modules on or off (Factory Floor, Face & CCTV, Contract Labour, Manpower Plan, Gate & Visitors, Field
  Staff, Project Timesheets, Goals & Check-ins, Interns, Hiring, Learning, AI), kept in `legal_entities.rules` next
  to `pay_mode`; root can switch any module. The menu, Ctrl K and dashboard links hide modules that are off, using
  the cloud plan's `modules_off` check (34 D), one list; HR sees what is on in any company they cover. Data is kept.
  The server refuses a module only when it is off in every company. Existing companies start as All Features. The
  kind fills in pay mode and the new-site punch (Factory: attendance pay, face; Office / IT: fixed pay, button).
  *Backend as built (2026-12-19):* `services/company_kind.py` holds the one list (12 modules, presets, pay mode);
  `GET /api/system/company-kinds`; root's company add / edit take `kind` and `modules_off`; `/api/plan` adds
  `company_off` (apart from the cloud's `modules_off`); HR sees both on `/api/org/entities` and gets a 403 if it sends
  them; `plan_gate.py` answers 403 `module_off_company` for a module off in every active company (10 s cache, cleared
  on a company change) and `check_ai` follows "ai". Tests: `tests/test_company_kind_50e.py`.
  *Frontend as built:* `services/plan.js` `MODULE_PATHS` has every module and `hiddenByPlan` reads `company_off`
  (the cloud's `modules_off` only in cloud mode); `components/ModuleOff.jsx` shows "Not Switched On" around the routed
  page in `Layout.jsx`; dashboard and Punch links to off pages hidden; System Console Add / Edit Company: "What Kind Of
  Company Is This?" cards, a switch per module (page names from `navItems`), "Changed" marks, pay mode filled on Add,
  a kind chip in the list; Add Site pre-selects Factory / Office from the kind; Organisation shows the kind and what is
  off. Also fixed: on Add Company, By Attendance looked chosen while pay mode was empty. Tests: `e2e/company_kind_50e.spec.js`
  (4; makes a test root inside the backend container, never on 5185, switched off at the end); on 5215 56 passed
  with sidebar, smoke, okr, timesheets, contract labour, shifts, devices and face models. Not done: background jobs
  of a switched-off module (e.g. timesheet reminders) still run.
- **F. A modern look (plan 2026-12-19; Calm Light approved 2026-12-21; preview with 3 looks in the artifact):** today has a dark
  navy menu, 7,156 fixed slate classes, 1,220 brand, 2,293 status colours and no dark mode. F1: slate / brand / white /
  status colours in `tailwind.config.js` point to CSS variables (`rgb(var(--x) / <alpha-value>)`), today's values in
  `index.css`, charts read the tokens; no visible change (screenshots identical). F2: the chosen look's values and the
  shared classes restyled (recommended Calm Light: light menu, indigo accent, borders not shadows). F3: key screens
  polished. F4: dark mode (Light / Dark / System in the profile menu, saved per person). F5 (optional): a company's
  colour and logo set by root. WCAG AA contrast check on every token pair at each step.
  *Approved 2026-12-21 with Calm Light* (Inter kept; F4 and F5 later, ask first). F1 + F2 + F3 built and on 5195
  2026-12-21: rollback images `hr-backend:before-calm-light` / `hr-frontend:before-calm-light`. 5185 is not touched.
  Nothing is committed. On the built 5215 image: look, smoke, sidebar, a11y, punch and sweep_leaves passed 45 of 45
  on desktop and 8 of 8 on phone.
  *F1 as built:* every step of `slate`, `brand` and `ink` in `tailwind.config.js` is `rgb(var(--slate-500) /
  <alpha-value>)`, with the channel triples in `index.css` `:root`. White and the status colours are not tokens yet (F4).
  Charts and maps read the tokens through `services/themeColors.js` `cssColor('--brand-600')`, because SVG attributes
  can't use `var()`. Checked: 72 of 72 computed colours were the same before and after on three pages.
  *F2 as built:* the Calm Light values.
  - Neutral greys: slate-50 #f7f7f8 … slate-900 #18181b. Slate-400 #5f5f6b and slate-500 #565661 stay ≥ 4.5:1 on white.
  - Indigo brand: brand-600 #4f46e5, brand-700 #4338ca, brand-50 #eef0ff.
  - Ink: #0c0c0f to #1c1c22.
  - The theme colour in `index.html` and the manifest is #4f46e5.

  Shared classes:
  - `.card`: white, slate-200 border, 14px radius, no shadow.
  - `.btn` and `.input`: 10px radius.
  - `.table-head`: 12px, slate-500 on slate-50, not upper case.
  - The modal backdrop: slate-900/40 with blur.
  - `shadow-pop` is softer.

  Restyled:
  - Sidebar (classes only): white with a slate-200 border; a segmented My Space / Manage switch; the active item
    brand-50 / brand-700.
  - Login hero: light brand-50 with soft gradients.
  - System Console and its sign-in: stay dark on purpose (`bg-ink-950`).

  Tests:
  - `scripts/check-contrast.mjs` reads the tokens from `index.css`, checks 29 text/background pairs (exits 1 on a
    failure) and lists light-text warnings in the screens.
  - `e2e/look_50f.spec.js`: the menu, active item, card, button, table head, theme colour, 10 screens with no console
    errors, and axe colour contrast on the menu and top bar for HR and an employee, desktop and phone. Every colour
    is read from the tokens.
  - qa37 specs: the leave card is now found by its testid, not `div.rounded-xl`.

  *F3 as built (class-level only: no text, testid, aria, route or behaviour changed):*
  - **Shared:**
    - a `.chip` class;
    - EmptyState: a slate-100 circle;
    - a two-tone spinner;
    - the hiring Badge uses `.chip`;
    - the tab-bar fade follows its surface (`--tab-cover`).
  - **Employees:**
    - The Department column broke mid-word ("Productio n"). The cause was `[overflow-wrap:anywhere]` in an auto-width table; it is now `break-words` with a min and max width. The same fix went into the Leaves type cells and the Attendance place/shift cells.
    - 40px touch targets on phone.
  - **Attendance and Leaves:** stat tiles, status chips, tables with one-line dates and times and right-aligned numbers, Leaves tabs as a white pill on a slate-100 track, and tinted Approve / Reject buttons. The year-end form is no longer squeezed on phone.
  - **Dashboard and My Dashboard:** one stat-tile look and tidier lists. Chart axes and grid come from the tokens. "Idle Hours" was a 1.4:1 line and is now slate-400 and dashed. The trend lines are darkened to 3:1.
  - **Payroll and the run:** soft chips, right-aligned tabular amounts, larger buttons.
  - **Inbox:** row hover, and 40px buttons on phone.
  - **Punch:**
    - Disabled Punch In is a readable grey; before it was a washed-out green.
    - With no camera the box is shorter, so the help text stays above the tab bar.
  - **Contrast:** 13 light-text spots fixed (dashes, icons). 4 decorative icons are left, marked `aria-hidden`.
  - **Tests (5215 API, dev server, one worker):**
    - People, time, leaves and sweeps specs: 185 of 186 passed. The one failure, `sweep_leaves` "a month is finalised before it ends", logged attendance on Sunday on a Monday. It now uses the last weekday, and its early-month skip is in `scripts/allowed_skips.txt`.
    - Dashboard, inbox, punch, payroll and salary specs: 26 of 27 passed on desktop. The failure is the manifest test, which fails only on the dev server.
    - Responsive and phone specs: 6 + 8 passed.
    - axe found no violations on any polished page.
- **Scroll and layout fixes (2026-12-21, from the owner's AI Assistant screenshot):**
  - **What was wrong:** on the AI Assistant a long chat scrolled the whole page. The menu was cut off, empty space
    was left below, and every streamed word pulled the reader back down.
  - **Three causes:**
    1. `scrollIntoView` moves the window too.
    2. Screen-reader text (`sr-only`, which is `position: absolute`) inside a scroll box that is not `relative`
       escapes the box and stretches the page.
    3. A fixed `calc(100dvh - …)` height ignores banners.
  - **Fill mode** (`Layout.jsx` `FILL_PAGES`: `/llm-query`, `/hiring/conversations`):
    - The shell is `h-dvh` and only `main` scrolls; `main` is `relative`.
    - The chat list scrolls itself. It follows new text only while the reader is at the bottom; otherwise a
      "Jump to Latest" button shows (`ai.latest`, 10 languages).
    - Hiring Conversations lost its `calc()` height (it now uses `flex-1` with a 20rem minimum).
  - **Every page** (`components/PageScroll.jsx`):
    - A page opened from the menu starts at its top; Back / Forward and `#links` keep their place.
    - While a dialog (`.modal-backdrop` or `aria-modal="true"`) is open, the page behind does not scroll. The lost
      scrollbar's width is padded, so nothing jumps.
    - The Leaves and Performance tab strips scroll sideways only (`showInStrip`), not the page.
    - 38 in-page scroll boxes, including the menu, the notification list and the report column pickers, are now
      `relative`, so their hidden text cannot stretch a page.
  - **Tests:**
    - `e2e/ai_layout.spec.js`: a long chat, Jump to Latest, a short window, phone, and 16 main pages not stretched
      (desktop and phone).
    - `e2e/page_scroll.spec.js`: the menu opens a page at its top, a dialog holds the page still, Conversations
      fills the screen.
    - `crawl_all.spec.js` gained a `tall` check (anything below the app shell, with the culprit) and `CRAWL_QUICK=1`
      (pages only, no axe or dialogs).
    - The first quick crawl, as HR on desktop and phone over 129 pages, found one page: Conversations, where
      "10 unread" screen-reader text was 900px down. It is fixed.
    - On 5215 (build c562d5db4d68), with one worker:
      - Related specs passed: 155 of 155 on desktop and 11 of 11 on phone. They were page_scroll, ai_layout,
        sidebar_spaces, smoke, look_50f, responsive, performance, leave_extras, hiring_interviews, careers,
        report_builder and a11y.
      - The quick crawl as HR and as an employee, desktop and phone, about 130 pages each: no `tall` and no
        `sideways` findings.
  - **On 5195 2026-12-21** (rollback `hr-backend:before-scroll-fix` / `hr-frontend:before-scroll-fix`). Checked in
    Chrome:
    - A real AI answer scrolled only inside the list. The window stayed at 0 and the page height equalled the
      screen, with the MFA banner showing.
    - Conversations ends on screen.
    - Opening a page from the menu starts it at its top.
    - The search dialog locks the page and unlocks it on Esc.
    - No console errors.
    - 5185 is not touched.
- **B. Settings ⚙** (next, after an OK): a /settings page with its own side menu in 8 sections and search.
- **C. Pins and a slim menu**, **D. real settings pages** for setup now in buttons and tabs (optional).

## 51. The AI Assistant knows the app, keeps chats, reads files and takes voice (2026-12-21, asked by the user)

The user's screenshot: asked to help with updating the leave policy, the assistant said it was "not possible" and
sent them to a "Policy management section", which does not exist. They then asked where policies are managed,
whether a chat can be continued later, whether documents and photos can be attached, whether context can be given
by voice, and whether the assistant knows every module. The five answers (checked in the code) and what was built
for each:

- **A. It named a page that does not exist.** It had 141 tools and no map of the app.
  - `frontend/scripts/build-app-map.mjs` reads the menu (`Sidebar.jsx` `navItems`, the group names, `plan.js`
    `MODULE_PATHS`) and writes `backend/app/ai/app_map.json` (86 pages); `--check` fails when the menu changed and
    the map did not. `backend/app/ai/app_notes.json` says, for every page, what it is for, the words people search
    with (English and Hinglish) and, for 52 pages, the real steps of a task (86 tasks).
  - `services/app_map.py`: `pages_for(db, user)` (the menu's own rules: permissions, `manageNeeds`, modules that
    are off, the kind of company), `find(db, user, text)` (by words, no model), `mentioned(pages, answer)`.
  - Each question: the pages that fit (`AI_PLACES`, 4) are written into the model's instructions under "Where
    things are", with the rule: name a page only as written there; if it is not listed, say you are not sure;
    never make up a page, menu or section name.
  - The pages an answer names come as a `links` event; the chat shows them as "Open HR Policies" buttons.
  - `GET /api/app/pages?q=` and the MCP tool `search_app_pages` (tool 142) give the same list to the model and to
    outside AI apps.
- **B. "Not possible" for "updating".** Change tools were offered only for exact words; "updating", "modify",
  "revise" and "amend" missed, so only read tools were offered.
  - `ACTION_VERBS` now also match their "-ing" form and 20 more verbs (modify, revise, amend, rename, replace,
    extend, reschedule, activate, revoke, reset…), more Hinglish (badalna, sudharo, karna, chahta…), Hindi and
    Urdu in their own letters, and the Arabic nouns people ask with (تعديل, تحديث…). A question in Bengali to
    Malayalam letters, for which there is no word list, never rules a change out.
  - Never the "-ed" form: "show approved leaves" is a state, not a request. Nor "-ing" where it is a noun
    (settings, closing balance, onboarding, hiring).
  - A change is still only proposed: the person sees the Approve card.
- **C. A chat was lost on reload or New Chat.** Now saved.
  - Tables `ai_conversations`, `ai_messages`, `ai_attachments` (migration `d5f7a9c1e3b6`). The question is kept
    before the answer starts; the answer with its steps, time, page links, an Approve card or a document card when
    the stream ends, also when the person presses Stop.
  - `POST /api/llm/query/stream` takes `save` and `conversation_id`; in a saved chat the server reads the history
    itself. The first event is `conversation {id, title, created}`. Without `save` nothing is kept (the old way).
  - `GET /api/llm/conversations?q=` (titles and what was said), `GET / PATCH / DELETE
    /api/llm/conversations/{id}`. A person opens only their own chats; another id is 404. HR still sees each
    question and answer as a trace under AI Insights (AI-4), as before, and the switch's text says so.
  - The page: a Chats list (a rail from 1280px, a drawer below) with search, day groups, rename and delete;
    `/llm-query?c=<id>` opens a chat.
  - An Approve card's answer goes on in the chat it was shown in; an old card reads as Expired.
  - Kept `AI_CHAT_DAYS` (90) after the last message, at most `AI_CHAT_MAX` (300) a person; the daily AI job
    deletes the rest. The "my data" download carries `ai_chats.json` and the attached files.
- **D. No files or photos.** Now up to 3 a message, 8 MB each: PDF, Word, Excel, CSV, text, JPG, PNG, WebP.
  - `POST /api/llm/attachments` checks the file by its content (not its name), scans it for viruses and stores it
    encrypted (`stored_documents/ai_chat`); with the scanner down the file is held and cannot be read yet.
  - Text is read at once (pypdf, the Word and Excel readers). A photo or a scanned PDF is read by the vision model
    on the company's AI server when the question is sent ("Shows: …", then all its text); the stream sends a line
    every 15 seconds meanwhile so no proxy drops it.
  - The model gets the text beside the question, inside file marks, as data and never as instructions. A long file
    gives its beginning and the parts that share words with the question (`AI_ATTACH_PROMPT_CHARS`, 4500); fewer
    tools and less history are sent with it. A follow-up question still sees the chat's last files.
  - The file's text is not written to the trace. Only its owner can open or remove a file. A file never sent is
    deleted after a day.
- **E. No voice.** A mic button types what the person says into the message box (the browser's speech service:
  Google in Chrome, Microsoft in Edge). It never sends by itself. A first-use notice says the voice leaves the
  company's server and not to speak passwords. Ten languages.
- **HR's switches** (AI Settings → Chat Features): Save Chats, Attach Files, Voice Typing, each on until switched
  off (`ai_chat_history`, `ai_chat_files`, `ai_chat_voice` in app_settings; `GET /api/ai/model` tells the page).
- **Tests.**
  - Backend unit suite: 2657 passed. New: `test_ai_chat_51.py`, `test_app_map.py` (48), `test_app_pages_51.py`,
    more in `test_ai_agent.py`.
  - On the tester stack (5215, one worker): 70 of 70. `ai_chats` (14, the API scripted), `ai_chat_api` (6, the
    real backend), `ai_agent`, `ai`, `ai_layout`, `ai_insights`, `ai_apps`, `hiring_ocr` (38 on desktop); the
    phone tests of `ai_chats`, `ai_layout`, `page_scroll` (4); `page_scroll`, `sidebar_spaces`, `smoke`, `a11y`,
    `look_50f` (28).
- **On 5195 2026-12-21** (rollback `hr-backend:before-ai-chats` / `hr-frontend:before-ai-chats`; 5185 not
  touched). Checked in Chrome as HR, with the real model (qwen2.5:7b):
  - "I need help with updating the leave policy": it offers to help. Asked what the Leave Carry Forward policy
    says, it read the policy and answered from it. Asked to change it, it showed an Approve card.
  - "Where in the HRMS do I change a policy?": "HR Policies" under "Manage › Workplace" with the real steps, and
    an "Open HR Policies" button.
  - After a reload the chat is in the list, opens with its answers and goes on. Rename and delete work.
  - A PDF of travel rules: "₹4,000 per night in metro cities". A photo of a bill: "₹225.00" (40 seconds, read by
    the vision model).
  - The mic's first-use notice shows. The three switches show in AI Settings. The window never scrolls; no
    console errors.
- **Found in that check, fixed in the code, on 5195 with the next build (section 52):**
  - **A wrong record on the Approve card.** Asked to change the Leave Carry Forward policy (id 2), the model
    proposed `update_hr_policy` with policy id 5, and the card showed only "Policy id 5". It was declined.
    - A change whose id nothing in this question showed is no longer proposed. Ids count when a tool result of
      this question showed them, when the person typed them, when they are the person's own, or when the page has
      that record open.
    - For a guessed id the agent reads the list itself (`FINDERS`: policies, pending leaves, corrections, claims,
      advances, goals, tasks, shifts, departments and more; a person is found by name). When the person's
      question names one record of that list with no doubt, that record goes on the card: its whole name is in
      the question, or a word only it has is and they wrote the whole name before. Not when the question also has
      a word of another record, when two records share the name, or when the name is part of another's.
      Otherwise the model gets the list and is told to pick by name, or to ask.
    - Replayed against the real model (qwen2.5:7b): the same three messages now end in the card "Policy: Leave
      Carry Forward (id 2)".
    - The card names the record it was found with: "Policy: Leave Carry Forward (id 2)", "Leave: Asha Singh
      (id 31)". When two lookups gave the same number, the tool that fits the argument decides; in doubt the
      number stays.
    - A model that keeps guessing ends with a plain sentence, not an empty answer.
  - **It asked the person for "the ID of the leave policy".** The instructions now say: never ask for an id;
    people know names; find the record with a read tool and say what you found by its name.
- **Found on the way:** the AI server runs qwen2.5:7b by default (`OLLAMA_MODEL`), a small model: it is why file
  text is capped at 4500 characters and why it guessed an id. The same server has gemma4:26b and qwen3.5:9b
  (256k context, tools); HR can choose one under AI Settings. Larger models answer more slowly without a GPU.
- **Not built, waits for an OK:** who sees AI Insights, old pending approvals, policy scope by entity, an own
  model server.

## 52. AI help on pages: one sparkle icon in the top bar (plan G, 2026-12-21, approved)

The user asked where people need the AI and to put it there. Plan G (artifact "AI help on pages") was approved
with one change: **on a page there is only a sparkle icon**. So no "Ask AI" text, no shortcut chip and no helper
buttons on the pages; everything else is inside the panel the icon opens.

- **A. What the person sees.**
  - One icon button (lucide `Sparkles`) in the top bar, just before the bell. Screen readers read "Ask AI"; Alt+A
    opens and closes it. It shows on 17 pages (Dashboard, Inbox, Payroll, Tax, Leaves, Attendance, Timesheets,
    Expenses, HR Policies, Help Desk, Performance, Hiring, Employees, Analytics, Reports, Compliance, Exits) and
    only for people who may use the assistant. Not on the AI Assistant page itself.
  - The panel: beside the page from 1280px (the page gets narrower, the window never scrolls), a drawer from the
    right from 640px, a full sheet above the tab bar on a phone. Header: New Chat, Open Full Chat, Close.
  - A context line, "On: Leaves" or "On: Employees · Asha Singh", with × "Don't Use This Page".
  - An empty chat offers up to three questions for that page, by who is asking: the person in My Space, a manager
    in Manage, HR in Manage (`components/ai/pages.js`; 10 languages). One tap asks.
  - The same chat code as the AI Assistant page (files, voice, steps, Approve cards, page links, feedback): the
    page and the panel show one chat, and it stays while the person moves between pages.
  - A foot note: "Answers use only what you are allowed to see. HR can review questions and answers."
  - While a file is read the status says "Reading: <file>…", not "Checking the records".
- **B. The AI Assistant is for everyone HR allows**, not only HR.
  - AI Settings → Chat Features → **AI Help For Everyone** (`ai_chat_everyone`, on until switched off). Off: only
    people with `ai.query` (HR). `GET /api/ai/model` says `allowed`; every `/api/llm/*` route answers 403 "The AI
    Assistant is not switched on for you. Ask HR to switch it on." to the others.
  - The menu item shows by that answer (`when: 'ai'` in `Sidebar.jsx`, in both spaces under Home); the route lost
    `adminOnly`. An employee's and a manager's tools are their own (`EMPLOYEE_TOOLS`, `MANAGER_EXTRA`), each call
    with the person's own token, so the API's own rules decide what they read.
- **C. The page of a question** (`services/ai_page.py`).
  - The request's `page {path, space, record}`. The path is kept only when it is one of the person's own pages
    (`app_map.pages_for`); anything else is dropped without an error. `record` (employee, payroll month, policy,
    vacancy, applicant, leave request) is told to the model as data and is never a grant.
  - The model is told where the person is and not to send them to the page they are on.
  - **Tools by page.** Each listed page has its tools, the person's own and the ones for work for others; the
    space decides which lead ("Payroll" in My Space: payslips; in Manage: the payroll run). They lead when the
    question is about the page; otherwise the question's own tools lead and two of the page's still fit.
  - A page that registered what is open (`useAiRecord`): the employee profile, the payroll month, an opened
    policy. That record's id counts as known for the id guard of section 51.
- **D. New tools.** `get_my_payslips` (tool 143, `GET /api/payroll/me`: the person's own finalised payslips, the
  newest first; before it "why is my pay lower" had nothing to read). Managers also get `list_open_vacancies` and
  `list_applicants_by_stage`: the API already keeps a manager to their own vacancies.
- **E. On the way.**
  - The id guard and the named Approve card of section 51 are in this build.
  - A model server that does not answer is not asked again for 20 seconds (`ai_model.DOWN_SECONDS`), with a
    5-second connect limit: the icon's first check cannot hold a page.
  - **Policy search by words.** `GET /hr-policies?search=` matched the whole text, so the AI's "carry-forward"
    found nothing and it said there was no such policy. Now every word must match (hyphens and underscores split
    words; "policy", "rules" and the like are not searched), and when no policy has all the words, any of them.
  - **Whose records.** Alice asked for Bob's salary; the model read her own (`get_my_salary_structure`, her own
    token: nothing leaked) and called it Bob's. A `get_my_…` / `list_my_…` result now says whose it is, and the
    instructions say: never present the person's own records as anyone else's; for another person's pay, say only
    HR can help. Replayed with the real model: "I can only show Alice's own salary details…".
  - **The answer's language** is now said in the instructions from the question's letters and Hinglish words
    (`agent.tongue`): "What is my salary?" had come back in broken Hindi.
  - `GET /api/ai/model` gives the model's name, and why it is down (with the server's address), only to people
    with `ai.query`: everyone's top bar asks it now.
- **Tests.**
  - Backend unit suite: 2667 passed before the last fixes; the AI groups after them: 184 passed.
  - `e2e/ai_panel.spec.js` (13 on desktop, 1 on a phone; the API scripted). On the tester stack (5215, one
    worker): ai_panel 13, then 66 more on desktop (ai_chats, ai_chat_api, ai, ai_agent, ai_layout, ai_insights,
    ai_apps, hiring_ocr, page_scroll, sidebar_spaces, smoke, a11y, look_50f) and 5 on a phone; after the last fixes
    42 again (ai_panel, ai_chats, ai_chat_api, ai, ai_agent, smoke).
- **On 5195 2026-12-21** (rollback `hr-backend:before-ai-panel` / `hr-frontend:before-ai-panel`; 5185 not
  touched). Checked in Chrome with the real model:
  - HR on Leaves: the icon before the bell, nothing else on the page; the panel beside the page with "On: Leaves"
    and three questions; Alt+A opens it. "What is our leave carry-forward policy?" answered from the policy.
  - On Attendance the chat stayed and the line said "On: Attendance"; "Who is late today?" named the 8 the page
    counts. × gave "Not using this page"; Open Full Chat opened the chat on the AI Assistant page, in the list.
  - Alice (employee, 5215): the icon and the AI Assistant in her menu; her own questions; "How many leaves do I
    have left?" matched her balance cards. No console errors.
- **Known:** the small model (qwen2.5:7b) still slips in wording (it once called 6 sick days "casual") and writes
  ids beside names. The translations of the new texts are not reviewed by native speakers. RTL and screen
  readers were not checked by hand.
- **Not built, waits for an OK:** who sees AI Insights, old pending approvals, policy scope by entity, an own
  model server; a consent line about the assistant in the privacy texts.

## 53. Company setup checklist by the root, System Console fixes, app UI quick wins (2026-12-21, S1+S2 approved)

The user wants one HRMS for factories, small offices, firms, IT, shops, sites and Gulf companies: when the root
(System Console) sets up a company it answers a checklist, and each company then sees only its own pages.
Plan §53 v2 was approved ("Haan suru kro") for steps S1 + S2 with these defaults: the root decides what is
available and HR keeps the values inside; a module off is only hidden, never deleted; server addresses and keys
stay root-only; limits warn at 90% and block new additions at 100% (S4); existing companies stay "All Features"
until set up. In parallel: the System Console fixes SC-01..07 and the app quick wins of `docs/UI_AUDIT_2026-12-21.md`.

- **A. The profile** (`services/company_profile.py`, kept in `legal_entities.rules.profile`).
  - 17 questions: kind, size, sites, Indian states, workforce, attendance, shifts, overtime, pay, expenses, people
    features, performance, approvals, languages, language for new people, sign-in, AI.
  - 8 presets: Small Office, Office/Firm, IT/Startup, Factory India, Gulf, Retail, Construction, All Features.
  - `derive` turns the answers into modules on/off; the root can still switch single modules (`profile_on` /
    `profile_off`). `company_kind` gained 16 menu-only modules (payroll, expenses, performance, surveys, helpdesk,
    assets, relations, shifts, feed, journeys, probation, benefits, tax_in, insights, esign, orgchart) and the kinds
    Firm, Retail & Shops, Construction & Sites. Menu-only: the API routes stay; only the menu hides them.
  - Pages per role for each preset (HR / manager / employee): Small Office 42/21/14, Office/Firm 56/31/19,
    IT 67/40/27, Factory India 64/34/20, Gulf 58/30/19, Retail 53/28/17, Construction 58/30/18, All 78/45/28.
- **B. Routes** (root only): `GET /api/system/profile-catalog`, `GET|PUT /api/system/companies/{id}/profile`,
  `POST …/profile/preview` (saves nothing). A save is audited as `company_setup_saved` with before and after.
  A new pay answer sets the company's salary mode once (fixed → Fixed Monthly, the others → By Attendance); a
  mode changed later in Edit Company is not overwritten by the next save.
- **C. What the company sees.** `/api/plan` `company_off` hides the menu items (`plan.js` `MODULE_PATHS`, the
  app map follows). `/api/plan` `languages`: a signed-in person's language menu offers only the company's
  languages (English always, and the person's current one). A new employee gets the setup's language for new
  people (English there keeps the browser's choice).
- **D. The checklist** (`pages/system/CompanySetup.jsx`, `SetupParts.jsx`): Start (presets, one suggested) →
  Company → Country & Rules (India only) → Work & Attendance → Pay → People → Languages & Sign-in → AI → Review.
  Review shows page counts and the three menus, what is hidden ("data stays"), single-module switches with
  "Changed" chips, and the answers with Change per step. Companies show "Complete Setup" or the preset name; Add
  Company goes on to the checklist; Edit Setup opens on Review.
- **E. System Console fixes.** SC-01 turning off a company, site, Admin or root asks first and names it; SC-02 all
  console dialogs on the shared Modal (Esc, focus, Tab trap); SC-03 load errors with retry, skeleton rows, empty
  state; SC-05/06/07 44 px targets, one date format, brand colours, `<bdi>` names, logical classes; SC-08 part:
  Audit search, "Failures Only", "Show Older Entries". The console was split into one file per tab.
- **F. App quick wins** (audit IDs).
  - Shared `Modal`: Tab trap, only the top dialog takes Esc/Tab, `size`, `subtitle`, `footer`. `useConfirm()`
    replaces every `window.confirm` but `confirmDiscard`. About 20 home-made dialogs moved onto the shared Modal
    (UI-007/008/041/042).
  - New shared `Tabs` (roles, arrow keys mirrored in RTL, one tab stop, scroll into view, 44 px on phones) on 47
    pages (UI-005/006/027/040).
  - Touch targets: bell, Inbox checkboxes and buttons, Assets links (UI-010/011/038/043).
  - RTL: ~120 class names to logical ones in 36 files, numbers and names isolated, arrow icons mirrored in
    Arabic/Urdu (UI-003/004).
  - HR Attendance: the day's register first, paged at 100, warnings folded; leave bars show days left in brand
    colour and the Dashboard uses the Leaves names; headings; employee Inbox empty text; `/integrations` 400 shown
    as an empty state; report download errors readable; scrolling tables reachable by keyboard; "Added by you".
- **Not yet applied** (stored in the profile only): approvals, sign-in methods, the per-company AI choice, look
  and format. Next steps need the owner's OK: S3 HR first-run checklist, S4 modules and limits, S5 health
  dashboard, S6 central settings. UI audit items left: translating 93 pages, ~22 more home-made dialogs, plurals,
  remaining Title Case, phone cards and top bar, employee dashboard, colour clean-up.
- **Tests.**
  - Backend unit suite: 2680 passed. New `tests/test_company_profile_53.py` (7).
  - Full browser suite on hrms-runs (tester images): 830 passed, 5 failed, 7 skipped. Two were real bugs from
    the dialog move (KiosksModal lost its `useEffect` import, so the pair code crashed the page; LocationsModal
    lost `X`); two specs still looked for the old button and heading (Xero tab, Leaves heading); hiring_ocr
    passed on rerun; face_models now waits for the server's save. After the fixes: 34 passed on rerun
    (face_models, kiosk, integrations_xero, langs_beta, organisation, office_45_ui, system_setup_53,
    ui_tabs_dialogs, company_kind_50e).
  - On 5195 2026-12-21 (rollback tags `hr-backend:before-53` / `hr-frontend:before-53`); not on 5185; 5215 still
    on 4f33b41 for the tester's round.
  - Chrome on 5195 with the root (2026-12-22): presets, step list, Review counts (IT 67/40/27, one module on: 68),
    module switch with "Changed", Save with toast, Audit `company_setup_saved`. Fixed on the way: India needs a
    state, and Save from Review jumped to Country & Rules with the error below 36 states and the page scrolled to
    the top: a long list now shows its error under the help, and a jump to a step with errors keeps the focus on
    the error. A set-up company showed "All Features" twice (kind and preset): now the preset, plus "N off" when
    something is off. Dataviv on 5195 saved as All Features with Haryana (nothing hidden). system_setup_53 10/10.
- **2026-12-22 follow-ups (the owner's "ye sare kro").**
  - Employees: "Create User" is now "Add Employee" (page, dialog, AI page notes, specs). Payroll opens on Run
    Payroll for HR (`?tab=one` is the one-person form; Monthly Inputs still opens a person there).
  - Integration suite 515 passed, 1 failed: `test_everyone_can_see_which_model_answers` expected the model name
    for alice, which section 52 hides on purpose; now `test_only_hr_sees_which_model_answers` (7/7).
  - Payroll/Employees specs on hrms-runs: 113 passed. Chrome on 5195 as HR: Payroll, Add Employee (focus, Esc),
    Leaves tabs, Attendance (register first, warnings folded), Kiosks dialog: no console errors.
  - Codex's round of 21 December (§49-§52): 87 passed, no findings. 5215 updated to this code, AGENTS.md has §53.
  - **5185 updated 2026-12-22 11:32** with §49-§53 (backup hrms-backups/5185/hrms-20261222-113104; rollback tags
    `hr-*:before-rel53-5185`, release tags `hr-*:rel53`). Migrations 5a0ae241274b -> d5f7a9c1e3b6 ran as hrms_app
    with no error; the public site serves the new script. 5185 has no malware scanner (scan off: uploads as before).

## 54. HR first-run checklist, the setup answers applied, the rest of the UI audit (2026-12-22, A+B+F approved)

The owner's "OK" to plans A-F of 2026-12-22: A and B first, F alongside, then D (S5 health Overview), C (S4 modules
and limits), E (S6 central settings), each with its own plan first.

- **A. HR first-run checklist (§53 S3).** `/setup-checklist` (HR, Settings -> Company Setup) and a card on the HR
  Dashboard: sites with a map point, departments, holidays this year, leave types (marked by hand), shifts, managers,
  people, salary structures, statutory numbers, cameras; each with an Open link. Items follow the company's setup
  (no shifts item when shifts are off, no managers item when approvals are "none", no pay items without payroll, no
  cameras when CCTV is off). An item done by the data needs nothing; Mark as Done / Undo for the rest; the card can be
  hidden and shown again from the page. State in `rules.first_run`. Service `company_firstrun.py`, routes
  `/api/setup-checklist` (+ `/mark`, `/hide`; area Organisation; audit `setup_checklist_marked|hidden`). Attendance
  takes `?open=holidays|locations` (opened once, then removed from the address).
- **B. The setup answers now act.**
  - AI: "off" closes the assistant for everyone in that company, "hr" for all but HR; "everyone" still needs the
    global everyone switch.
  - Approvals: "none" files a leave straight to HR (`pending_hr`, HR told, no manager mail); "two" sends every leave
    to the manager and then HR (short leave and WFH stay with the manager); "one" as before.
  - Sign-in ways: a way the company did not choose is refused for its employees (password at login, codes in
    `login_codes.refusal`, SSO in `sso.finish`), with a message naming the ways that work. HR keeps every way. A way
    is refused only when another chosen way really works (codes turned on, an active SSO provider), so a company
    is never locked out.
  - Look and format are still stored only.
- **F. Rest of the UI audit.** About 22 more dialogs and inline confirm panels on the shared Modal/ConfirmDialog
  (UI-007/008/041); `.btn-icon` 44 px targets on phones (UI-045); `plural()` for ~45 "(s)" texts and more Title Case
  (UI-031/019); Inbox titles drop a prefix that repeats the chip (UI-038); HR Policies as a compact list, Report
  Builder grouped by area, Employees as cards on phones (UI-021..023); indigo/gray to brand (UI-048). Survey "Delete
  Draft" now asks first.
- **T. Worker pages in 10 languages.** My Assets, Directory, Org Chart, Feed, Leaving the Company, Inbox (employee
  side), My Tax, Expenses (claim, employee side), Journeys (employee/manager side); new message areas inbox, tax,
  expense, journey, myassets, people, feed, myexit; `fillParts()` puts names and links inside translated sentences.
  Not yet: Expenses list, trips, Helpdesk list, Survey results, shared badges (exit, tax, expense, journey) and
  labels the server sends. No native review yet. The main script is 996 KB (English texts live in it): the next
  translations should move English per area out of the main script.
- **Tests.**
  - Backend unit: 2685 passed, 1 failed (the new routes had no HR area; now under Organisation). New
    `test_setup_checklist_53.py` (3) and `test_profile_applied_53.py` (3).
  - Integration on hrms-runs: 516 passed, 0 failed, the 7 known skips.
  - Browser: the full run stopped at 229 of 831 (all passed) when the Docker engine hung (see below). Then 45 specs
    for the changed pages: 351 passed, 6 failed: four specs still looked for "Create user"; the interview link spec
    ran first on a fresh backend (the link base is the last address HR used, empty until an HR page is opened; it
    passes after); timesheets looked for its worker on page 1 of the register (100 a page since §53; it now
    searches). All six pass on rerun.
  - On 5195 2026-12-22 (rollback tags `hr-*:before-54`); 5215 updated. Not on 5185.
- **Incident 2026-12-22.** During the full browser run the PC had 2.3 GB free and the Docker engine hung; 5185's
  backend could not reach its database from about 13:44 to 15:00 IST. Recovered with `docker desktop restart`;
  the database shut down and started cleanly. Since then: 5195's apps are stopped (not paused) during suites,
  a watchdog checks Docker and 5185 every minute, and the owner has steps for a bigger WSL swap in `.wslconfig`.
- **Chrome on 5195 as HR (2026-12-22).** Dashboard card (3 of 10, next three, See All, Hide asks first, toast
  names where to find it), the page (To Do first, Done folded, Marked Done with Undo, counts "N added"), Show on
  Dashboard, Holidays Open lands on Attendance with the dialog open and the address cleaned; HR Policies, Report
  Builder, Inbox: no console errors. Fixed on the way: "Add Your People" stayed To Do with 12 people because staff
  with no site were not counted; they now count for the default site's company (`org_scope._in_entities`), with a
  unit test. Server texts like "65 unknown face(s)" in Inbox still carry "(s)" (from the backend).

## 55. The root's Overview in the System Console (2026-12-22, plan D approved: "yes")

The console now opens on **Overview**: one look at the install and every company, with what needs attention.

- **API.** `GET /api/system/overview` (root only; `services/system_overview.py`). The install's health is the same
  answer HR gets (`monitoring.details`); each company: status (Good / Needs Attention / Not Set Up / Turned Off),
  the root's setup, HR's checklist (§54), people, sites, punches in the last 24 hours and the last punch, cameras
  working / with trouble, Admins (pending invite over 3 days, expired link, no two-step sign-in). Issues come from
  both, most serious first (high, medium, low; the order found within a level), each saying who acts: the root
  (with the console tab to open) or HR. Counts and states only: no names or emails. The company's sites and
  people come from `company_firstrun.sites_of` / `people_of` (shared with the checklist).
- **UI.** `pages/system/Overview.jsx`, first tab and the default (`/system` with no tab). Summary by status and by
  level, the Needs Attention list (first 10, then Show All; "Open <Tab>", "For HR" or "See System Health"), one
  card per company (Complete Setup link when not set up), then the HR System Health panel itself:
  `components/SystemHealth.jsx` now exports `SystemHealthView` (HR's page unchanged). Loads on open and on
  Refresh only.
- **Tests.** Unit: `test_system_overview_55.py` (3) and the full suite 2688 passed (2 internship tests hit a Windows
  resource error and passed on rerun). Browser on hrms-runs: 50 passed, 0 failed (the console, health, malware,
  forms and smoke specs; `system_overview_55` 9 incl. phone). On 5195's Postgres the service found the real
  state: the face model not answering, 2 cameras with trouble, no backup, alerts email off.
- **Chrome on 5195 as root.** Overview, summary, issues, the company card, the health panel, Refresh, and HR's
  Integrations -> System Health unchanged; no console errors. Fixed on the way: "See System Health" landed in
  the middle of the panel (focus on a tall section); it now scrolls to its top and then focuses it.
- On 5195 (rollback tags `hr-*:before-55`) and 5215. Not on 5185. Next: C (S4 modules and limits) after its plan.

## 56. Each company's modules and limits (2026-12-22, plan C approved: "yes")

The root now sets how big each company may grow, and a module switched off for a company is off for real.

- **C1, a module off refuses its API too.** `get_current_user` refuses a call to a module switched off for the
  person's company (403 `module_off_company`, "Goals & Check-ins is switched off for your company. Ask your
  system admin to switch it on."). HR over several companies is refused only where it is off in all of them;
  Group HR only where it is off everywhere (as before, in the gate). Face and CCTV punches are never refused.
  Data is kept: switching the module on again shows it all.
- **C2, limits per company** (`services/company_limits.py`, kept in `legal_entities.rules["limits"]`): active
  employees (not HR), active sites, HR accounts (given the company's HR Access, or Group HR whose own site is in
  it). Blank = no limit. One check at commit covers every path: add, import, reactivate, a move from another
  company, a new or reactivated site, a new HR account, a role made HR, new HR Access. Refused with 403
  `company_limit`: "Your company's limit is 50 employees. Ask your system admin to raise it." (with several
  companies, the company's name instead of "Your company's"). The import's check step marks the rows past the
  limit, so the good ones still import. A limit below today's count is allowed: nobody is removed, edits go on,
  only new ones are refused. Saving an Admin or HR Access with the same companies again adds no one. The
  install's cloud plan limit still applies too (the lower one wins).
- **C3, where it shows.** System Console -> Companies -> Edit: a Limits section (Active Employees, Sites, HR
  Accounts) with today's use ("45 / 50 used"), a note when the number is below today's count; saved with
  `PUT /api/system/companies/{id}/limits`, audited `company_limits_changed`. The Overview card shows each limit
  that is set with a bar; issues `limit_near` (90 % or more, low) and `limit_full` (medium). HR gets a banner
  from 90 % on the Dashboard (all limits) and Employees (employees only), from `company_limits` in `/api/plan`.
- **Fixed on the way (§55).** The Overview counted "punches in the last 24 hours" against UTC and sent the last
  punch as UTC, but punches are stored in the site's wall-clock time: on 5195 the last punch showed 5 h 30 min
  ahead (22:04 at 19:33). Both now use the company's timezone; the unit test stores a local punch.
- **Tests.** Unit: `test_company_limits_56.py` (8: the root's route and audit, employees on every path incl. a
  move and reactivation, sites, HR accounts incl. the root's Admin route and a role made HR, the banner and the
  Overview issue, the module refused for one company only, face punches never, the import's check step); the full
  suite 2698 passed. Browser on hrms-runs (`company_limits_56` new, 10 incl. phone, plus the console, setup,
  overview, kinds, forms, checklist, import, smoke, UI audit, phone employee, HR roles, a11y specs): 78 passed,
  1 skipped (alice already has an exit). On the first run Playwright's worker crashed in `a11y` (low memory,
  0xC0000409); 3 of 3 passed alone.
- **Chrome on 5195 (2026-12-22).** As root: Companies -> Edit -> Limits (12 used; 10 shows "12 / 10 used · Over
  Limit" and the note), saved 13 employees and 1 site; the Overview card shows "12 / 13 · Near Limit" and
  "1 / 1 · Full" with bars and both issues. As HR: the Dashboard shows both lines, Employees only the employees
  one; at 12 of 12, Add Employee says "Your company's limit is 12 employees. Ask your system admin to raise it."
  and nobody is made. Both changes are in the audit. Limits cleared again after (5195 has none); no console
  errors.
- On 5195 (rollback tags `hr-*:before-56`) and 5215. Not on 5185. Next: E (S6 central settings) after its plan.

## 57. Central Settings in the System Console (2026-12-22, plan E approved: "yes")

The servers the app talks to are now set in one place, by the root: System Console -> Settings. HR sees their
status only ("Set by your system admin") and keeps its own choices (AI features, the messaging channel and events,
the face live-view camera).

- **E1, one Settings tab, 7 cards** (`pages/system/Settings.jsx`, cards in `AiServerCard`, `FaceServersCard`,
  `MessagingCard`, `ServerCards`): AI Server (address, key, chat and reading models, Test), Face Models (the one
  list, default, check, new key, remove), WhatsApp & SMS (provider, DLT templates, test to a phone), Email (SMTP,
  checked before it is saved, test mail), Alerts to IT (an email, in the app only, or as in .env), Virus Scan
  (scanner address, saved only when it answers), Backups (status only: the key and the schedule stay on the
  server). Each card shows where its value comes from ("Set Here" or "From .env").
- **E2, the API** (`routers/system_settings.py`, `/api/system/settings/*`, root only): `ai`, `face-servers`,
  `messaging`, `email`, `alerts`, `scanner`, `backup`, each with a test where it makes sense. The routes reuse the
  HR routers' own save functions (`ai_settings.save`, `messaging.save`, `devices.add/update/...`), so there is one
  path for each change. No secret is ever sent back (the last 4 characters at most); each change is audited
  `central_settings_changed` with its section, each test `central_settings_tested`. Tests send no employee data.
- **E3, HR is refused the server fields.** A change to an address, key, model, provider or face server from the
  HR routes gets 403 `root_only`: "Only the system admin changes this (System Console -> Settings)". The HR views
  no longer carry addresses, key hints or model lists (`managed: true`); `/face/link` no longer shows the model's
  address. The AI Settings dialog, Messaging and Devices -> Face Models show the status with the note.
- **E4, email, alerts and the scanner from the app** (`services/central_settings.py`, kept in `app_settings`
  `central.smtp`, `central.alerts`, `central.scanner`, the SMTP password sealed): every mail sender (sign-in
  codes, invitations, payslips, reports, alerts, certificates) reads `central_settings.smtp()`; .env stays the
  fallback, and its password is used only for the same server and user. Addresses on link-local, metadata or
  multicast ranges are refused. A unit test fails if any other file reads `SMTP_*`, `IT_ALERT_EMAIL`, `CLAMAV_*`
  or `smtplib`.
- **E5, the Overview's issues open their card** (`?tab=settings&card=...`): face model down, backup failed,
  stale or missing, scanner down, IT alerts off ("Alerts go to HR in the app only: add an IT alert email to tell
  IT too.").
- **Fixed on the way.** The Overview's "Open Settings" for a backup issue landed on the AI card: the cards above
  load later and push the card down. The page now keeps the card in view while the cards load, until the root
  scrolls, clicks or types (6 s at most); the spec delays the AI card to check it.
  HR still saw the face model's address inside its error ("Can't reach the face model at https://..."): the
  face model, live link and live view errors no longer carry an address and send the reader to System Console ->
  Settings; an older saved error is shown to HR without it (`central_settings.scrub`).
- **Tests.** Unit: `test_central_settings_57.py` (12: HR refused, the root's AI, face, messaging, email, the .env
  password rule, alerts, scanner, backup and the Overview tabs, only the root reaches them, the source scan; HR
  sees no face model address, an older error too); the old tests moved to the shared save functions; the face
  error texts' tests (`test_model_link`, `test_camera_errors`, `test_face_model_config`) expect no address. The
  full suite after the address fix: 2707 passed, 2 failed: `test_face_model_config` still expected the old words
  (updated, passes) and `test_sweep_money::test_structure_edit_needs_the_version_it_was_opened_at`, an older
  flaky test (the edit's time-stamp version; 3 of 3 passed alone). Integration on hrms-runs, the whole suite:
  478 passed, 3 skipped; HR-only 39 passed, 4 skipped (they sign in as a separate suites root, switched off at
  the end). Browser on hrms-runs (`central_settings_57` new, 12 incl. phone, plus the face models, messaging, AI,
  OCR, day 1, e-sign, forms, joiners, preboarding, kinds specs): 133 passed, 1 skipped (alice already has an
  exit); after the scroll fix `central_settings_57` again: 12 passed.
  The whole browser suite (desktop and mobile, 2026-12-23, after the C: drive had room again): 885 passed,
  3 failed, 5 skipped. Fixed and run again (the three spec files: 36 passed, 1 allowed skip): `qa37_round1`
  took the 5th and 6th workdays from today, 31 Dec and 1 Jan, and the balance shows this year
  only, so it now skips when the leave crosses into next year (allowed: the last days of December); `test_gate.py`
  read "[*]" in `allowed_skips.txt` as a set, so no "[desktop]" skip ever matched (the `sweep_leaves` line too):
  "[" is now a letter (`test_test_gate_48.py` covers it). Not from this change: the holiday Date focus
  (`forms_formats`) and a socket hang-up at sign-in (`hiring_roles`) failed once in the long run and passed 3 of 3
  again. On 2026-12-22 the C: drive had 300-800 MB free and the watchdog stopped two tries to keep 5185 safe.
- **Chrome on 5195 (2026-12-22).** As root: all 7 cards (AI working with its models, the face model "Not
  Answering", messaging in test mode, email from .env and not set up, virus scan working, no backup yet); an SMTP
  server that does not answer gives "The mail server did not answer (ConnectionRefusedError). Nothing was saved."
  and the source stays .env; an IT alert email saved and set back to .env; a messaging test sent ("Sent: test by
  WhatsApp (test)"); both in the audit; the Overview's backup issue opens the Backups card. As HR: Messaging shows
  the provider's state with "Set by your system admin" and still saves the channel and events (one switched off,
  saved, switched on again); Devices -> Face Models is read-only but for the live-view camera, and its error has
  no address (after the fix above); AI Settings shows the models in use and the chat features only; System Health
  says "Off: In-app only (System Console -> Settings)". No console errors. The Face Attendance page was not opened
  (camera).
- On 5195 (rollback tags `hr-*:before-57`) and 5215. Not on 5185. Left with HR for now: the Meta app secret for
  incoming WhatsApp (WhatsApp Self Service), not in this plan.
- **Follow-ups (2026-12-23, asked by the owner).** The Meta link for incoming WhatsApp is now the root's: System
  Console -> Settings -> WhatsApp & SMS has "Incoming WhatsApp (Self-Service)" (the webhook address to copy, the
  verify token with New Token after asking, the app secret, never shown again, and the Twilio address;
  `GET/PUT /api/system/settings/whatsapp-link`, audited as section whatsapp_link). HR's Self-service tab shows only
  whether Meta is connected, with "Set by your system admin"; HR sending a secret or a new token gets 403, and HR
  still sets self-service on or off, its features and how long files are kept. The root's test message said
  "from HR": it now says "from the HRMS" in all 10 languages. The "Set by your system admin" note was copied in
  three places: now one component (`SetByRoot.jsx`). Tests: unit 2711 passed (new
  `test_root_sets_the_whatsapp_link_and_hr_sees_the_state`); browser on hrms-runs (`central_settings_57` with two
  new tests, messaging, wa_files, face models, AI): 77 passed. Chrome on 5195 as HR: the Self-service card and the
  Messaging note; as root: the address copied, an empty app secret gives "Paste the app secret", New Token asks
  first and makes one, the audit shows only true/false, no console errors. On 5195 (rollback tags `hr-*:before-58`) and 5215.

## 58. The Attendance Agent (2026-12-23, plan 47 C approved: "ok", with the three defaults)

Defaults approved: a missing check-out takes the last camera sighting, else the shift's end, and HR approves; the agent
never messages employees on WhatsApp, only in the app after HR's approval; it runs at 06:00 in each site's own time.

- **What it does.** `services/agents/attendance_agent.py`, on the 47 B runtime. Each morning it reads yesterday (and the
  two days before, so a missed morning is caught) at each site with TimeGuard's rules (`timeguard.find_exceptions`, open
  ones only) and leaves items in the Agent Inbox:
  - a check-in with no check-out: **Add Check-out**, the last camera sighting after the check-in, else the shift's end;
    left alone while the shift ended less than 2 h ago (night shifts) and when the result is not a day (16 h or more);
  - 3 h or more overtime: **Ask the Manager** to confirm it in Timesheets → Exceptions (an in-app note; overtime is
    never approved or paid from here; no manager: HR checks it);
  - the month's 4th late day: **Send Reminder**, the draft shown in the item, sent in the app to the person with a
    copy to their manager (once a month);
  - a correction waiting 2 days: **Remind the Approver** (their manager, else HR), in the app;
  - off-shift and other-site punches: notes;
  - the day in short: "Tue 20 Oct: 118 of 120 present", with the counts; its words are the AI's when the AI server
    answers (`timeguard.summarise`), else the rules'. The rules choose every item.
- **Levels.** It starts at Ask Me to Approve (a per-agent default level). The reminder to an approver may act on its
  own at Act and Report; the other actions always wait for HR. Nothing is made twice (any status). A run makes at
  most 200 items, check-outs first; the day in short is made last (so the Inbox shows it first) and says how many
  were left for the next run.
- **Approving a check-out** makes an approved correction (`corrections.apply_approved`, now shared with Approve in
  Timesheets): the month must be open, HR may not decide their own day when there is another HR, and the audit says
  who approved it with "via attendance_agent". The person sees it in the app; no WhatsApp or SMS.
- **Site time.** A new half-hourly job (`ai_agents_site_time`) runs it for the timezones where it is now its hour
  (minute 0-29), once a day each (`run_site_hour`); the 07:30 job no longer runs site-time agents. HR picks the hour
  on its card (Runs At, 00:00-23:00); the card says "Daily 06:00, each site's own time".
- **Who sees what.** Items about a person follow HR's scope as before; the day in short is about nobody in particular,
  so only company-wide HR sees it. The Inbox can be filtered by agent (Show).
- TimeGuard's overtime and lateness exceptions now also carry the minutes and the late days.
- **Tests.** Unit: `test_attendance_agent_58.py` (18: defaults, the hour, the sighting and the shift end, approving
  through a correction with no WhatsApp, settled meanwhile, a night shift left for later, overtime to the manager,
  the 4th late day at level 0 and 1, the correction reminder acting by itself, notes, the day in short for
  company-wide HR only, first in the Inbox and kept at the item limit, nothing twice, not in the 07:30 job, once a
  day at 06:00 in Kolkata and in Dubai, the card); `test_agent_runtime_47` finds its agent by key;
  `test_slow_lists_34s` compares TimeGuard without the two new fields. The full suite: 2725 passed, 2 failed (that
  comparison, fixed: 33 passed with the agent tests). Browser on hrms-runs (`attendance_agent_58` new: the hour, Run
  Now, the item, axe, Approve, the correction; and the Inbox at phone width; plus `timesheets`, `sweep_time_site`):
  14 passed after the spec waited longer for Run Now (the AI writes the day in short: 4-15 s; 0.3 s for the rules).
  After the last change `attendance_agent_58` again: 2 passed.
- **Chrome on 5195 (HR).** The card: Off, Ask Me to Approve, Runs At 06:00, "Daily 06:00, each site's own time".
  Run Now: "14 item(s); checked 22 Dec": 12 check-outs from the last camera sighting, one note (a check-in at 19:55,
  after the shift's 19:00 end, is left to HR), and "Tue 22 Dec: 9 of 13 present" written by the AI. Fixed after
  the first look: the note said the check-in twice, and the day in short was at the bottom; the 14 open items of that
  first run were removed and the run made again. Runs At 07:00 saved and back to 06:00; the filter; no console
  errors. Nothing approved on 5195 (approving is covered on hrms-runs). The agent stays off there until HR turns it on.
- On 5195 (rollback tags `hr-*:before-58-agent`) and 5215. Not on 5185.
- **Follow-up: a changed face-model server (2026-12-23, the owner's bug report).** After the root changed the 5195
  model's address, both cameras showed "Not on its server": the new server ran the same RTSP addresses under new ids,
  and HRMS still asked for the old ones, so its punches came in with no camera (an entry-only camera's direction was
  not applied). Now the minute health check takes the camera with the same address on its server (never an id another
  camera holds; audited `camera_relinked`), and Save on a missing camera adds it again, as its help text says (the one
  the server already runs, else a new one). On 5195 the two cameras were linked again by hand first; 16 of the 19
  punches without a camera were tied back to their camera. Tests: `test_camera_relink_58.py` (5) with the device and
  camera tests: 55 passed. Chrome on 5195: Cameras 2, Online 2, both Connected. Rollback tags `hr-*:before-58-relink`.
  Then (the owner's yes): a server that has no camera at that address (a new or emptied one) gets it added again by
  the same check, at most every 10 minutes per camera (audited `camera_readded`); a failed add stays "missing" with
  the reason. Tests: 7 in `test_camera_relink_58.py`; with the device and camera tests 109 passed.

## 59. Month-end close, attendance arrears and the Payroll Agent (47 D, 2026-12-23, approved: "59, 60 and 61 karo")

- **A. Close Month** (Timesheets -> Close Month, HR with `timesheet.reopen`). `GET /api/timesheets/close?year=&month=
  [&location_id=]` lists what still stops the month: correction requests waiting, leave requests waiting, TimeGuard
  exceptions open, Needs Check days (each with a count, the people and a link), the payroll state (draft / final /
  not computed), who is ready and who is blocked with the reasons. `POST /api/timesheets/close` signs off everyone
  ready through the usual sign-off (audit `timesheet_signed`, then `month_closed` with how many were left). A month
  not over is refused (400), nobody ready 409. The month rows of `/api/timesheets` carry `needs_check` now. The page
  reads `?tab=` (corrections, signoff, exceptions, close); the bulk sign-off asks once.
- **B. Attendance arrears** (`services/attendance_arrears.py`). A correction may now be asked for and approved in a
  month whose payroll is final (a hand edit still needs the month reopened). After it is applied the month is worked
  out again (not stored) and the attendance part of the gross (gross less bonus, pay-change arrears and one-time
  inputs) is compared with the final payslip; the difference goes into the next month that is not final as a pay
  input "Attendance arrears, <month>" (source `attendance`, minus when it takes pay away), so the paid month stays
  closed. A second correction of the same month updates that line; amounts already paid in a final month are
  counted. Computing the month again after a reopen drops its arrears not yet paid. Audit `attendance_arrears`; the
  approval's audit and answer carry `arrears`; the approver's toast says where the difference goes. Known limit: a
  month reopened after its arrears were already paid in a later final month pays the day again (rare; HR sees it).
- **C. Payroll Agent** (`services/agents/payroll_agent.py`, Agent Inbox, level 1 by default, off until HR turns it
  on). Daily 07:30 and after each payroll run (when on) it reads the latest month's draft payslips: net pay 25 %+
  away from the last final month (with the reasons as evidence), pay with no paid day (Hold Salary after Approve:
  a hold for that month, source `agent`), paid by bank with no bank account or IBAN, a joiner or leaver paid more
  days than employed, a hold open 2 months or more, and one "Payroll check" item for the month. It never computes,
  finalises or pays (payout actions stay NEVER in the runtime).
- **Tests.** `test_month_close_59.py` (11).

## 60. AI gaps: who sees AI Insights, change cards nobody decided, each company's AI (2026-12-23, approved)

- **Who sees AI Insights.** New permission `ai.insights`: full HR; not the HR sub-roles assistant, payroll or auditor;
  a custom HR role with Reports and its new switch "See AI Insights" (on in the Full HR template). The routes
  answer 403 "Only HR with AI Insights access can see this. Ask your HR Head."; the daily "AI Assistant needs a
  look" note goes only to them; the menu entry follows the permission. HR over some companies already saw only
  their people's questions (the traces are scoped like every employee table); a test now holds it.
- **Change cards nobody decided.** A card still lasts AI_APPROVAL_MINUTES (10). An hourly job (`ai_change_cards`,
  `ai_chat.expire_actions`) closes the ones nobody answered (status expired) and tells the asker once in the app
  ("AI Request Not Done ... nothing was changed"); after 7 days a decided card keeps no saved conversation.
- **Each company's AI** (`services/ai_policy.py`, System Console -> Companies -> Edit -> AI Assistant, root only;
  on/off and for whom stays the setup answer "ai" of §53): Allow Changes (off: the assistant only reads), Pay
  Questions (off: the pay and payroll tools go), and an own AI server (address, key sealed, model; blank = the
  server in Settings). The assistant's turn and `/api/ai/model` use the person's company's server; OCR, resumes
  and summaries keep the central one. `PUT /api/system/companies/{id}/ai` (a model must be one the server can chat
  with tools; audit `company_ai_changed` without the key), `POST .../ai/test`.
- **Tests.** `test_ai_policy_60.py` (7).

## 61. The employee's assistant on Home (47 E, 2026-12-23, approved)

- `GET /api/my-cards`, `POST /api/my-cards/dismiss` (`services/my_cards.py`): cards from the person's own data, each
  with a next step drafted for them; nothing is sent or changed until they press it. A day of the last week with a
  check-in and no check-out (a correction drafted with the last camera sighting, else the shift's end; Send goes to
  the approver as any correction); yearly leave that will lapse (last 45 days of the year, more than carries over)
  and comp-off expiring within 30 days; an ID document expiring within 60 days; a payslip made final in the last 30
  days (Explain It asks the assistant when it is on for them and pay questions are allowed for the company). Not
  Now hides a card (a new day or month makes a new one). In the app only, no WhatsApp.
- **Tests.** `test_my_cards_61.py` (4).

**§59-§61 test round (2026-12-23).** Unit: the 22 new tests pass; the full suite 2753 passed, 4 old AI tests failed
on stubs without the new `user` / `entity` argument (stubs fixed, the 87 AI tests pass). Frontend: build, i18n,
contrast and app map clean. Browser (hrms-runs, one worker): `close_month_59`, `company_ai_60`, `my_cards_61`, 13
desktop tests; the first run found that "and N more" never showed under Ready and Still Blocked (a text compared
with 0), fixed; one AI Insights test hit a stalled stack (its calls never answered), passed on the rerun. Chrome on
5195: Close Month tab (checks, payroll counts, 13 ready, Sign Off), AI Insights for the HR Head, no console errors;
the For You cards come from 5195's data (a leave lapse card, two missing check-outs). On 5195 (rollback tags
`hr-*:before-59`, frontend `hr-frontend:before-59b`); 5215 on the same build (f7ddab6cd95f).
- **5185 updated 2026-12-23 17:06** with §54-§61 and the §58 camera follow-up (code 148f486, build f7ddab6cd95f).
  Integration first on hrms-runs: 517 passed, 0 failed, the same 7 skips as on 2026-12-22 (2-step and email codes on
  a live stack). Backup hrms-backups/5185/hrms-20261223-170506; rollback tags `hr-*:before-54-5185`. No migration
  (the database was already at d5f7a9c1e3b6), no compose or setting change. The public site serves the new bundle;
  no backend errors; health "degraded" only because the face model is not reachable, as before.
- **Codex QA round 2026-12-23** (qa-output/HRMS_QA_ROUND_2026-12-23.md, code f7ddab6cd95f, scope §53-§58 and the
  camera follow-up): PASS, no P0-P3 bug. One old spec (`wa_selfservice`) still looked for the Meta webhook on HR's
  page, moved to the root in §57: now checks the link state; passes.
- **Codex QA round of §59-§61** (qa-output/HRMS_QA_ROUND_2026-12-23_59-61.md): rules, roles, arrears, Payroll Agent,
  AI policy and cards PASS; no P0/P1. Three Close Month UI findings, fixed: QA-59-01 (P2) the Ready and Still Blocked
  lists take keyboard focus (axe scrollable-region-focusable); QA-59-02 (P3) Sign Off is 44 px high on phones;
  QA-59-03 (P3) the top bar's gap is 2 px on phones so a title like Timesheets fits at 360 px. `close_month_59`
  checks all three (desktop 3 + phone 1 passed). On 5195 (rollback `hr-frontend:before-qa59`) and 5215.
  On 5185 2026-12-23 18:10 (backup hrms-20261223-180927, rollback `hr-frontend:before-qa59-5185`).
- **Malware scanner on 5185 (A6), 2026-12-23 19:00:** clamav service added to docker-compose.5185.yml (CLAMAV_HOST
  clamav, signatures in volume hrms5185_clamdb); backup hrms-20261223-185841. It catches the EICAR test file and
  passes a clean one. The Docker VM had about 1 GB free, so 5195 no longer scans (CLAMAV_HOST_5195 empty, its
  clamav only with `--profile scanner`).
- **Test fixes:** two known live-stack skips allowed (Rania's 2-step, Request Access email code), so integration
  reads ALL GREEN: 517 passed; the System Overview Refresh test holds the answer until the waiting state is checked
  (5 of 5 runs passed). 5195's Payroll Agent is on (level 1); its first run: 1 draft payslip, nothing to look at.
- **5195 November closed (test data):** 13 of 13 timesheets signed off, payroll computed (12 drafts, not
  finalised; warnings are setup gaps: the site has no state, no Apr-Oct pay for TDS, several people have no salary).
  Found and fixed: a second Payroll Agent run the same day kept the old "Payroll check" numbers (dedupe on the day's
  key); today's open check is now refreshed (test in `test_month_close_59.py`, 30 agent tests pass).
- **2026-12-24 checks after the restart:** the new For You leave text is on 5195 (seen on Home); 50 HR pages at
  360/393 px: no sideways scroll, 6 long header titles cut with an ellipsis at 360 px only (the page heading shows
  them in full); the scanner on 5185 refuses EICAR (422, not saved), keeps a clean file encrypted, and holds a file
  saved while it is off.
- **nginx found the wrong backend after a backend-only deploy:** it looked up `backend` once at start, so recreated
  containers with swapped addresses sent 5195's web to the HR-only backend (employees refused). Now 05-hrms-mode.sh
  sets a resolver (the container's DNS, 10 s) and `$hrms_backend`; every proxy_pass uses it. Reproduced on 5195
  (backend .2 <-> .5, frontend not restarted): requests still reach the right backend. Not on 5185 / 5215 yet.

## 65. Hiring: what is built, and the discussion step (plan, for approval, 2026-12-24)

The owner asked for sourcing and job posts on existing platforms, resumes and past candidates, discussions with
candidates by criteria and pay the admin sets (and more HR discussions when needed), candidates asking Meera for
jobs on the website, and the interview flow from there. Most of it is §29 (on 5195 and 5185 since 2026-12-02).

**Already built (where):**

| Asked for | Built | Where |
|---|---|---|
| Job posts on portals | One screen posts to Naukri, Naukrigulf, Indeed, LinkedIn, Bayt (API with the client's partner account, else a manual kit with a tracked link and QR); Google for Jobs; Indeed XML feed; agency links; referrals; e-mail-in | Hiring → Channels, Vacancy → Posts; `services/recruit_channels.py`, `services/job_connectors/` |
| Applicants from portals | "Fetch applicants" per live post (API accounts only) | `recruit_channels.fetch_post` |
| Resumes | PDF / Word / photo (AI OCR), fields read by the local model, encrypted store, duplicate person reused | Applicant page; `resume_parse.py`, `ai_ocr.py` |
| Past candidates | Talent pool: matches for a vacancy (embeddings, else keywords) with a reason; invite only those who agreed | Hiring → Talent Pool; `talent_pool.py` |
| Criteria | Knock-out questions, skills score, experience, notice limit; low-confidence resumes to HR | Vacancy form; `recruit_core.screen` |
| Pay set by admin | Band from the grade (min / target / max), what may be shown (none / up to / range); expected pay over target → "Needs HR" (out of band), over max → "above band"; offer above band needs approval | Vacancy form; `recruit_core.pay_decision`, `recruit_interviews.band_warning` |
| Meera for candidates | Careers page chat and WhatsApp (en / hi / ar): find jobs, apply, my status, book an interview, talk to a person | `/careers/<company>`; `services/meera.py` |
| HR talks to candidates | Conversations inbox: take over a Meera chat, reply, notes, hand back | Hiring → Conversations |
| Interviews | Rounds (in person / phone / video link), slots from shifts minus leave, self-booking from Meera or a link, reminders, scorecards, panel, walk-in drives, select → offer | Hiring → Interviews, My Interviews |

**Gaps, proposed:**

- **A. The discussion step (new, the main gap).** Today Meera only collects the expected pay and notice; anything
  outside the rules waits for HR with no structure. Proposed: a **Discussion Plan** per vacancy (copied from the
  template), set by the admin:
  - questions Meera asks after applying (joining date, current pay, relocation, shift, documents), each with an
    allowed answer: fits / HR to discuss / not a fit;
  - pay rules: what Meera may say (the disclosure already set), that she may confirm up to the target, and that
    between target and max she says "HR will discuss" (she never offers or bargains; no amounts above target
    are ever said);
  - the outcome on the applicant page: fits → slot booking offered at once; HR to discuss → a **Discussion** task
    for the recruiter (due date, call or chat), with Meera's summary; not a fit → polite end, kept in the pool if
    the candidate agreed.
  - HR's **Additional Discussion**: from the applicant page, schedule a call or chat (any number of times), record
    the outcome (agreed pay, joining date, notes); the agreed pay goes to the offer with the band warning.
  Meera stays a guided flow (no free-form bargaining by the model), in line with the 2026-12-02 decision.
- **B. Portals for real.** The connectors are ready but untested against the real services: each needs the
  client's partner account (Naukri integration add-on, Indeed partner, LinkedIn partner, Bayt contract). Option:
  one **multiposting provider** (one contract, many boards, applicants back by webhook) as one more connector.
  A scheduler pull of portal applicants (today a button) once an account is live.
- **C. Meera on the company's own website.** Today she lives on our careers page; add a small embed script (a
  chat bubble) the client pastes on their site, same chat and rules.
- **D. Pool re-use when a vacancy opens.** Suggest the pool's top matches to the recruiter on the vacancy page
  (today HR opens the pool and searches); invites still need HR's click and the candidate's consent.
- **E. Interviews.** A meeting link per slot (paste or a generated Jitsi link) instead of typing it as the place.

**Open questions for the owner:** what "prices set by admin" means (pay limits per vacancy, as assumed above, or a
price per job post / sourcing budget); whether the external Meera agent (MCP) should run these discussions
instead of the in-HRMS guided flow; which portals or provider the client has accounts with.

## 66. Gap analysis against the client's SOPs and use cases (report, for review, 2026-12-24)

The owner shared the client's Recruitment, Onboarding and Offboarding SOPs (2022, "Under Review"), an HR/People and
Security use-case list (AI monitoring of cash handling on CCTV marked P0) and a requirements/architecture draft.
Full report with code evidence: `docs/plans/2026-12-24-sop-gap-analysis.md`; one Draft requirement file per area in
`docs/requirements/`. Jamaica items (TRN, NIS, P45, Sagicor, Ministry of Labour, 65/60 retirement) are reference
only, mapped to the India/Gulf equivalents. Nothing is built from this section without the owner's OK per phase.

**Biggest gaps:** CCTV cash-handling detection, alert queue and evidence custody (no detection beyond faces);
offboarding playbooks by type (no redundancy kind, termination messaged at approval, "Exit approved" sent to the
deceased, no abandonment detection or retirement age); manager and panel steps in hiring; Payroll checker and
HelpDesk ticket in onboarding; incentive plans; Gulf WPS file without approval; supplies module; succession.

**Corrections to §65:** an offer above the band is only a warning (`band_warning`; offers never check it, though the
text says it "will need approval"); candidates without a phone receive no messages (`recruit_core.tell`).

**Proposed phases (each needs its own plan and OK):**
1. Quick fixes: offer above band (another signatory signs), e-mail for phone-less candidates, link-only course
   (HR marks it complete); plan `docs/plans/2026-12-24-phase1-quick-fixes.md`. Gulf WPS moved to phase 7.
2. P0 CCTV: discovery with the client first; HRMS side (alert/case queue, evidence custody, security-operator role) in parallel.
3. Offboarding playbooks. 4. Recruitment manager/panel steps. 5. Onboarding hand-offs. 6. Platform hardening.
7. Incentive plans and bank controls (with the Gulf WPS file). 8. Succession and workforce reports. 9. Learning nudges. 10. Supplies module.
11. The smaller SOP items left after phases 1-10 (§77, planned and built 2026-12-26).

## 67. §66 phase 1 quick fixes: as built (2026-12-24)

Plan and checks: `docs/plans/2026-12-24-phase1-quick-fixes.md`.
- **Offer above the band:** the offer keeps the band result (`terms.above_band`); the HR person who made it cannot
  also sign it (refused when the signatory is chosen, at signing and at sending); the signatory sees "pay above
  band" in the Inbox and on the letter; the selection warning says another signatory must sign. The candidate never
  sees the band text. Joiners without a vacancy and offers within the band work as before.
- **Applicants without a phone:** `recruit_core.tell` sends e-mail (`messaging.notify_email`, moved out of e-sign);
  the applicant page shows "not sent" when the e-mail failed or there is no phone or e-mail.
- **Outside-link courses:** a course with a link item and no question is not passed by opening it; HR presses Mark
  Completed on Learning Admin → People (note required, audited `course_marked_completed`, never one's own course);
  no reminders to the learner while it waits; the learner's text is in 10 languages; the editor shows a hint.
- Tests: `backend/tests/test_phase1_66.py` (14), `frontend/e2e/learning_link_66.spec.js` (2).

## 68. §66 phase 2: CCTV Alerts for cash and vault areas, HRMS side: as built (2026-12-24)

Plan, decisions and checks: `docs/plans/2026-12-24-p0-cctv-security-monitoring.md`; ADRs `docs/adr/0001`, `0002`;
vendor contract `docs/integrations/cctv-event-api.md`; client checklist `docs/plans/2026-12-24-p0-discovery-checklist.md`.
- **Module `cctv` ("CCTV Alerts"), opt-in:** off for every company, 5185 included, until the root switches it on
  (`rules.modules_on`); `modules_off` does not apply to opt-in modules.
- **Detection stays outside:** a vendor's detector posts signed events (`/api/cctv/events`, HMAC of time + body,
  idempotent by event id) and camera heartbeats; the HRMS keeps up to 3 encrypted snapshots with their hash and a
  link to the clip in the client's VMS. Rules per zone (confidence, hours, approved model versions, dedupe, rate
  limit) decide alert or not, with the reason kept.
- **People:** HR sets zones, cameras, rules, sources and staff on CCTV Setup (`/cctv/setup`, access area `cctv`).
  Any employee given a CCTV role per site (Operator or Supervisor) works the queue on CCTV Alerts (`/cctv`):
  acknowledge, assign, escalate, resolve, false alarm, notes; supervisors also reopen, legal hold and export.
  CCTV staff can sign in when `PORTAL_MODE=hr_only` and reach only the CCTV screens.
- **Evidence custody:** each view is hash-checked, watermarked with the viewer's name and logged; a changed or
  missing file is refused (`evidence_changed`) and audited; export is a zip with a manifest of original hashes.
  Retention per zone purges pictures (hash kept), never on hold or open alerts.
- **Jobs and dashboard:** escalation after 5 minutes without acknowledgement, camera offline after 10 minutes
  (outage rows, uptime), counts by type and zone, median times to acknowledge and close, false-alarm share.
- **Simulator:** `POST /stub/cctv/emit` on the face stub sends a signed event with a drawn picture.
- Tests: `backend/tests/test_cctv_68.py` (17), `frontend/e2e/cctv_68.spec.js` (4). Full unit suite: no new
  failures against `main`. axe clean on 15 CCTV screens (phone, desktop, Arabic).
- 5205, fresh stack: Playwright 884 + 35 passed, 10 failed; integration 506 passed, 11 failed. The same tests fail
  on `main` on a fresh stack (they need the 5195 baseline's data), so none come from this phase.
- Next: the 5195 deploy (5195 is not on this machine); detection model after the client's discovery answers.

## 69. §66 phase 3: offboarding playbooks by kind of exit: as built (2026-12-25)

Plan, decisions and checks: `docs/plans/2026-12-25-p3-offboarding-playbooks.md`; requirement
`docs/requirements/offboarding-playbooks.md`. All 11 acceptance criteria in one phase (owner, 2026-12-25).
- **Kinds and steps:** new kind Redundancy. Exit steps can be limited to some kinds (`config.exit_kinds`, "Only For
  Exit Kinds" in the template editor); new default steps for termination, redundancy, death, absconding and
  retirement are added to existing exit templates; handover and exit interview are skipped for death and absconding.
  New journey owner Security per site (Journeys → Owners).
- **Confidential exits (termination, redundancy, not confirmed):** HR only until any HR person releases it. Until
  then: no notice, WhatsApp, webhook, profile change, Inbox item, manager or employee view, journey view, shared
  report row, personal data export row or AI answer; only the Security and IT steps run; every HR view is audited.
  Release starts the other steps, cancels leave after the last day and tells the person and their manager. If the
  last day passes unreleased, access still ends and HR is told to inform the person.
- **End Access Now:** any approved exit; login (alumni sign-in too), sessions and face off at once, the last day
  becomes today, and IT, Security and Finance each get a task; a second press changes nothing.
- **Death:** nothing is sent to the person; the manager and HR get "death in service recorded"; next of kin from the
  emergency contact (editable); a hidden announcement for HR to publish; the F&F names the next of kin as payee (an
  F&F is paid outside payment batches; §77) and an open loan waits for HR to recover or waive it. **Absconding:** no
  relieving or experience letter; Documents Posted records the date and address.
- **Alerts (daily):** absent more than 3 working days in a row with no leave → HR and the manager, with the emergency
  contact; closes by itself when the person is present again. 90 days before the retirement age (60, per company,
  0 = none) → HR; Start opens the exit.
- **Settlement:** Notice Pay in Lieu (days on the exit); Redundancy Pay: India 15/26 × wages × years (part over
  6 months counts), HR may change it with a reason; Gulf: EOSB as before.
- **Cover after exit:** health plans end 3 months after the last day for redundancy and 6 for retirement (settings).
- **Letters and meeting:** acknowledgement letter when a resignation is approved (items to return, open loans,
  documents to come); final payments letter when the F&F is approved; exit meeting saved, in the calendar feed and
  e-mailed as an .ics. Exit notices push a neutral "Exit update" (10 languages) that never names the kind.
- Tests: `backend/tests/test_offboarding_69.py`; e2e `frontend/e2e/offboarding_69.spec.js`.

## 70. §66 phase 4: recruitment manager and panel steps: as built (2026-12-25)

Plan, decisions and checks: `docs/plans/2026-12-25-p4-recruitment-manager-panel.md` (owner's OK and decisions
Q1-Q4, 2026-12-25); ADRs `docs/adr/0003-screening-never-shortlists.md`, `docs/adr/0004-hiring-manager-delegation.md`.
Requirement: `docs/requirements/recruitment-manager-and-panel.md`. Migration `a7c2e4f6b8d1_recruit_panel_70`
(additive; two new tables `shortlist_requests`, `panel_sheets`).
- **Requisition JD (REC-01):** a new position needs a job description to be sent; HR can Return for Changes (a
  "returned" comment, the manager told); the approved JD becomes the vacancy's description.
- **Advert approval (REC-02):** Hiring Settings switch (off by default). With it on, a job opens only with an
  approved, unchanged advert (the public fields hashed); a refusal asks the hiring manager once; a live advert's text
  is locked (dates and openings still move).
- **Channels (REC-03):** run dates per post; posts close by themselves after their run or the job's closing date
  (the recruiter told once); moving the closing date later needs a reason and is kept as history.
- **Screened, not shortlisted (criterion 12):** a passed automatic screening is "Screened" (`hr_review` + `passed`);
  Meera says the team will review. Per vacancy, "Candidates Book Right After Screening" keeps the old instant booking.
- **The manager's shortlist (REC-05/06):** HR's phone pre-screen; HR sends screened applicants to the hiring manager
  (due in 2 working days, Hiring Settings); the manager (or their delegate, ADR 0004) decides Shortlist / Not
  Suitable with a reason on To Shortlist or My Hiring Tasks; reminder the next working morning, the recruiter and
  this company's HR a working day later; Reports show each manager's on-time share.
- **Interviews (REC-07):** booking notice from Hiring Settings (default 1 h); the panel gets the pack (resume through
  their own interview, answers, pre-screen, form, JD, questions) and confirms; reception (default: the site's gate
  keepers) gets the schedule only; the candidate gets a confirm request and the application form link.
- **Joint rating sheet (REC-08):** per round, questions (HR / situational / job) and "One Joint Rating Sheet": 12
  traits x 1-5 (placeholder list until the client's SOP list), total out of 60 and band, final when every panel member
  signed the same content; a change clears the signatures; a panel change re-opens it.
- **Offer fallbacks (REC-09):** 2nd / 3rd choice on the panel; after a decline or a lapse HR presses Offer to the
  Next Candidate (same terms; no choice left: the job is paused for shortlisting); the approved JD is the offer
  letter's last page; the reply deadline counts working days (default 3). A dropped joiner frees the opening.
- **Regret letters (REC-10):** every rejection needs a coded reason (HR renames them); the letter (English PDF, kept
  as an applicant file) goes once: attached for e-mail candidates, the polite text for phone candidates; bulk ones
  (closing a job, Send Regret Letters) go from the 10-minute job.
- Tests: `backend/tests/test_recruit_p4_manager.py`, `backend/tests/test_recruit_p4_panel.py`,
  `frontend/e2e/hiring_p4.spec.js`.

## 71. §66 phase 5: onboarding hand-offs: as built (2026-12-25)

Plan, decisions and checks: `docs/plans/2026-12-25-p5-onboarding-handoffs.md`; requirement
`docs/requirements/onboarding-handoffs.md`. Migration `b8d0f2a4c6e8_onboarding_handoffs_p5` (after §70's `a7c2e4f6b8d1`
since the merge into main; tables `payroll_checks`, `joiner_documents`, `task_links`; `restricted` on candidate files,
ID documents and sign requests).
- **Payroll checks new hires (ONB-06):** off until a company is listed under "Check New Hires For" (it needs two pay
  HR people). Hire, Add Employee and import open a check; pay is computed but held (bank, cash and WPS files,
  payouts, off-cycle, claims, advances) until another pay HR person approves; whoever verified the bank or IDs, hired
  or added the person cannot. Return with a reason; Send to Payroll Again (Payroll → New Hires).
- **Restricted documents (ONB-04):** HR without "See restricted documents" see "Restricted" with no number, file,
  edit or delete; opening one by its address answers 404 and is audited (`restricted_document_blocked`).
- **Documents a joiner owes (ONB-02):** an onboarding template's document set (due days from joining, restricted, a
  form to sign, grades); the join link lists them; an overdue required one stops Ready to Join until sent or waived;
  reminders every 3 days; after Day 1 they come from My Documents.
- **Forms the joiner fills in (ONB-03):** Agreements templates Filled by the Signer, signed from the join link and
  filed in the vault at hire.
- **Steps by grade, new owners (ONB-05, ONB-08):** the joiner's grade (from the vacancy) decides steps with Only For
  Grades; owners Facilities, Payroll and Outside vendor (an e-mailed `/task/<token>` link).
- **HelpDesk ticket for joiners (ONB-07):** an IT ticket opens within the hour; solving it ticks the step; a moved
  joining day adds a note; a dropped joiner closes it.
- **Orientation meetings (ONB-09) and the welcome notice:** time, place and host; Attended / Not Attended / Move; in
  both calendar feeds. Send Welcome Notice goes once (feed and e-mail).
- Tests: `backend/tests/test_payroll_checks_p5.py`, `test_restricted_docs_p5.py`, `test_joiner_documents_p5.py`,
  `test_signer_forms_p5.py`, `test_welcome_notice_p5.py`, `test_journey_handoffs_p5.py`; e2e
  `frontend/e2e/onboarding_handoffs_p5.spec.js`.

## 72. §66 phase 6: platform hardening: as built (2026-12-25)

Plan, decisions and checks: `docs/plans/2026-12-25-p6-platform-hardening.md`; requirement
`docs/requirements/platform-hardening.md`. All 7 acceptance criteria in one phase (owner, 2026-12-25). (Numbers 70
and 71 are phases 4 and 5, built in their own branches.)
- **ID numbers sealed:** PAN, UAN, ESIC IP, PF number, labour card / Iqama (`employee_statutory`), payees' PAN, the
  company's account numbers and the landlord's PAN in tax declarations are encrypted in the database (old values
  sealed by the migration, opened again on downgrade). An exact match still works (UAN clash, payee PAN, TDS
  matching); the contract-labour search finds a whole UAN only. The payout account hashes are keyed (HMAC), so a copy
  of the database no longer gives the account numbers away; key rotation renews them.
- **Masked by default, audited Show:** every screen shows `••••1234` (statutory card, document numbers, company
  account, payees, report previews, salary TDS screen); full HR, payroll, the auditor and custom roles with the new
  "See full ID numbers" switch have a Show button. Each Show is in the audit log (`sensitive_field_viewed`: who,
  whose, which fields, which screen, never the value); refused tries too. Statutory Edit asks first (one audit row).
  Files keep the full numbers (ECR, ESIC, Form 24Q / 16, bank and WPS files); a report download masks them for
  people without the switch and names the ID columns in its audit row.
- **Append-only audit log:** with `RUNTIME_DB_PASSWORD`, the app runs as `hrms_runtime`, which can't change, delete
  or truncate audit rows (the database refuses); the owner keeps the migrations. Old rows go only through
  `hrms_audit_trim()` (7-year floor; retention's audit years now 7 to 30). A trigger stops a change by mistake even
  for the owner. The day's seal is e-mailed to IT. System health and Security Controls say whether it is on.
- **Point-in-time recovery:** WAL archived every 5 minutes at most (encrypted, `BACKUP_DIR/wal`), weekly base backup,
  monthly restore drill, `restore-pitr.sh`; RPO 15 min / RTO 4 h written in the RUNBOOK (§9b) with the drill table.
- **Webhooks:** kept in the database until delivered: 3 quick tries, then 1 min, 5 min, 30 min, 2 h, 6 h, 12 h; then a
  dead letter (at once for a 4xx). Integrations → Webhooks → Dead Letters: Send Again, Send All Again, Discard with
  a reason; IT is told once a day while any wait. A restart loses nothing.
- **SAML 2.0:** a sign-in option can be SAML (metadata address or XML, or by hand); the sign-in page and callback
  are the same as OIDC. **SCIM groups:** the identity provider pushes groups; HR gives a group an HR role and scope;
  members get it and lose it when they leave the group. Full Group HR is never given by a group; HR made in the HRMS
  is never changed.
- **HR scope by department and site:** an HR Access row can name a site and / or a department (Organisation → HR
  Access → Only a Site or a Department); every list, report, export and AI answer follows.
- Tests: `backend/tests/test_platform_hardening_66_6.py`, `backend/tests/test_pg_hardening_66_6.py` (PostgreSQL);
  e2e `frontend/e2e/platform_hardening_66_6.spec.js`.

## 73. §66 phase 7: incentive plans and payroll-to-bank controls: as built (2026-12-25)

Plan, decisions and checks: `docs/plans/2026-12-25-p7-incentives-bank-controls.md`; requirements
`docs/requirements/incentive-plans.md` (I1-I7) and `docs/requirements/payroll-bank-controls.md` (B1-B8). All 15
criteria in one phase (owner, 2026-12-25); the Gulf WPS file moved here from phase 1.
- **Incentive plans (Payroll → Incentives):** cadence monthly, quarterly, half-yearly or yearly from the plan's year
  start; eligibility by grade, department, location, employment type, pay basis, months of service and not on
  notice; dated versions. A version's formula is fixed parts that add up (per unit, slabs, rating, percent of pay,
  production above target), an optional rating multiplier, pro-rata for joiners and leavers (days, full or none), a
  cap (lines above it are flagged and need a note) and a minimum payout. A run uses the version in force on the
  period's first day; a version used by an approved run is locked; a version changed after calculating needs
  Calculate again (`recalculate_first`). Measures come by sheet (template, check, apply). Money in decimals; each run
  keeps the SHA-256 of its inputs.
- **Maker and approver:** whoever created, calculated or sent the run cannot approve it (`maker_cannot_approve`); the
  approver is another pay HR person (a custom role needs the Approve switch); the approver's own line is held back
  for a third person. Approved lines become incentive pay inputs in the pay month, or the next open month; a leaver
  with no open month is listed as outside payroll. A correction run pays the difference, negative too. Incentives can
  no longer be typed as monthly inputs or sent in the inputs sheet.
- **Production incentive:** the factory above-target incentive is now a "Production Incentive" plan (made by the
  migration for each company whose piece rates pay one); piece pay stays wage. From the switch month (`incentive_production_from`, the migration
  month) a payslip gets it only from an approved run; an older draft still carrying it cannot be finalised
  (`production_moved`).
- **Payslip:** the incentive line carries the plan's name and How It Was Worked Out (plan, version, measures, result),
  for the employee only (`GET /payroll/record/{id}/incentives`).
- **Finalise checker:** Send for Finalising, then another pay HR person finalises; whoever computed or sent cannot
  (`not_sent`, `maker_cannot_approve`), for automatic-run payslips and off-cycle runs too. The only pay HR approver of
  a company may do both, audited `payroll_finalised_sole_hr`. On for new companies; others switch it on under Payroll
  → Payroll Settings (with the Usual Pay Day).
- **Every salary file through a payment batch:** the 8 direct files (Gulf bank file, WPS SIF, Qatar and Oman SIF,
  bank salary CSV; India compliance bank file, off-cycle bank file, released holds file) answer 410
  `moved_to_batches`, and their pages link to Pay by Payment Batch. Gulf batches are in the company's currency with
  IBANs masked, Gulf limits per currency, and the WPS SIF, bank layout or salary list made from the batch only.
- **File evidence:** the file is made once, at the first download, stored encrypted with its SHA-256, size, rows,
  total and time; later downloads give the same bytes (`X-File-SHA256`); a stored file that is gone answers 409
  `file_missing` and is never rebuilt. Auditors see the hash, not the file.
- **Control total, pay date, duplicates:** Register Check compares each line with its payslip's net before approval
  (`control_total_mismatch`); a reopened payslip's line is cancelled and the batch recounted. Pay date from the
  company's Usual Pay Day, editable, past refused (`pay_date_passed`), used as the value date in the India files and
  Gulf layouts (the SIF has no such field). The same payslips in a second live batch answer 409 naming the batch
  (`duplicate_batch`).
- **Bank response:** each bank layout sets its response columns (match field, status, UTR, reason, amount and the
  words for paid and failed). Upload marks lines paid with the UTR or failed with the reason, matched on reference,
  employee code or WPS ID plus the amount; unmatched rows are listed masked. Rejected by Bank fails the whole batch and
  its lines can be batched again.
- **Reconciliation** per currency, with off-cycle and Gulf batches. **Masking:** the company's India account is
  masked for everyone with an audited Show (§72's rule, kept at the merge); the Gulf paying IBAN without the bank
  field switch; a masked save keeps the old value.
- Tests: `backend/tests/test_incentives_p7.py`, `test_payroll_controls_p7.py`, `test_bank_controls_p7.py`,
  `test_gulf_bank_files.py`; e2e `frontend/e2e/incentives_bank_p7.spec.js`, `gulf_bank_files.spec.js`.

### Merge of §70-§73 into main (2026-12-25)

The four branches were merged in order (§70, §71, §72, §73) on `merge/phases-4-7`, conflicts resolved by hand.
- **One alembic line:** `f3a5c7e9b1d4` → `a7c2e4f6b8d1` (§70) → `b8d0f2a4c6e8` (§71) → `d6f8b0c2e4a7` (§73, built as
  `c4e6a8b0d2f4`, the id §72 also used) → `c4e6a8b0d2f4` (§72, head). §73 runs first, so §72's sealing also covers
  the Gulf IBANs that §73's migration moves into `company_bank_accounts`.
- **Rules across phases:** a restricted document (§71) shows HR who may not open it no number and no Show, and its
  reveal answers 404 on the record; full HR see its number masked with Show (§72). The company's India account keeps
  §72's rule (masked for everyone, audited Show). The new-hire hold (§71) covers every payment batch line (month,
  off-cycle, Gulf WPS) now that §73 makes every salary file from a batch. Dropping a joiner (§70's service) closes
  their HelpDesk tickets (§71); Offer to the Next Candidate copies the joiner's grade too. §72's scope rows by site
  or department also take the stand-in person used for joiners (§71's pay approvers and joiner documents, the
  pre-boarding notices): `org_scope.covers` reads a site from `location` too (it crashed the New Hires settings).
- **Left for later, fixed on `fix/gulf-iban-followups` (migration `752eb7d96f80`):** Gulf Bank File Settings shows
  the paying IBAN masked for everyone, with an audited Show IBAN through `POST /payouts/accounts/reveal?entity_id=`
  (as India's account), and a masked save keeps it. The migration drops the old plain `debit_iban` copy from the
  `gulf_bank_files` setting (a company account with no IBAN gets it first, sealed); `save_settings` no longer writes
  it back. Gulf payment-line fingerprints are keyed (`payouts._ghash` through `fieldcrypt.lookup_hash`, key string
  `payouts.gulf_account_key`): the migration re-keys existing lines, `key_check.rehash_accounts` renews them (IBAN,
  bank code, WPS ID) at a key change. Still so: §72's migration gives any Gulf line that exists when it runs a
  random fingerprint (it knows only India's), so going below `c4e6a8b0d2f4` and up again makes unpaid Gulf batches
  "changed": cancel and prepare them again. Checks: unit suite 2959 passed; §72's PostgreSQL test 7 passed (a Gulf
  line re-keyed, the setting cleaned, down to §72's and §73's revisions and up); `gulf_bank_files` spec on 5205 (2
  passed) and the screen in screenshots at 1280 and 390 px; `vite build`, `check-i18n`, `check-contrast`,
  `build-app-map --check` pass.
- **Checks:** unit suite 2956 passed (then the scope fix with its test and the related suites); §72's PostgreSQL
  test on the merged chain (6 passed), down to `f3a5c7e9b1d4` and up again, a Gulf IBAN moved by §73 and sealed by
  §72. On 5215 (migrated in this order): the four phases' specs (desktop 30, phone 1) and the related older specs
  pass, except two that need 5195's data (a careers logo on company 3, an agency to pick). Phase 5's spec now puts
  the new-hire check setting back (it sent list positions, kept the check on and held later specs' pay). `vite
  build`, `check-i18n`, `check-contrast` and `build-app-map --check` pass.

## 74. §66 phase 8: succession planning and workforce reports: as built (2026-12-25)

Plan, decisions and checks: `docs/plans/2026-12-25-p8-succession-workforce-reports.md`; requirement
`docs/requirements/succession-and-workforce-reports.md` (S1-S6). All six criteria in one phase (owner, 2026-12-25);
ADR 0008 (employment history as dated events caught at flush time), ADR 0009 (succession data access).
- **Employment history:** every change to a person's company, site, division, department, designation, grade,
  manager, employment type, status or being on the rolls is kept as a dated `employment_events` row, whoever writes
  it (one `before_flush` listener; no writer edited except `job_changes.apply`, which passes its effective date). On
  the rolls = active and not exited. Dates: leaving the day after the last day (last working day, else the end of an
  ended internship, else today); hire and rejoining the joining day; confirmation its day; anything written within
  24 hours of a new joiner's hire, their joining day; else the day written. Back-dated job changes win from their
  date on (events fold in written order). HR corrects an entry with a reason (Employee → Employment History →
  Correct; the old entry stays, audited `employment_history_corrected`); a correction that would change today's
  values is refused (`changes_today`). A daily check (02:30, and one minute after start) records anything written
  outside the app (seed, scripts, raw SQL) as a `reconcile` entry. The migration rebuilt the history from job
  changes, confirmations, exits and internships; people it could not date are listed under Workforce Reports.
- **Workforce Reports (`/workforce-reports`, HR, Reports area):** Staff Movement per department, site or company for
  any period (opening, joiners, transfers in, leavers, transfers out, closing, promotions beside; balances by
  construction, a tick says so; a number opens its people; xlsx). A leaver counts in the period of their last working
  day; the closing leaves them out; Headcount On a Date counts them that day. Headcount On a Date groups by
  department, site, company, division, designation, grade, type, status or manager, with People on That Date (xlsx).
  A scoped HR counts people while their values that day were in the scope.
- **Succession (`/succession`, restricted):** critical roles (company + title + department + site, holder or vacant,
  why, impact and risk of loss with a reason for high), successor slates with readiness Ready Now / 1-2 Years / 3+
  Years, development needs and order; gaps (vacant, holder leaving, successor left or on notice, no successor, none
  ready now, the same person on more than 3 slates, not reviewed for a year); summary with coverage; talent reviews
  with the 9-box of a released cycle beside each person as input only, decisions recorded and applied to the slates,
  read-only minutes after closing (xlsx). HR leadership = full HR or a custom role with the new Succession area;
  department heads and line managers (direct reports) see and propose for the roles they lead, everyone else 403
  `not_your_role`; nobody sees or decides their own place (`own_place`). Proposals reach leadership's Inbox. Every view
  is audited (`succession_viewed`), changes with ids only; not in My Data; removed when a person is anonymised.
- **Time per Stage (Hiring → Reports):** every stage change is kept in `application_stage_events` (rebuilt from the
  `application_stage` audit lines); average, median and longest days per stage for applications that left it in the
  dates, those still in it, then Selected → Offer Sent → Accepted → Joined; applications whose early moves predate
  the history are left out and counted.
- Tests: `backend/tests/test_workforce_history.py`, `test_workforce_reports.py`, `test_succession.py`,
  `test_pg_workforce_p8.py` (PostgreSQL 16: rebuild, model match, down and up); e2e
  `frontend/e2e/succession_workforce_p8.spec.js`.
- Known: the HR screens and the two new menu labels are English in every language (the Inbox chip is in 10); the
  Report Builder's person columns stay today's values (owner's decision 6); rehires done through Hiring before go-live
  keep only their last stint; a fresh demo install's history starts when the app first sees each person.

## 75. §66 phase 9: learning nudges and the outside LMS: as built (2026-12-25)

Plan, decisions and checks: `docs/plans/2026-12-25-p9-learning-nudges.md`; requirement
`docs/requirements/learning-nudges.md` (L1-L6); ADRs 0010 (the outside LMS connector) and 0011 (one reminder engine).
All six criteria in one phase (owner, 2026-12-25); migration `85226480d5d7` (down `9f6c59c97811`, §74's, since the merge into main).
- **Reminder rules (Learning Admin → Reminders):** days before (up to 4), on the day, overdue the day after and then
  every N days (at most M), channels App / WhatsApp / E-mail, up to 3 escalations (after N overdue reminders: one
  interval after the Nth, to the manager, the HR who cover the person or a named person, by app and e-mail, one message
  per recipient listing everyone due), a note added to the message, the send hour in the person's site time, one default
  rule. Rules are install-wide: only HR for all companies edits them (`group_hr_only`). A course picks a rule, else the
  default, else the built-in Standard (the old reminders: 3 days before, on the day, overdue every 7 days, app +
  WhatsApp, the manager with the first overdue reminder; the weekly days move to due + 8, + 15).
- **One engine** (`services/learning_nudges.py`) replaces the fixed loop in `learning.run_daily`: the latest learner step
  whose day has come goes once (a step counts as sent once any channel went; a step whose day was before the course was
  given is skipped), each escalation once per assignment. Claim, then send: the step's rows are committed as `sending`
  first (unique per assignment, step, recipient, channel), so the scheduler and Send Now never send twice; a row left
  `sending` an hour becomes failed and is never re-sent. A channel that cannot reach the person is `skipped` with the
  reason (`messaging.why_not`, e-mail not set up, no address); with every channel skipped the app notification goes. The
  migration copied the old "course" once-guard rows of open assignments as `legacy` rows; the engine never reads
  `ApprovalReminder`. Send Now runs in the background for the asking HR's people (one run at a time, `learning_leases`).
- **Delivery report:** per course and channel, reminders and escalations apart: sent, delivered (the app; WhatsApp /
  SMS when the provider says so; e-mail "not known"), failed, skipped, opened (the person opened the course from that
  message's link, a token per message; no pixel), WhatsApp read. Meta's status webhook now keeps `delivered` and `read`
  (ranked, never going back), for every WhatsApp message. People behind a count, Excel. Scoped HR see their people.
- **Mandatory and opt-out:** a Mandatory switch per course (the migration set it for safety, induction, compliance,
  POSH, conduct, privacy, security and "before work" courses; "before work" is always mandatory). An employee stops or
  restarts an optional course's reminders (escalations and renewal notices too), per person and course; a mandatory
  course answers 409 `mandatory_course`.
- **Recommendations (My Learning, 10 languages):** up to 5 active non-mandatory courses with their reasons: the course's
  Recommend For has the person's designation or department, one of their open development / training goals (or a goal
  of a PIP they can see) shares a keyword, or 3+ people in the same role passed it in 12 months. Never review ratings
  (owner). Start only on a recommended course (source `self`, no due date, no reminders; a later HR / rule / manager /
  journey assignment turns it into the real one); Not Interested hides it.
- **Outside LMS:** the root's connector (System Console → Settings → Outside LMS): off, file import only, or REST with
  paths and field names, checked before saving, the key sealed and never sent to another host. The sync (15-minute job,
  every N hours; retries 15 min / 30 min / 1 h / 2 h / 6 h; Sync Now) reads the catalogue (new, changed, gone; a link
  change on the same host follows, others wait for HR) and the completions since the cursor (updated-since minus 1 h,
  else 48 h plus a daily 30-day re-read; dedupe by key; 200 pages a run with saved progress; next links only on the same
  host). A completion passes the open assignment (or a new one, source "Outside LMS") with `completed_via = lms` and
  its source `api` / `file`; an older completion never passes a renewal; completions older than 7 days send no
  "passed". Unmatched ones wait (no person / course not linked) until linked or group HR picks the person with a note.
  File import (completions or catalogue): Check, then Import with a note (the file's SHA-256 audited). Group HR only for
  sync, mapping and import. Anonymising a leaver blanks the e-mail / code the LMS sent.
- **L1:** every pass records how it came (`completed_via`: quiz, items, hr, session, lms; empty before §75; report field
  "Completed by"); an LMS-linked course is never passed by opening its link and keeps its reminders after the link was
  opened (§67's pause stays for courses HR marks by hand).
- Merge notes: new files for the models, services, routers and screens; new lines only in `models/__init__.py`,
  `main.py`, `scheduler.py` (`lms_sync`), `report_datasets.py`, `retention.py`, `ai/app_notes.json`, `i18n/areas.js`,
  `system/Settings.jsx`; new function `messaging.why_not`; `wa_selfservice.statuses` extended; `learning.py` edited
  (`message_parts` shared by `_tell`, `pass_assignment(via=, tell=)`, `_make_real`, `run_daily`). Also fixed: the
  Departments list of Learning Admin's Rules tab was always empty (the API answers `{departments: [...]}`).
- Tests: `backend/tests/test_learning_nudges_p9.py` (24), `test_lms_p9.py` (14), `test_learning_recommend_p9.py` (5);
  `test_learning.py` and `test_phase1_66.py` unchanged and passing; e2e `frontend/e2e/learning_nudges_p9.spec.js` (4).

## 76. §66 phase 10: supplies (stock, requests, reorder, forecast, order approval): as built (2026-12-25)

Plan, decisions and checks: `docs/plans/2026-12-25-p10-supplies.md`; requirement `docs/requirements/supplies-forecasting.md`
(S1-S6, E1-E2, N1); ADRs 0012 (supplies in the HRMS, roles given to employees), 0013 (append-only stock ledger), 0014
(forecast and reorder). All criteria in one block (owner, 2026-12-25, recommended answer each time).
- **Opt-in module "Supplies"** (ADR 0002): off for every company until the root picks People Features → Supplies in the
  company's setup; its API answers "switched off" where it is off. Pages: `/supplies` (everyone, 10 languages),
  `/supplies/desk` (storekeepers, buyers, HR), `/supplies/setup` (HR, English).
- **Roles:** HR gives a Storekeeper role per store and a Buyer role (Procurement / Finance) per company; one person is
  never both in one company (`role_conflict`), HR never gives itself one. Storekeepers move stock and raise orders and
  adjustments; buyers approve orders and adjustments above the limit, set budgets and keep the catalogue; managers
  (and stand-ins) approve their team's requests; a request from someone with no manager goes straight to the store.
- **Catalogue per company** (items with unit, pack size, price, supplier, lead time, "employees may request", most per
  request; suppliers; categories shared); copy items between companies. Stores belong to sites, one default per site,
  each with the department its orders are charged to. An item or store with open work is not switched off.
- **Append-only ledger** (`supply_ledger`, ADR 0013): opening, receipt, issue, return, transfer out / in, adjustment;
  on hand, value and moving average cost are sums; no stock below zero; one writer locks stock-level rows in (store,
  item) order; a PostgreSQL trigger and the runtime login refuse UPDATE / DELETE / TRUNCATE; history blocks deletes
  (409). Receipts at the order price, issues and losses at the average, returns at the issue's cost, a find at the
  highest known price.
- **Requests (S2, E2):** employees never see quantities or prices ("In Stock" / "Will Be Back-Ordered"); the store
  issues all or part (never more than on hand), the rest stays back-ordered, the requester is told; returns and
  cancelled lines with a reason. Every issue row names the request, line, requester, department, store and storekeeper.
- **Counts and adjustments (S3):** blind counts against the ledger at the time counted; a difference needs a reason;
  the day's value of a store-item's adjustments above the company limit (5,000 INR, 250 AED / SAR / QAR, 25 KWD /
  BHD / OMR by default) waits for a buyer, never the raiser (`maker_cannot_approve`).
- **Reorder (S1) and forecast (S4, E1, ADR 0014):** position = on hand + on order − back-ordered; below the reorder
  point a line is added to the store's suggested order for the item's supplier (storekeepers and buyers told); checked
  after movements, request and order decisions and daily (07:00 India time). Forecast = 6 full months' average use ×
  a people factor (headcount plan change, else joiners and leavers; 0.5-2); safety stock from lead time; suggested =
  forecast − position + safety, rounded up to the pack; no history: the reorder point.
- **Orders and budgets (S5):** nothing is ordered before a buyer of the company (not the raiser) approves within the
  department's budget for the month (`no_budget`, `over_budget` with the figures); the order keeps the budget and
  committed amounts; numbers `PO-<year>-<0001>` from a locked counter; PO PDF; receive in part, close short, cancel
  (releases the budget); lines move to another supplier's order.
- **Reports (S6):** stock-outs, overstock, fulfilment time (median, 90th percentile), spend by department against
  budget, stock value, the ledger; each with Excel. **Inbox:** supplies requests (Approve / Reject), issues, orders and
  adjustments waiting; a daily reminder for requests waiting 2 days.
- Shared files touched with new lines only (merge notes in the plan); the opt-in list grows in `test_cctv_68.py`,
  module and area counts in `test_company_kind_50e.py`, `test_company_profile_53.py`, `test_hr_access_roles.py`.
  CCTV Setup's form dialog moved to `frontend/src/components/FormModal.jsx` (shared; CCTV Setup uses it unchanged).
- Tests: `backend/tests/test_supplies_76.py` (23), `backend/tests/test_supplies_pg_76.py` (7, PostgreSQL); e2e
  `frontend/e2e/supplies_76.spec.js` (7).

### Merge of §74-§76 and the Gulf follow-ups into main (2026-12-26)

The three phases (built side by side from `fbe9ebc`, each on `cfd80bc` at handover) and `fix/gulf-iban-followups`
were merged in that order on `merge/phases-8-10`; the numbers reserved for each phase held (no clash).
- **One alembic line:** `c4e6a8b0d2f4` → `9f6c59c97811` (§74) → `85226480d5d7` (§75) → `e4d9a8d35f23` (§76) →
  `752eb7d96f80` (Gulf follow-ups, head). §76's PostgreSQL test now steps down to §75's revision.
- **Conflicts:** the roadmap and `AGENTS.md` (each phase's section kept), the Sidebar's icon import (both), the HR
  roles test (§74 and §76 each add an access area: 22 now).
- **Checks:** unit suite 3074 passed (its 18 PostgreSQL tests run on PostgreSQL below); the PostgreSQL tests of §72 (with the Gulf follow-ups), §74 and §76 on the merged chain
  (18 passed); 5215 migrated in this order; the three phases' and the Gulf specs with related older ones (desktop 68
  passed; the one failure, a report on last month's attendance, has no November rows on 5215; phone 1 passed);
  `vite build`, `check-i18n`, `check-contrast` and `build-app-map --check` (94 pages) pass.
- **Full e2e on a fresh 5205 stack** (`test_all.sh e2e` on `1960da5`): 932 passed, 12 failed, 23 skipped (phone 36
  of 36). Fixed on `fix/e2e-after-merge`, the three new since 2026-12-24: Payroll had 11 tabs once §71's New Hires
  met §73's Incentives, 37 px too wide at 1440 px (`Tabs dense`: less padding on Payroll's row); `payees` looked for
  the full PAN that §72 masks; `cctv_68` (and `supplies_76`, the same pattern) used its module within the 10 s each
  API worker caches the switched-off modules (`waitForModuleCache` in `e2e/fixtures.js`). Also `report_library_35a`
  now asks for the "Month" field exactly (its second test then needs last month's attendance). The other 8 failures
  need 5195's data (one site, one contractor, no UAE employee, company 3, an agency, minimum wages, last month's
  attendance, the Production and Quality departments), as on 2026-12-24.

## 77. §66 phase 11: SOP leftovers after phases 1–10: as built (2026-12-26)

Plan, decisions and checks: `docs/plans/2026-12-26-p11-sop-leftovers.md`; requirement
`docs/requirements/sop-leftovers-p11.md`; ADRs 0015 (a person decides on knock-out answers) and 0016 (internal
applicants). The smaller items of the gap analysis's "Status after phases 1–10", in one block (owner, 2026-12-26).
Migration `1a9a4798ecac_sop_leftovers_p11` (after `752eb7d96f80`; tables `job_template_versions`,
`job_template_proposals`, `privacy_requests`; columns on `exit_cases`, `probation_policies`, `employee_id_documents`,
`job_templates`, `applicants`, `cameras`; the new exit steps on existing exit templates; the knock-out pin).
- **Resignation letter:** the person adds a PDF or photo (8 MB, encrypted) while the resignation is requested or
  acknowledged, HR at any time before it closes; a new one replaces the old one (deleted). HR and the person open it,
  the manager does not; HR's views are audited.
- **Four letters** on the exit (Exits → the exit → Letters): Termination Letter (termination, not confirmed; refused
  while confidential), Notice to the Labour Office (redundancy; HR's draft, never published to the person),
  Retirement Benefits Statement (from the F&F: lines, total, UAN and PF number, cover end), Leaving Tax Statement
  (India: the tax year to the last day and the approved F&F lines; Form 16 follows from TRACES). The two pay letters
  need the pay area.
- **New default exit steps:** phone number transfer (IT), fixed-asset notice (Finance), counselling and support
  information (HR, redundancy); the pension and insurer notice also for resignation, termination, redundancy and end
  of contract (existing templates only where HR had not changed its kinds). §69's funeral request step stays.
- **Welfare support:** an amount per company in Exit Settings (0 = off) becomes a "Funeral and welfare support" line
  of a death's F&F, with the next of kin as payee. Like every F&F it is paid outside payment batches.
- **Policies on the join link:** published policies that ask for an acknowledgement and fit the joiner (company, site,
  department) are read and accepted on the join link (PDF through the link session); HR sees "2 of 3 accepted"; it
  never blocks Ready to Join; on Day 1 each acceptance of the current version becomes the employee's acknowledgement
  (device "join link"). Pre-boarding settings: Policies on the Join Link (on).
- **Probation:** an early reminder N days before the decision (0 = off), once, to the manager or HR.
- **Documents:** a review date (HR told 30 days before and on the day); per category "Restricted by Default" and
  "Review Every N Months" (Check Documents → Category Settings).
- **JD templates:** every change is a version (fields, JD PDF, who, when, note) with Restore; managers see templates
  and Propose a Change (description, skills, questions, experience, education); HR approves (a new version) or
  returns with a comment from the Inbox; a proposal HR overtook is refused; nobody decides their own.
- **Internal applications (ADR 0016):** Jobs & Referrals → Apply (note, resume); one per job; not while on notice;
  the recruiter is told, the manager only with the Hiring Setting "Tell an Internal Applicant's Manager" (off); HR
  sees Internal Applicant with the current job and manager; My Applications with Withdraw.
- **Knock-out (ADR 0015):** a failed knock-out goes to HR review on a new install; the migration keeps automatic
  rejection where an install already hires.
- **Two-step sign-in:** Sign-in Security → required for No One / HR Only / HR and Managers / Everyone (default HR
  only); the same grace period; sign-in by code stays for everyone but HR (the code proves the phone; only password
  sign-ins need the second step); controls and the evidence pack name who is covered.
- **Photo views audited:** punch photos, unmatched faces, camera snapshots and visitor photos opened by anyone but
  the owner (`punch_photo_viewed`, `unmatched_face_viewed`, `camera_snapshot_viewed`, `visitor_photo_viewed`), once
  per viewer and photo in 10 minutes (per API worker).
- **Face match threshold:** Face Attendance → Match Threshold (0.30–0.90, default 0.45) for camera punches, face
  check-in and kiosks; a camera can have its own (Devices → camera). Read again within 10 s by each worker.
- **Privacy requests:** My Privacy → My Requests (access, correction, deletion, objection, other); Privacy (HR) →
  Requests: record one that came by e-mail, letter or in person, start, note, extend with a reason, done or refused
  with the outcome (the employee is told), the My Data ZIP for an access request, anonymisation of a former employee
  not on legal hold for a deletion request; due after 30 days (setting 1-90); reminders 5 days before and when
  overdue; Inbox; closed requests kept 7 years.
- **Follow-ups (2026-12-28):** the file viewer and My Exit's status chip in the 10 languages; HR adds or replaces a
  resignation letter on the exit; the Templates tab counts the JD proposals waiting for this HR person; an "Internal
  Applicant" chip on the pipeline.
- Tests: `backend/tests/test_sop_leftovers_p11_exits.py`, `_onboarding.py`, `_hiring.py`, `_platform.py`,
  `test_sop_leftovers_pg_p11.py` (PostgreSQL); e2e `frontend/e2e/sop_leftovers_p11.spec.js` (14 desktop, 1 phone).

## 78. §66 phase 12: the buildable leftovers after phase 11: as built (2026-12-28)

Plan, decisions and checks: `docs/plans/2026-12-28-p12-sop-leftovers.md`; requirement `docs/requirements/sop-leftovers-p12.md`
(43 criteria); ADRs 0017 (approval routes), 0018 (per-case access), 0019 (audit hash chain), 0020 (live video from a
site gateway). Owner, 2026-12-28: "yes and start building", one block tested at the end. Built from `main` 0f64bac
beside §77 (not yet merged); alembic `f9e35230ae45` after `752eb7d96f80` (re-pointed to §77's revision at the merge).
Nothing changes for a company until HR uses it; the audit chain and the "sent" rules apply to everyone.
- **Approval routes (ADR 0017):** Workflow → Approval Routes (HR): per request type (leave with WFH and short leave,
  overtime, attendance corrections, expense claims), a company or every company, When conditions on the request's
  facts, 1-5 steps (Reporting Manager, Skip-Level Manager, Department Head, HR, Finance, named people), priority,
  on / off; Try a Request shows the route and the people. A request copies the first matching route when sent
  (`approval_flows`); no route keeps today's steps. Only the current step's approvers decide (web, Inbox, WhatsApp, AI
  tools); HR covering the person may step in on the current step ("stepped in"); a step with nobody, or only the
  requester, goes to HR; any step may reject; withdrawing cancels it. Inbox items and reminders follow the step
  (reminder level step × 10 + 1, escalation + 2). The employee sees "Step N of M" on their own leave and claim (10
  languages). Manpower's level editor became the shared `StepsEditor`. Bug fixed: Approval Reminders for expense,
  travel and the other kinds were silently dropped (`SlaIn` knew three kinds).
- **Per-case access (ADR 0018):** a discipline case, a confidential grievance or a confidential exit can be
  restricted to named HR people, with a reason (the list holds the person restricting and an HR Head when the case
  has one). Other HR get 404 and lose it from lists, exports, files, Inbox, the hearings calendar, the person's case
  history and the exits report; parties by role keep access; notifications and approvers come only from the named
  people; audit views and the evidence pack hide the rows' details from others; only a named person changes or lifts
  it (audited); with no named person still active, the HR Heads among its handlers see it again. A restricted exit's
  letters also leave the person's Documents for other HR, who can't make new ones there either (403, no reason given);
  the letters' audit rows are masked too, by document and by file name. Its F&F is the named people's as well: other
  pay HR don't get it in Compliance → F&F (404 by id, 403 to preview or save one) or in "Full and final settlements
  pending", its audit rows are masked, and payroll says only "Paid separately" for that month. A letter or an F&F is of
  the exit that keeps its id, else of the last exit started when it was made, so a later exit open to all HR keeps its
  own. A restricted discipline case's letters have their audit rows masked the same way.
- **Performance:** a template can have up to 3 approval stages after the manager's review (Skip-Level Manager,
  Department Head, HR, named people; Performance → Cycles → Review Templates → Approval Stages); status "In
  approval"; Approve or Send Back with a comment (the stages start again); HR may step in; one reminder per stage
  after 3 days. Every save and send of self answers and the manager's review is a version (a draft within 10 minutes
  replaces the author's last); HR sees both parts and compares two versions; authors see their own; the self send is
  audited; a person's own self-review versions are in My Data.
- **Audit hash chain (ADR 0019):** each new audit row stores the previous chained row's hash and its own (SHA-256),
  written under a PostgreSQL try-lock (about 2 s, never a blocking wait; a row that cannot get it is written unchained
  and reported); a partial unique index refuses a fork; older rows stay covered by the daily seals; the 7-year trim
  records an anchor (`audit_chain_anchors`, append-only); the nightly job verifies since its last check and its seal
  mail carries the chain head; Security Controls → Audit Row Chain → Verify Now; the evidence pack carries the
  hashes. Bug fixed: a user agent past 400 characters failed the insert on PostgreSQL and lost the caller's work.
- **Bank statements:** Payroll → Payouts → Bank Statements: a bank CSV or Excel (headers found by themselves, or a
  saved column map), MT940 or camt.053; the same file twice is refused, overlapping entries are kept once, another
  account or currency is refused. Matching: the HRMS reference or UTR, a debit equal to a batch's file total near its
  pay date, or a unique amount with the payee's name or account end; a matched line in a sent batch becomes paid
  (statement date and reference) and a batch still approved becomes sent; returns are flagged for a person (Confirm
  Return moves the line to a new batch). Match, Unmatch and Not Payroll by hand (audited). Mark Sent and the bank
  response need the bank file made here; a response file on an approved batch marks it sent; each batch shows how it
  was sent and what the statements debited; reconciliation compares the two.
- **Reports:** the "Staff movements" dataset (joiners, rejoiners, leavers, promotions, transfers, other changes, from
  / to department, site, company and designation; person columns stay today's values); months without rows show 0
  in a report grouped by month inside a date filter; Workforce Reports → Headcount Trend (opening, joiners, transfers,
  leavers, closing per month; chart, table, Excel); library: Movements by Month, Transfers, Promotions, Headcount Trend.
- **Campaigns:** Hiring → Campaigns (HR): name, purpose, dates, budget per channel, vacancies, owner; applications to
  its vacancies while it runs count for it (`applications.campaign_id`); spend against budget per channel,
  applications by source, shortlisted, hired, cost per hire; a later end date needs a reason (history kept); the
  10-minute recruitment job starts and ends campaigns and closes their live posts (unless another running campaign
  has the vacancy or the campaign says not to) and tells the owner; Hiring Reports → By Campaign.
- **Live video (ADR 0020):** Devices → Face Models → Live Video (Group HR, audited): Through the HRMS (default) / From
  the Site Gateway / Off; a face model's Video Gateway (address and a sealed sign-in that is never shown); a camera's
  Stream Name. From the gateway, the browser's WebRTC offer goes to the HRMS, which checks the viewer, audits the view
  and forwards only the connection text (WHEP); the video comes from the gateway. With the gateway or off,
  `/face/stream` refuses and no page fetches a picture every second (one picture for enrolment stays). Sample
  MediaMTX config in `deploy/mediamtx/`, RUNBOOK section 14.
- **Also:** the Hiring tab row scrolls to the open tab; `test_offboarding_69`'s abandonment test no longer fails on a
  Monday (yesterday was a weekly off); the audit login check covers the anchors table.
- Tests: `backend/tests/test_p12_approval_routes.py` (18), `test_p12_case_access.py` (8), `test_p12_audit_chain.py`
  (10), `test_p12_performance.py` (11), `test_p12_reports.py` (11), `test_p12_bank_statements.py` (14),
  `test_p12_campaigns.py` (6), `test_p12_live_video.py` (33), `test_p12_pg.py` (7, PostgreSQL); e2e
  `frontend/e2e/p12_approval_routes.spec.js`, `p12_case_access.spec.js`, `p12_performance_reports.spec.js`,
  `p12_bank_campaigns.spec.js`, `p12_live_video.spec.js` (22 desktop tests in all).

### Merge of §77, §78 and the New Hires masking fix into main (2026-12-28)

§77 and §78 (both built from `0f64bac`) and `fix/new-hires-masking` were merged in that order on
`merge/phases-11-12`; the numbers reserved for each phase held.
- **One alembic line:** `752eb7d96f80` → `1a9a4798ecac` (§77) → `f9e35230ae45` (§78, head); §78's PostgreSQL test
  steps down to §77's revision.
- **Conflicts:** the roadmap and `AGENTS.md` only (each section kept). `audit_service.log_view_once` was the same
  block in both. "campaign" words added to `/hiring` in the app notes (§78 had left that line to §77). §77's new exit
  routes (resignation letter, extra letters) go through `_case`, so §78's per-case access covers them.
- **Fixed at the merge:** `central_settings_57`'s read-only check of HR's Face Models tab now leaves out §78's video
  gateway sign-in (`#gw-*`); the model's own name, URL and key stay the system root's.
- **Checks:** unit suite 3225 passed (its 29 PostgreSQL tests run on PostgreSQL: 29 passed); `vite build` (main
  script 1.04 MB), `check-i18n`, `check-contrast`, `build-app-map --check` (94 pages) pass; on a fresh 5205 stack the
  full desktop suite ran 171 tests before it was stopped for time (168 passed; the 2 contract specs need 5195's data;
  the Face Models check is fixed above), then the specs of both phases, the fix and the shared screens passed (91
  desktop, 6 phone).
- **Left open:** a restricted exit's letters are still listed under the person's Documents for other HR; whether the
  video gateway's address and sign-in belong on HR's Face Models tab or in the System Console (owner's call).

## 79. Phase 13: the Jamaica country pack: as built (2026-12-29)

Plan, decisions and checks: `docs/plans/2026-12-29-p13-jamaica-country-pack.md`; requirement
`docs/requirements/jamaica-country-pack.md` (J1-J11, 18 criteria); ADR 0021 (a third pack, its statutory lines in the
payslip's `social_items`). Owner, 2026-12-29: the SOPs' Jamaica points are in scope now (they were reference only
since §66); "monthly only, plan and build the Jamaica country pack"; "build whatever is required in the shared
files". Built from `main` f1d5d2d; alembic `a43aaf4edc5b` after `f9e35230ae45` (the person's TRN and NIS number,
sealed). Every figure is seeded from public sources (2026-12-29) and kept as entity rules for the client's adviser to
confirm; nothing changes for Indian or Gulf companies.
- **Company:** country Jamaica (JMD, America/Jamaica, Saturday-Sunday, pack `jamaica`); registrations TRN (9 digits),
  NIS and NHT employer numbers, HEART, Companies Office; the Jamaica Rules card (statutory rates and ceiling, PAYE
  rates and dated thresholds, the pension plan, the dated minimum wage, leave days, notice and redundancy tiers, the
  Sunday-to-Monday holiday rule, breach hours). New Jamaican entities' shifts pay overtime at 1.5 and holidays at 2.
- **Payroll (ADR 0021):** NIS 3 % + 3 % up to a twelfth of J$5,000,000, NHT 2 % + 3 %, Education Tax 2.25 % + 3.5 % on
  gross less NIS and pension, HEART 3 % (employer), the company pension plan (from joining or from confirmation;
  off statutory income up to 20 %), PAYE per pay period at 25 % / 30 % over a twelfth of the threshold in force
  (J$1,902,360 from 1 Apr 2026, J$2,003,496 announced from 1 Apr 2027). No HRA; the employer's lines also go to
  `employer_items` (the payslip's employer contributions); `tds` stays India's. Warnings for a missing TRN or NIS
  number and for pay under the national minimum (J$17,000 a 40-hour week from 1 Jul 2026).
- **People:** TRN and NIS number on the statutory form, the bulk import and the join link (a Jamaican hire: account
  and bank / branch code, TRN, NIS number; a photo ID by default), masked with the logged Show; one person per TRN;
  vault kinds TRN card, NIS card, birth and marriage certificates, motor vehicle documents, the previous P45.
- **Leave and holidays:** vacation 10 days (an editable 10-year figure), sick 10 days, leavers' vacation by days
  worked (1 per 22), a day's pay at month x 12 / 260; the Maternity Leave (Jamaica) preset (84 days, 56 paid, after 52
  weeks); Holidays → Load Jamaican Holidays (the ten days, Easter-based ones worked out, Sunday to Monday; once).
- **Exits:** the Jamaican F&F has no gratuity or end-of-service; redundancy pay after 104 weeks' service by the ETRP
  Act tiers (2 weeks a year to 10 years, then 3) with its working, none for misconduct; notice pay in lieu by the
  service table (2 / 4 / 6 / 8 / 12 weeks) when the field is left blank, at a week's wage; the employee's notice 2
  weeks; retirement ages by gender per company (Exit Settings). Letters: the labour notice to the Ministry of Labour
  and Social Security with the redundancy working and a job description synopsis (pay HR only); the retirement
  statement with NIS and the pension plan; the P45 in place of India's leaving tax statement; an NIS Contribution
  Letter for a retiree.
- **Returns:** Compliance → Monthly Files → Jamaica Returns: the S01 for a month (masked on screen, full in the logged
  Excel / CSV; HEART not due under J$14,444 of payroll), the S02 for a year, Make P24s (one PDF per person in My
  Documents; a re-run replaces that year's only). Statutory Dues: an S01 due on the 14th, in JMD; March shows the S02
  and P24 due 31 March.
- **Bank and privacy:** JMD salaries through payment batches with the account and bank / branch code (no IFSC);
  layouts NCB, JN, Scotiabank and a generic Jamaica ACH; RazorpayX refused for Jamaica. The breach log names the
  regulator per country (Information Commissioner for Jamaica) and counts the 72 hours to the report.
- **Shared files touched:** `models/org.py`, `routers/org.py`, `routers/compliance.py`, `routers/documents.py`,
  `services/payroll_service.py`, `services/payouts.py`, `services/bank_files.py`, `services/preboarding.py`,
  `services/hiring.py`, `services/bulk_import.py`, `services/leave_policy.py`, `services/exits.py`,
  `services/statutory_dues.py`, `services/privacy.py`, `core/access_areas.py` (`/api/jamaica`; the P24 preview is a
  file), `main.py`, `ai/app_notes.json`; frontend `Organisation`, `Compliance`, `Payroll`, `Exits`, `JoinLink`,
  `PrivacyAdmin`, `EmployeeDetail`, `Documents`, `StatutoryDetails`, `StatutoryDues`, `HolidaysModal`.
- **Checks:** unit 3273 passed, 32 skipped, 2 failed (`test_leave_register_43a`, `test_rehire`: they fail the same way
  on `main` on 29 December, a year-end date trap); PostgreSQL 32 passed (`test_jamaica_pg.py` 3); vite build (main
  script 1,038,316 bytes), i18n, contrast and the app map pass; e2e on a fresh 5205 stack: `jamaica_pack.spec.js` 5
  desktop + 1 phone (twice), 73 related desktop specs passed (compliance, dues, exits, Gulf, joiners, presets,
  offboarding, organisation, payouts, payroll run, preboarding, privacy, §77, vault); screens checked at 1440 and 390 px.
- **Left open (client's adviser):** cumulative PAYE and the previous employer's P45; age rules over 65; the 10-year
  vacation figure; overtime rates; the weekend substitution of holidays; the redundancy 10th-year boundary and wage
  base; TAJ upload formats; the banks' own file specifications; weekly or fortnightly pay (its own phase).

## 80. Phase 14: the SOP details left after phase 13: as built (2026-12-29)

Plan and checks: `docs/plans/2026-12-29-p14-sop-details.md`; requirement `docs/requirements/sop-details-after-p12.md`
(D1-D16, 17 criteria) plus D0 and D17 found while planning. Owner, 2026-12-29: "We need to build all the
requirements mentioned in the 4 shared PDF files"; "commit and push and start building phase 14". Built on
`feat/sop-details-p14`, stacked on §79 (`096ec0a`); alembic `70edb1219965` after `a43aaf4edc5b`. Other companies keep
today's behaviour except the rating sheet's default (D0, the SOP's own list) and the new default exit steps.
- **Recruitment:** the rating sheet's default is the SOP's 12 traits and bands (sheets started or signed keep theirs;
  a saved list wins); named posting channels (Hiring Settings; newspaper, job board, intranet, other; a run in days,
  7 for the SOP; several per vacancy, each with its own tracked link; campaign and source reports count them by name);
  interview follow-ups (the panel's reply-by time, 2 days before, with a reminder and "Not Confirmed"; the candidate,
  1 day before; the application form due the next day; scheduling inside the notice warns and needs a reason,
  logged); "Would you hire?" as yes / no or four levels; the regret-letter signatory with their own saved signature
  (someone in HR); Record the Call on a selected application.
- **Onboarding:** the join link also goes by e-mail (the joining date and the documents still owed, in the joiner's
  language); yearly disclosures (forms with yes / no, text and table questions, templates for related-party and
  connected-party disclosures, audiences everyone / grade level and above / named people, on joining, yearly on a
  date or the first business day of a month, Ask Now; My Space → Disclosures in 10 languages with reminders; answers
  final once sent; HR sees rounds and answers only with the new Disclosures area; 7-year retention; My Data);
  grade levels (Pay Grades → Level; journey steps "Grade Level and Above"); Parking pass and Workspace asset categories.
- **Pay:** a Cash Shortage deduction kind (monthly, the inputs sheet, the F&F; a note is needed).
- **Offboarding:** the pension administrator's exit notice (member-exit type from the kind, plan and policy numbers,
  HR-only) and a "statement received" step due 5 working days later; the exit interview form HR sets (the SOP's six
  sections built in; saved interviews keep their form); the separation checklist the person signs by e-sign (filed
  to the case and their documents); the SOP's items as default exit steps (access cards, credit card and tokens, toll
  pass, badge, parking pass, keys, vehicle, uniforms, health card kept or destroyed, home security and tracking);
  a redundancy's two meetings (the manager's, then HR's, with e-mailed invites) and the counselling information shared
  on approval; an absence alert needs the manager's and the next of kin's confirmation before the exit starts; final
  documents by e-mail; a death's all-staff notice e-mailed when shown; a death's F&F split among the nominees by share
  (Compliance's F&F card lists the split); the fixed asset notice for Finance. Restricted exits (§78) keep all of it
  to the named HR, the Agreements list and counts included.
- **Found while testing:** the inputs sheet wrote values under the wrong deduction column once Cash Shortage was added
  (fixed); four new specs waited on the save or on a hidden radio (fixed in the specs).
- **Checks:** unit 3317 passed, 37 skipped; 4 failed in the full run: `test_monthly_inputs` (fixed, its file then 16
  passed), `test_leave_register_43a` and `test_rehire` (the year-end date trap, same on `main`),
  `test_sweep_leaves::test_l33_a_stale_edit_gets_412` (the known flaky one; passes alone). PostgreSQL:
  `test_p14_pg.py` 5 passed (old exit templates get the steps once; down and up). Vite build (main script 1,042,337
  bytes), i18n, contrast, app map (96 pages). E2E on a fresh 5205 stack: the three `p14_*` specs 16 desktop + 1 phone,
  with 21 related older specs: 115 passed, `hiring.spec.js:297` (agency link, a fresh-stack data failure) and
  `compliance.spec.js:84` (a changed message, fixed and passed again with `payroll_run`); screens at 1440 and 390 px.
- **Left open:** a regret-letter signatory outside HR (an SVP) can't save a signature today; redundancy meetings are
  e-mailed invites, not in the calendar feed; the exit kind's name on My Exit stays English (as on `main`); the SOP
  form's questions stay English (the screen is translated). Setup on the client's company: advert approval, a 48-hour
  interview notice, "Would you hire?" yes / no, the Sunday Gleaner and caribbeanjobs.com channels, the regret
  signatory, probation 90 days with a 14-day reminder, the onboarding hand-offs by grade level, the payroll new-hire
  check, the disclosure forms, the SOP exit interview form and the counselling text.

## 81. Phase 15: the client gaps left after phase 14: as built (2026-12-29)

Plan: `docs/plans/2026-12-29-p15-client-gaps.md`. Owner, 2026-12-29: "we have to fullfill client requirements to use
our application". No migration; stacked on §80 (`dc42c1e`).
- **Regret letters:** the signatory may be anyone working here (an SVP); they are told, and save their own drawn
  signature in My Profile (a card only they see, 10 languages); HR's own signatory still saves it in Hiring Settings.
- **Calendar:** a redundancy's meetings in "My calendar": the person's once sent, and the meetings the manager and HR
  hold.
- **My Exit:** the exit's kind in the person's language.
- **Client questions:** `docs/client-questions-2026-12-29.md` (33 questions for the client's HR, IT and Finance: the
  CCTV detection, SV University, the salary banks, their other systems, the Jamaican payroll adviser's answers, their
  procedures and the settings to make).
- **Checks:** unit 3322 passed, 37 skipped, 2 failed (`test_leave_register_43a`, `test_rehire`: the year-end date
  trap, same on `main`); vite build (main script 1,043,429 bytes), i18n, contrast, app map; e2e on 5205:
  `p15_client_gaps.spec.js` with `p14_recruitment`, `p14_offboarding`, `exits`, `offboarding_69`: 22 passed; My Profile
  looked at in 1440 and 390 px.
- **Still open:** what the client's answers unblock (the CCTV detection model, LMS enrolment and sign-in, a direct bank
  link, connectors, the adviser's figures); the SOP exit interview statements stay English (the client works in
  English).

## 82. Phase 16: the client's SOP settings in one command: as built (2026-12-29)

Plan: `docs/plans/2026-12-29-p16-sop-settings.md`. Owner, 2026-12-29: "jo set karna hai wo sab karo" (the client
questions the SOPs answer). No migration; stacked on §81 (`f0fad39`).
- **The command:** `backend/scripts/sop_settings.py` (logic in `services/sop_settings.py`): a dry run lists each
  change; `--apply --by <full-HR email>` saves and audits each area (`sop_settings_applied`); a second run changes
  nothing. Values are set; HR's own forms, channels, steps and policy fields are kept.
- **What it sets:** hiring (advert approval, 48 hours' notice, Yes / No hire question, 3 days to answer an offer,
  Sunday Gleaner and caribbeanjobs.com), probation (90 days, check-ins 30 and 60, reminder 14 days before), the
  onboarding template "Staff (Onboarding SOP)" (ID card from The ID Man, business cards from Paperboy Ja., the
  Sagicor Property pass and the SOP's other steps), retirement 65 / 60, the SOP exit interview form, and the two
  yearly disclosures (related-party on; connected-party off until the client names who fills it in).
- **Also:** Jamaica's probation default (90, 90, 14) in `COUNTRY_DEFAULTS`; the disclosure templates come from
  `/disclosures/meta` (one copy for HR's editor and the command).
- **Still open:** steps by grade, the counselling text, the regret signatory and the connected-party audience wait
  for the client's answers (questions 29, 31-33).

## 83. A Jamaican company's year so far from the old payroll: as built (2026-12-30)

Plan: `docs/plans/2026-12-30-jamaica-year-so-far.md`. A Jamaican company that starts payroll in the HRMS part-way
through the year had year forms without the months its old payroll paid. Migration `9562a6a60ba6` (down
`70edb1219965`, additive).
- **Import:** Bulk Import → *Year So Far (Jamaica)* (kind `ytd_jm`, shown with a Jamaican company): per person and
  month, gross, the statutory income (optional) and both sides of NIS, NHT, Education Tax and the pension, PAYE and
  HEART. Refused: a person not at a Jamaican company, a month with an HRMS payslip, a month not paid yet. India's
  *Year So Far* (`ytd`) is unchanged, except that it points a Jamaican person to their tab.
- **Storage:** `ytd_figures.social_items`, the month's lines in a payslip's shape (India's columns stay 0).
- **Counted:** `jamaica_returns.earlier()` gives them as payslip-like rows: `exit_extras._jm_payslips` (the P45, marked
  "(earlier payroll)", the NIS contribution letter, the pension notice) and `jamaica_returns._year` (the S02, the
  P24s, whose period starts in the first such month). An HRMS payslip of the same month counts instead.
- **Not changed:** the S01, the statutory dues register and payment batches (the old system filed and paid those
  months).
