# Secure development

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<HRMS supplier's lead>` (process); `<IT head>` (checks for the company) |
| Approved by | `<Information security owner>` |
| Date | 2026-12-04 |
| Next review | `<date + 12 months>` |

The company does not develop the HRMS; the supplier does. This document says how the HRMS is built (so the company
can rely on it under ISO A.8.25–A.8.31 and SOC 2 CC8.1) and what the company checks.

## 1. How the HRMS is built (the supplier)

- **Plan before build.** Each feature has a written plan (`docs/ENTERPRISE_HRMS_ROADMAP.md`) agreed before coding.
- **Security in the design.** Permissions are named and checked on the server for every endpoint
  (`core/permissions.py`); entity scope is applied to every query; sensitive fields are masked by one rule
  (`services/field_security.py`); the auditor HR access is refused every change centrally.
- **Common attacks handled in code:** SQL through the ORM only; Jinja autoescape and sanitised previews against XSS;
  an xhtml2pdf link callback and no external fetches against SSRF; Excel / CSV formula injection blocked
  (`services/excel.py`); upload type checked by the file's content (magic bytes) with size limits; image
  decompression-bomb limit; safe links against open redirects; rate limits keyed on the trusted proxy hop.
- **Secrets** never in the code: `.env`; weak `SECRET_KEY` and database passwords refused in production; tokens
  masked in logs.
- **Tests before a release:** unit tests (in-process, about 1,600), integration tests against a running stack,
  browser tests (Playwright), and a migration-graph test. A release goes to a test stack first.
- **Security review:** a full review at go-live (2026-11-17: two reviewers, all critical / high findings fixed with a
  unit test each; `docs/GO_LIVE_PLAN.md`, Stage 3) and dependency checks (`pip-audit`, `npm audit`), with the
  remaining items explained.
- **Environments:** development and test stacks are separate from production (their own database, keys and ports);
  production data is not copied to development (`[Supplier]` confirm in the contract).

## 2. Known limits (to tell the auditor)

- The Content-Security-Policy is report-only except `frame-ancestors`, `object-src` and `base-uri`.
- Dependency scanning was done at go-live; it is not yet automatic on every release (`GAP_LIST.md`).
- No independent penetration test yet (`GAP_LIST.md`).

## 3. What the company checks

- `[Company]` The supplier contract has: secure development, fixing security issues in `<N>` days by severity,
  telling the company of a vulnerability or breach, no production data in development, source-code escrow or access
  if the supplier stops.
- `[Company]` Each release's notes list security fixes; the company applies security releases within `<14>` days.
- `[Company]` A yearly penetration test of the company's deployment, by an independent tester.
- `[Company]` Only named people can read or change the HRMS folder on the server (it holds the source and `.env`).
