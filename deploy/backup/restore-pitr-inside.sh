#!/usr/bin/env bash
# Point-in-time restore into this stack's database volume (roadmap 66 phase 6). Runs in the `restore-pitr` tool
# container (docker-compose.prod.yml, profile "tools") with the database STOPPED; start it through
# deploy/backup/restore-pitr.sh, which asks for confirmation, stops the app and the database, and starts them after.
#
#   restore-pitr-inside.sh "2026-12-25 10:20:00"      (UTC)
#
# 1. the current database files are kept, encrypted, as BACKUP_ROOT/before-pitr-YYYYmmdd-HHMMSS.tar.gz(.gpg);
# 2. the newest base backup made before the time is put in their place, with recovery settings: when the database
#    starts it replays the archived WAL up to the time and opens (a new timeline; the old WAL stays archived).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
LOG_TAG="pitr restore"
. "$here/lib.sh"

[ "${HRMS_RESTORE_CONFIRMED:-}" = "yes" ] || { echo "Run deploy/backup/restore-pitr.sh, not this script directly."; exit 2; }
target="${1:?usage: restore-pitr-inside.sh \"YYYY-MM-DD HH:MM:SS\" (UTC)}"
tgt=$(date -u -d "$target UTC" +%s) || { log "not a time: $target"; exit 2; }
target="$(date -u -d "@$tgt" '+%Y-%m-%d %H:%M:%S')"
PGDATA="${PGDATA:-/var/lib/postgresql/data}"
BASE_ROOT="${BACKUP_ROOT:-/backups}/base"
WAL="${WAL_DIR:-/backups/wal}"
[ -f "$PGDATA/PG_VERSION" ] || { log "no database files at $PGDATA"; exit 2; }
if [ -f "$PGDATA/postmaster.pid" ] && gosu postgres pg_ctl -D "$PGDATA" status > /dev/null 2>&1; then
  log "the database is running: stop it first (restore-pitr.sh does)"; exit 2
fi
base=""
for b in $(ls -1d "$BASE_ROOT"/base-* 2>/dev/null | sort -r); do
  made=$(date -u -d "$(sed -n 's/^created: //p' "$b/info.txt")" +%s 2>/dev/null || echo 0)
  if [ "$made" -gt 0 ] && [ "$made" -lt "$tgt" ]; then base="$b"; break; fi
done
[ -n "$base" ] || { log "no base backup made before $target UTC"; exit 2; }
if [ -f "$base/base.tar.gz.gpg" ] && [ -z "${BACKUP_KEY:-}" ]; then log "the base backup is encrypted: set BACKUP_KEY"; exit 2; fi
dec "$(part "$base" base.tar.gz)" | drain tar -tzf - > /dev/null || { log "the key does not open $(basename "$base")"; exit 2; }

t0=$(date +%s)
keep="${BACKUP_ROOT:-/backups}/before-pitr-$(date +%Y%m%d-%H%M%S).tar.gz"
log "keeping the current database files as $keep${BACKUP_KEY:+.gpg}"
if [ -n "${BACKUP_KEY:-}" ]; then
  tar -czf - -C "$PGDATA" . | enc "$keep.gpg"
else
  tar -czf "$keep" -C "$PGDATA" .
fi
log "putting $(basename "$base") in place, recovering to $target UTC"
find "$PGDATA" -mindepth 1 -delete
dec "$(part "$base" base.tar.gz)" | drain tar -xzf - -C "$PGDATA"
cat >> "$PGDATA/postgresql.auto.conf" <<CONF
restore_command = 'WAL_DIR=/wal bash /opt/hrms-backup/restore-wal.sh %f %p'
recovery_target_time = '$target+00'
recovery_target_action = 'promote'
CONF
touch "$PGDATA/recovery.signal"
rm -f "$PGDATA/postmaster.pid"
chown -R postgres:postgres "$PGDATA"
chmod 700 "$PGDATA"
log "ready in $(( $(date +%s) - t0 )) s: start the database; it replays the WAL to $target UTC, then opens"
