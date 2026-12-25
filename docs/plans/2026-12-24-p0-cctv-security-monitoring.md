# Plan: P0 CCTV alerts for cash-handling and vault areas (HRMS side)

- **Date:** 2026-12-24
- **Status:** Built (v2 approved by the owner 2026-12-24), branch `feat/cctv-alerts`; on 5215 only, see "As built"
- **Related:** `docs/requirements/cctv-cash-handling-monitoring.md`, `docs/plans/2026-12-24-sop-gap-analysis.md`
  (Phase 2), client checklist `docs/plans/2026-12-24-p0-discovery-checklist.md`, roadmap §66

## Context
The client's P0: about 12 security staff watch about 200 cameras and find most cash-handling cases after the event.
They want AI to watch cash-handling and vault areas and raise alerts that people review. new-hrms has a camera stack
for face attendance only: no object or activity detection, no security alert, queue or evidence custody (gap report
section 10). The detection model is not in this repo and the events are not defined yet.

Owner decisions (2026-12-24):
- Operators are **any employee given a CCTV role per site** (Operator or Supervisor), like gate guards; they see
  only the CCTV screens, nothing of HR or pay.
- Evidence is **up to 3 snapshots per alert, stored encrypted with a hash, plus a link to the clip** in the client's
  VMS; video never passes through the HRMS.
- Build the **vendor-neutral HRMS side now** with a simulator; the detection model is chosen after the client's
  discovery (checklist written in this phase).

## Changes after the architecture review (v2)
The review (framework `architecture-reviewer`, 2026-12-24) approved the boundary and the separate tables, with
changes. Checked in the code: `/api/security` is already sign-in security (`backend/app/routers/security.py`, auditors may write
there), company modules are opt-out (`company_profile.derive` uses `on.get(m, True)`), and the production default is
`PORTAL_MODE=hr_only`. So v2:
- uses the name **"CCTV Alerts"**: module `cctv`, API `/api/cctv`, pages `/cctv` and `/cctv/setup`, access area
  `cctv` (setup only);
- adds **opt-in modules** (`company_kind.OPT_IN`): `cctv` stays off for every company, 5185 included, until the root
  switches it on;
- adds a `cctv_events` table (idempotency for every event, the tuning log), a `cctv_staff` table (role per site),
  camera outages for uptime, model versions approved per source, legal hold actions, and a fixed order for writing
  evidence and committing;
- puts the ingest paths in `cloud_plan.CAPTURE` (detection never stops over billing) and the new tables in company
  scope (`org_scope`);
