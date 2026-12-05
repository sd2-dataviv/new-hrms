#!/usr/bin/env bash
# Restore an HRMS backup set (database + documents) into the production stack. Run on the
# server from the repository folder:
#
#   ./deploy/backup/restore.sh hrms-20261117-013000          # asks you to type RESTORE
#   ./deploy/backup/restore.sh hrms-20261117-013000 --yes    # no question (scripts, restore tests)
#   ./deploy/backup/restore.sh hrms-20261117-013000 --no-start   # leave the app stopped afterwards
#                                                               # (to look first; then ./deploy/hrms.sh up -d)
#
# The set is a folder name under BACKUP_DIR (as listed by: ls "$BACKUP_DIR"). What happens:
#   1. the app (backend, scheduler, frontend) stops; the database starts if it is not running
#   2. the database is DROPPED and recreated from the backup; the document volumes are emptied
#      and refilled from it (restore-inside.sh, in the `restore` tool container)
#   3. the app starts again; the backend's start runs `alembic upgrade head`, which brings an
#      older backup up to this version's schema. A backup made by a NEWER version needs that
#      version's images (see Rollback in docs/RUNBOOK.md).
# Works the same on a fresh, empty stack (a new server, a restore test).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
dc="$here/../hrms.sh"

set_name=""; yes=""; start=yes
for arg in "$@"; do
  case "$arg" in
    --yes) yes=--yes ;;
    --no-start) start=no ;;
    -*) echo "unknown option $arg"; exit 2 ;;
    *) set_name="$arg" ;;
  esac
done
if [ -z "$set_name" ]; then
  echo "usage: $0 <backup set, e.g. hrms-20261117-013000> [--yes] [--no-start]"; exit 2
fi
set_name="$(basename "$set_name")"
[[ "$set_name" =~ ^hrms-[0-9]{8}-[0-9]{6}$ ]] || { echo "Not a backup set name: $set_name"; exit 2; }

if [ "$yes" != "--yes" ]; then
  cat <<EOF

  ##################################################################################
  #  RESTORE $set_name
  #
  #  This REPLACES ALL HRMS DATA on this server (project ${HRMS_PROJECT:-hrms-prod}):
  #  every employee, attendance, leave, payroll record and document is overwritten
  #  with the backup's. Anything entered after the backup was taken is LOST.
  #  The app is down while it runs.
  ##################################################################################

EOF
  read -r -p "Type RESTORE to continue: " answer
  [ "$answer" = "RESTORE" ] || { echo "Cancelled."; exit 1; }
fi

t0=$(date +%s)
echo "[restore] stopping the app"
"$dc" stop frontend scheduler backend >/dev/null 2>&1 || true
"$dc" up -d --wait db

echo "[restore] restoring $set_name"
"$dc" --profile tools run --rm -T -e HRMS_RESTORE_CONFIRMED=yes restore "/backups/$set_name"

if [ "$start" = no ]; then
  echo "[restore] finished in $(( $(date +%s) - t0 )) s; the app is stopped (--no-start). Start it: ./deploy/hrms.sh up -d"
  exit 0
fi
echo "[restore] starting the app (migrations run at the backend's start)"
"$dc" up -d
echo "[restore] finished in $(( $(date +%s) - t0 )) s. Check: ./deploy/hrms.sh ps (backend healthy), then sign in."
