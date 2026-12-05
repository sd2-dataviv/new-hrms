# Backup and restore

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<IT administrator>` |
| Approved by | `<Information security owner>` |
| Date | 2026-12-04 |
| Next review | `<date + 12 months>` |

## 1. Targets

| | Target | Why |
|---|---|---|
| RPO (data that may be lost) | 24 hours | one backup a night; `<shorter if payroll day needs it: take a backup by hand before and after the run>` |
| RTO (time to be back) | `<4 hours>` on the same server, `<1 working day>` on a new one | restore measured at 24 s for the test data; a real database takes longer |

## 2. What the HRMS does (roadmap 31, RUNBOOK §8–9)

- `[HRMS]` The `backup` container makes a set every night at `BACKUP_TIME` (01:30): `db.dump` (pg_dump of the whole
  database), `documents.tar.gz` (all stored files, already encrypted one by one), `SHA256SUMS`, `info.txt` (row
  counts). 30 days are kept (`BACKUP_KEEP_DAYS`). If the server was off at that time, a backup is made at start.
- `[HRMS]` With `BACKUP_KEY` set both files are gpg AES-256 (`.gpg`), streamed with no plain copy on disk. A key that
  is still the example text, or under 16 characters, stops the backup. Without a key the backups are plain and a
  weekly alert says so.
- `[HRMS]` Every run writes its result to the database. System health → Backups and `/api/health` show the status
  (ok / failed / stale after 26 h / not set up). Full HR and `IT_ALERT_EMAIL` get an alert once a day while a backup
  failed or is missing, and when a restore check failed.
- `[HRMS]` Every 30 days (`RESTORE_CHECK_DAYS`) the newest set is restored into a scratch database
  (`hrms_restore_check`) and compared with `info.txt`: tables, migration, employees, documents. The result and the
  "restore check due" warning (40 days) are on System health and in the evidence pack (`backups.json`).
- `[HRMS]` `deploy/backup/restore.sh <set>` restores the whole database and documents (asks you to type RESTORE).

## 3. What the company does

- `[Company]` **Off the server:** `BACKUP_DIR` on a NAS / second disk, or `BACKUP_COPY_CMD` to copy each set to
  another place, `<and one copy off-site or offline each week>` (ransomware can't reach an offline copy).
- `[Company]` Keep `BACKUP_KEY` in the password safe, apart from the server and the backup disk.
- `[Company]` **Full restore test every 3 months** on a spare machine or a second project (RUNBOOK §9): restore,
  start the app, sign in, check a few people and documents and one payslip. Record it (date, set, who, time taken,
  result) in `<the restore test log>`. This is the evidence the auditor asks for under A.8.13 / SOC 2 A1.3.
- `[Company]` Before every update, take a backup by hand (RUNBOOK §7).
- `[Company]` Check System health → Backups each week; act on any alert the same day.

## 4. What is not backed up by the HRMS

- `backend/.env` (holds the keys): keep a copy in the password safe, not with the backups.
- The TLS certificate and server configuration: `<company's server backup>`.
- Devices' own memory (biometric machines keep their punches until pushed).
