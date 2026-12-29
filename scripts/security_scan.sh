#!/usr/bin/env bash
# Product security scans for each release (roadmap 35 B6). Writes reports, never fixes anything.
# Usage: scripts/security_scan.sh [out_dir]   (Git Bash on Windows or Linux/macOS bash)
# Env: BACKEND_IMAGE, FRONTEND_IMAGE, ZAP_TARGET, SECSCAN_VENV, SKIP (space list: pip bandit npm trivy gitleaks syft zap)
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/docs/compliance/scans/$(date +%Y-%m-%d)}"
BACKEND_IMAGE="${BACKEND_IMAGE:-hr-backend:e2e2}"
FRONTEND_IMAGE="${FRONTEND_IMAGE:-hr-frontend:e2e2}"
ZAP_TARGET="${ZAP_TARGET:-http://host.docker.internal:5205}"
SECSCAN_VENV="${SECSCAN_VENV:-$HOME/.cache/hrms-secscan-venv}"
SKIP="${SKIP:-}"
TRIVY_IMG=aquasec/trivy:latest
GITLEAKS_IMG=zricethezav/gitleaks:latest
SYFT_IMG=anchore/syft:latest
ZAP_IMG=ghcr.io/zaproxy/zaproxy:stable

# Git Bash: stop /path rewriting in docker -v arguments.
export MSYS_NO_PATHCONV=1
mkdir -p "$OUT"
LOG="$OUT/run.log"
# Docker needs a Windows path under Git Bash, a plain path elsewhere.
winpath() { (cd "$1" && (pwd -W 2>/dev/null || pwd)); }
R="$(winpath "$ROOT")"
O="$(winpath "$OUT")"
# Native Windows tools (pip-audit.exe, bandit.exe) need C:/ paths too.
ROOT="$R"; OUT="$O"; LOG="$OUT/run.log"
mkdir -p "$SECSCAN_VENV" && SECSCAN_VENV="$(winpath "$SECSCAN_VENV")"
log() { echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG"; }
skip() { case " $SKIP " in *" $1 "*) log "skip $1"; return 0;; esac; return 1; }
SOCK=(-v /var/run/docker.sock:/var/run/docker.sock)
TMPD="$(mktemp -d)"
# Remove our temp files and any ZAP container left by an interrupted run.
trap 'rm -rf "$TMPD"; docker rm -f hrms-zap-baseline >/dev/null 2>&1 || true' EXIT

# Only the local test stack may be scanned by ZAP.
case "$ZAP_TARGET" in
  http://host.docker.internal:5205|http://host.docker.internal:5205/) ;;
  *) echo "ZAP_TARGET must be the automated test stack http://host.docker.internal:5205" >&2; exit 2;;
esac

log "out=$OUT backend=$BACKEND_IMAGE frontend=$FRONTEND_IMAGE"

VB=""
case " $SKIP " in *" pip "*" bandit "*|*" bandit "*" pip "*) ;; *)
  if [ ! -x "$SECSCAN_VENV/Scripts/python.exe" ] && [ ! -x "$SECSCAN_VENV/bin/python" ]; then
    # Scanner venv kept outside the repo, never backend/.venv.
    (py -3.12 -m venv "$SECSCAN_VENV" 2>/dev/null || python3 -m venv "$SECSCAN_VENV")
  fi
  [ -x "$SECSCAN_VENV/Scripts/python.exe" ] || [ -x "$SECSCAN_VENV/bin/python" ] || { log "no scanner venv at $SECSCAN_VENV"; exit 1; }
  VB="$SECSCAN_VENV/Scripts"; [ -d "$VB" ] || VB="$SECSCAN_VENV/bin"
  "$VB/python" -m pip install -q --disable-pip-version-check -U pip-audit bandit >>"$LOG" 2>&1;;
esac

if ! skip pip; then
  log "pip-audit $("$VB/pip-audit" --version)"
  "$VB/pip-audit" -r "$ROOT/backend/requirements.txt" --desc -f json -o "$OUT/pip-audit-backend.json" 2>>"$LOG"
  "$VB/pip-audit" -r "$ROOT/controlplane/requirements.txt" --desc -f json -o "$OUT/pip-audit-controlplane.json" 2>>"$LOG"
fi

if ! skip bandit; then
  log "$("$VB/bandit" --version | head -1)"
  for f in json txt; do
    (cd "$ROOT" && "$VB/bandit" -r backend/app controlplane/cp -x '*/tests/*,*/test_*' -ll -q -f $f -o "$OUT/bandit.$f")
  done
fi

if ! skip npm; then
  log "npm $(npm --version) (sends the dependency list to the npm registry)"
  for d in frontend mobile; do
    (cd "$ROOT/$d" && npm audit --json >"$OUT/npm-audit-$d-full.json" 2>>"$LOG"; npm audit --omit=dev --json >"$OUT/npm-audit-$d-runtime.json" 2>>"$LOG")
  done
fi