- lets CCTV staff sign in on `hr_only` installs, limited to an allow-list of paths (owner's choice).

## Scope
**In:** module "CCTV Alerts" (opt-in); zones, cameras, detection sources, approved model versions and rules; a signed
event API and heartbeat; events and deduplicated alerts; the queue (acknowledge, assign, note, escalate, resolve,
false positive; supervisor: reopen, legal hold and release, export); evidence custody (hash, watermark, access log);
CCTV roles per site; escalation of unacknowledged alerts; evidence retention with legal hold; camera uptime; a
dashboard; a simulator in the test stub; the vendor contract document; the client discovery checklist.
**Out:** the detection model; reading RTSP or VMS streams in the HRMS; face recognition or identity matching;
any link from alerts to discipline or employee records; WhatsApp alerts (in-app and push only).

## Assumptions & open questions
- A detection source belongs to one company (entity) and serves many cameras; a camera's site is its zone's site.
- Event types are codes the client defines (e.g. `cash_unattended`, `vault_open_after_hours`); stored as configured
  labels, not built-in logic.
- Operating hours use the site's time zone (`location_service` helpers, as `gate.py` does).
- Snapshots: JPEG, at most 300 KB each, at most 3 per alert; only alerted events keep pictures.
- Open (client): exact events, first cameras, VMS clip links, thresholds, review hours, retention (checklist).
- Sign-in (owner, 2026-12-24): where `PORTAL_MODE=hr_only`, people with a CCTV role may sign in too, and reach only
  the CCTV pages, their own notifications and their own password / two-step settings; other employees stay out.

## User flows
1. **HR setup** (CCTV Setup, English, HR with area `cctv`): the root switches the module on → zones (site, name,
   kind, purpose, owner, retention days, hours) → detection source (secret shown once; approved model versions) →
   cameras (source camera reference, zone, VMS channel) → rules per zone (event type, minimum confidence, severity,
   when, dedupe minutes) → people: CCTV role per site (HR may grant only for sites in their scope, never to themselves).
2. **Detection** → `POST /api/cctv/events` (signed) → event stored → rule check → new alert, merged into an open one,
   or "not alerted" with the reason → notice to that site's operators after the commit.
3. **Operator** (CCTV page, 10 languages, phone or desktop): queue → alert → watermarked snapshots ("Checking file"
   while the virus scan holds them), clip link, details, history → acknowledge, assign, note, escalate, resolve
   (outcome note) or false positive (reason).
4. **Supervisor:** also reopen, legal hold and release (reason), export (reason), dashboard; escalations when a high
   or critical alert waits too long.
Error states: unknown camera → 422 and counted on the source; module off for the source's company → 409; evidence
changed → "Evidence changed" (code `evidence_changed`) and reported; file held by the scanner → `evidence_held`.

## API contract (all under `/api/cctv`)
| Method | Path | Auth / who | Request | Response | Errors |
|---|---|---|---|---|---|
| POST | `/events` | source: `X-Cctv-Source`, `X-Timestamp`, `X-Signature` = `webhooks.sign(secret, "<ts>." + raw body)`, compared with `hmac.compare_digest` | `{v:1, event_id, camera, type, confidence, occurred_at, model:{name,version}, snapshots:[base64 JPEG ≤ 300 KB, ≤ 3], clip_url?}` | 202 `{event_id, outcome: alerted / merged / not_alerted, alert_id?, reason?}`; a repeated `event_id` returns the first answer | 401 signature or older than 5 min; 409 module off; 413 too big (checked from `Content-Length` first); 422 unknown camera / bad JPEG / bad fields |
| POST | `/heartbeat` | source (signed) | `{v:1, cameras:[{camera, state, error?}]}` | 204 | as above |
| GET | `/alerts` | CCTV staff (their sites) | `status, severity, site, zone, from, to, page` | page of rows | 403 |
| GET | `/alerts/{id}` | CCTV staff (their sites) | — | alert, events, evidence list (no images), actions | 404 outside their sites |
| POST | `/alerts/{id}/{action}` | operator: `acknowledge, assign, note, escalate, resolve, false-positive`; supervisor also `reopen, hold, release` | `{note?, assignee_id?}`; note required for resolve, false-positive, reopen, hold, release | the alert (conditional update on the expected state) | 409 wrong state or changed meanwhile; 422 |
| GET | `/evidence/{id}.jpg` | CCTV staff (their sites) | — | watermarked JPEG (viewer, time, alert), `no-store` | 404; 409 `evidence_held` / `evidence_changed` |
| POST | `/alerts/{id}/export` | supervisor | `{reason}` | ZIP: watermarked images, alert and actions JSON, manifest with each picture's original and watermarked SHA-256 | 403; 422 |
| GET | `/dashboard` | supervisor; operator read-only | `from, to, site` | counts, median acknowledge / resolve minutes (computed in Python), false-positive rate, camera uptime %, sources last seen | 403 |
| GET/POST/PUT/DELETE | `/setup/{zones,cameras,rules,sources,staff}` | HR (`require_admin`, area `cctv`), within their company scope | per table | rows | 403; 409 in use |
| POST | `/setup/sources/{id}/rotate` | HR | — | the new secret, shown once | — |

The contract for detection vendors goes in `docs/integrations/cctv-event-api.md` (signing example, fields, answers,
limits, retries).

## Data model & migration
One Alembic migration, new tables only (integer keys like the rest of the schema; expand-only; downgrade drops them):
- `cctv_sources` (name, entity_id, secret_enc via `secretbox`, approved_versions JSON, is_active, last_seen_at,
  last_error, refused_count)
- `cctv_zones` (location_id, code unique per site, name, kind: cash_counter / vault / cash_room / other, purpose
  NOT NULL, owner_id, retention_days default 30, hours JSON, is_active)
- `cctv_cameras` (name, source_id, source_ref unique per source, zone_id NOT NULL, vms_channel, state, last_seen_at,
  offline_since, is_active); the site comes from the zone and must belong to the source's company
- `cctv_camera_outages` (camera_id, started_at, ended_at) like `DeviceOutage`, for uptime
- `cctv_rules` (zone_id, event_type, label, min_confidence, severity: low / medium / high / critical, when: always /
  in_hours / out_of_hours, dedupe_minutes default 10, is_active)
- `cctv_events` (source_id, event_id UNIQUE per source, camera_id, alert_id NULL, outcome: alerted / merged /
  not_alerted / refused, reason, event_type, confidence, model_name, model_version, occurred_at, received_at)
- `cctv_alerts` (location_id, zone_id, camera_id, rule_id, source_id, event_type, severity, confidence,
  model_version, occurred_at, received_at, last_seen_at, repeat_count, status: new / acknowledged / escalated /
  resolved / false_positive, assignee_id, escalation_sent_at, legal_hold, clip_url, closed_at); index
  (location_id, status, occurred_at) and (status, severity, received_at)
- `cctv_evidence` (alert_id, path `cctv/<alert_id>/<sha256>.jpg`, sha256, size, captured_at, purged_at)
- `cctv_actions` (alert_id, actor_id, action, note, at) and `cctv_evidence_access` (evidence_id, actor_id, action:
  view / export, ip, at): append-only, no update or delete route
- `cctv_staff` (employee_id, location_id, level: operator / supervisor, granted_by, granted_at), unique
  (employee_id, location_id)

## Backend changes
- New: `backend/app/models/cctv.py`, `backend/app/services/cctv_alerts.py`, `backend/app/routers/cctv.py`
  (prefix `/cctv`).
- Ingest order: check signature, size and that each snapshot decodes as JPEG (Pillow) → insert the event (and the
  alert) and flush; on a duplicate `event_id` return the first answer → write files to fixed paths with
  `filestore.write` (encrypted, scanned) → insert evidence rows → commit (on failure delete the written files) →
  notices after the commit (`notification_service.notify(..., commit=False)` then commit).
- Rules: approved model version, minimum confidence, hours in the site's time zone, dedupe window (merge into the
  open alert, `repeat_count`), per-camera rate limit counted from `cctv_events` (a "noisy camera" notice to
  supervisors).
