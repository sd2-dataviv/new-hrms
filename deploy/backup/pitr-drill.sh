#!/usr/bin/env bash
# Restore drill for point-in-time recovery (roadmap 66 phase 6), without touching the live database. Runs in the
# `backup` container: from backup-loop.sh every PITR_DRILL_DAYS (30) days, or by hand:
#
#   ./deploy/hrms.sh exec backup bash /opt/hrms-backup/pitr-drill.sh                       # to 10 minutes ago
#   ./deploy/hrms.sh exec backup bash /opt/hrms-backup/pitr-drill.sh "2026-12-25 10:20:00"  # a time, UTC
#
# 1. a small write and a WAL switch on the live database, so the archive reaches past the time;
# 2. the newest base backup made before the time, and the archived WAL, restored into a scratch server inside this
#    container (port 5499, socket only), recovered to the time and promoted;
# 3. checked: the audit rows up to a minute before the time equal the live database's; the employees are there;
# 4. timed (the RTO) and removed. The result goes to app_settings monitor.backup.pitr_drill (System health,
#    Security Controls) and a line to paste into the drill table of docs/RUNBOOK.md is printed.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
LOG_TAG="pitr drill"
. "$here/lib.sh"

BASE_ROOT="${BACKUP_ROOT:-/backups}/base"
WAL="${WAL_DIR:-/backups/wal}"
DAYS="${PITR_DRILL_DAYS:-30}"
scratch="${PITR_SCRATCH:-/tmp/hrms-pitr-drill}"
port=5499
: "${PGHOST:?}" "${PGUSER:?}" "${PGDATABASE:?}"

if [ "${1:-}" = "--if-due" ]; then
  [ "$DAYS" -gt 0 ] || exit 0
  last=$(cat "${BACKUP_ROOT:-/backups}/.last-pitr-drill" 2>/dev/null || echo 0)
  [[ "$last" =~ ^[0-9]+$ ]] || last=0
  [ $(( $(date +%s) - last )) -ge $(( DAYS * 86400 - 3600 )) ] || exit 0
  shift
fi
target="${1:-$(date -u -d '10 minutes ago' '+%Y-%m-%d %H:%M:%S')}"
tgt=$(date -u -d "$target UTC" +%s) || { log "not a time: $target (YYYY-MM-DD HH:MM:SS, UTC)"; exit 2; }
target="$(date -u -d "@$tgt" '+%Y-%m-%d %H:%M:%S')"
t0=$(date +%s)
base="" reason="" restored="null" live="null" employees="null"

record() {
  local ok=$1 secs=$(( $(date +%s) - t0 ))
  status monitor.backup.pitr_drill "$(printf '{"at":"%s","ok":%s,"target":"%s UTC","base":"%s","seconds":%d,"minutes":%d,"audit_rows":%s,"live_rows":%s,"employees":%s,"error":"%s"}' \
    "$(now_utc)" "$ok" "$target" "$(basename "${base:-none}")" "$secs" $(( (secs + 59) / 60 )) "$restored" "$live" "$employees" "$reason")"
}
stop_scratch() {
  if [ -f "$scratch/postmaster.pid" ]; then gosu postgres pg_ctl -D "$scratch" -m immediate stop > /dev/null 2>&1 || true; fi
  rm -rf "$scratch"
}
fail() {
  reason="$1"
  log "FAILED: $reason"
  [ -f "$scratch/drill.log" ] && tail -5 "$scratch/drill.log" | sed 's/^/[pitr drill] postgres: /'
  record false
  stop_scratch
  exit 1
}

for b in $(ls -1d "$BASE_ROOT"/base-* 2>/dev/null | sort -r); do
  made=$(date -u -d "$(sed -n 's/^created: //p' "$b/info.txt")" +%s 2>/dev/null || echo 0)
  if [ "$made" -gt 0 ] && [ "$made" -lt "$tgt" ]; then base="$b"; break; fi
done
[ -n "$base" ] || fail "no base backup made before $target UTC (basebackup.sh)"
log "restoring $(basename "$base") + WAL to $target UTC"

status monitor.backup.pitr_drill_started "$(printf '{"at":"%s"}' "$(now_utc)")"
switched=$(psql -Atc "select pg_walfile_name(pg_switch_wal())")
for _ in $(seq 1 60); do
  [ "$(psql -Atc "select coalesce(last_archived_wal, '') >= '$switched' from pg_stat_archiver")" = "t" ] && break
  sleep 2
done
live=$(psql -Atc "select count(*) from audit_logs where \"timestamp\" <= timestamp '$target' - interval '1 minute'")

stop_scratch
mkdir -p "$scratch"
dec "$(part "$base" base.tar.gz)" | drain tar -xzf - -C "$scratch" || fail "the base backup could not be read (BACKUP_KEY?)"
cat >> "$scratch/postgresql.auto.conf" <<CONF
restore_command = 'WAL_DIR=$WAL bash $here/restore-wal.sh %f %p'
recovery_target_time = '$target+00'
recovery_target_action = 'promote'
CONF
touch "$scratch/recovery.signal"
rm -f "$scratch/postmaster.pid"
chown -R postgres:postgres "$scratch"
chmod 700 "$scratch"
gosu postgres env BACKUP_KEY="${BACKUP_KEY:-}" pg_ctl -D "$scratch" -l "$scratch/drill.log" -W \
  -o "-p $port -k /tmp -c listen_addresses='' -c archive_mode=off -c hot_standby=off -c max_connections=300 -c hba_file=$scratch/pg_hba.conf" \
  start > /dev/null || fail "the scratch server did not start"
q() { psql -h /tmp -p "$port" -d "$PGDATABASE" -Atc "$1"; }
# no connections until the WAL is replayed to the time and the server opens (hot standby off)
deadline=$(( $(date +%s) + 7200 ))
until q 'select 1' > /dev/null 2>&1; do
  sleep 2
  [ -f "$scratch/postmaster.pid" ] || fail "the scratch server stopped during recovery (the time may be past the archive's end)"
  [ "$(date +%s)" -lt "$deadline" ] || fail "recovery took more than 2 hours"
done
[ "$(q 'select pg_is_in_recovery()')" = "f" ] || fail "still in recovery"
restored=$(q "select count(*) from audit_logs where \"timestamp\" <= timestamp '$target' - interval '1 minute'")
employees=$(q "select count(*) from employees")
gosu postgres pg_ctl -D "$scratch" -m fast stop > /dev/null 2>&1 || true
[ "$restored" = "$live" ] || fail "audit rows up to the time: $restored restored, $live in the live database"
[ "$employees" -gt 0 ] || fail "no employees in the restored database"
secs=$(( $(date +%s) - t0 ))
record true
rm -rf "$scratch"
date +%s > "${BACKUP_ROOT:-/backups}/.last-pitr-drill"
log "OK in $secs s: $restored audit rows, $employees employees, to $target UTC from $(basename "$base")"
echo "RUNBOOK drill row: | $(date -u '+%Y-%m-%d') | ${HRMS_STACK_NAME:-this stack} | $target UTC | $(( (secs + 59) / 60 )) min | OK ($restored audit rows match) |"
