# Plan: Platform hardening (Phase 6)

- **Date:** 2026-12-25
- **Status:** Built (OK 2026-12-25), branch `feat/platform-hardening` in `../new-hrms-p6`; spec passed on 5215, not deployed; see "As built"
- **Branch / worktree:** `feat/platform-hardening` in `../new-hrms-p6`, from `ff578a5` (Phase 3); alembic head
  `f3a5c7e9b1d4`
- **Related:** `docs/requirements/platform-hardening.md`, `docs/plans/2026-12-24-sop-gap-analysis.md` (section 11,
  Phase 6)

## Context
The client's architecture draft asks for sealed government and bank IDs, audited unmasked views, an append-only audit
log, point-in-time recovery with written RPO / RTO, reliable webhooks, SAML with SCIM groups, and HR scope by
department and location. Checked in the code (worktree at `ff578a5`):

**IDs and masking**
- `SealedString` (AES-SIV, deterministic, so `==` and `IN` still work) already seals bank accounts, IBANs and vault
  document numbers (`backend/app/core/fieldcrypt.py:4-5`, `:65-81`; `models/compliance.py:75`, `:81`;
  `models/org.py:280`; `models/payee.py:39`).
- Plain today: `employee_statutory.uan`, `pf_number`, `esic_ip`, `pan` (`models/compliance.py:70-73`),
  `wps_person_id` (`:80`); `payees.pan` (`models/payee.py:32`); `company_bank_accounts.account_number` and
  `rzp_account_number` (`models/payout.py:30`, `:39`).
- The payout account hashes are unkeyed SHA-256 of "account|IFSC" (`services/payouts.py:69-72`, used for
  `payout_lines.account_hash` and `employee_statutory.bank_hash`): anyone with a copy of the database can try every
  account number of a bank and find the real one, which undoes the sealing of `bank_account`.
- Readers that need the plain value: exact matches (UAN clash `routers/compliance.py:606-610`; payee PAN clash
  `services/payee_tds.py:83`; TDS PAN matching `services/tds_certificates.py:100`,
  `services/payee_certificates.py:60`, `:120`) keep working through the deterministic seal. One substring search
  breaks: contract labour matches part of a UAN with `LIKE` (`services/contract_labour.py:431-433`).
- Key rotation exists and covers every `SealedString` column by itself (`services/key_check.py:45-51`, `:168-183`).
  The 28 O migration shows how to seal existing rows and open them again on downgrade
  (`alembic/versions/61a858652c4d_secure_documents.py:39-78`).
- Masking: one rule, `field_security.can_see` (`services/field_security.py:61-80`); full HR, auditor and payroll see
  every ID, the assistant none, a custom role by its `sens_tax` / `sens_bank` switches. The statutory card sends the
  full PAN and bank account to any HR Head (`routers/compliance.py:560-581`); the company bank account is sent in full
  (`services/payouts.py:97-108`); the vault number by the same rule (`services/vault.py:258-259`). No view of a full
  ID is audited. Files taken away are (`core/dependencies.py:182-186`, `hr_export`).

**Audit log**
- `audit_logs` (`models/audit_log.py:13-35`), written by `log_action`, which never raises
  (`services/audit_service.py:39-72`).
- A daily digest chain already exists: every finished UTC day is hashed into `audit_digests` and the chain is checked
  nightly and on the Security Controls page (`services/controls.py:88-121`, `:137-166`, `:404-410`;
  `models/security_controls.py:38-47`). It catches a changed past day, but: today's rows are open until midnight, and
  whoever can change `audit_logs` can also rewrite `audit_digests` to match.
- The app connects as `hr_user`, which the postgres image makes a **superuser** (`docker-compose.prod.yml:41-45`,
  `:76`; the e2e stacks the same, `docker-compose.e2e.yml:24`); migrations, seed and the app share that login
  (`backend/Dockerfile:45`, `alembic/env.py:15`). No trigger or grant protects any table (no `TRIGGER` in
  `alembic/versions`).
- Retention deletes audit rows older than `audit_log_years` (default 7, allowed 1 to 30)
  (`services/retention.py:40-42`, `:473-479`). Nothing else updates or deletes audit rows; an employee with audit rows
  can't be deleted (`routers/employees.py:760-770`).

**Backups**
- Nightly encrypted `pg_dump` plus documents, 30 days, a monthly test restore (`deploy/backup/backup.sh:1-20`,
  `deploy/backup/backup-loop.sh`, `deploy/backup/restore-check.sh`; `docs/RUNBOOK.md` sections 8 and 9). No WAL
  archiving, so up to about 24 h of work can be lost; RPO / RTO are not written anywhere.
