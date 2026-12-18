#!/bin/bash
# The tester's own stack (project hrms-audit), always on the code in this folder.
#   scripts/tester_stack.sh status    is each running stack on the code in this folder?
#   scripts/tester_stack.sh update    build this code, back up the tester's database, start the stack
#   scripts/tester_stack.sh fresh     the same, with an empty demo company
#   scripts/tester_stack.sh suite-data   the same, with the company the browser specs are written for (hrms-runs' kept copy)
#   scripts/tester_stack.sh stop
# Web http://127.0.0.1:5215  API :8061 (all roles) :8062 (HR only)  Postgres :5490  face stub :9061
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1

P=hrms-audit
export E2E_TAG=tester E2E_WEB_PORT=5215 E2E_API_PORT=8061 E2E_HR_API_PORT=8062 E2E_DB_PORT=5490 E2E_FACE_PORT=9061
DC=(docker compose -p "$P" -f docker-compose.e2e.yml)
BACKUPS=${TESTER_BACKUPS:-$HOME/hrms-backups/tester}

# One value for the code that goes into the images (tests and docs are not in it)
fingerprint() {
  local files
  files=$(git ls-files -co --exclude-standard -- backend frontend | grep -vE '^(backend/tests/|frontend/e2e/)' \
    | LC_ALL=C sort -u | while IFS= read -r f; do if [[ -f $f ]]; then echo "$f"; fi; done)
  paste -d' ' <(git hash-object --stdin-paths <<< "$files") <(echo "$files") | git hash-object --stdin | cut -c1-12
}

label() { docker inspect -f '{{index .Config.Labels "hrms.source"}}' "$1" 2>/dev/null || true; }

status() {
  local want port name c state
  want=$(fingerprint)
  echo "code in this folder: $want  (commit $(git rev-parse --short HEAD)$([[ -n $(git status --porcelain -- backend frontend) ]] && echo ' + uncommitted changes'))"
  for name in "hrms-audit:5215 tester" "hrms-e2e2:5195 QA site" "hrms-runs:5205 automated suites"; do
    c=${name%%:*}; port=${name#*:}
    for part in backend-1 frontend-1; do
      state=$(docker inspect -f '{{.State.Status}}' "$c-$part" 2>/dev/null || echo missing)
      local has verdict; has=$(label "$c-$part")
      if [[ -z $has ]]; then verdict="UNKNOWN (image has no source label)"
      elif [[ $has == "$want" ]]; then verdict=CURRENT; else verdict="OLD ($has)"; fi
      echo "  $port, ${part%-1}: $state, $verdict"
    done
  done
}

build() {
  local f; f=$(fingerprint)
  docker build -q --label "hrms.source=$f" -t hr-backend:tester ./backend
  docker build -q --label "hrms.source=$f" --build-arg VITE_API_URL= -t hr-frontend:tester ./frontend
}

wait_api() {
  for _ in $(seq 1 80); do
    curl -sf "http://127.0.0.1:$E2E_API_PORT/api/health" > /dev/null && return 0
    sleep 3
  done
  echo "API not healthy on :$E2E_API_PORT (docker logs $P-backend-1)" >&2; return 1
}

update() { # keep | fresh | suite
  build
  "${DC[@]}" up -d --no-build db
  for _ in $(seq 1 40); do docker exec "$P-db-1" pg_isready -q -U hr_user -d hr_manager && break; sleep 2; done
  mkdir -p "$BACKUPS"
  local out; out="$BACKUPS/audit-$(date +%Y%m%d-%H%M%S).dump"
  docker exec "$P-db-1" pg_dump -U hr_user -d hr_manager -Fc > "$out"
  docker exec -i "$P-db-1" pg_restore -l < "$out" > /dev/null
  echo "backup: $out"
  if [[ $1 != keep ]]; then
    "${DC[@]}" stop backend backend-hr
    docker exec "$P-db-1" sh -c 'dropdb -U hr_user --if-exists --force hr_manager && createdb -U hr_user hr_manager'
  fi
  if [[ $1 == suite ]]; then
    docker run --rm -v hrms-runs_baseline:/baseline:ro postgres:16 cat /baseline/db.dump \
      | docker exec -i "$P-db-1" pg_restore -U hr_user -d hr_manager --no-owner --no-acl
    # leave booked into next year needs that year's holiday list
    docker exec "$P-db-1" psql -U hr_user -d hr_manager -qc "insert into holidays (date, name, location_id)
      select make_date(extract(year from now())::int + 1, 1, 26), 'Republic Day', null
      where not exists (select 1 from holidays where extract(year from date) = extract(year from now()) + 1)"
  fi
  "${DC[@]}" up -d --no-build
  wait_api
  status
  echo "open http://127.0.0.1:$E2E_WEB_PORT"
}

case "${1:-status}" in
  status) status ;;
  update) update keep ;;
  fresh) update fresh ;;
  suite-data) update suite ;;
  stop) "${DC[@]}" stop ;;
  *) sed -n '2,9p' "$0"; exit 2 ;;
esac
