# Product security scans: 2026-12-05 (roadmap §35 B6)

**Scope:**
- The HRMS repository: backend/, frontend/, mobile/ and controlplane/.
- The images `hr-backend:e2e2` and `hr-frontend:e2e2`.
- A passive ZAP baseline against the local test stack at `http://host.docker.internal:5195`.

Port 5185, hrms-test.instavivai.com and other public hosts were **not** scanned. To repeat the scans for each release, run `scripts/security_scan.sh [out_dir]`.

No secret values appear in this folder:
- gitleaks ran with `--redact`.
- Trivy masks matches.
- The reports were checked for the 5185 SECRET_KEY, full JWTs and every `.env` value.

## 0. Fixed the same day (re-scan to confirm)

| # | Finding | Fix |
|---|---|---|
| 15 | CSP was only report-only (ZAP 10055) | The full policy is enforced; `CSP_MODE=report` switches back. It also allows YouTube-nocookie frames and the face stream (`ws(s)://$http_host`). The Playwright smoke runs on 5195 found no CSP errors. |
| 2 | nginx:1.27-alpine on Alpine 3.21.3, out of support (3 CRITICAL, 77 HIGH) | `nginx:stable-alpine` (now Alpine 3.24.4, nginx 1.30.8) plus `apk upgrade --no-cache`; the build stage uses `node:22-alpine` |
| 8 | Backend OS openssl / zstd | The image is rebuilt with `--pull` |
| 10 | setuptools' vendored jaraco.context / wheel | `pip uninstall -y setuptools` after install; the app imports fine without it |
| 16 | bandit B314 in `resume_parse.py` (no size limit) | `defusedxml==0.7.1`, plus a 20 MB cap on `word/document.xml` |
| 17 | Expired kiosk JWTs in `/app/reports/api-report.html` | `reports/` and `mcp_try.py` added to backend/.dockerignore (`tests/` stays: the e2e face stub runs from it) |
| 18 | xhtml2pdf 0.2.16 (CVE-2024-25885) | `xhtml2pdf==0.2.29`; PDF and letter tests pass |
| 19 | pytest in the controlplane runtime requirements | Moved to `controlplane/requirements-dev.txt` as `pytest==9.0.3` |
| 11, 13 | cross-spawn, nanoid, source-map-js (frontend build tools) | `npm audit fix`; nothing CRITICAL is left |
| 20 | ZAP 90004 | `Cross-Origin-Opener-Policy` and `Cross-Origin-Resource-Policy: same-origin` added; COEP is accepted as not set (it would break the OSM tiles) |

**Still open** (2026-12-07: all done or ready, see `../2026-12-07/SUMMARY.md`). These are listed as actions in the HRMS (/security/registers → Actions, source "scan"):
- #3: the 5185 SECRET_KEY is written in `docker-compose.5185.yml`. It must move to the git-ignored `.env` before any commit or push.
- #1: Capacitor 8.6.3 plus a tar override, then rebuild the APK when mobile work resumes.
- #4: replace python-jose with PyJWT.
- #6: run the containers as a non-root user.
- #7: react-router-dom 7.
- #12: vite 6.
- On 5185, the backend and face-stub ports should be bound to 127.0.0.1.
- Release builds should set `cleartext: false`.
- Run an authenticated API scan on 5195.

## 1. What ran

| Tool | Version | Command (short) | Raw output |
|---|---|---|---|
| pip-audit | 2.10.1 (scratch venv, Python 3.12) | `pip-audit -r backend/requirements.txt --desc -f json`, and the same for controlplane | pip-audit-backend.json, pip-audit-controlplane.json |
| bandit | 1.9.4 | `bandit -r backend/app controlplane/cp -x '*/tests/*,*/test_*' -ll` | bandit.json, bandit.txt |
| npm audit | npm 11.19.0 / Node 24.21.0 | `npm audit --json`, and again with `--omit=dev`, in frontend/ and mobile/ | npm-audit-{frontend,mobile}-{full,runtime}.json |
| Trivy | 0.77.0 | image scans (vuln and secret, HIGH and CRITICAL); a secret scan at all severities; `config` on Dockerfiles, compose, nginx and deploy | trivy-*.json/.txt, trivy-config.* |
| gitleaks | 8.30.1 | `gitleaks dir --redact`; .env files excluded and listed by name only | gitleaks.json, env-files.txt |
| syft | 1.57.2 | CycloneDX SBOMs for both images and the source | sbom-*.cdx.json |
| ZAP baseline | 2.17.1 | `zap-baseline.py -t http://host.docker.internal:5195 -m 2 -I` (passive, no login) | zap-baseline-5195.{html,json,md}, zap.yaml |

