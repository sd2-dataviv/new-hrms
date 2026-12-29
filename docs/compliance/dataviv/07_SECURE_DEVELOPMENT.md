# Secure development (Dataviv)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Engineering lead>` |
| Approved by | `<Information security owner>` |
| Date | 2026-12-05 |
| Next review | `<date + 12 months>` |

`[Today]` = true in the repo on 2026-12-05. `[To do]` = Dataviv must set it up before the audit.

## 1. Plan and design

- `[Today]` Each feature has a written plan agreed before coding (`docs/ENTERPRISE_HRMS_ROADMAP.md`).
- `[To do]` Each plan has a short "security notes" part: new data, who can see it, new endpoints, new suppliers,
  abuse cases. Higher-risk features (sign-in, permissions, payroll, files, integrations) get a threat review.
- `[Today]` Security patterns in the code: permissions checked on the server per endpoint (`core/permissions.py`),
  entity scope on every query, field masking (`services/field_security.py`), ORM only (no hand-built SQL), upload
  checks by content, Excel formula injection blocked, safe redirects, production refuses unsafe settings.

## 2. Source control

- `[Today]` The repo is in git (`master`); `.gitignore` keeps `.env` files, keys, data, builds and caches out.
- `[To do]` First commit; a private remote on `<GitHub organisation>`; branch protection (`06_CHANGE_MANAGEMENT.md`
  §4); access per `03_ACCESS_CONTROL_POLICY.md`; a daily mirror (`05_...`).
- `[To do]` `CODEOWNERS` for sensitive paths (`backend/app/core/`, `services/field_security.py`, `filestore.py`,
  `secretbox.py`, `deploy/`, `alembic/`) so those need the engineering lead's review.

## 3. Review

- `[To do]` Every pull request is reviewed by someone other than the author (`06_...` §2), with this checklist:
  permission on every new endpoint; scope and masking applied; input checked; no secrets or personal data in logs;
  migration safe and reversible; tests added for the security-relevant parts.
- Code written with an AI coding assistant is reviewed the same way as any other code; the author is responsible
  for it.

## 4. Tests

- `[Today]` Unit tests (about 1,600, in-process), integration tests against a running stack, Playwright browser
  tests, and a migration-graph test. Security fixes get a unit test that fails without the fix.
- `[To do]` CI runs unit tests and the migration-graph test on every pull request; the full set before a release.

## 5. Security scans

`[Today]` `scripts/security_scan.sh` runs these and writes reports to `docs/compliance/scans/<date>/`; it never
changes code. First run: 2026-12-05.

| Tool | Checks |
|---|---|
| `pip-audit` | known vulnerabilities in Python dependencies (backend, control plane) |
| `bandit` | risky patterns in Python code (SAST) |
| `npm audit` | known vulnerabilities in frontend and mobile dependencies |
| Trivy | known vulnerabilities and secrets in the built images; config issues |
| gitleaks | secrets in the repo |
| syft | SBOM (CycloneDX) of the source and the images |
| OWASP ZAP baseline | passive scan of the local test stack (5205 only) |

- `[To do]` Run the script before every release and attach the report folder to the release. Run gitleaks and the
  dependency audits in CI on every pull request `<when CI exists>`.
- `[To do]` Triage: each high or critical finding is fixed before release or written down with a reason (not
  reachable, no fix yet, accepted until `<date>`) in Registers → Actions. Record each run in Registers → Reviews
  (kind: scan); the controls dashboard warns when the last scan is older than 3 months.
- Fix times after a finding is confirmed: critical `<7>` days, high `<30>` days, medium `<90>` days, low at the next
  convenient release.

## 6. Dependencies and supply chain

- New dependencies need a reason in the pull request; prefer maintained, widely used packages.
- Versions are pinned (`requirements.txt`, `package-lock.json`); base images pinned by tag `<and digest>`.
- Updates: monthly for security patches, quarterly for the rest.
- The SBOM of each release is kept with it, so Dataviv can answer "are we affected by CVE-X" for any version.

## 7. Releases and signing

- `[Today]` Images are tagged with the version; the update keeps old images for rollback.
- `[To do]` Record each release's image digests in the release notes; `<sign images with cosign>`.
- `[To do]` Android: a release keystore (upload key) kept per `04_...`, Play App Signing; only debug builds exist
  today.
- `[To do]` Builds come from CI on a tagged commit, not from a developer laptop, once CI exists.

## 8. Environments and test data

- `[Today]` The local test stacks (5205 for the automated suites, 5215 for the tester) and the public test site (its
  own server) are separate stacks with their own database, keys and ports. All hold test data only; the public test
  site is kept as a clean company.
- Customer production data is never used in development or test. Test data is made up or anonymised. A customer
  data set needed to reproduce a bug is handled under `11_...` and stays off test sites.
- The ZAP scan and any other active testing target only Dataviv's own test stacks.

## 9. Independent testing

- `[To do]` A penetration test of the product by a qualified third party every 12 months and after major changes;
  findings tracked in Registers → Actions; a summary letter can be shared with customers.
- `[To do]` A security contact for researchers (`security@<domain>`, `/.well-known/security.txt` on Dataviv sites).
