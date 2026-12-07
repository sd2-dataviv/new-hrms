# Product security scans: 2026-12-07 (roadmap §35 B6, follow-up)

This round closes the open actions from the 2026-12-05 scan (`../2026-12-05/SUMMARY.md`) and runs the first
**authenticated** API scan.

**Scope:**
- The images `hr-backend:e2e2` and `hr-frontend:e2e2`, and the deploy files (Dockerfiles, compose, nginx, deploy/).
- The local test stack at `http://host.docker.internal:5195`, nothing else.
- Port 5185, hrms-test.instavivai.com and other public hosts were **not** scanned.

No secret values appear in this folder:
- The scan tokens lived 3 hours and were passed to ZAP only as environment.
- The reports were checked for JWTs: none found.

## 1. What ran

| Tool | Command (short) | Raw output |
|---|---|---|
| pip-audit | `pip-audit -r backend/requirements.txt -f json` (python:3.12-slim) | pip-audit-backend.json |
| npm audit | `npm audit --json` in frontend/ (also `--omit=dev`) and mobile/ | npm-audit-*.json |
| Trivy 0.77.0 | `image --scanners vuln,secret --severity HIGH,CRITICAL` on both images; `config` on the deploy files | trivy-hr-*.json, trivy-config.json |
| ZAP API scan (stable) | `scripts/api_scan.sh`: OpenAPI import (876 operations), active scan, with a bearer token | zap-api-{employee,hr}.{html,json,md} |
| bandit 1.9.4 | `scripts/security_scan.sh` (SKIP the rest): `bandit -r backend/app controlplane/cp -ll` | bandit.json, bandit.txt |
| gitleaks 8.30.1 | `gitleaks dir --redact`; .env files listed by name only | gitleaks.json, env-files.txt |
| syft 1.57.2 | CycloneDX SBOMs for both images and the source | sbom-*.cdx.json |
| Authorization sweep | every GET without path parameters, as an employee (alice), looking for other people's data | (no file; result below) |

The ZAP scan ran in two passes:
- **employee pass:** a worker's token, every operation (GET, POST, PUT, DELETE).
- **HR pass:** the HR Head's token, GET only, so no test data was deleted.

The test database was backed up first. The smoke tests afterwards passed (26 Playwright tests), so it was not
restored.

## 2. The 2026-12-05 actions

