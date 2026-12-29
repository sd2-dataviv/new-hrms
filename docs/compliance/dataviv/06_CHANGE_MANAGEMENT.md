# Change management: code, releases, hotfixes, servers (Dataviv)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Engineering lead>` |
| Approved by | `<Information security owner>` |
| Date | 2026-12-05 |
| Next review | `<date + 12 months>` |

## 1. Kinds of change

| Kind | Examples | Approved by | Record |
|---|---|---|---|
| Code change | feature, fix, refactor, dependency bump, migration | a reviewer other than the author (PR approval) | the pull request |
| Release | a new version of images and / or the Android app | Engineering lead | release tag, release notes, scan report |
| Hotfix (emergency) | a security fix, a broken payroll calculation in the field | Engineering lead; reviewed within `<2 working days>` after | PR marked `hotfix`, incident or ticket link |
| Hosted environment change | update of the client's server or cloud stacks, server patches, firewall, DNS, TLS | Operations lead | change log; control plane update log |
| ISMS / policy change | a new version of a policy here | Security owner; director for 02 | document version table |

## 2. Code changes

1. Work on a branch, never directly on `master`.
2. Open a pull request with what and why, the roadmap section, and any database migration or new setting.
3. CI runs: unit tests, the migration-graph test, lint, and the scans in `07_SECURE_DEVELOPMENT.md`. A failing
   check blocks the merge.
4. One reviewer who did not write the change approves it. Changes to authentication, permissions, encryption,
   payroll calculations or migrations get a second look from `<the engineering lead>`.
5. Merge. The branch protection rules (§4) make steps 3–4 impossible to skip without an admin override, and an
   override is logged by the git host.

## 3. Releases

1. Freeze: pick the commit; update the version (`HRMS_VERSION`, app `versionCode`).
2. Run the full checks: unit tests, integration tests against a running stack, Playwright smoke, and
   `scripts/security_scan.sh` (reports to `docs/compliance/scans/<date>/`).
3. Run the automated suites on the local test stack (5205) and the tester's checks on 5215; then update the
   client's server (backup first, RUNBOOK §7); smoke test.
4. Release notes: features, database changes, new settings, **security fixes** (with severity, without exploit
   detail before customers can update).
5. Tag the commit (`v<version>`), push images with that tag and record their digests; build and sign the
   Android release.
6. Cloud stacks (when live): the control plane updates a pilot client first, then the rest, with a backup before
   each update and automatic rollback on failure.
7. Tell customers on own servers: what changed, how urgent, how to update (RUNBOOK §7) and roll back (§10).

## 4. Branch protection on `master` (git host settings)

- Pull request required; at least 1 approval; stale approvals dismissed on new commits.
- Required status checks: tests and scans.
- No force-push, no deletion; the rules apply to admins too (`<"include administrators" on>`).
- `<Signed commits required: optional>`.
- Screenshot or export these settings each quarter as evidence.

## 5. Hotfixes

- Allowed only for a security issue or a serious fault in the field.
- The fix still goes through a pull request and CI. If no reviewer is reachable, the engineering lead may merge
  and a reviewer reviews within `<2 working days>`; the PR notes why.
- Customers are told the same day the release is ready, with the severity.

## 6. Hosted environments

- Updates of the client's server use the documented update path (backup first, RUNBOOK §7); a failed update is rolled
  back (§10).
- Server and DNS changes: noted in `<the change log>` with who, when, what, why and how checked.
- Settings changed inside Dataviv's HRMS instance are recorded automatically in its audit log.

## 7. Rollback

Every release must be reversible: the previous image tag stays in the registry; database migrations have a tested
downgrade or a backup restore path; the previous APK stays available.