- The client's live stack (5185) runs on a Windows PC that may be off at night; its backup runs at 14:00 or at start
  (`docker-compose.5185.yml:91-110`).

**Webhooks**
- Deliveries are queued in memory (`ThreadPoolExecutor`) and tried 3 times within 12 seconds
  (`services/webhooks.py:83-86`, `:227-254`). A restart loses what is queued (the row stays `ok = null` for ever); a
  receiver down for a minute loses the event. HR sees the last 50 deliveries per webhook, with no replay
  (`routers/integrations.py:452-459`; `models/integrations.py:51-63`).

**SSO and SCIM**
- OIDC with PKCE only (`services/sso.py:1-22`; `models/sso.py:23-41`); providers are set by full Group HR
  (`routers/sso.py:258-300`). SCIM has Users only, no Groups (`routers/scim.py:1-16`); roles are always set by hand.
  No SAML library in `backend/requirements.txt` (only `defusedxml`).

**HR scope**
- An HR Head's scope rows are an entity or one of its divisions (`models/org.py:259-269`); `org_scope.compute` turns
  them into the employee ids and sites every ORM query is filtered by (`services/org_scope.py:101-119`, `:151-238`);
  writes outside are refused (`:265-290`); notices go to the HR covering a person (`:342-362`); set under
  Organisation → HR Access (`routers/org.py:645-701`, `frontend/src/pages/Organisation.jsx:319`). Departments belong
  to no entity (`models/department.py:18-23`); employees have `department_id` and `location_id`
  (`models/employee.py:30`, `:55`). Raw SQL, which the scope hook can't see, is used only in `key_check`,
  `monitoring` and `routers/cloud.py`, none of them a people list.

## Owner decisions (2026-12-25)
1. **One block:** all seven parts together, tested at the end.
2. **Masked by default, audited Show:** everyone sees `••••1234`. Show is for people with a new "See Full ID Numbers"
   switch: on by default for full HR, payroll and auditor, off for the assistant and custom roles (a custom role
   gets it as a switch, `sens_full_ids`). Every Show is audited: who, whose, which field, when.
3. **Separate app login, 7-year floor:** the app connects as `hrms_app`, which can only add and read audit rows;
   rows older than 7 years go only through a database function that refuses a newer cut (retention's
   `audit_log_years` range becomes 7 to 30); a trigger as a second guard.
4. **RPO 15 min / RTO 4 h:** WAL archived every 5 minutes (encrypted), a weekly base backup, 14 days of
   point-in-time restore; targets and a drill table in the RUNBOOK. 99.9 % stays out (needs a standby). On 5185 the
   RPO holds only while the PC is on.
5. **SAML and SCIM groups, never full Group HR:** SAML 2.0 with python3-saml; SCIM groups map to HR roles and scope;
   full Group HR is never given through SCIM; every role change audited and HR told.
6. **Scope rows:** a row = company + optional division + optional department + optional site, all of the row's
   conditions apply together ("Shreeji India · Pune Plant · Production"); several rows add up.

## Scope
In: the 7 acceptance criteria of the requirement, in parts A to G below.
Out: a standby server, failover and 99.9 % monitoring (requirement, out of scope); SAML single logout and
IdP-initiated sign-in; SCIM groups for anything but HR roles; per-case scope; moving SSO set-up to the system root
(it stays with full Group HR, as today); data residency (open question to client IT).

## Assumptions & open questions
- Until client IT answers: RPO 15 min / RTO 4 h are the targets for a production server (`docker-compose.prod.yml`);
  the Windows PC behind 5185 meets the RPO only while it is on, and its WAL copy is only as safe as the disk it is on.
- Identity provider unknown: SAML is tested against a local test IdP in the unit tests (signed responses made with a
  test key) and against Entra ID's metadata format; OIDC stays as it is.
- Aadhaar is not stored (only `contract_workers.aadhaar_last4`, `models/contract_labour.py:61`), so it is not in
  scope.
- Open (client IT, added to the discovery checklist): firm RPO / RTO / availability; IdP and protocol; hosting and
  data residency; where the off-site WAL copy goes.

## User flows
1. **Show an ID:** HR opens a person's Statutory card → PAN, UAN, ESIC, PF, labour card and bank show as
   `••••1234` → Show next to one field (only for HR allowed to see it) → the full value for 60 seconds, then masked
   again; the audit log has who, whose, which field, when. Edit asks the same way (one audit row for the card).
2. **Auditor checks the log:** Security Controls → Audit Log Chain → Verify: intact, or the first broken day and why;
   System health says whether the database protects the log ("Append-only: on").
