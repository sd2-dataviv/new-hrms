#!/usr/bin/env bash
# Restore one backup set into this stack's database and document volumes. Runs inside the
# `restore` tool container (docker-compose.prod.yml, profile "tools"); start it through
# deploy/backup/restore.sh, which asks for confirmation and stops the app first.
#
#   restore-inside.sh /backups/hrms-YYYYmmdd-HHMMSS
#
# 1. checks SHA256SUMS; 2. drops and recreates the database, pg_restore; 3. replaces the
# contents of stored_documents and employee_documents with the backup's.
# An encrypted set (db.dump.gpg, roadmap 31) needs BACKUP_KEY, the key it was made with.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
LOG_TAG=restore
. "$here/lib.sh"

set_dir="${1:?usage: restore-inside.sh /backups/hrms-YYYYmmdd-HHMMSS}"
[ "${HRMS_RESTORE_CONFIRMED:-}" = "yes" ] || { echo "Run deploy/backup/restore.sh, not this script directly."; exit 2; }
[ -d "$set_dir" ] || { echo "No backup set at $set_dir"; exit 2; }
t0=$(date +%s)

log "checking checksums"
(cd "$set_dir" && sha256sum -c SHA256SUMS)
if [ -f "$set_dir/db.dump.gpg" ] && [ -z "${BACKUP_KEY:-}" ]; then
  log "this backup is encrypted: set BACKUP_KEY (the key it was made with) in the .env"; exit 2
fi
dec "$(part "$set_dir" db.dump)" | drain pg_restore --list > /dev/null || { log "the key does not open this backup"; exit 2; }

log "waiting for the database"
for _ in $(seq 1 60); do pg_isready -q && break; sleep 2; done
pg_isready

db="$PGDATABASE"
log "recreating database $db"
psql -v ON_ERROR_STOP=1 -d postgres -c "DROP DATABASE IF EXISTS \"$db\" WITH (FORCE)"
psql -v ON_ERROR_STOP=1 -d postgres -c "CREATE DATABASE \"$db\" OWNER \"$PGUSER\""

log "pg_restore"
dec "$(part "$set_dir" db.dump)" | drain pg_restore --exit-on-error --no-owner --no-privileges --role="$PGUSER" -d "$db"

log "documents"
for d in stored_documents employee_documents; do
  find "/data/$d" -mindepth 1 -delete
done
dec "$(part "$set_dir" documents.tar.gz)" | drain tar -xzf - -C /data

log "done in $(( $(date +%s) - t0 )) s"
echo "alembic version: $(psql -Atc 'select version_num from alembic_version' 2>/dev/null || echo '?')"
echo "employees: $(psql -Atc 'select count(*) from employees'), documents: $(find /data/stored_documents /data/employee_documents -type f | wc -l) files"
