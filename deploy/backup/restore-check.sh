#!/usr/bin/env bash
# Roadmap 31: prove a backup set can be restored, without touching the live data. Runs in the `backup`
# container after a backup every RESTORE_CHECK_DAYS days, or by hand:
#
#   ./deploy/hrms.sh exec backup bash /opt/hrms-backup/restore-check.sh /backups/hrms-YYYYmmdd-HHMMSS
#
# 1. the checksums; 2. the dump decrypted (BACKUP_KEY) and restored into a scratch database
#    (hrms_restore_check), which is dropped afterwards; 3. the same number of tables, the same
#    migration and the same number of employees as when the backup was made (info.txt);
# 4. the documents archive decrypted and listed: the same number of files.
# The result goes to app_settings monitor.backup.restore_check (System health; an alert when it fails).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
LOG_TAG="restore check"
. "$here/lib.sh"

set_dir="${1:?usage: restore-check.sh /backups/hrms-YYYYmmdd-HHMMSS}"
BACKUP_ROOT="${BACKUP_ROOT:-/backups}"
scratch=hrms_restore_check
name="$(basename "$set_dir")"
t0=$(date +%s)
reason=""

record() {
  local ok=$1
  status monitor.backup.restore_check "$(printf '{"at":"%s","ok":%s,"set":"%s","seconds":%d,"tables":%s,"rows":%s,"documents":%s,"error":"%s"}' \
    "$(now_utc)" "$ok" "$name" "$(( $(date +%s) - t0 ))" "${tables:-null}" "${rows:-null}" "${files:-null}" "$reason")"
}
fail() {
  reason="$1"
  log "FAILED: $reason"
  psql -q -d postgres -c "drop database if exists $scratch with (force)" >/dev/null 2>&1 || true
  record false
  exit 1
}

[ -d "$set_dir" ] || fail "no backup set $name"
info() { sed -n "s/^$1:[[:space:]]*//p" "$set_dir/info.txt" | head -1; }

log "checking $name"
(cd "$set_dir" && sha256sum -c --quiet SHA256SUMS) || fail "checksums do not match"

psql -q -v ON_ERROR_STOP=1 -d postgres -c "drop database if exists $scratch with (force)" >/dev/null
psql -q -v ON_ERROR_STOP=1 -d postgres -c "create database $scratch" >/dev/null
log "restoring into the scratch database $scratch"
dec "$(part "$set_dir" db.dump)" | drain pg_restore --exit-on-error --no-owner --no-privileges -d "$scratch" \
  || fail "the database did not restore"

q() { psql -Atq -d "$scratch" -c "$1"; }
tables=$(q "select count(*) from pg_tables where schemaname = 'public'")
rows=$(q "select coalesce(sum((xpath('/row/c/text()', query_to_xml(format('select count(*) as c from %I.%I', schemaname, tablename), false, true, '')))[1]::text::bigint), 0) from pg_tables where schemaname = 'public'")
alembic=$(q "select version_num from alembic_version" 2>/dev/null || echo '?')
employees=$(q "select count(*) from employees" 2>/dev/null || echo '-')
psql -q -d postgres -c "drop database if exists $scratch with (force)" >/dev/null

want_tables=$(info tables); want_alembic=$(info alembic); want_emp=$(info "rows employees")
[ -z "$want_tables" ] || [ "$tables" = "$want_tables" ] || fail "tables: $tables restored, $want_tables backed up"
[ "$alembic" = "$want_alembic" ] || fail "migration: $alembic restored, $want_alembic backed up"
[ "$employees" = "$want_emp" ] || fail "employees: $employees restored, $want_emp backed up"

log "listing the documents"
files=$(dec "$(part "$set_dir" documents.tar.gz)" | drain tar -tzf - | grep -vc '/$' || true)
want_files=$(info documents | grep -o '^[0-9]*')
[ "$files" = "$want_files" ] || fail "documents: $files in the archive, $want_files backed up"

date +%s > "$BACKUP_ROOT/.last-restore-check"
record true
log "passed in $(( $(date +%s) - t0 )) s: $tables tables, $rows rows, $employees employees, $files documents ($alembic)"