3. **Webhook receiver down:** each delivery is retried for about a day (1 min, 5 min, 30 min, 2 h, 6 h, 12 h), then
   lands in Dead Letters on Integrations → Webhooks; IT gets one e-mail a day while any are waiting; Replay sends it
   again (one or all); Discard closes it with a reason.
4. **SAML sign-in:** Group HR adds a SAML provider (IdP metadata URL or XML) and gives the IdP the SP metadata link
   → the sign-in page shows "Sign in with <name>" → the IdP posts back → signed in like OIDC. SCIM pushes groups;
   HR maps a group to an HR role (Settings → Single Sign-On → Groups); people join or leave roles as the IdP says.
5. **HR for one site:** Group HR sets an HR Head's access to "Shreeji India, site Pune Plant" (or "department
   Production") → that HR's lists, reports, exports, dashboards and AI answers show only those people.
6. **Restore drill:** IT runs `pitr-drill.sh` → the newest base backup and the WAL are restored into a scratch
   database to "10 minutes ago" → the time taken and the checks are shown on System health and pasted into the
   RUNBOOK's drill table.

## API contract (all under `/api`)
| Method | Path | Who | What |
|---|---|---|---|
| POST | `/compliance/employees/{id}/statutory/reveal` | HR allowed by `can_see` | `{fields: [...]}` → the full values; one audit row |
| POST | `/vault/documents/{id}/reveal` | as above (`id_number`) | the document number in full; audited |
| POST | `/payouts/accounts/{entity_id}/reveal` | pay HR | the company account number; audited |
| GET | `/compliance/employees/{id}/statutory` (changed) | as today | IDs and bank always masked (also for full HR) |
| GET | `/integrations/webhooks/dead-letters` | Group HR | waiting dead letters (hook, event, tries, last error) |
| POST | `/integrations/webhooks/deliveries/{id}/replay` | Group HR | send again now (also from dead letters) |
| POST | `/integrations/webhooks/dead-letters/replay-all` | Group HR | per webhook; at most 500 at a time |
| POST | `/integrations/webhooks/deliveries/{id}/discard` | Group HR | reason required |
| GET | `/sso/saml/{id}/metadata` | public | SP metadata XML |
| GET | `/sso/saml/{id}/start` | public | redirect to the IdP (AuthnRequest, state kept server-side) |
| POST | `/sso/saml/{id}/acs` | public (IdP posts) | checks the response, signs in, redirects to the app |
| POST/PUT | `/sso/admin/providers` (changed) | full Group HR | + `protocol` (oidc / saml), IdP entity id, SSO URL, certificates |
| GET/POST/PUT/PATCH/DELETE | `/scim/v2/Groups[/{id}]` | SCIM key | groups and members (RFC 7644) |
| GET/PUT | `/sso/admin/group-roles` | full Group HR | SCIM group → HR role (built-in or custom) and HR scope |
| PUT | `/org/hr-access/{id}` (changed) | full Group HR | scope items + `department_id`, `location_id` |
| GET | `/security-controls` (changed) | as today | + checks: append-only on, PITR fresh, drill result |

