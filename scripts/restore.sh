#!/usr/bin/env bash
# Restore a Career Assistant instance backup produced by scripts/backup.sh.
# Usage: scripts/restore.sh <archive.tar.gz>
# WARNING: replaces the current database contents and uploads volume.
set -euo pipefail

print_help() {
    sed -n '3,/^[^#]/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
    exit 0
}
case "${1:-}" in -h|--help) print_help ;; esac

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ARCHIVE="${1:?Usage: scripts/restore.sh <archive.tar.gz> (see --help)}"

if [[ ! -f "$ARCHIVE" ]]; then
  echo "No such archive: $ARCHIVE" >&2
  exit 1
fi

if [[ -f "$ROOT/docker/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/docker/.env"
  set +a
fi
POSTGRES_DB="${POSTGRES_DB:-neuronection_career}"
POSTGRES_USER="${POSTGRES_USER:-neuronection_career_owner}"
POSTGRES_PASSWORD="${CAREER_DB_OWNER_PASSWORD:-${POSTGRES_PASSWORD:?Set CAREER_DB_OWNER_PASSWORD (env or docker/.env)}}"
COMPOSE_FILE="${CAREER_COMPOSE_FILE:-docker/docker-compose.prod.yml}"
[[ "$COMPOSE_FILE" = /* ]] || COMPOSE_FILE="$ROOT/$COMPOSE_FILE"
COMPOSE=(docker compose --env-file "$ROOT/docker/.env" -f "$COMPOSE_FILE")
if [[ "$COMPOSE_FILE" == *standalone* && -f "$ROOT/docker/docker-compose.override.yml" ]]; then
  COMPOSE+=(-f "$ROOT/docker/docker-compose.override.yml")
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
tar xzf "$ARCHIVE" -C "$WORK"

echo "==> Restoring database (drops existing rows)"
"${COMPOSE[@]}" exec -T db \
  env PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -U "$POSTGRES_USER" \
  -d "$POSTGRES_DB" --clean --if-exists < "$WORK/database.dump"

echo "==> Restoring uploads volume"
docker run --rm -v career-assistant_uploads_data:/data -v "$WORK":/in:ro alpine \
  sh -c "rm -rf /data/* && tar xzf /in/uploads.tar.gz -C /data"

echo "==> Done. Restart the app to re-run migrations if needed:"
echo "    ${COMPOSE[*]} up -d"