- `backend/app/core/permissions.py`: `CCTV_DESK` and `CCTV_SUPERVISE` from `cctv_staff` (loaded with the user, like
  `gate_location_id` gives `GATE_DESK`); HR gets neither automatically.
- Sign-in on `hr_only` installs (`backend/app/core/dependencies.py` `portal_access_error` and `get_current_user`,
  `backend/app/routers/auth.py` password, code and SSO sign-in): a non-HR person with a `cctv_staff` row, in a company
  with the module on, passes; their requests are limited to `CCTV_ONLY_PATHS` (`/api/cctv/` except `/setup`,
  `/api/auth/`, their own sign-in security, notifications and push), like `AGENT_ONLY_PATHS` for the desktop agent.
  The frontend shows such a person only the CCTV pages.
- `backend/app/core/access_areas.py`: area `cctv` with only `/api/cctv/setup` (keeps the access-areas route test
  green).
- `backend/app/services/company_kind.py`: module `cctv` ("CCTV Alerts", GATED, prefix `/api/cctv`) and
  `OPT_IN = ("cctv",)`: `off_of` adds it unless the company profile turned it on; `backend/app/services/company_profile.py`:
  People Features option "CCTV Alerts", left out of the base and "All Features" presets. Update
  `test_company_kind_50e` (module count) and `test_company_profile_53` (`derive(all)`).
- `backend/app/services/cloud_plan.py`: `/api/cctv/events` and `/api/cctv/heartbeat` in `CAPTURE`; the service still
  answers 409 when the source's company has the module off.
- `backend/app/services/org_scope.py`: zones and cameras (by site) and sources (by entity) in company scope;
  `cctv_staff` is scoped by its `employee_id`.
- `backend/app/services/push.py`: `cctv_alert` in `PUSH_EVENTS` with texts in en / hi / ar.
- `backend/app/services/retention.py`: an evidence step in `run_daily` (purge pictures after the zone's days unless
  the alert is open or on hold; keep the hash; sweep orphan files; counts-only audit).