Errors use the existing shapes; new codes: `reveal_not_allowed`, `delivery_not_dead`, `saml_invalid` (with a reason
like OIDC's: `bad_signature`, `wrong_audience`, `expired`, `replayed`, `unknown_email`).

## Data model & migration
One migration after `f3a5c7e9b1d4` (Phases 4 and 5 are built on older commits in their own worktrees; whichever
merges later re-points its `down_revision`):
- Sealed columns: `employee_statutory.uan`, `pf_number`, `esic_ip`, `pan`, `wps_person_id`; `payees.pan`;
  `company_bank_accounts.account_number`, `rzp_account_number` → `SealedString(200)`. Existing values normalised
  (spaces out, PAN upper case) and sealed in place as 28 O did; downgrade opens them.
- Keyed hashes: `payout_lines.account_hash`, `employee_statutory.bank_hash`, `payees.bank_hash` recomputed as
  HMAC-SHA256 with a key derived from the file key (`fieldcrypt.lookup_hash`); `key_check.rotate` recomputes them.
- `webhook_deliveries`: `next_try_at` (index), `state` (`queued` / `sending` / `delivered` / `dead` / `discarded`),
  `dead_at`, `discarded_by`, `discard_reason`, `replay_of`. Old rows: delivered → `delivered`; failed → `dead`; null
  → `queued` (they are retried once).
- `sso_providers`: `protocol` (default `oidc`), `saml_entity_id`, `saml_sso_url`, `saml_certs` (JSON, up to 2 for
  rotation), `saml_metadata_url`; `client_id` / `issuer` nullable for SAML. `sso_login_states`: `saml_request_id`.
  New `saml_assertions_seen` (assertion id, provider, expires_at) against replay.
- New `scim_groups` (id, external_id, display_name, created/updated), `scim_group_members` (group, employee),
  `scim_group_roles` (group, hr_role or hr_access_role_id, scope items JSON, priority). `employees.role_source`
  (`manual` / `scim`, default `manual`).
- `hr_scopes`: `department_id`, `location_id` (both nullable, FK, ON DELETE CASCADE); the unique key gains both.
- Database roles (Postgres only, part C): done by a start-up step, not the migration (it needs passwords from the
  environment), see C.

## Backend changes
**A. Sealed IDs and keyed lookups (AC 1)**
- Models: the eight columns above as `SealedString(200)`; `fieldcrypt.lookup_hash(value)`; `payouts._hash` uses it.
- Writers normalise before saving (one helper next to `_FORMATS`, `routers/compliance.py:544-551`), so the
  deterministic seal matches: UAN clash, payee PAN clash, TDS PAN matching keep working unchanged.
- Contract labour search: a full 12-digit UAN matches exactly (`EmployeeStatutory.uan == q`); a partial UAN no longer
  matches (said in the search box's hint).
- `key_check` already re-seals every `SealedString` column; it also recomputes the keyed hashes.
- A start-up check (on System health and Security Controls): "Plain ID numbers in the database: 0".

**B. Audited unmasked views (AC 2)**
- New `field_security.reveal(db, viewer, subject_id, fields, request)`: refuses fields the viewer may not see
  (`reveal_not_allowed`, also audited as a failure), returns the values, writes `sensitive_field_viewed`
  {employee_id, fields, screen}. Values are never written to the audit row or the logs.
- The statutory card, the vault document, the company bank account and the payee screen send masked values to
  everyone (the person themselves sees their own in full, as today) and get full values only through reveal.
- Who may reveal (decision 2): `field_security.can_reveal`: full HR, payroll, auditor; a custom role with
  `sens_full_ids` (added to the role editor's switches, `frontend/src/pages/HRAccessRoles.jsx`); never the
  assistant. Files keep full values where the law needs them (ECR, ESIC, Form 24Q / 16, bank and
  WPS files, HR's Excel with ID columns); they stay audited as `hr_export`, now with the ID columns named.
- Report builder: ID columns masked on screen for everyone; the download carries them for people allowed to see them
  (audited `hr_export` with the field names).

**C. Append-only audit log (AC 3)**
- Two database logins: the owner (`hr_user` today: migrations, seed, the role step, backups) and a new app login
  `hrms_app` used by the backend and the scheduler. A start-up step `python -m app.db_roles` (run as the owner,
  before uvicorn, `backend/Dockerfile:45`) creates or updates `hrms_app` (password from `APP_DB_PASSWORD`), grants
  SELECT / INSERT / UPDATE / DELETE on every table and sequence, revokes UPDATE, DELETE and TRUNCATE on `audit_logs`
  and `audit_digests`, and sets default privileges so new tables follow. `DATABASE_URL` = the app login,
  `DATABASE_OWNER_URL` = the owner (alembic and the role step use it).
- Without `DATABASE_OWNER_URL` (unit tests on SQLite, a dev PC) everything runs as today, and System health and
  Security Controls say "Audit log not protected by the database" (warn).
- Retention: old audit rows are removed only through `hrms_audit_trim(before)`, a `SECURITY DEFINER` function owned
  by the owner that refuses a cut newer than 7 years (decision 3); `retention.trim` calls it; `audit_log_years`
  allows 7 to 30 (`services/retention.py:42`), a saved value under 7 is read as 7.
- Today's rows: with the database refusing changes they are protected as soon as they are written; the digest
  chain stays and reports a changed or missing row of any sealed day (not id gaps: a rolled-back insert leaves one
  legitimately). The daily digest is also e-mailed to `IT_ALERT_EMAIL`, so a copy lives outside the database.
- A trigger on both tables as a second guard (raises on UPDATE / DELETE unless called from the trim function), so a
  mistake in code fails loudly even on a stack without the split login.

**D. Point-in-time recovery (AC 6)**
- Postgres with `wal_level=replica`, `archive_mode=on`, `archive_timeout=300` and an `archive_command` that
  compresses and encrypts each WAL file with `BACKUP_KEY` (gpg, as the nightly backup) into `WAL_DIR`
  (`docker-compose.prod.yml`, `docker-compose.5185.yml`, `docker-compose.e2e.yml` for the test stacks).
- `deploy/backup/basebackup.sh`: a weekly `pg_basebackup` (tar, compressed, encrypted) from the backup container;
  WAL older than the second-newest base backup is removed (14 days of point-in-time restore); nightly dumps stay.
- `deploy/backup/restore-pitr.sh <time>`: stop the app, restore the base backup into a new volume, replay WAL to the
  time, start, check, keep the old volume until IT removes it.
- `deploy/backup/pitr-drill.sh`: the same into a scratch container to "now − 10 min", timed; checks that recovery
  reached the target and that the audit rows up to that time match the live count; writes
  `monitor.backup.pitr_drill` (System health; a Security Controls check; an alert when it fails or is older than 35
  days).
- Monitoring: the age of the newest archived WAL file (alert over 30 min) and of the newest base backup (over 8 days).
- `docs/RUNBOOK.md`: Recovery Targets (RPO, RTO, what is and isn't covered), the PITR restore steps, and a drill table
  (date, stack, target time, minutes, result).

**E. Webhooks: durable retries and dead letters (AC 7)**
- `emit` writes rows with `state=queued, next_try_at=now` and submits them as today (quick first try).
- `deliver` tries once; on failure sets `next_try_at` by the schedule (1 m, 5 m, 30 m, 2 h, 6 h, 12 h; 4xx other
  than 408 / 429 goes dead at once); after the last try → `dead`.
- A scheduler job every minute picks due `queued` rows (and `sending` rows stuck over 10 minutes after a restart),
  `FOR UPDATE SKIP LOCKED`, 50 at a time.
- Replay makes a new delivery (`replay_of`), same event id in the body so receivers can drop duplicates; Discard
  needs a reason; both audited (`webhook_replayed`, `webhook_discarded`). A daily e-mail to `IT_ALERT_EMAIL` and a
  System health line while dead letters wait. Deliveries older than 90 days are trimmed (dead ones kept until
  replayed or discarded).

**F. SAML and SCIM groups (AC 4)**
- SAML 2.0 SP with `python3-saml` (decision 5): SP-initiated, HTTP-Redirect request, HTTP-POST response; the
  response or assertion must be signed by a configured IdP certificate; audience, destination, recipient, time window
  (60 s leeway), InResponseTo against the kept state, assertion id never seen before. Email from NameID or the
  `emailaddress` claim; then the same path as OIDC (`sso.find_employee`, `sign_in_blocked`, `password_off`,
  break-glass, session from `routers.auth._issue`). Refusals audited `sso_login_failed` with the reason.
- SCIM Groups resource (list with `displayName eq` filter, get, create, replace, patch members add / remove, delete),
  advertised in `/ServiceProviderConfig` and `/ResourceTypes`.
- Group roles: when a person's groups change, the highest-priority mapped group gives their HR role and scope;
  `role_source=scim`. No mapped group: back to employee, but only for `role_source=scim` (HR made by hand stays).
  Full Group HR (HR access admin) is never given through SCIM (decision 5); the last Group HR can't be removed by
  SCIM. Every change audited `scim_role_changed`, HR told.

**G. HR scope by department and site (AC 5)**
- A scope row = company + optional division + optional department + optional site; the conditions of one row all
  apply, rows add up (decision 6). `org_scope.compute` builds that condition; the scope's sites are the row's site, or
  the company's sites when the row names none (as divisions today); `hr_covering` uses the same rule.
- `set_hr_access` checks the site belongs to the company; the department needs no company (departments are shared).
- Writes: a site-scoped HR can't change other sites (`_check_writes`); company-level records (pay runs, statutory
  files) stay as for a division today (`ensure_entity`).
- Every list, report, export, dashboard and AI tool is already filtered through the scope hook; tests cover each kind.

## Frontend changes
- `frontend/src/components/StatutoryDetails.jsx`: masked fields with a Show button (eye icon, 44 px, aria-label
  "Show PAN"), hidden again after 60 s; Edit asks once ("Opening the form shows the full numbers; this is logged").
- Vault document number, company bank account (Payouts settings), payees: the same shared `RevealField` component.
- Integrations → Webhooks: a Dead Letters tab (count badge), Replay / Replay All / Discard (reason dialog), each
  delivery's tries and next try.
- Settings → Single Sign-On (`SsoSettings.jsx`): protocol choice, SAML fields (metadata URL or XML upload, SP
  metadata link to copy), Test; a Groups tab (SCIM groups → HR role, scope, priority).
- Organisation → HR Access: department and site pickers on each scope row; the label reads "Shreeji India · Pune
  Plant · Production".
- System health and Security Controls: append-only state, newest WAL and base backup, last drill.
- HR screens stay English (as today); the sign-in page's SAML button text goes through i18n (10 languages).

## Security considerations
- No decrypted ID in logs, audit rows, error texts or AI answers; reveal responses `Cache-Control: no-store`.
- Reveal is rate-limited per HR user (60 a minute) and audited even when refused.
- The app login can't change audit rows; the trim function is the only delete path and has a floor.
- SAML: signature required, XML parsed with external entities off (`defusedxml` / python3-saml's settings), replay
  table, strict audience and destination; the IdP certificate is shown by fingerprint only.
- SCIM can't grant full Group HR; group changes for HR roles always notify HR.
- WAL and base backups encrypted with `BACKUP_KEY`; restoring needs it (the RUNBOOK says where it is kept).
- Webhook replay re-checks the URL (`check_url`) and re-signs with the current secret.

## Observability
Audit actions `sensitive_field_viewed`, `webhook_replayed`, `webhook_discarded`, `webhook_dead`, `saml_login`,
`scim_group_changed`, `scim_role_changed`, `hr_access_changed` (now with department and site), `pitr_drill`;
monitor keys `monitor.backup.wal`, `monitor.backup.base`, `monitor.backup.pitr_drill`; new Security Controls checks
for append-only, PITR freshness, the drill and plain IDs.

## Tasks
- [x] 1. Migration and models; up / down / up on a throwaway Postgres 16 with plain IDs in it; `compare_metadata` clean.
- [x] 2. A: sealed IDs, normalising writers, keyed hashes, contract-labour search, rotation — unit tests.
- [x] 3. B: reveal endpoints, masked views, report builder, export audit — unit tests.
- [x] 4. C: `app.db_roles`, split URLs, trim function, trigger, gap check, digest e-mail — unit tests plus a Postgres
       test that the app login gets "permission denied" on UPDATE / DELETE.
- [x] 5. E: webhook states, schedule, minute job, replay / discard, dead-letter e-mail — unit tests.
- [x] 6. F: SAML SP (test IdP with a test key), SCIM Groups, group roles — unit tests.
- [x] 7. G: scope rows with department and site, `hr_covering`, writes — unit tests across lists, reports, exports.
- [x] 8. D: compose changes, basebackup / restore-pitr / drill scripts, monitoring, RUNBOOK — drill on a throwaway
       copy of the production stack (the test stacks, 5215 included, have no backup container).
- [x] 9. Frontend: statutory, vault, payouts, payees, webhooks, SSO, HR Access, health; app notes and map.
- [x] 10. Playwright (one worker; on the local p6 stack, then on 5215 with the owner's OK): Show PAN → audit row;
        dead letter → discard; site-scoped HR sees only that site; SAML button goes to the identity provider.
- [x] 11. Roadmap "as built", tester notes in `AGENTS.md`, discovery questions added.

## Test plan
| Behaviour | Level | Cases |
|---|---|---|
| Sealed IDs | unit | stored text starts `enc1:` for all eight columns; reads plain; UAN clash 409 still; payee PAN clash; TDS PAN match; exact UAN search; partial UAN no match; migration seals old rows and downgrade opens them |
| Keyed hash | unit | the same account gives the same hash; not plain SHA-256; rotation recomputes; payout "same account" flag still works |
| Reveal | unit | full HR / payroll / auditor allowed; custom role only with `sens_full_ids`; assistant refused and audited; the person sees their own; one audit row per reveal with fields, no values; GET is masked for full HR |
| Append-only | unit + Postgres | app login: UPDATE / DELETE / TRUNCATE refused; INSERT and SELECT work; trim through the function only, floor enforced; the trigger refuses an UPDATE when the split login is off; a deleted row of a sealed day breaks the chain; chain verify unchanged |
| Webhooks | unit | receiver 500 → next tries on the schedule; 400 → dead at once; restart (stuck `sending`) → picked again; dead after the last try; replay sends a new signed delivery; discard needs a reason; Group HR only |
| SAML | unit | valid signed response signs in; unsigned, wrong certificate, wrong audience, expired, replayed id, unknown InResponseTo, XML with an external entity → refused with the reason; SCIM-blocked person refused |
| SCIM groups | unit | create group, add / remove members → role follows the mapping and priority; manual HR untouched; Group HR never granted; last Group HR kept |
| Scope | unit | site row: employee list, attendance, leave, payroll rows, report builder rows, Excel export, analytics show only that site; department row; company + site + department; writes outside refused; `hr_covering` |
| PITR | drill | restore to now − 10 min on 5215 within RTO; audit rows match; result on System health and in the RUNBOOK |
| UI | Playwright | the four journeys in task 10, desktop and phone, axe |

## Risks & rollout
- **Live data change:** sealing IDs rewrites rows on 5195 and 5185. A backup first (it is the owner's call on 5185);
  the downgrade opens them again; a wrong `FILES_KEY` already stops new sealed writes (`key_check`).
- **The split login touches every stack's start:** without `APP_DB_PASSWORD` / `DATABASE_OWNER_URL` the stack runs
  as today (warn), so an old `.env` never stops a start. `tester_stack.sh` and `e2e_stack.sh` get the new variables.
- **WAL on the Windows PC (5185):** archiving needs disk: at most one 16 MB file per 5 minutes while anything is
  written (none when the database is idle), compressed (mostly empty when quiet), cleaned after 14 days; the disk
  check (`_disk_job`) watches `WAL_DIR`. If the archive folder fails, Postgres keeps WAL in its own volume, which
  grows; the 30-minute WAL monitor alerts long before that matters.
- **python3-saml needs `xmlsec`:** wheels exist for Linux and Windows; if the build needs the C library, the Dockerfile
  adds `libxmlsec1` (checked in task 6). Fallback if it can't be built: `signxml` with our own checks (more code to
  review).
- **Docker memory (about 7.6 GB):** the drill starts one extra Postgres container; nothing else runs then.
- **Two migration heads:** Phases 4 and 5 are being built on older commits; the branch merged later re-points.
- Rollout: 5215 → 5205 suites → 5195 (its machine) → 5185 on the owner's go, with a backup first. Rollback: code
  revert; migration downgrade (opens the IDs, drops the new columns and tables); the role step is undone by removing
  the two variables.

## ADRs needed
- Point-in-time recovery with WAL archiving and scripts (new infrastructure; why not pgBackRest / WAL-G).
- Two database logins (owner and app) and the append-only audit log.
- SAML with python3-saml (a new native dependency).

## As built (2026-12-25)
Code on branch `feat/platform-hardening` (from `ff578a5`, Phase 3); migration `c4e6a8b0d2f4` after `f3a5c7e9b1d4` (after §73's `d6f8b0c2e4a7` since the merge into main);
roadmap §72; ADRs 0005, 0006, 0007 (0003 and 0004 are Phase 4's).
- **Backend:** `app/db_roles.py` (runtime login: setup, exec, audit protection), `app/services/saml.py`,
  `app/services/scim_groups.py`; sealed columns and keyed hashes (`core/fieldcrypt.py` `lookup_hash`,
  `services/payouts.py`, `services/key_check.py` `rehash_accounts` / `plain_counts`); `field_security`
  `may_reveal` / `mask_ids` / `reveal` and the reveal routes (statutory, vault, company account, payees); webhook
  states, retries and dead letters (`services/webhooks.py`, `routers/integrations.py`, the minute job); HR scope rows
  with department and site (`services/org_scope.py` `RowRule`, `clean_items`, `covers`); PITR state, the new
  Security Controls checks and the daily seal e-mail (`services/monitoring.py`, `services/controls.py`).
- **Deploy:** `deploy/backup/archive-wal.sh`, `restore-wal.sh`, `basebackup.sh`, `pitr-drill.sh`, `restore-pitr.sh`,
  `restore-pitr-inside.sh`; `deploy/db/pg_hba.conf`, `deploy/db/runtime-role.sh`; WAL archiving in
  `docker-compose.prod.yml`, `docker-compose.e2e.yml` (test stacks), `docker-compose.5185.yml`; `backend/Dockerfile`
  starts through `app.db_roles`; `frontend/nginx.conf` sends `X-Forwarded-Host`.
- **Frontend:** shared `RevealField` and `ScopeRows`; Statutory & Bank, ID documents, Payouts settings, Contractors,
  report preview note, Webhooks (Dead Letters, delivery states), Single Sign-on (SAML, Groups and HR Roles), HR Access
  rows, System health (audit log, PITR, dead letters); AI notes for the new tasks.

Changes from the plan, found while building:
- The runtime login is `hrms_runtime`, not `hrms_app`: 5185 and the cloud client stacks already run as `hrms_app`,
  the owner of their tables. `DATABASE_URL` stays the owner; `RUNTIME_DB_PASSWORD` turns the runtime login on;
  `python -m app.db_roles exec -- CMD` starts uvicorn and the scheduler with it and leaves the owner's password out
  of their environment (no `DATABASE_OWNER_URL` / `APP_DB_PASSWORD`). Where the owner can't make logins (5185),
  `deploy/db/runtime-role.sh` makes it once; 5185's compose leaves it off (`RUNTIME_DB_PASSWORD_5185` empty).
  The start hashes the runtime password (SCRAM) before Postgres sees it, so it never lands in Postgres's logs
  (checked with `log_statement=ddl`); a failed setup only logs the error's type and the app starts as the owner.
- Also sealed: the landlord's PAN in tax declarations. Also masked: the contract-labour worker list (UAN, ESIC) and
  the salary TDS screen. A report download masks ID columns for people without the Show switch.
- The trigger also refuses TRUNCATE. The trim is NULL-safe: audit rows with no resource were never trimmed while
  someone was on legal hold (the old filter); now they are, after the retention years.
- Stage 3 ("SCIM never changes an HR account") is kept for HR made in the HRMS; an HR role a SCIM group gave can be
  updated or blocked by the identity provider (it is its to manage).
- Webhooks keep the 3 quick tries before the retry schedule; a failed Send Test is not a dead letter.
- PITR: the archive's state comes from `pg_stat_archiver` (nothing written for it); replication for
  `pg_basebackup` needs `deploy/db/pg_hba.conf`; the drill waits for recovery itself (`pg_ctl -w` returns early with
  hot standby off; found in the drill).
- SAML: python3-saml needs `allowSingleLabelDomains` for local stacks (`http://localhost:5215`); the SSO screen
  builds the Service Provider addresses from `PUBLIC_APP_URL`, else from the browser's address, as the sign-in does.

Checks:
- `backend/tests/test_platform_hardening_66_6.py`: 22 tests (sealed IDs and exact matches, keyed hashes and
  rotation, Show and its audit for each role, masked values sent back unchanged, report masking, trim floor,
  webhooks retries / dead letters / replay / discard / restart, SAML sign-in and 8 refusals, assertion replay,
  metadata, SCIM groups and roles, scope by site / department / both, HR Access API).
- `backend/tests/test_pg_hardening_66_6.py` on a throwaway PostgreSQL 16 (PG_TEST_URL): 6 tests, twice: the migration
  seals old plain values and keys the hashes, downgrade opens them, up again; no model differences on the changed
  tables (index=True on primary keys never created by the first migrations is older); `hrms_runtime` refused UPDATE,
  DELETE, TRUNCATE, DROP and DISABLE TRIGGER on the audit tables; the 7-year floor; the trigger stops the owner.
- Updated tests that expected full numbers for HR (`test_field_security`, `test_org_api`, `test_sweep_people`), the
  UAN search (`test_contract_labour`), SCIM schemas and the public SSO list. Full unit suite: see the handover.
- PITR on a throwaway copy of `docker-compose.prod.yml` (db + backup only): WAL archived encrypted, base backup,
  drill to a time (14 s, audit rows matched), and a real point-in-time restore (rows after the time gone, new
  timeline, the old files kept as `before-pitr-*.tar.gz.gpg`).
- Playwright on the p6 code run locally (backend on a scratch SQLite, vite dev server; 5215 not rebuilt):
  `frontend/e2e/platform_hardening_66_6.spec.js` desktop 3 passed, 1 skipped (the dead letter needs the stack's
  database, `E2E_DB_CONTAINER`), mobile 1 passed. Looked at in Chromium, desktop and phone: statutory card (masked,
  shown), dead letters and the discard dialog, deliveries, SAML card and form, groups and the role dialog, HR Access
  rows, Payouts settings, System health; axe clean on the statutory card, HR Access dialog, SAML card, dead letters.
- `vite build`, `check-i18n`, `check-contrast`, `build-app-map --check` pass.
- On 5215 (owner's OK; the branch built into `hrms-audit` with `tester_stack.sh update`, the tester's data kept):
  the spec 5 passed twice (desktop 4 with the dead letter, mobile 1). Both backends ran as `hrms_runtime`; the
  trigger refused the owner's DELETE; WAL archived (0 failed); the spec's PANs and UANs sealed, none in the audit
  log. Then 5215 went back to its backup from before (`f3a5c7e9b1d4`, 38 people) and the main folder's code.

Not done here: the suites on 5205 with this code, 5195 and 5185 (the owner's go). For 5185:
a backup first; the migration seals the IDs in place; WAL archiving needs `BACKUP_DIR_5185/wal`; the runtime login
stays off until `deploy/db/runtime-role.sh` and `RUNTIME_DB_PASSWORD_5185`.
