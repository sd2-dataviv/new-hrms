# Business continuity (HR, attendance and payroll)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Group HR>` with `<IT administrator>` |
| Approved by | `<Top management>` |
| Date | 2026-12-04 |
| Next review | `<date + 12 months>`; exercise once a year |

## 1. What matters most

| Process | Can wait | Workaround while the HRMS is down |
|---|---|---|
| Attendance capture | minutes (data is kept on devices) | biometric machines keep punches and push them when the server is back; the phone app keeps offline punches; paper register at the gate as the last resort |
| Payroll run and bank file | `<2 days>` before pay day | run it after recovery; if pay day is at risk, pay last month's net by the bank's own portal and adjust next month (decided by Group HR and Finance) |
| Leave, approvals, letters | 1–2 days | e-mail approvals, entered later |
| Statutory filings (PF / ESI / TDS / WPS) | to the due date | files from the last good backup on a restored copy |

## 2. Scenarios

| Scenario | Response | Time |
|---|---|---|
| A container crashes | Docker restarts it (`restart: unless-stopped`); the scheduler has a standby | minutes |
| A bad update | rollback (RUNBOOK §10) | < 1 hour |
| Server disk / hardware lost | new server, install (RUNBOOK §3) with the same `.env`, restore the last set (RUNBOOK §9) | `<1 working day>` |
| Ransomware on the server | as above on a clean server, from an offline / off-site copy | `<1–2 days>` |
| Site lost (fire, flood) | as above at `<the second site / provider>` | `<2 days>` |
| Key person away | two named people for: the server, the password safe, Group HR, payroll | — |

## 3. What the HRMS gives

- Encrypted nightly backups with a monthly automatic restore check; health and backup alerts (`05_...`).
- A documented install, update, rollback and restore (`docs/RUNBOOK.md`); a full restore into an empty stack was
  measured at 24 s for the test data (Stage 4, 2026-11-17).
- Devices and apps that buffer punches when the server can't be reached.

## 4. What the company does

- `[Company]` Keep `.env` and `BACKUP_KEY` in the password safe and an off-site backup copy.
- `[Company]` Decide where a replacement server comes from (`<spare machine / provider>`), and test the full restore
  every quarter (`05_...`).
- `[Company]` A UPS for the server and network (`<runtime>`); a second internet link if remote sites punch online.
- `[Company]` Exercise one scenario a year; record what worked and what didn't.
