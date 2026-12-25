#!/usr/bin/env bash
# The weekly base backup for point-in-time recovery (roadmap 66 phase 6). Runs in the `backup` container: from
# backup-loop.sh after the nightly backup when the last one is BASE_BACKUP_DAYS (7) old, or by hand:
#
#   ./deploy/hrms.sh exec backup bash /opt/hrms-backup/basebackup.sh [--if-due]
#
# Writes BACKUP_ROOT/base/base-YYYYmmdd-HHMMSS/:
#   base.tar.gz(.gpg)   pg_basebackup (tar, no WAL inside: the WAL archive has it), encrypted with BACKUP_KEY
#   info.txt            when, the first WAL file it needs (start_wal), the size
# Keeps the newest BASE_BACKUP_KEEP (2) and removes the WAL files older than the oldest kept one's start, so a
# restore can go to any time of about the last 14 days. The result goes to app_settings monitor.backup.base.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
LOG_TAG="base backup"
. "$here/lib.sh"

BASE_ROOT="${BACKUP_ROOT:-/backups}/base"
KEEP="${BASE_BACKUP_KEEP:-2}"
DAYS="${BASE_BACKUP_DAYS:-7}"
WAL="${WAL_DIR:-/backups/wal}"
: "${PGHOST:?}" "${PGUSER:?}" "${PGDATABASE:?}"
[[ "$KEEP" =~ ^[1-9][0-9]*$ ]] || { log "BASE_BACKUP_KEEP must be 1 or more"; exit 2; }
[[ "$DAYS" =~ ^[0-9]+$ ]] || { log "BASE_BACKUP_DAYS must be a number"; exit 2; }

if [ "${1:-}" = "--if-due" ]; then
  [ "$DAYS" -gt 0 ] || exit 0
  last=$(ls -1d "$BASE_ROOT"/base-* 2>/dev/null | sort | tail -1 || true)
  if [ -n "$last" ] && [ "$(find "$last" -maxdepth 0 -mmin -$(( DAYS * 1440 - 60 )) | wc -l)" -gt 0 ]; then
    exit 0
  fi
fi
if [ "$(psql -Atc "select current_setting('archive_mode')")" != "on" ]; then
  log "WAL archiving is off on the database (archive_mode): no base backup (RUNBOOK: Point-in-time recovery)"
  exit 0
fi

stamp=$(date +%Y%m%d-%H%M%S)
name="base-$stamp"
work="$BASE_ROOT/.partial-$name"
final="$BASE_ROOT/$name"
encrypted=false
[ -n "${BACKUP_KEY:-}" ] && encrypted=true
t0=$(date +%s)
failed() {
  local rc=$?
  [ $rc -eq 0 ] && return
  rm -rf "$work"
  log "FAILED (exit $rc)"
  status monitor.backup.base "$(printf '{"at":"%s","ok":false,"name":"%s","exit":%d}' "$(now_utc)" "$name" "$rc")"
}
trap failed EXIT

mkdir -p "$work"
start_wal=$(psql -Atc "select pg_walfile_name(pg_current_wal_lsn())")
log "pg_basebackup -> $final (from WAL $start_wal)"
if $encrypted; then
  pg_basebackup -D - -Ft -X none -z --checkpoint=fast | enc "$work/base.tar.gz.gpg"
  dec "$work/base.tar.gz.gpg" | drain tar -tzf - > /dev/null
  file="$work/base.tar.gz.gpg"
else
  log "WARNING: BACKUP_KEY is not set: this base backup is NOT encrypted"
  pg_basebackup -D - -Ft -X none -z --checkpoint=fast > "$work/base.tar.gz"
  tar -tzf "$work/base.tar.gz" > /dev/null
  file="$work/base.tar.gz"
fi
bytes=$(stat -c %s "$file")
{
  echo "created: $(date -u -Iseconds)"
  echo "start_wal: $start_wal"
  echo "encrypted: $encrypted"
  echo "size: $(numfmt --to=iec "$bytes")"
} > "$work/info.txt"
mv "$work" "$final"

ls -1d "$BASE_ROOT"/base-* | sort | head -n -"$KEEP" | while read -r old; do log "removed old base backup $old"; rm -rf "$old"; done
oldest=$(ls -1d "$BASE_ROOT"/base-* | sort | head -1)
keep_from=$(sed -n 's/^start_wal: //p' "$oldest/info.txt")
removed=0
if [[ "$keep_from" =~ ^[0-9A-F]{24}$ ]] && [ -d "$WAL" ]; then
  for f in "$WAL"/*; do
    [ -f "$f" ] || continue
    seg="$(basename "$f")"
    seg="${seg:0:24}"
    [[ "$seg" =~ ^[0-9A-F]{24}$ ]] || continue
    if [[ "$seg" < "$keep_from" ]]; then rm -f "$f"; removed=$(( removed + 1 )); fi
  done
fi
find "$BASE_ROOT" -mindepth 1 -maxdepth 1 -type d -name '.partial-*' -mmin +720 -exec rm -rf {} + || true
secs=$(( $(date +%s) - t0 ))
log "done in $secs s ($(numfmt --to=iec "$bytes")); removed $removed WAL files older than $keep_from"
status monitor.backup.base "$(printf '{"at":"%s","ok":true,"name":"%s","seconds":%d,"bytes":%d,"encrypted":%s,"start_wal":"%s","wal_removed":%d}' \
  "$(now_utc)" "$name" "$secs" "$bytes" "$encrypted" "$start_wal" "$removed")"
trap - EXIT
