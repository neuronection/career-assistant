#!/usr/bin/env bash
# Restore a Career Assistant instance backup produced by scripts/backup.sh.
# Usage: scripts/restore.sh <archive.tar.gz> [--with-env]
#        --with-env  write the archived env beside docker/.env (never over it)
# WARNING: replaces the current database contents and uploads volume.
set -euo pipefail

print_help() {
    sed -n '3,/^[^#]/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
    exit 0
}
case "${1:-}" in -h|--help) print_help ;; esac

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# shellcheck source=/dev/null
source "$ROOT/scripts/lib-docker.sh"
ARCHIVE=""
WITH_ENV=0
for arg in "$@"; do
  case "$arg" in
    --with-env) WITH_ENV=1 ;;
    -h|--help) print_help ;;
    -*) echo "Unknown option: $arg (see --help)" >&2; exit 1 ;;
    *) ARCHIVE="$arg" ;;
  esac
done
if [[ -z "$ARCHIVE" ]]; then
  echo "Usage: scripts/restore.sh <archive.tar.gz> [--with-env] (see --help)" >&2
  exit 1
fi

if [[ ! -f "$ARCHIVE" ]]; then
  echo "No such archive: $ARCHIVE" >&2
  exit 1
fi
take_install_lock "$ROOT"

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

# An encrypted archive is decrypted with the operator-held key first; the
# private key never lives on the host that produced the backup.
case "$ARCHIVE" in
  *.age)
    command -v age >/dev/null 2>&1 \
      || { echo "age is not installed — needed to decrypt $ARCHIVE" >&2; exit 1; }
    PLAINTEXT="$WORK/$(basename "${ARCHIVE%.age}")"
    echo "==> Decrypting $ARCHIVE (age)"
    age -d -o "$PLAINTEXT" "$ARCHIVE"
    ARCHIVE="$PLAINTEXT"
    ;;
esac

tar xzf "$ARCHIVE" -C "$WORK"

if [[ "$WITH_ENV" -eq 1 ]]; then
  # Writes docker/.env.restored with mode 600; never overwrites the live env.
  place_archived_env "$WORK/env" "$ROOT" "docker/.env" || exit 1
fi

echo "==> Restoring database (drops existing rows)"
"${COMPOSE[@]}" exec -T db \
  env PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -U "$POSTGRES_USER" \
  -d "$POSTGRES_DB" --clean --if-exists < "$WORK/database.dump"

echo "==> Restoring uploads volume"
docker run --rm -v career-assistant_uploads_data:/data -v "$WORK":/in:ro alpine \
  sh -c "rm -rf /data/* && tar xzf /in/uploads.tar.gz -C /data"

echo "==> Done. Restart the app to re-run migrations if needed:"
echo "    ${COMPOSE[*]} up -d"
