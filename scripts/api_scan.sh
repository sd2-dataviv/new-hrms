#!/bin/bash
# 35 B6: an authenticated ZAP API scan of the automated test stack (5205) only, through the web port (nginx).
#   employee pass: every operation, active scan (a worker trying what they shouldn't)
#   HR pass:       GET operations only (reads with full rights; no deletes on the test data)
# Usage: DB_BACKUP=<file outside the repo> scripts/api_scan.sh <out_dir>
# Env: STACK_PREFIX (hrms-runs), WEB_PORT (5205), API_PORT (8051), SCAN_MINS (40)
# Tokens are minted inside the backend container for 3 hours and passed to ZAP as environment only;
# the reports are checked for them afterwards.
set -euo pipefail
OUT="${1:?out dir}"
BK="${DB_BACKUP:?DB_BACKUP: a file outside the repo for the test database backup}"
P="${STACK_PREFIX:-hrms-runs}"
WEB_PORT="${WEB_PORT:-5205}"
MINS="${SCAN_MINS:-40}"
ZAP_IMG=ghcr.io/zaproxy/zaproxy:stable
[ "$WEB_PORT" = "5205" ] || { echo "only the automated test stack 5205 may be scanned" >&2; exit 2; }
mkdir -p "$OUT"
OUT_ABS="$(cd "$OUT" && pwd -W 2>/dev/null || pwd)"
export MSYS_NO_PATHCONV=1

echo "== backup of the test database"
docker exec "$P-db-1" pg_dump -U hr_user -d hr_manager -Fc > "$BK"

echo "== OpenAPI specs"
curl -sf "http://127.0.0.1:$WEB_PORT/api/openapi.json" -o "$OUT/openapi.json" 2>/dev/null \
  || curl -sf "http://127.0.0.1:${API_PORT:-8051}/openapi.json" -o "$OUT/openapi.json"
python - "$OUT" "$WEB_PORT" <<'PY'
import json, sys, os
out, port = sys.argv[1], sys.argv[2]
spec = json.load(open(os.path.join(out, "openapi.json"), encoding="utf-8"))
spec["servers"] = [{"url": f"http://host.docker.internal:{port}"}]
json.dump(spec, open(os.path.join(out, "spec-all.json"), "w"), indent=1)
spec["paths"] = {p: {m: v for m, v in ops.items() if m in ("get", "parameters")}
                 for p, ops in spec["paths"].items() if "get" in ops}
json.dump(spec, open(os.path.join(out, "spec-get.json"), "w"), indent=1)
print("operations:", sum(len(o) for o in json.load(open(os.path.join(out, "spec-all.json")))["paths"].values()),
      "GET:", len(spec["paths"]))
PY

token_for() {   # $1 = email; a 3-hour token, never printed
  docker exec -i "$P-backend-1" python - "$1" <<'PY'
import sys
from datetime import timedelta
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.employee import Employee
db = SessionLocal()
e = db.query(Employee).filter(Employee.email == sys.argv[1]).one()
print(create_access_token({"sub": str(e.id)}, timedelta(hours=3)))
PY
}

run_pass() {    # $1 = name, $2 = spec, $3 = email
  local tok; tok="$(token_for "$3")"
  echo "== ZAP API scan: $1 (as $3, up to $MINS min)"
  ZAP_AUTH_HEADER_VALUE="Bearer $tok" docker run --rm --name "hrms-zap-api-$1" \
    -e ZAP_AUTH_HEADER=Authorization -e ZAP_AUTH_HEADER_VALUE -e ZAP_AUTH_HEADER_SITE="host.docker.internal" \
    -v "$OUT_ABS:/zap/wrk:rw" "$ZAP_IMG" zap-api-scan.py -t "/zap/wrk/$2" -f openapi -I \
    -r "zap-api-$1.html" -w "zap-api-$1.md" -J "zap-api-$1.json" \
    -z "-config scanner.maxScanDurationInMins=$MINS -config scanner.maxRuleDurationInMins=5" || true
  for f in "$OUT"/zap-api-"$1".*; do
    if grep -qF "$tok" "$f"; then sed -i "s#$tok#<token removed>#g" "$f"; echo "token removed from $f"; fi
  done
}

run_pass employee spec-all.json "${EMPLOYEE_EMAIL:-alice@company.com}"
run_pass hr spec-get.json "${HR_EMAIL:-admin@company.com}"
rm -f "$OUT/openapi.json"
echo "== done: $OUT (the database backup is $BK)"
