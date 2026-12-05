# Access control, passwords and two-step sign-in

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Group HR>` with `<IT administrator>` |
| Approved by | `<Information security owner>` |
| Date | 2026-12-04 |
| Next review | `<date + 12 months>` |

`[HRMS]` = the product does it. `[Company]` = the company must do it.

## 1. Who gets what

| Account | What it can do | Given by |
|---|---|---|
| Employee | own attendance, leave, payslips, documents, requests | HR (Employees) or bulk import |
| Manager | the above, plus their direct reports only (team.* permissions) | HR |
| HR, full | everything in their scope | full Group HR only |
| HR assistant | HR work without pay, privacy settings or HR access | full Group HR only |
| Payroll officer | pay work, not performance / helpdesk / privacy / HR access | full Group HR only |
| Auditor (read only) | reads everything in scope, changes nothing; every download logged | full Group HR only |
| Entity-scoped HR | any of the above, limited to some legal entities / divisions | full Group HR only |
| System root | creates companies and their first admins (`/system`), can be limited by IP (`SYSTEM_ALLOW_IPS`) | set in `.env` at install |
| API key / SCIM token | the scopes given (read, write, scim) | Group HR (Integrations → API keys) |

- `[HRMS]` Permissions are checked on the server for every request (`core/permissions.py`, `get_current_user`);
  entity scope is applied to every database query of a scoped HR user (`services/org_scope.py`).
- `[HRMS]` Pay, bank and ID fields are masked for people not allowed to see them (`services/field_security.py`).
- `[HRMS]` Portal mode `hr_only` (default) lets only HR sign in to the web app; employees use WhatsApp, kiosk or the
  agent. `all_roles` opens self-service.
- `[Company]` Give the narrowest HR access that does the job. Keep at least two full Group HR accounts (one can be a
  break-glass account kept sealed) and two system roots.

## 2. Joiners, movers, leavers

- `[HRMS]` A new person gets an account when HR adds them (or SCIM / bulk import); invited people set their own
  password from a link; a temporary password must be changed at first sign-in.
- `[HRMS]` A leaver's exit sets the account inactive on the last working day (alumni keep read-only access to their
  own papers). SCIM deprovisioning from Entra / Okta blocks sign-in at once (never for HR accounts).
- `[HRMS]` Role or HR-access changes are recorded in the job history and the audit log (`hr_role_changed`,
  `hr_access_changed`).
- `[Company]` HR tells IT the same day when someone with HR access leaves or moves; IT removes any server or VPN access.

## 3. Quarterly access review

- `[HRMS]` Group HR starts a review (Access review → Start). Every manager confirms or removes each direct report's
  access; HR confirms the HR accounts and people without a manager. Inbox items and reminders (3 days before the due
  day, on it, and every 3 days after) chase them.
- `[HRMS]` "Remove" changes the account at once through the normal employee edit (deactivate, make an employee, make
  a manager, or narrow HR access) and writes `access_review_removed` to the audit log (with before / after).
- `[HRMS]` Group HR signs it off. The result is kept with its SHA-256 and a server signature; Excel and PDF exports;
  it is in every evidence pack.
- `[Company]` Run it every quarter; sign it off within 30 days; act on anything odd (shared accounts, people who
  never sign in, HR accounts without two-step).

## 4. Passwords

- `[HRMS]` New passwords: at least 10 characters, at most 128, not a commonly leaked one; stored as bcrypt hashes.
- `[HRMS]` Optional expiry (Sign-in security → password expiry, 0 = never, else 30–730 days). Current good practice
  (NIST SP 800-63B) is no forced expiry with two-step on; the company decides.
- `[HRMS]` A typed key or token that equals the user's own password is refused (browser autofill protection).
- `[HRMS]` Lockout after 5 wrong passwords or codes for 15 minutes (HR changes it: 3–20 tries, 1–1440 minutes); the
  person and HR are told; HR can unlock.
- `[HRMS]` Sign-in rate limit: 10 a minute per address (`LOGIN_RATE_LIMIT`); shared across workers when
  `RATE_LIMIT_STORAGE_URI` is set (Redis in `docker-compose.prod.yml`).
- `[Company]` No shared accounts. Passwords are never sent by chat or e-mail; use the set-password link.

## 5. Two-step sign-in (MFA)

- `[HRMS]` Two ways: an authenticator app (TOTP, 30 s) or a code to the verified e-mail / phone. 10 single-use
  recovery codes (stored hashed). "Remember this device" for 30 days, revocable.
- `[HRMS]` Required for every HR account by default (`MFA_REQUIRED_FOR_HR=true`) after a grace period (7 days,
  0–90); HR can require the app only (`hr_must_use_app`). The system root signs in with a password plus an e-mail
  code or the app.
- `[HRMS]` An unusual sign-in (a device or country not seen in 90 days) alerts the person and HR.
- `[HRMS]` Known decision (Go-live Stage 3): HR signing in through the company's SSO trusts the identity provider's
  MFA and is not asked again by the HRMS. `[Company]` Require MFA in the identity provider for HR.
- `[Company]` Set the grace period short (e.g. 3 days) in production and check `two_step.csv` monthly.

## 6. Sessions

- `[HRMS]` Access tokens last 30 minutes, refresh tokens 14 days (rotated, stored as SHA-256). Signing out ends the
  session at once; a person can sign out other sessions; HR can sign someone out everywhere and reset their
  two-step (another HR account: full Group HR only).
- `[Company]` Lock screens when away (`12_ACCEPTABLE_USE.md`).

## 7. Privileged and technical access

- `[Company]` Server (SSH), database and `backend/.env` access: named IT people only, with keys not passwords,
  logged. The database and API are not published outside Docker in production (only nginx 80/443).
- `[Company]` Supplier support access only when asked, time-limited, with an HR auditor account or a screen share.
