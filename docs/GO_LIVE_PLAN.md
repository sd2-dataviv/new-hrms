# HRMS go-live plan (for approval, 2026-11-17)

Phases 0–17 are built and manually tested. This plan takes the product from "works on the test stack" to "running safely for a real client". It adds no new features. Each stage ends with a short report and your OK before the next one starts, the same way the phases worked.

**Where we start**
- **Tests:** since 2026-11-16, each phase got only unit and smoke tests. Phases 14F–17 have never been through the full test set together, or with large data.
- **Bugs that only real conditions find:** one is already proven. The payroll run crashed on PostgreSQL with real data, and SQLite tests could not see it.
- **The duplicate scheduler:** every backend process starts its own scheduler. With two processes (the main API and the HR-only API), every job runs twice: reminders, payroll auto-run, retention.
- **Deployment target:** the client runs the HRMS **standalone, on its own server, with docker compose**, not on WorkflowHub. The face model stays separate and is linked by URL.
- **Nothing has been deployed** to hrms.instaviv.in or the client's server as part of Phases 10–17.

---

## Stage 1: full regression (about 1 day)
Everything is run once on the test stack (5195), and every failure is fixed.
- **Backend:** all unit tests (724), the integration tests against the stack, and the HR-only API tests.
- **Browser:** all ~50 Playwright specs, the accessibility scan, and the responsive (phone width) checks.
- **Migrations:** the whole chain from an empty database to the latest version, plus down and up again on PostgreSQL.
- **Output:** a pass/fail table, with every fix listed.

*This is an exception to the "unit + smoke only" rule (2026-11-16), and it needs your OK (decision 1).*

## Stage 2: load and performance (1–2 days)
A disposable stack is filled with a realistic factory's data. Nothing real is used.
- **Data:**
  - **5,000 workers** over 3 sites and 2 entities (India + UAE).
  - **6 months** of attendance: camera sightings and punches, leave, overtime.
  - 1,000 open approvals, plus documents, expenses and helpdesk tickets.
- **What is measured:**
  - The time for the main pages: dashboard, employees, attendance day view, Inbox, payroll, report builder.
  - **One month's payroll run for 5,000 people.** Target: under 10 minutes, with no errors.
  - Camera check-in throughput: about 300 people arriving within 15 minutes at shift start.
  - Report builder: a 6-month attendance export.
- **Fixes:** slow database queries get indexes or query fixes, and anything over its target is reported with a fix.
- **Output:** a table of each action's time before and after the fixes.

## Stage 3: security review (1–2 days)
A focused review of the risky parts, with the findings fixed:
- **Sign-in:** MFA, lockout, sessions, SSO (OIDC token checks), SCIM keys, and the WorkflowHub sign-in left off.
- **Access:** HR sub-roles and field masking across every API and export; employee and manager access to other people's data (ID tampering); the HR scope by entity.
- **Files:** every upload (type and size checked by content), file downloads (who can fetch what), and ZIP exports.
- **Injection and abuse:** API inputs, the report builder (no SQL from users), rate limits, CSRF/CORS settings, and security headers in nginx.
- **Secrets and data:** no secrets in images or logs, the `.env` handling, the encryption key for stored secrets, and personal data in logs.
- **Dependencies:** a check of Python and npm packages against known-vulnerability lists. This uses `pip-audit` / `npm audit`, **a download, so I ask first**.
- **Output:** findings by severity, each one fixed or explained.

## Stage 4: production readiness (2–3 days)
- **One scheduler:**
  - A new setting, `RUN_SCHEDULER`: on in exactly one backend process, off in the others. This fixes the duplicate jobs.
  - A test proves that each job runs once.
- **Production settings, as a checklist and a `.env.example`:**
  - Basics: `DEMO_MODE=false`, `ALLOW_SIGNUP=false`, the portal mode, and the first HR account (created once, with MFA required).
  - Secrets: a strong `SECRET_KEY` and the encryption key.
  - External services: SMTP, the WhatsApp provider, the Ollama server URL, the face model URL and key, and `PUBLIC_APP_URL`.
  - Network: CORS origins and trusted hosts.
- **HTTPS:** TLS certificates (Let's Encrypt, or the client's own), HTTP redirected to HTTPS, and HSTS.
- **Backups:**
  - A nightly PostgreSQL dump plus the document folders (`stored_documents`, `employee_documents`).
  - 30 days kept, copied off the server.
  - **A real restore test** onto a fresh stack. A backup that was never restored doesn't count.
- **Monitoring:**
  - A health endpoint for the API, the database, the scheduler's last run and the face model.
  - Error alerts by email to the client's IT: the server returning 500s, a failed scheduler job, a full disk.
  - Container restart policy, log rotation, and a disk-space warning.
