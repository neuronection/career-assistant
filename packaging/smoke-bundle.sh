#!/usr/bin/env bash
# Boot the frozen PyInstaller bundle in web mode and assert /health + the SPA.
# Shared by CI (the packaging job) and repoctl's packaging preflight lane.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUNDLE="${BUNDLE:-$ROOT/backend/dist/careerassistant/careerassistant}"
PORT="${CAREER_API_PORT:-8199}"
DATA_DIR="${CAREER_DATA_DIR:-$ROOT/packaging/_smoke}"
LOG="${SMOKE_LOG:-$ROOT/packaging/_smoke.log}"

if [[ ! -x "$BUNDLE" ]]; then
  echo "smoke-bundle: frozen bundle missing at $BUNDLE" >&2
  exit 1
fi

mkdir -p "$DATA_DIR"
cleanup() {
  if [[ -n "${server_pid:-}" ]]; then
    kill "$server_pid" 2>/dev/null || true
    wait "$server_pid" 2>/dev/null || true
  fi
  if [[ "${SMOKE_KEEP_LOG:-0}" != "1" ]]; then
    rm -f "$LOG"
  fi
}
trap cleanup EXIT

CAREER_DATA_DIR="$DATA_DIR" CAREER_SKIP_SEED=1 CAREER_API_PORT="$PORT" \
  "$BUNDLE" web >"$LOG" 2>&1 &
server_pid=$!

ok=""
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:${PORT}/health" >"$DATA_DIR/health.json" 2>/dev/null; then
    ok=1
    break
  fi
  sleep 1
done

if [[ -z "$ok" ]]; then
  echo "smoke-bundle: server never became healthy on port $PORT" >&2
  [[ -f "$LOG" ]] && cat "$LOG" >&2
  exit 1
fi

grep -q '"status": *"ok"' "$DATA_DIR/health.json"
curl -fsS "http://127.0.0.1:${PORT}/" | grep -q 'id="root"'
# Unknown /api/v1 routes must return a JSON error, never the SPA shell. In
# web/authenticated mode the unauthenticated catch-all session route refuses
# with 401 (or 403/404 depending on guard order) before routing could fall
# through to a non-JSON response.
resp="$(curl -sS -o "$DATA_DIR/notfound.json" -w '%{http_code} %{content_type}' \
  "http://127.0.0.1:${PORT}/api/v1/definitely-not-a-route")"
[[ "$resp" =~ ^(401|403|404)\ application/json ]]
grep -q '"detail"' "$DATA_DIR/notfound.json"
echo "smoke-bundle: OK"
