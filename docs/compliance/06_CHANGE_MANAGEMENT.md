# Change management

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<IT administrator>` |
| Approved by | `<Information security owner>` |
| Date | 2026-12-04 |
| Next review | `<date + 12 months>` |

## 1. Kinds of change

| Kind | Examples | Who approves | Record |
|---|---|---|---|
| New HRMS version | a release from the supplier | `<IT head>` + `<Group HR>` (payroll timing) | change log + release notes |
| Server / network | OS patches, firewall, TLS certificate, `.env` settings | `<IT head>` | change log |
| HR settings in the app | sign-in security, retention, roles, HR access, payroll rules | Group HR | the HRMS audit log (automatic) |
| Emergency | a security fix, a broken payroll run | `<IT head>`, told to management after | change log within 1 working day |

## 2. A new HRMS version (RUNBOOK §7 and §10)

1. `[Company]` Read the release notes; check for database changes and new settings.
2. `[Company]` Plan the window outside payroll and shift change; tell HR.
3. `[Company]` Take a backup by hand: `./deploy/hrms.sh exec backup bash /opt/hrms-backup/backup.sh`.
4. `[Company]` Note the running `HRMS_VERSION`; put the new files in place keeping `backend/.env`; set the new version.
5. `[HRMS]` `./deploy/hrms.sh up -d --build` builds images tagged with the version (old images stay); the backend runs
   the database migrations (`alembic upgrade head`) itself before it starts; the scheduler waits for it to be healthy.
6. `[Company]` Check: containers healthy, sign in, open a few pages, `/api/health` ok.
7. `[Company]` If it goes wrong: roll back (RUNBOOK §10): the old version's files and `HRMS_VERSION`, and restore the
   pre-update backup when the database changed.
8. `[Company]` Record: date, from / to version, who, checks done, result.

Recommended: try a new version first on a test copy (a second project with a restored backup, RUNBOOK §9).

## 3. Settings changed in the app

- `[HRMS]` Every change to sign-in security, retention, HR access, roles, entities, divisions, payroll and other
  settings is written to the audit log with who, when and what. The audit log is in every evidence pack.
- `[HRMS]` Production start-up refuses unsafe settings (`APP_ENV=production`): demo data, open sign-up, a weak
  database password or `SECRET_KEY`, a CORS rule that lets any site in.
