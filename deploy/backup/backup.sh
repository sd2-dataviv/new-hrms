#!/usr/bin/env bash
# One HRMS backup (Stage 4; roadmap 31: encrypted, watched, restore-checked). Runs inside the `backup`
# container (postgres:16 image) of docker-compose.prod.yml: nightly from backup-loop.sh, or by hand:
#
#   ./deploy/hrms.sh exec backup bash /opt/hrms-backup/backup.sh
#
# Writes BACKUP_ROOT/hrms-YYYYmmdd-HHMMSS/ (BACKUP_ROOT = /backups = the host's BACKUP_DIR):
#   db.dump.gpg              pg_dump custom format, encrypted with BACKUP_KEY (gpg AES-256)
#   documents.tar.gz.gpg     the stored_documents and employee_documents volumes, encrypted
#   SHA256SUMS               checksums of both (checkable without the key), checked before a restore
#   info.txt                 when, database size, row count of a few tables, alembic version
# Without BACKUP_KEY the two files are written plain (db.dump, documents.tar.gz) and the HRMS warns.
# The set is built in a hidden .partial folder and renamed only when complete, so a half-written
# backup never looks like a good one. Sets older than BACKUP_KEEP_DAYS (default 30) are deleted.
# BACKUP_COPY_CMD (optional) then runs with BACKUP_SET=<the new folder>, e.g. to copy it off the
# server; its failure is reported as a failed backup.
# Every run's result goes to the database (app_settings monitor.backup.*): the HRMS shows it on
# System health and alerts HR / IT when a backup fails or is missing. Every RESTORE_CHECK_DAYS
# (default 30) the new set is also restored into a scratch database and checked (restore-check.sh).
# /backups/last-success holds the time of the last good backup.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
. "$here/lib.sh"

BACKUP_ROOT="${BACKUP_ROOT:-/backups}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-30}"
DOCS_ROOT="${DOCS_ROOT:-/data}"
CHECK_DAYS="${RESTORE_CHECK_DAYS:-30}"
: "${PGHOST:?}" "${PGUSER:?}" "${PGDATABASE:?}"

stamp=$(date +%Y%m%d-%H%M%S)
name="hrms-$stamp"
work="$BACKUP_ROOT/.partial-$name"
final="$BACKUP_ROOT/$name"
encrypted=false
[ -n "${BACKUP_KEY:-}" ] && encrypted=true
step=start
t0=$(date +%s)

failed() {
  local rc=$?
  [ $rc -eq 0 ] && return
  rm -rf "$work"
  log "FAILED at '$step' (exit $rc)"
  status monitor.backup.run "$(printf '{"at":"%s","ok":false,"set":"%s","step":"%s","exit":%d,"encrypted":%s}' \
    "$(now_utc)" "$name" "$step" "$rc" "$encrypted")"
}
trap failed EXIT

[[ "$KEEP_DAYS" =~ ^[0-9]+$ ]] || { step=settings; log "BACKUP_KEEP_DAYS must be a number"; exit 2; }
[[ "$CHECK_DAYS" =~ ^[0-9]+$ ]] || { step=settings; log "RESTORE_CHECK_DAYS must be a number"; exit 2; }
if $encrypted && [[ "$BACKUP_KEY" == "<"* ]]; then step=settings; log "BACKUP_KEY is still the example text: generate one (openssl rand -base64 33)"; exit 2; fi
if $encrypted && [ "${#BACKUP_KEY}" -lt 16 ]; then step=settings; log "BACKUP_KEY is too short (16 characters at least)"; exit 2; fi
$encrypted || log "WARNING: BACKUP_KEY is not set: this backup is NOT encrypted"
mkdir -p "$work"
ext=""; $encrypted && ext=".gpg"

step=database
log "database $PGDATABASE on $PGHOST -> $final"
if $encrypted; then
  pg_dump -Fc --no-owner --no-privileges | enc "$work/db.dump.gpg"
  dec "$work/db.dump.gpg" | drain pg_restore --list > /dev/null       # the key opens it and the dump is readable