- **Real data import:**
  - The client's employees, sites, shifts, leave balances and opening salary details.
  - Uses the bulk import from Phase 8, with a dry run and an error report first.
- **Runbook:** how to deploy, update, back up, restore, roll back, rotate secrets and add an HR user (1–2 pages for the client's IT).
- **Output:** a filled checklist, a backup restore that has been proven, and the runbook.

## Stage 5: deploy and first payroll (1 week of hypercare)
Nothing goes to any real server without your explicit OK on the day.
1. **Staging dry run** on the client's server, or a copy of it: the full deploy from the runbook, the data import, and a smoke test.
2. **Pilot:** **one site** goes live first: attendance, leave and Inbox. The other sites follow after a week without problems.
3. **Parallel payroll:** the first month is calculated **in both the old system and the HRMS**. The differences are explained and fixed before any payslip is released.
4. **Go-live day checklist:** backups taken, the version tagged, DNS and TLS ready, the face model pointed at the new address, HR trained (a 1-hour walkthrough), and the rollback steps ready (the previous images plus the database dump from that morning).
5. **Hypercare (first 2 weeks):** I watch the error alerts and logs daily, fix problems quickly, and give a short daily status to you.

---

## Decisions needed (my default first)
1. **Full regression in Stage 1:** **yes, once, before go-live**. Afterwards it goes back to unit + smoke per change.
2. **Load test size:** **5,000 workers, 6 months**. *(Or: the client's real headcount, if you tell me.)*
3. **Security tools download** (`pip-audit`; `npm audit` is built in): **yes**.
4. **Where it goes live:** **the client's own server with docker compose**. *(Or: hrms.instaviv.in. That brings the WorkflowHub gate decision back, which is still pending.)*
5. **Pilot:** **one site first, then the rest after a week**.
6. **First payroll:** **run in parallel with the old system for one month**.
7. **Domain and HTTPS:** who provides them (the client's IT, or us) and the name. *I need this from you.*
8. **Backups off the server:** where to copy them (the client's NAS, S3 / Azure, another server). *I need this from you.*

## Time
About **1.5–2 weeks** of work for Stages 1–4 (they can partly overlap), then the go-live week. Stage 5's dates depend on the client.

---

## Stage 1: result (2026-11-17)
| Suite | Result |
|---|---|
| Unit (`pytest -m unit`) | **725 passed** |
| Integration (live API, all roles) | **455 passed**, 42 skipped (they need another portal mode or are hr_only) |
| HR-only API | **42 passed** |
| Playwright (all 289, one worker) | **287 passed**. 1 timed out loading a page while the machine was busy (`sso.spec`: it passed 3/3 twice when re-run alone; the page answers in 0.2 s), and 1 depended on it |
| Accessibility (axe, part of the above) | 0 violations |
| Migrations | An empty PostgreSQL database goes up to head, down to base and up again with no errors |

**Fixed in the app (real issues):**
- **The manager's "team size"** and the team summary counted people who had left. They now count active people only; access to people who left is unchanged.
- **The one-reply AI timesheet summary** (`POST /timeguard/summary`) could wait minutes, or ~30 s with a slow model. It is now capped at 25 s **in total** with no retry, then falls back to the rule-based summary. The streaming version the page uses is unchanged. A test was added.

**Fixed in the tests:**
- **The token-replay test** used the shared demo account Alice. Replay detection rightly ends all her sessions, and since Phase 17 her access tokens too, which broke every later test. It now uses its own throwaway employee.
- **The suite now runs over 30 minutes on shared session tokens:** the e2e stack gives 60-minute access tokens (`ACCESS_TOKEN_EXPIRE_MINUTES`, test stack only; production stays 30).
- **A self-edit test** still expected an employee to change their own phone directly; since 14 F that goes through HR.
- **Integration runs need** `FACE_STUB_URL` (the stack's face stub) and `HR_BACKEND_CONTAINER` (the backend container's name). Without them, tests reached the other stack.

**How to run the full set:**
- `HR_API_URL=http://localhost:8041 FACE_STUB_URL=http://localhost:9041 HR_BACKEND_CONTAINER=hrms-e2e2-backend-1 pytest -m "not unit"`
- `HR_API_URL=http://localhost:8042 pytest -m hr_only`
- `E2E_BASE_URL=http://localhost:5195 E2E_API_URL=http://localhost:8041 E2E_FACE_STUB_URL=http://localhost:9041 npx playwright test --workers=1`

**Noted for later stages:**
- The duplicate-scheduler race (Stage 4).
- This machine's own connection to the Ollama server failed once (an SSL error from the host). It works from inside the containers.

## Stage 2: result (2026-11-17)
- **Data:** 5,004 employees (India and UAE, 3 sites); 702k attendance days and 1.51M punches over 6 months; 27k leave requests; 1,000 open approvals. Generated by `backend/scripts/load_seed.py` in 215 s; measured with `backend/scripts/load_measure.py`.
- **25 of 26 measured calls meet their targets.** The before → after times:

  | Call | Before | After |
  |---|---|---|
  | HR dashboard | 1.8 s / 7.4 s | 0.08 s / 0.17 s |
  | HR Inbox | 2.2 s | 0.22 s |
  | Attendance on the busiest day | 3.8 s | 1.4 s |
  | TimeGuard, one week | 23 s | 1.4 s |
  | Payroll for 4,920 people | 20.8 min | 5.5 min |

  Every person's gross, net, status and warnings are identical before and after. The camera rush (300 arrivals within 60 s) had 0 errors, with p95 0.1 s.
- **Not met:** the HR Timesheets month view for all 5,000 people takes 123 s → **7.8 s** (target 2 s). It needs a product decision: a site / department filter or paging.
- **The fixes:**
  - The payroll run no longer keeps every employee in the database session.
  - Statuses for many people at once (timesheets) and bulk queries in TimeGuard, the dashboards and the Inbox.
  - `core/fast_json.py`: byte-identical, faster JSON for 8 large answers.
  - Migration **`e1f3a5b7c9d2`**: 5 indexes on attendance, leave, overtime and reporting manager.
- **Checked on the test stack after the fixes:** unit 725, integration 455, HR-only 42, and 41 browser tests for the pages that changed. All pass.
- **For Stage 4:**
  - gzip in nginx (answers of 4–6 MB);
  - more than one backend worker, after the single-scheduler fix;
  - the payroll run page polls the whole run every 2 s;
  - the directory stops at 1,000 people and the Inbox lists at 200–500;
  - the xlsx export of 50k rows takes ~28 s (openpyxl write-only mode would be faster).

## Stage 3: result (2026-11-17)
**Dependencies:**
- `pip-audit` (in a separate throwaway environment) found 13 known issues in 7 packages; `npm audit` found 4.
- Upgraded: python-jose 3.5.0, jinja2 3.1.6, fpdf2 2.8.8, fastmcp 3.4.10, python-dotenv 1.2.2, axios 1.21.1 (with follow-redirects 1.16.3).
- Left, explained:
  - xhtml2pdf (a ReDoS; input is now HR-only, 1 MB cap, no external fetches);
  - ecdsa (timing leak when signing; the app doesn't sign with it);
  - python-jose's remaining HMAC/public-key advisory (our tokens are HS256 with a secret; SSO accepts RS/ES only);
  - react-router 6 open redirect (blocked in the app: `notification_service.safe_link` plus the bell's check).

**Code review (two reviewers plus the lead): fixed, each with a unit test**
- **Critical:**
  - The WorkflowHub sign-in was on by default with a LAN address, so anything answering there could sign in as anyone. It is now off unless `WFH_AUTH_SERVICE_URL` is set.
  - An HR assistant or payroll officer could become full HR, or take over the HR Head (password and MFA reset).
  - HR limited to one entity could create Group HR.
- **High:**
  - Letter XSS and SSRF: Jinja autoescape, an xhtml2pdf `link_callback`, and sanitised previews.
  - The rate limit could be skipped with a fake `X-Forwarded-For`; the key now comes from the trusted proxy hop.
  - Pay leaks to HR assistants and managers: the AI assistant, reviews, salary statistics, job changes, intern stipends, pay letters, imports, settlements, API keys, the public API and bank-change requests.
  - Access requests, SSO set-up, HR scopes and scim keys are now Group full HR only.
  - An employee could rewrite their own past attendance days through `POST /attendance/log`. Now only today; no holiday; the login is no earlier than 30 min before the first sync; punches win.
- **Medium / low:**
  - Excel / CSV formula injection, and the weak `SECRET_KEY` refused when not in demo mode.
  - The Pillow decompression bomb on the candidate link; audit and sign-in IPs.
  - nginx security headers (CSP report-only; `frame-ancestors 'self'`).
  - LLM markdown images; stored documents kept out of the image.
  - Notification open redirects; the camera WebSocket now checks sign-out / SCIM, and the arbitrary `?camera=` is removed.
  - Self-management checks for managers.

**Tests after all fixes:**
- Unit: 776.
- Integration: 455.
- HR-only: 42. One old test uploaded a 2025 day as the desktop agent; it now uploads today and checks that a past day is refused.
- Browser: 289 / 289, with the new headers live.

**Product decisions open:**
1. OIDC / WorkflowHub sign-ins of HR skip the app's own MFA.
2. SCIM can block HR accounts, including the break-glass account.
3. HR approving their own leave / overtime / corrections.
4. SSO login CSRF: the state is not bound to the browser; a frontend change is needed.
5. `/iclock` (biometric push) open to anyone who knows a machine's serial: limit it to the factory network.
6. Ports 8020 (backend) and 5450 (Postgres) are published in `docker-compose.yml`; the desktop agent uses 8020.
7. `frame-ancestors 'self'` blocks embedding in WorkflowHub.

**Production checklist from Stage 3:**
- Settings: `SECRET_KEY` (32+ characters, or the app won't start), `DEMO_MODE=false`, `ALLOW_SIGNUP=false`, `TRUSTED_PROXY_HOPS`, `CORS_ORIGIN_REGEX`, `FRAME_ANCESTORS`, `ATTENDANCE_WEBHOOK_SECRET`, a strong `POSTGRES_PASSWORD`.
- Network: HSTS at the TLS proxy; don't publish the database port.

**Stage 3 decisions (the user, 2026-11-17) and what was done:**
1. **SSO / WorkflowHub sign-ins of HR:** trust the company's identity provider (its MFA). No change.
2. **SCIM:** never changes or blocks HR accounts. It now answers 403 "HR accounts are managed in the HRMS" and records an audit row (`scim_hr_change_refused`).
3. **HR's own requests:** decided by another HR person. A company with a single HR Head may decide their own, recorded in the audit log (`own_request_decided_sole_hr`); an auditor doesn't count as another HR person. Applies to leave, overtime, corrections, timesheets and TimeGuard reviews (`core/dependencies.ensure_hr_not_deciding_own`).
4. **The desktop agent goes through nginx** (`…/api`), and ports 8020 and 5450 are closed in production. This is done in Stage 4.

After these:
- Unit tests: 779.
- The related integration tests: 75.
- The related browser specs: 27.

All pass.

## Stage 4: result (2026-11-17)
**Built:**
- **One scheduler:** `RUN_SCHEDULER` plus a PostgreSQL advisory lock, and a dedicated `scheduler` container (`python -m app.scheduler_main`). A standby takes over within ~60 s. Every job reports to monitoring.
- **`docker-compose.prod.yml`** (run with `./deploy/hrms.sh`): only nginx is published (80/443). The database, API and scheduler are internal, with `WEB_CONCURRENCY` API workers, healthchecks and log rotation.
- **nginx:**
  - `TLS_MODE=off|files|proxy` (HTTPS, HSTS and the HTTP→HTTPS redirect in files mode);
  - gzip;
  - an `ICLOCK_ALLOW` allow-list on `/iclock` and `/api/iclock`;
  - the Stage 3 security headers.
- **Backups:** `deploy/backup/` runs nightly (`BACKUP_TIME`), keeps 30 days, uses `BACKUP_DIR`, with an optional `BACKUP_COPY_CMD` off-site copy. **The real restore test passed:** row counts were identical in all 149 tables and the document files identical by sha256 (backup 7 s; restore 24 s).
- **The production guard (`APP_ENV=production`)** refuses demo mode, open sign-up, a weak DB password, a wildcard CORS rule and a weak `SECRET_KEY`.
- **`backend/.env.production.example`** has every setting.
- **Monitoring:**
  - `GET /api/health` (public), `GET /api/health/details` (HR), and Integrations → System health.
  - Alerts in the app and by email to `IT_ALERT_EMAIL`: failed jobs (1 per job per hour), server errors (1 per 15 min), and a disk under 10 % (1 per day).
- **From the Stage 2 recommendations:**
  - a Timesheets site / department filter (it opens on the first site for companies over 500 people);
  - the payroll run page polls a light progress endpoint;
  - directory paging;
  - manager filters in the Inbox moved into SQL.
- **Desktop agent:** goes through nginx (`…/api`), not :8020. It also had a bug (it never signed in again after 30 min); fixed.
- **Fixed:** the scheduler's `journeys_on_start` timezone bug.
- **`docs/RUNBOOK.md`** for the client's IT.
- **Dev compose:** 5450 and 8020 are now bound to 127.0.0.1.

**Tests on the real images** (after re-downloading the python / node / nginx base images, with the user's OK):
- Unit: 819.
- Integration: 455.
- HR-only: 42.
- Browser: 289 / 289.

**Still open:**
1. The domain and the TLS provider (just settings: `TLS_MODE`, certificate paths).
2. Where backups are copied (`BACKUP_DIR` / `BACKUP_COPY_CMD`).
3. The real employee import (needs the client's data; the bulk import has a dry run).
4. The rate limiter is kept in memory per worker: with 2 workers, the login limit is effectively doubled. Fine at 2; move it to a shared store before raising the worker count.
