#!/usr/bin/env bash
# Test-app-only OpenAPI fuzz (plan 238, D3). Read-only GET operations, loopback
# app, scratch test DB, mock AI and file mail; report-first unless FUZZ_STRICT=1.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${FUZZ_PORT:-8119}"
BASE="http://127.0.0.1:${PORT}"
DB="${CAREER_DATABASE_URL:-postgresql+asyncpg://neuronection_career_owner:career_dev_pw@127.0.0.1:5433/neuronection_career_test}"
case "$DB" in
  *localhost*|*127.0.0.1*) ;;
  *) echo "run-schemathesis: refusing non-loopback DB $DB" >&2; exit 2 ;;
esac
case "$DB" in
  *test*|*e2e*) ;;
  *) echo "run-schemathesis: refusing non-test DB $DB" >&2; exit 2 ;;
esac
export CAREER_APP_ENV=test
export CAREER_DATABASE_URL="$DB"
export CAREER_MOCK_AI=1
export CAREER_RATELIMIT_AI=0
export CAREER_RATELIMIT_ENABLED=false
export CAREER_SCHEDULER_ENABLED=false
export CAREER_MAIL_TRANSPORT=file
export CAREER_MAIL_DIR="${CAREER_MAIL_DIR:-$ROOT/packaging/_fuzz-mail}"
export CAREER_DATA_DIR="${CAREER_DATA_DIR:-$ROOT/packaging/_fuzz-data}"
mkdir -p "$CAREER_MAIL_DIR" "$CAREER_DATA_DIR"

cleanup() {
  if [[ -n "${server_pid:-}" ]]; then
    kill "$server_pid" 2>/dev/null || true
    wait "$server_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT

cd "$ROOT/backend"
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port "$PORT" \
  >"$ROOT/packaging/_fuzz-server.log" 2>&1 &
server_pid=$!
for _ in $(seq 1 30); do
  curl -fsS "$BASE/health" >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS "$BASE/health" >/dev/null || {
  echo "run-schemathesis: app never became healthy" >&2
  cat "$ROOT/packaging/_fuzz-server.log" >&2 || true
  exit 1
}

set +e
uv run schemathesis run ../contracts/openapi.json --url "$BASE" \
  --checks all --max-examples 20 --request-timeout 10 \
  --include-by "method == 'GET'"
rc=$?
set -e
if [[ "$rc" -ne 0 && "${FUZZ_STRICT:-0}" != "1" ]]; then
  echo "run-schemathesis: report-only finding (exit $rc); set FUZZ_STRICT=1 to block"
  exit 0
fi
exit "$rc"
