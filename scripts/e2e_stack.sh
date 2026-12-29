#!/bin/bash
# The automated suites' own stack (project hrms-runs), so test data never shows up on another stack.
#   scripts/e2e_stack.sh up                  start it (a fresh demo company the first time)
#   scripts/e2e_stack.sh baseline            copy SOURCE_DB's database in and keep it as the reset point
#   scripts/e2e_stack.sh reset               back to the kept copy (after a run, or before a full one)
#   scripts/e2e_stack.sh test <specs> [args] Playwright on this stack (desktop unless --project=... is given)
#   scripts/e2e_stack.sh stop | status
# Web http://127.0.0.1:5205  API :8051 (all roles) :8052 (HR only)  Postgres :5480  face stub :9051
# Env: E2E_TAG (images, e2e2), SOURCE_DB (baseline source, e.g. hrms-audit-db-1), E2E_CHROME (a browser of your own)
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)

P=hrms-runs
export E2E_TAG=${E2E_TAG:-e2e2} E2E_DB_PORT=5480 E2E_FACE_PORT=9051 E2E_API_PORT=8051 E2E_HR_API_PORT=8052 E2E_WEB_PORT=5205
DC=(docker compose -p "$P" -f docker-compose.e2e.yml -f docker-compose.runs.yml)
DB="$P-db-1"
SOURCE_DB=${SOURCE_DB:-}
TMPD=$(cd "${TMPDIR:-/tmp}" && (pwd -W 2>/dev/null || pwd))
SESSION="$TMPD/hrms-runs-session.json"
LOCK="$TMPD/hrms-runs.lock"

psql_db() { MSYS_NO_PATHCONV=1 docker exec "$DB" "$@"; }

wait_db() {
  for _ in $(seq 1 40); do psql_db pg_isready -q -U hr_user -d postgres && return 0; sleep 2; done
  echo "database not ready" >&2; return 1
}

wait_api() {
  for _ in $(seq 1 80); do
    curl -sf -o /dev/null "http://127.0.0.1:$E2E_API_PORT/api/health" && return 0
    sleep 3
  done
  echo "API not healthy on :$E2E_API_PORT (docker logs $P-backend-1)" >&2; return 1
}

up() {
  "${DC[@]}" up -d --no-build
  wait_api
}

reset() {
  psql_db test -s /baseline/db.dump || { echo "no kept copy yet: run '$0 baseline' first" >&2; return 1; }
  "${DC[@]}" stop backend backend-hr
  psql_db sh -c 'dropdb -U hr_user --if-exists --force hr_manager && createdb -U hr_user hr_manager'
  # the dump's own owner and grants don't exist here; everything belongs to hr_user
  psql_db pg_restore -U hr_user -d hr_manager --no-owner --no-acl /baseline/db.dump
  rm -f "$SESSION"
  # leave booked into next year needs that year's holiday list; the kept copy may be older
  psql_db psql -U hr_user -d hr_manager -qc "insert into holidays (date, name, location_id)
    select make_date(extract(year from now())::int + 1, 1, 26), 'Republic Day', null
    where not exists (select 1 from holidays where extract(year from date) = extract(year from now()) + 1)"
  # roadmap 57: messaging in test mode (nothing leaves the stack); only the system root changes it in the app
  psql_db psql -U hr_user -d hr_manager -qc "insert into app_settings (key, value, updated_at)
    values ('messaging', '{\"provider\": \"test\"}', now()) on conflict (key) do update
    set value = jsonb_set(coalesce(nullif(app_settings.value, '')::jsonb, '{}'::jsonb), '{provider}', '\"test\"')::text,
        updated_at = now()"
  up
  echo "reset to: $(psql_db cat /baseline/info.txt 2>/dev/null)"
}

baseline() {
  [ -n "$SOURCE_DB" ] || { echo "SOURCE_DB: the container whose database to copy (e.g. hrms-audit-db-1)" >&2; exit 2; }
  docker inspect "$SOURCE_DB" >/dev/null
  "${DC[@]}" up -d --no-build db
  wait_db
  MSYS_NO_PATHCONV=1 docker exec "$SOURCE_DB" pg_dump -U hr_user -d hr_manager -Fc \
    | MSYS_NO_PATHCONV=1 docker exec -i "$DB" sh -c 'cat > /baseline/db.dump.new'
  psql_db pg_restore -l /baseline/db.dump.new >/dev/null
  psql_db mv /baseline/db.dump.new /baseline/db.dump
  local rev
  rev=$(MSYS_NO_PATHCONV=1 docker exec "$SOURCE_DB" psql -U hr_user -d hr_manager -tAc "select version_num from alembic_version")
  psql_db sh -c "echo '$SOURCE_DB at $(date '+%Y-%m-%d %H:%M'), alembic $rev' > /baseline/info.txt"
  reset
}

run_tests() {
  until mkdir "$LOCK" 2>/dev/null; do
    # a run that was killed leaves its lock behind: take it over once its process is gone
    holder=$(cat "$LOCK/pid" 2>/dev/null)
    if [[ -n $holder ]] && ! kill -0 "$holder" 2>/dev/null; then rm -rf "$LOCK"; continue; fi
    echo "another run holds $LOCK; waiting"; sleep 10
  done
  echo $$ > "$LOCK/pid"
  trap 'rm -rf "$LOCK"' EXIT
  curl -sf -o /dev/null "http://127.0.0.1:$E2E_API_PORT/api/health" || up
  local project=(--project=desktop)
  for a in "$@"; do [[ $a == --project* ]] && project=(); done
  # no headless shell installed here: the newest Chromium Playwright has downloaded
  if [[ -z ${E2E_CHROME:-} && -n ${LOCALAPPDATA:-} ]]; then
    E2E_CHROME=$(ls -d "$(cygpath -u "$LOCALAPPDATA" 2>/dev/null || echo "$LOCALAPPDATA")"/ms-playwright/chromium-*/chrome-win64/chrome.exe 2>/dev/null | sort -V | tail -1 || true)
    [[ -n $E2E_CHROME ]] && export E2E_CHROME=$(cygpath -m "$E2E_CHROME" 2>/dev/null || echo "$E2E_CHROME")
  fi
  cd "$ROOT/frontend"
  E2E_DB_CONTAINER="$DB" E2E_SESSION_FILE="$SESSION" \
  E2E_BASE_URL="http://127.0.0.1:$E2E_WEB_PORT" E2E_API_URL="http://127.0.0.1:$E2E_API_PORT" \
  E2E_FACE_STUB_URL="http://127.0.0.1:$E2E_FACE_PORT" E2E_VIDEO=${E2E_VIDEO:-off} \
    ./node_modules/.bin/playwright test "$@" "${project[@]}" --reporter="${E2E_REPORTER:-line}"
}

case "${1:-}" in
  up) up ;;
  baseline) baseline ;;
  reset) reset ;;
  test) shift; run_tests "$@" ;;
  stop) "${DC[@]}" stop ;;
  status)
    "${DC[@]}" ps
    # read from the volume itself, so it works while the stack is stopped
    MSYS_NO_PATHCONV=1 docker run --rm -v "${P}_baseline:/baseline:ro" postgres:16 cat /baseline/info.txt 2>/dev/null \
      || echo "no kept copy yet" ;;
  *) sed -n '2,9p' "$0"; exit 1 ;;
esac
