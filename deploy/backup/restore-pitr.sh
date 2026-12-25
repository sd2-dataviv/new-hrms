#!/usr/bin/env bash
# Point-in-time restore of the production stack (roadmap 66 phase 6): the database as it was at a time (UTC), from
# the newest base backup before it and the archived WAL. Documents are not changed (they are not in the WAL: use
# the nightly set's documents with restore.sh if they must go back too). Run on the server from the repository:
#
#   ./deploy/backup/restore-pitr.sh "2026-12-25 10:20:00"          # asks you to type RESTORE
#   ./deploy/backup/restore-pitr.sh "2026-12-25 10:20:00" --yes    # no question
#
# What happens: the app and the database stop; the current database files are kept (encrypted) in BACKUP_DIR as
# before-pitr-*.tar.gz.gpg; the base backup goes in their place (restore-pitr-inside.sh); the database starts,
# replays the WAL to the time and opens; the recovery settings are cleared; the app starts (migrations and the
# database logins at the backend's start). Time it: that is the RTO (docs/RUNBOOK.md, Recovery Targets).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
dc="$here/../hrms.sh"
target=""; yes=""
for arg in "$@"; do
  case "$arg" in
    --yes) yes=--yes ;;
    -*) echo "unknown option $arg"; exit 2 ;;
    *) target="$arg" ;;
  esac
done
[ -n "$target" ] || { echo "usage: $0 \"YYYY-MM-DD HH:MM:SS\" (UTC) [--yes]"; exit 2; }
date -u -d "$target UTC" > /dev/null || { echo "Not a time: $target"; exit 2; }

if [ "$yes" != "--yes" ]; then
  cat <<TXT

  ##################################################################################
  #  POINT-IN-TIME RESTORE to $target UTC
  #
  #  The database goes back to that time: everything entered after it is LOST (the
  #  current files are kept in BACKUP_DIR as before-pitr-*). The app is down meanwhile.
  ##################################################################################

TXT
  read -r -p "Type RESTORE to continue: " answer
  [ "$answer" = "RESTORE" ] || { echo "Cancelled."; exit 1; }
fi

t0=$(date +%s)
echo "[pitr] stopping the app and the database"
"$dc" stop frontend scheduler backend db >/dev/null 2>&1 || true
"$dc" --profile tools run --rm -T -e HRMS_RESTORE_CONFIRMED=yes restore-pitr "$target"
echo "[pitr] starting the database (it replays the WAL first)"
"$dc" up -d db
for _ in $(seq 1 1440); do
  state=$("$dc" exec -T db psql -U hr_user -d hr_manager -Atc "select pg_is_in_recovery()" 2>/dev/null || true)
  [ "$state" = "f" ] && break
  sleep 5
done
[ "$state" = "f" ] || { echo "[pitr] the database is still recovering after 2 hours: see ./deploy/hrms.sh logs db"; exit 1; }
"$dc" exec -T db psql -U hr_user -d hr_manager -qc "ALTER SYSTEM RESET restore_command" \
  -c "ALTER SYSTEM RESET recovery_target_time" -c "ALTER SYSTEM RESET recovery_target_action" \
  -c "select pg_reload_conf()" > /dev/null
echo "[pitr] starting the app"
"$dc" up -d
echo "[pitr] finished in $(( $(date +%s) - t0 )) s (the RTO of this restore). Check: ./deploy/hrms.sh ps, then sign in."