else
  pg_dump -Fc --no-owner --no-privileges -f "$work/db.dump"
  pg_restore --list "$work/db.dump" > /dev/null
fi

step=documents
log "documents"
if $encrypted; then
  tar -czf - -C "$DOCS_ROOT" stored_documents employee_documents | enc "$work/documents.tar.gz.gpg"
else
  tar -czf "$work/documents.tar.gz" -C "$DOCS_ROOT" stored_documents employee_documents
fi

step=checksums
(cd "$work" && sha256sum "db.dump$ext" "documents.tar.gz$ext" > SHA256SUMS)

step=info
docs=$(find "$DOCS_ROOT/stored_documents" "$DOCS_ROOT/employee_documents" -type f | wc -l)
db_bytes=$(stat -c %s "$work/db.dump$ext")
docs_bytes=$(stat -c %s "$work/documents.tar.gz$ext")
{
  echo "created:        $(date -Iseconds)"
  echo "database:       $PGDATABASE ($(psql -Atc "select pg_size_pretty(pg_database_size(current_database()))"))"
  echo "alembic:        $(psql -Atc "select version_num from alembic_version" 2>/dev/null || echo '?')"
  echo "tables:         $(psql -Atc "select count(*) from pg_tables where schemaname = 'public'")"
  for t in employees attendance_logs attendance_punches leave_requests payroll_records audit_logs; do
    echo "rows $t: $(psql -Atc "select count(*) from $t" 2>/dev/null || echo '-')"
  done
  echo "documents:      $docs files"
  echo "encrypted:      $($encrypted && echo 'yes (gpg AES-256, BACKUP_KEY)' || echo 'NO (set BACKUP_KEY)')"
  echo "db.dump:        $(numfmt --to=iec "$db_bytes")"
  echo "documents.tgz:  $(numfmt --to=iec "$docs_bytes")"
} > "$work/info.txt"

mv "$work" "$final"
log "done in $(( $(date +%s) - t0 )) s: $(du -sh "$final" | cut -f1)"

step=cleanup
if [ "$KEEP_DAYS" -gt 0 ]; then
  find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -name 'hrms-*' -mtime +"$KEEP_DAYS" -print -exec rm -rf {} + \
    | sed 's/^/[backup] removed old set: /'
fi
find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -name '.partial-*' -mmin +720 -exec rm -rf {} + || true

copied=false
if [ -n "${BACKUP_COPY_CMD:-}" ]; then
  step=copy
  log "copying off the server (BACKUP_COPY_CMD)"
  BACKUP_SET="$final" BACKUP_NAME="$name" bash -c "$BACKUP_COPY_CMD"
  copied=true
fi

date -Iseconds > "$BACKUP_ROOT/last-success"
secs=$(( $(date +%s) - t0 ))
at=$(now_utc)
status monitor.backup.run "$(printf '{"at":"%s","ok":true,"set":"%s","step":"done","seconds":%d,"encrypted":%s,"copied":%s}' \
  "$at" "$name" "$secs" "$encrypted" "$copied")"
status monitor.backup.last_ok "$(printf '{"at":"%s","set":"%s","db_bytes":%d,"docs_bytes":%d,"documents":%d,"encrypted":%s,"keep_days":%d,"copied":%s}' \
  "$at" "$name" "$db_bytes" "$docs_bytes" "$docs" "$encrypted" "$KEEP_DAYS" "$copied")"
trap - EXIT

# the restore check, every CHECK_DAYS days (0 = never); its result is recorded on its own
if [ "$CHECK_DAYS" -gt 0 ]; then
  last=$(cat "$BACKUP_ROOT/.last-restore-check" 2>/dev/null || echo 0)
  [[ "$last" =~ ^[0-9]+$ ]] || last=0
  if [ $(( $(date +%s) - last )) -ge $(( CHECK_DAYS * 86400 - 3600 )) ]; then
    bash "$here/restore-check.sh" "$final" || log "the restore check FAILED (see above); the backup itself is kept"
  fi
fi