| # | Action | Status |
|---|---|---|
| 1 | Capacitor 8.6.3 + tar | **Done.** @capacitor/* 8.6.3 and `overrides: tar ^8.1.4`; `npm audit` mobile shows 0; debug and release APKs rebuilt |
| 3 | 5185 SECRET_KEY in the compose file | **Ready.** It now reads `${SECRET_KEY_5185}` from the git-ignored `.env` (the same key, so sessions stay valid). It takes effect at the next 5185 restart |
| 4, 5 | python-jose and ecdsa | **Done.** Both replaced by `PyJWT[crypto]` 2.15.1. SSO checks `at_hash` by hand. pip-audit backend shows **0** |
| 6 | Containers as root | **Done for the HRMS:** backend uid 10001, frontend as the `nginx` user. Trivy config: DS-0002 is left only on `controlplane/Dockerfile` (not deployed; it mounts docker.sock) |
| 7 | react-router 6 | **Done.** react-router-dom 7.18.7 |
| 12 | vite 5 | **Done.** vite 6.4.6 and plugin-react 4.7. npm runtime shows 0; 3 moderate remain in build-only tools (workbox-build / glob under vite-plugin-pwa) |
| 9 | 5185 backend and face ports | **Ready.** `docker-compose.e2e.yml` binds 8031, 8032 and 9031 to 127.0.0.1. It takes effect at the next 5185 restart |
| – | Release builds allow plain http | **Done.** The manifest placeholder `usesCleartextTraffic` is true for debug and false for release; `cleartext: false` in capacitor.config.json |
| – | Authenticated API scan | **Done:** this report |

## 3. Cloudflare Web Analytics and the CSP

**The problem:**
- The public 5185 host goes through Cloudflare, and Cloudflare adds its analytics beacon.
- The enforced CSP (2026-12-05) blocked the beacon, so the browser console showed CSP errors.

**The fix:**
- `frontend/docker/05-hrms-mode.sh` has a new switch, `CLOUDFLARE_ANALYTICS` (off by default).
- When it is on, the CSP allows `https://static.cloudflareinsights.com` in `script-src` and
  `https://cloudflareinsights.com` in `connect-src`.
- `docker-compose.5185.yml` turns it on. It takes effect at the next 5185 restart.
- 5195 keeps it off, with `script-src 'self'`.

The other way is to turn off "Web Analytics" for the hostname in the Cloudflare dashboard. Then the switch is not
needed.

## 4. Counts (after the fixes)

| Tool / target | Critical | High | Medium | Notes |
|---|---|---|---|---|
| pip-audit backend | 0 | 0 | 0 | 132 packages, no advisories (was 3) |
| npm frontend runtime / full | 0 / 0 | 0 / 0 | 0 / 3 | the 3 are build-only |
| npm mobile | 0 | 0 | 0 | was 1 critical, 1 high |
| Trivy hr-frontend | 0 | 0 | | |
| Trivy hr-backend | 0 | 54 (7 fixable) | | Debian 13.8 OS packages only; Python packages 0; no secrets |
| Trivy config | 0 | 1 | | the control plane runs as root (accepted, see above) |
| bandit (medium and up) | 0 | 0 | 4 | the same B104 / B108 / B608 as 2026-12-05 (by design or false positive); was 5 |
| gitleaks | – | – | – | 4 findings, all test fixtures; the 5185 SECRET_KEY finding is gone (was 5) |
| ZAP API, employee | 0 FAIL | 6 WARN rules | | 116 rules passed |
| ZAP API, HR | 0 FAIL | 6 WARN rules | | 116 rules passed |

**The 7 fixable backend OS findings:**
- openssl 3.5.9 → 3.5.10 (CVE-2026-107494, CVE-2026-124709) and zstd.
- They wait for an updated `python:3.11-slim`. A `--pull` build today still got Debian 13.8.
- The Dockerfile has no apt step on purpose (see its comment). Rebuild with `--pull` when the base updates.

## 5. ZAP API findings and what was done

| Finding | Where | Verdict | Fix |
|---|---|---|---|
| **Server errors (500) on bad input** | 22 GET lists with `%00` in a filter (Postgres refuses NUL); unknown ids in `POST /api/shopfloor/incidents` and `POST /api/help/deflect` (foreign keys); a repeated device serial on `/iclock/cdata` (unique) | Real (robustness; the 500 also showed an error page) | `app/core/errors.py`: input the database refuses is now a 4xx: NUL is 400 `bad_characters`, an unknown reference is 422 `bad_reference`, a duplicate is 409 `already_exists`. A full DB pool is 503 with `Retry-After` |
| **The DB pool ran out (337 errors)** | Many `POST /api/llm/query/stream` at once: each assistant run holds a DB connection while the model thinks | Real: **any employee could make the API busy for everyone** | `app/routers/llm.py`: at most 2 assistant runs per person and `AI_MAX_RUNS` (8) per API worker; over that the API returns 429 `ai_busy`. The slot is freed at the end, on disconnect, or if the stream is never read |
| Application Error Disclosure | the same 500s | Real | Fixed with the row above |
| Private IP Disclosure | the person's own sessions, sign-ins, audit log, camera list | Expected: a person's own sign-in addresses, and HR's camera settings | None |
| PII Disclosure | `GET /api/compliance/employees/{id}/statutory` (HR) | Expected: HR's statutory screen; field masking applies by role | None |
| Unexpected Content-Type | PDF, Excel and ZIP downloads, redirects | False positive | None |
| CSP style-src 'unsafe-inline', COEP missing | the web pages | Accepted on 2026-12-05 | None |

**Authorization sweep (employee):**
- 118 GET lists answered 200.
- The 28 that could hold other people's data were opened: attendance, overtime, exits, journeys, expenses,
  performance, feedback, OKRs, inbox, search and others.
- None returned another person's records. The people pickers (`/api/performance/people`, `/api/feedback/people`)
  show the same fields as the directory: name, code, department and designation.
- Routes with an id were not swept here. The role and K2 unit tests cover them.

## 6. Found while testing the upgrades

| Finding | Fix |
|---|---|
| **PDF seals and seal checks did not work in the Docker images.** `pyHanko` was missing: it used to come with xhtml2pdf, and xhtml2pdf 0.2.29 (the 2026-12-05 fix) no longer brings it. Offers and e-sign PDFs were not sealed, and "check a PDF" said "not readable". This also affects 5185 | `pyHanko`, `pyhanko-certvalidator` and `asn1crypto` pinned in `backend/requirements.txt` |
| react-router 7: after sign-in with `?next=` (AI app consent) the user landed on the dashboard | The Login page reads `next` from the router's location (`afterSignIn` in AuthContext) |
| Report builder: count badges below AA contrast (axe) | opacity 70% → 90% |
| `scripts/security_scan.sh` made its scanner venv under `C:/c/Users/...` (Git Bash path), so bandit did not run | The venv path is converted to a Windows path; the script stops if there is no venv |

## 7. Tests

- Backend unit suite: 1766 passed.
- New unit tests: `test_input_the_database_refuses_is_a_4xx_not_a_500` and `test_assistant_runs_at_once_are_capped`.
- Playwright on 5195:
  - The full suite ran on the new images. It had 4 failures, all fixed: the sign-in redirect, the missing pyHanko,
    the contrast badge, and a list that pages (the test now searches).
  - Re-run after the API scan: 26 passed.

## 8. Where it stands

- **5185:** updated 2026-12-07 16:20 (backup `hrms-20261207-161915`, file volumes chowned to 10001, restart with
  `-f docker-compose.e2e.yml -f docker-compose.5185.yml`; 28 K came with it). Actions #3 and #9 were closed on 5195's
  register, the only one that holds the scan actions.
- **Still open:** the control plane image runs as root (not deployed).
- **Still open:** the backend base image. On 2026-12-07 16:25 `python:3.11-slim` was still Debian 13.8 with openssl
  3.5.9. Rebuild with `--pull` when it has openssl 3.5.10.
