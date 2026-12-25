# 0005. Point-in-time recovery with PostgreSQL's WAL archive and our own scripts

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** HRMS owner (RPO 15 min / RTO 4 h, §66 phase 6 decision 4)

## Context
The nightly `pg_dump` (roadmap 31) loses up to a day of work. The client asked for RPO 15 minutes and RTO 4 hours.
The stacks run the plain `postgres:16` image on one host (a Windows PC for 5185), with an encrypted backup folder
(`BACKUP_KEY`, gpg) and a backup container that already writes its results to the database.

## Options considered
1. **pgBackRest or WAL-G** — mature, but a custom database image, its own configuration, repository format and
   encryption keys next to the ones the backups already use.
2. **PostgreSQL's own archiving + scripts** — `archive_command` copies each WAL file (gzip + gpg with `BACKUP_KEY`)
   into `BACKUP_DIR/wal`; `pg_basebackup` weekly from the backup container; a drill and a restore script.

## Decision
Option 2: `deploy/backup/archive-wal.sh`, `restore-wal.sh`, `basebackup.sh`, `pitr-drill.sh`, `restore-pitr.sh`
(+ `restore-pitr-inside.sh`), `archive_timeout=300`, replication allowed with a password (`deploy/db/pg_hba.conf`).

## Consequences
- Positive: no new image or tool; one key and one folder for every backup; System health reads the archive's state
  from `pg_stat_archiver` (nothing written for it).
- Negative / trade-offs accepted: no parallel restore or incremental base backups; WAL retention is by the oldest
  kept base backup only; every forced WAL switch writes a 16 MB file (compressed small when quiet).
- Follow-up actions: move to pgBackRest if the database grows past what a weekly full base backup handles in the RTO.

## References
- `docs/RUNBOOK.md` §8a, §9a, §9b; `docs/plans/2026-12-25-p6-platform-hardening.md`
