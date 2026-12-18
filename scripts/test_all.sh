#!/bin/bash
# Every suite, with a result you can trust: exits non-zero on any failure, not-run test or skip that is not allowed.
#   scripts/test_all.sh                    unit, integration, then Playwright (desktop and mobile)
#   scripts/test_all.sh unit [pytest args]
#   scripts/test_all.sh integration [pytest args]     on the hrms-runs stack
#   scripts/test_all.sh e2e [specs]                   on the hrms-runs stack
# Full logs and result files: test-results/<date>/. Don't pipe this script (cmd | tail hides its exit code): read the logs.
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd -W 2>/dev/null || pwd)
PY="$ROOT/backend/.venv/Scripts/python.exe"; [[ -x $PY ]] || PY="$ROOT/backend/.venv/bin/python"; [[ -x $PY ]] || PY=python
OUT="$ROOT/test-results/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT"
RC=0
FILES=()

note() { # name, exit code
  echo "$1: exit $2 (log: $OUT/$1.log)"
  tail -3 "$OUT/$1.log"
  [[ $2 -eq 0 ]] || RC=1
}

py() { # name, marker, pytest args...
  local name=$1 marker=$2; shift 2
  (cd backend && PYTHONIOENCODING=utf-8 "$PY" -m pytest -m "$marker" -q -p no:cacheprovider -W ignore --color=no \
    --junitxml="$OUT/$name.xml" "$@") > "$OUT/$name.log" 2>&1
  note "$name" $?
  FILES+=("$OUT/$name.xml")
}

unit() { py unit unit "$@"; }

integration() {
  RUNS_WEBHOOK_ALLOW_PRIVATE=true bash scripts/e2e_stack.sh up > "$OUT/stack.log" 2>&1 || { note stack 1; return; }
  export FACE_STUB_URL=http://127.0.0.1:9051 HR_BACKEND_CONTAINER=hrms-runs-backend-1 HR_DB_CONTAINER=hrms-runs-db-1
  HR_API_URL=http://127.0.0.1:8051 py integration "not unit and not llm and not hr_only" "$@"
  HR_API_URL=http://127.0.0.1:8052 py hr_only "hr_only and not unit" "$@"
}

e2e() {
  local p
  bash scripts/e2e_stack.sh up > "$OUT/stack-e2e.log" 2>&1 || { note stack-e2e 1; return; }   # private webhooks refused again
  for p in desktop mobile; do
    E2E_REPORTER=line,json PLAYWRIGHT_JSON_OUTPUT_NAME="$OUT/e2e-$p.json" \
      bash scripts/e2e_stack.sh test "$@" --project=$p --pass-with-no-tests > "$OUT/e2e-$p.log" 2>&1
    note "e2e-$p" $?
    # specs given by name may have no test for one of the two projects
    if [[ $# -gt 0 ]] && grep -q 'No tests found' "$OUT/e2e-$p.log"; then continue; fi
    FILES+=("$OUT/e2e-$p.json")
  done
}

case "${1:-all}" in
  unit|integration|e2e) what=$1; shift; "$what" "$@" ;;
  all) unit; integration; e2e ;;
  *) sed -n '2,7p' "$0"; exit 2 ;;
esac

"$PY" scripts/test_gate.py "${FILES[@]}" | tee "$OUT/summary.txt"
[[ ${PIPESTATUS[0]} -eq 0 ]] || RC=1
echo "Result: $([[ $RC -eq 0 ]] && echo PASS || echo FAIL), logs in $OUT"
exit $RC