- `backend/app/scheduler.py`: escalation check and source / camera offline check every minute (index-backed).
- `backend/tests/face_stub/`: `POST /stub/cctv/emit` signs and sends a sample event with a generated JPEG.
- Audit (`log_action`): setup changes, role grants and revokes, rotations, holds, exports.

## Frontend changes
- `frontend/src/pages/CctvAlerts.jsx` (new, `/cctv`, alert detail `/cctv/alerts/:id`): Alerts and Dashboard tabs,
  refresh every 15 s, 360 px up, texts in `frontend/src/i18n/messages/cctv.js` in 10 languages.
- `frontend/src/pages/CctvSetup.jsx` (new, `/cctv/setup`, HR, English): Zones, Cameras, Rules, Sources, Staff;
  shared `Tabs`, `Modal`, `EmptyState`.
- Sidebar: "CCTV Alerts" in My Space for CCTV staff; "CCTV Setup" under Manage when the module is on; entries in
  `app_notes.json`; `node scripts/build-app-map.mjs --check`.

## Security considerations
- Forged or replayed events → HMAC over timestamp and raw body, 5-minute window, `event_id` idempotency; secrets
  sealed, shown once.
- Operators seeing HR data → no HR permission; every CCTV route checks the site against `cctv_staff` (404 outside);
  on `hr_only` installs their sessions reach only the CCTV allow-list.
- HR seeing raw evidence → HR has setup only; HR cannot grant themselves a role; grants only within their scope.
- Evidence tampering → SHA-256 at receipt checked on every view and export; append-only actions and access log.
- Evidence leaving → export for supervisors only, reason required, watermarked, logged.
- Flooding and storage → size and count caps, rate limit, retention; worst case about 0.9 GB a day at 300 KB.
- Misuse for discipline → no route links alerts to employees; outcomes are Security's free text.

## Observability
Source last seen, last error and refused count on Setup; camera states and uptime from heartbeats; the event log
with outcomes and reasons (for tuning); dashboard; audit entries above.

## Tasks
- [x] 1. Migration + models; upgrade / downgrade on SQLite and on Postgres (5205).
- [x] 2. Opt-in module, access area, permissions from `cctv_staff`, company scope, `CAPTURE` — unit tests.
- [x] 3. Ingest + heartbeat (signature, idempotency, rules, dedupe, rate limit, evidence order) — unit tests.
- [x] 4. Queue actions, notices, escalation — unit tests.
- [x] 5. Evidence view, export, retention step — unit tests.
- [x] 6. Setup API — unit tests.
- [x] 7. Dashboard and uptime — unit tests.
- [x] 8. Simulator in the face stub; vendor contract document.
- [x] 9. Frontend pages, sidebar, app notes, app map, 10 languages.
- [x] 10. Playwright on 5215 (one worker): setup → simulator event → operator acknowledges, views evidence, marks
  false positive → supervisor holds and exports; phone 390 px; Arabic (RTL).
- [x] 11. ADRs `0001-cctv-monitoring-boundary` and `0002-opt-in-company-modules`; roadmap "as built"; tester notes
  in `AGENTS.md`.

## Test plan
| Behaviour | Level | Cases |
|---|---|---|
| Ingest | unit | good signature → alerted; bad / old signature → 401; same event_id twice → same answer, counted once; repeat in dedupe → merged; below confidence, outside hours, unapproved model → not_alerted with reason, no pictures kept; unknown camera → 422; bad JPEG → 422; too big → 413; module off → 409; works while the cloud plan is read-only |
| Scope | unit | operator of site A: site B alert → 404; employee without a role → 403; HR without a role → 403 on alerts, 200 on setup; HR granting themselves or outside scope → refused; operator cannot read other people's HR or pay records |
| hr_only sign-in | unit | CCTV staff sign in and reach `/api/cctv/alerts`; the same person gets 403 on `/api/employees` and `/api/leaves`; an employee without a role is refused at sign-in; role removed → next request refused; `all_roles` installs unchanged |
| Opt-in | unit | new module off for every existing company; on only when the profile turns it on; `/api/security/*` (sign-in security) unaffected |
| Actions | unit | each transition; notes required; reopen / hold / release supervisor only; a stale state → 409; actions never edited |
| Evidence | unit | hash stored; changed file → `evidence_changed`; held file → `evidence_held`; view logged; watermark present; export supervisor only, manifest original hashes match the stored ones |
| Jobs | unit | escalation once (`escalation_sent_at`); offline camera → outage row and uptime; retention purges, keeps hash, skips holds and open alerts, removes orphan files |
| UI | Playwright | the journey above, phone and RTL |