if ! skip trivy; then
  log "$(docker run --rm $TRIVY_IMG --version | head -1)"
  TV=(docker run --rm "${SOCK[@]}" -v trivy-cache:/root/.cache/trivy -v "$O":/out)
  for img in "$BACKEND_IMAGE" "$FRONTEND_IMAGE"; do
    n="${img%%:*}"; n="${n##*/}"
    "${TV[@]}" $TRIVY_IMG image -q --scanners vuln,secret --severity HIGH,CRITICAL --format json -o "/out/trivy-$n.json" "$img"
    "${TV[@]}" $TRIVY_IMG convert -q --format table -o "/out/trivy-$n.txt" "/out/trivy-$n.json"
    # All-severity secret pass, so medium secrets (e.g. JWTs in baked files) show too.
    "${TV[@]}" $TRIVY_IMG image -q --scanners secret --format json -o "/out/trivy-$n-secrets-all.json" "$img"
  done
  # Copy only IaC files: walking node_modules over a Windows bind mount takes forever.
  (cd "$ROOT" && find . \( -name node_modules -o -name .venv -o -name venv -o -name dist -o -name android -o -name .git \
      -o -name stored_documents -o -name employee_documents -o -name demo_uploads -o -name scans \) -prune -o -type f \
      \( -name 'Dockerfile*' -o -name 'docker-compose*.yml' -o -name 'nginx*.conf' -o -path './deploy/*' -o -name 'node.yaml' \) -print |
    while read -r f; do mkdir -p "$TMPD/iac/$(dirname "$f")"; cp "$f" "$TMPD/iac/$f"; done)
  docker run --rm -v trivy-cache:/root/.cache/trivy -v "$(winpath "$TMPD/iac")":/src:ro -v "$O":/out $TRIVY_IMG config -q \
    --format json -o /out/trivy-config.json /src
  docker run --rm -v "$O":/out $TRIVY_IMG convert -q --format table -o /out/trivy-config.txt /out/trivy-config.json
fi

if ! skip gitleaks; then
  log "gitleaks $(docker run --rm $GITLEAKS_IMG version)"
  # Deps, builds, caches, git-ignored data; .env files are checked by name only (below).
  cat >"$TMPD/gitleaks.toml" <<'EOF'
[extend]
useDefault = true
[[allowlists]]
description = "deps, builds, caches, git-ignored data; .env files reported separately"
paths = ['''(^|/)node_modules/''', '''(^|/)\.?venv/''', '''(^|/)dist/''', '''(^|/)build/''', '''(^|/)\.gradle/''', '''(^|/)playwright-report/''', '''(^|/)test-results/''', '''(^|/)__pycache__/''', '''(^|/)\.mypy_cache/''', '''(^|/)\.pytest_cache/''', '''(^|/)\.git/''', '''(^|/)mobile/www/''', '''backend/(stored_documents|employee_documents|reports)/''', '''(^|/)demo_uploads/''', '''(^|/)docs/compliance/scans/''', '''(^|/)\.env$''']
EOF
  docker run --rm -v "$R":/src:ro -v "$(winpath "$TMPD")":/cfg:ro -v "$O":/out $GITLEAKS_IMG dir /src \
    --config /cfg/gitleaks.toml --redact --no-banner --exit-code 0 --report-format json --report-path /out/gitleaks.json 2>>"$LOG"
  # Secret .env files: names and git-ignore status only, never contents.
  (cd "$ROOT" && for f in .env backend/.env frontend/.env controlplane/.env; do
    [ -f "$f" ] && echo "$f exists; $(git check-ignore -q "$f" 2>/dev/null && echo git-ignored || echo NOT-git-ignored)"
  done) >"$OUT/env-files.txt"
fi

if ! skip syft; then
  log "$(docker run --rm $SYFT_IMG version | grep -m1 Version)"
  for img in "$BACKEND_IMAGE" "$FRONTEND_IMAGE"; do
    n="${img%%:*}"; n="${n##*/}"
    docker run --rm "${SOCK[@]}" -v "$O":/out $SYFT_IMG -q "docker:$img" -o "cyclonedx-json=/out/sbom-$n-image.cdx.json"
  done
  docker run --rm -v "$R/frontend":/src/frontend:ro -v "$O":/out $SYFT_IMG -q dir:/src/frontend --source-name hr-frontend-src \
    --exclude './node_modules/**' --exclude './dist/**' --exclude './playwright-report/**' --exclude './test-results/**' \
    -o cyclonedx-json=/out/sbom-frontend-src.cdx.json
  docker run --rm -v "$R/backend":/src/backend:ro -v "$O":/out $SYFT_IMG -q dir:/src/backend --source-name hr-backend-src \
    --exclude './.venv/**' --exclude './venv/**' --exclude './stored_documents/**' --exclude './employee_documents/**' --exclude './reports/**' \
    -o cyclonedx-json=/out/sbom-backend-src.cdx.json
fi

if ! skip zap; then
  log "ZAP baseline (passive, 2 min spider) on $ZAP_TARGET"
  docker run --rm --name hrms-zap-baseline -v "$O":/zap/wrk:rw $ZAP_IMG zap-baseline.py -t "$ZAP_TARGET" -m 2 -I \
    -J zap-baseline-5205.json -r zap-baseline-5205.html -w zap-baseline-5205.md >>"$LOG" 2>&1
fi

log "scanner image sizes:"
docker images --format '{{.Repository}}:{{.Tag}} {{.Size}}' | grep -E 'trivy|gitleaks|syft|zaproxy' | tee -a "$LOG"
log "done: $OUT (write the triage in SUMMARY.md)"
