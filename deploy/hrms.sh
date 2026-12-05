#!/usr/bin/env bash
# docker compose for the production stack, with its settings file and project name.
# Run from anywhere; everything after the script name goes to docker compose:
#
#   ./deploy/hrms.sh up -d --build          # install / update
#   ./deploy/hrms.sh ps                     # status (healthy?)
#   ./deploy/hrms.sh logs -f --tail 200 backend
#   ./deploy/hrms.sh exec backup bash /opt/hrms-backup/backup.sh     # a backup now
#
# HRMS_ENV_FILE (default backend/.env) and HRMS_PROJECT (default hrms-prod) override them,
# e.g. for a restore test on a second, disposable stack.
set -euo pipefail
cd "$(dirname "$0")/.."
export HRMS_ENV_FILE="${HRMS_ENV_FILE:-backend/.env}"
[ -f "$HRMS_ENV_FILE" ] || { echo "Missing $HRMS_ENV_FILE: copy backend/.env.production.example and fill it in (docs/RUNBOOK.md)."; exit 2; }
exec docker compose --env-file "$HRMS_ENV_FILE" -p "${HRMS_PROJECT:-hrms-prod}" -f docker-compose.prod.yml "$@"