## Risks & rollout
- Detection not ready → simulator plus the vendor contract; pilot on a few cameras after discovery.
- False-alert flood → dedupe, rate limit, rule thresholds, approved model versions.
- Privacy → opt-in module, purpose required per zone, no identity features, retention per zone, client sign-off.
- Rollout: 5215 → 5205 suites → 5195 testers; 5185 only on the owner's go after the client's privacy approval.
- Rollback: switch the module off (data kept); code revert; downgrade drops only the new tables.

## ADRs needed
- `0001-cctv-monitoring-boundary`: separate module, non-HR role per site, signed vendor-neutral event API, video kept
  outside the HRMS, setup by HR (the requirement named a Security admin).
- `0002-opt-in-company-modules`: modules that stay off until switched on.

## As built (2026-12-24)
Code on branch `feat/cctv-alerts`; roadmap §68.
- **Backend:** models `backend/app/models/cctv.py` (11 tables, migration `e1a3c5e7b9d2`), service
  `backend/app/services/cctv_alerts.py`, router `backend/app/routers/cctv.py` (20 paths under `/api/cctv`), job
  every minute (`scheduler._cctv_job`, only when a source exists), retention step `cctv_pictures`, push event
  `cctv_alert` (10 languages).
- **Opt-in module:** `company_kind.OPT_IN = ("cctv",)`. A company has it only when `rules["modules_on"]` lists it;
  `modules_off` is ignored for opt-in modules (found during the 5215 look: a saved list holding `cctv` in both kept
  it off).
- **hr_only:** CCTV staff sign in and reach only `dependencies.CCTV_ONLY_PATHS` (CCTV, own sign-in security,
  notices, push, plan); `/api/cctv/setup` stays HR-only. Permissions `cctv.desk` / `cctv.supervise` come from
  `cctv_staff` rows.
- **Pictures:** the shared `letter_view.watermark` now shrinks its bottom line to fit narrow pictures (the 480 px
  simulator picture cut it off).
- **Frontend:** `frontend/src/pages/CctvAlerts.jsx` (queue, alert, dashboard; 10 languages; phone first),
  `frontend/src/pages/CctvSetup.jsx` (HR, English; zones, cameras, rules, sources, staff).
- **Simulator:** `POST /stub/cctv/emit` in `backend/tests/face_stub/face_stub.py`; vendor contract
  `docs/integrations/cctv-event-api.md`.

Checks:
- Migration up, down and up again on a throwaway Postgres 16; `compare_metadata` showed no differences. 5215
  upgraded to `e1a3c5e7b9d2`.
- `backend/tests/test_cctv_68.py`: 17 tests, three runs in a row. Full unit suite: 2758 passed, 34 failed, the
  same 34 that fail on `main` (environment).
- `frontend/e2e/cctv_68.spec.js`: 4 passed on 5215 (one worker).
- Looked at in Chrome on 5215: operator list and alert on a 390 px phone, supervisor list, alert and dashboard on
  desktop, every setup tab and the zone form, setup on a phone, the operator pages in Arabic. axe (WCAG 2.1 AA):
  no violations on all 15 screens; no page errors.
- `vite build`, `check-i18n`, `check-contrast`, `build-app-map --check` (89 pages) pass.

- 5205 (a fresh stack: this machine has no 5195 to copy a baseline from): Playwright desktop 884 passed, 10 failed;
  mobile 35 of 35; integration 506 passed, 11 failed. The same failures on a fresh stack with older code: the 10 specs
  on `8995282`, and the 11 integration tests plus the esign, hiring_admin and hiring agency specs on `main`
  (`54329fa`). They need data the 5195 baseline gives (an agency, minimum wages, a UAE company, last month's
  attendance); none come from §67 or §68.

Not done here: the 5195 deploy (5195 is not on this machine); 5185 only after the client's privacy approval.