## 2. Counts by severity (before the fixes)

| Tool / target | Critical | High | Medium | Low | Notes |
|---|---|---|---|---|---|
| pip-audit backend | – | – | – | – | 3 advisories (python-jose, xhtml2pdf, ecdsa) |
| pip-audit controlplane | – | – | – | – | 1 (pytest 8.3.3) |
| bandit (medium and up) | – | 0 | 5 | 142 | |
| npm frontend full / runtime | 1 / 0 | 4 / 1 | 8 / 1 | 0 | |
| npm mobile full / runtime | 1 / 1 | 1 / 0 | 0 | 0 | |
| Trivy hr-backend | 1 (no fix) | 57 (9 fixable) | | | |
| Trivy hr-frontend | 3 | 77 | | | all fixable |
| Trivy secrets | 0 | 0 | 2 | 0 | expired JWTs in a test report |
| Trivy config | 0 | 3 | 0 | 3 | containers run as root |
| gitleaks | 5 findings | | | | 1 real, 4 test fixtures |
| ZAP | 0 FAIL | | 1 rule (CSP) | 2 rules | 62 rules passed |

## 3. Triage, most severe first

| # | Finding | Where | Verdict | Fix |
|---|---|---|---|---|
| 1 | GHSA-rvm3-566m-v7fv (CRITICAL) | mobile @capacitor/android 8.3.8 | Real | Capacitor 8.6.3, `npx cap sync android`, rebuild the APK |
| 2 | Alpine 3.21.3 out of support (openssl, pcre2, zlib, musl, libexpat, libxml2…) | hr-frontend | Real | **Fixed** (see section 0) |
| 3 | A literal SECRET_KEY | docker-compose.5185.yml:40 | Real | Use `${SECRET_KEY_5185:?}` with the value in .env; rotate the key if the file was shared |
| 4 | CVE-2026-85394, python-jose 3.5.0 | backend | Not exploitable today: every decode passes an explicit algorithms list | Move to PyJWT[crypto] |
| 5 | CVE-2024-23342, ecdsa | via jose | False positive: the app only signs with HS256 | Removed by #4 |
| 6 | DS-0002: the containers run as root | Dockerfiles | Real (hardening) | Non-root user |
| 7 | GHSA-x8j4-g9rr-8j87, react-router 6.30.4 | frontend runtime | Real, low impact | react-router-dom 7.18.7 |
| 8 | openssl and zstd in the backend OS | backend image | Real, hard to reach | **Fixed** with `--pull` |
| 9 | 47 HIGH with no Debian fix | backend image | The app does not use these functions | Accept; re-check at the next scan |
| 10 | jaraco.context and wheel inside setuptools | backend image | Not used at runtime | **Fixed** |
| 11–13 | cross-spawn, vite, nanoid, source-map-js | frontend build | Real, build only | `npm audit fix` **done**; vite 6 still open |
| 14 | node-tar (19 HIGH) | mobile @capacitor/cli | Real, build only | `overrides: tar ^8.0.2` |
| 15 | CSP report-only | 05-hrms-mode.sh | Real | **Fixed** |
| 16 | bandit B314 | resume_parse.py | Real, limited | **Fixed** |
| 17 | Expired JWTs in the image | backend reports/ | Hygiene | **Fixed** |
| 18 | CVE-2024-25885, xhtml2pdf | backend | Real, low | **Fixed** |
| 19 | pytest at runtime | controlplane | Low | **Fixed** |
| 20 | COOP / CORP (ZAP 90004) | 5195 | Low | **Fixed** |
| 21–27 | bandit B104/B108/B608, gitleaks test fixtures, ZAP "private IP" in placeholders, DS-0026 no HEALTHCHECK | various | False positives or by design | None |

## 4. Seen while triaging
- 5185 publishes ports 8031, 8032 and 9031 on 0.0.0.0. They should be bound to 127.0.0.1 in the 5185 override.
- In the compose files: no privileged containers, host network or cap_add. Only the controlplane mounts docker.sock.
- `mobile/capacitor.config.json` has `cleartext: true`. Set it to false for release builds.
- `.env`, `backend/.env` and `frontend/.env` exist and are git-ignored. They were not scanned.

## 5. Limits
- ZAP was passive and unauthenticated, so no /api endpoints were crawled. Next: an authenticated or OpenAPI scan, on 5195 only.
- pip-audit ran on Python 3.12 on Windows, while the image uses 3.11. Trivy's image scan agrees with it.
- bandit did not cover backend/scripts, tools, seed.py or desktop_agent.
- The repo has no commits, so gitleaks scanned only the working tree.
