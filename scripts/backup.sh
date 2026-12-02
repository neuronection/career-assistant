#!/usr/bin/env bash
# Career Assistant instance backup (Docker deployment): Postgres dump +
# uploads, one run row in the `backup_runs` ledger (ADR-0063 §2), optional
# age encryption, and an off-host upload (S3 / Azure / rclone) for T1.
#
# Usage: scripts/backup.sh [output-dir]
#
# Environment (.env or the shell):
#   BACKUP_REMOTE          off-host destination (empty = local-only, which
#                          is non-DR and must be labelled so):
#                            s3://bucket/prefix        → aws s3 cp (or rclone)
#                            https://acct.blob.../ctr  → azcopy copy
#                            remote:path  (any rclone target, has a `:`)
#   BACKUP_AGE_RECIPIENT   age public key — encrypts the archive before the
#                          upload (career: encrypt when the destination is
#                          shared; ADR-0063 §3)
#   AWS_PROFILE / AWS_* / RCLONE_CONFIG / AZCOPY_*  pass through to the tool
#
# Reads the resolved env file (.env, or the legacy location on an unmigrated
# tree; does not override real env vars).
set -euo pipefail
umask 077

print_help() {
    sed -n '3,/^[^#]/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
    exit 0
}
CHECK_ONLY=0
case "${1:-}" in
  -h|--help) print_help ;;
  --check) CHECK_ONLY=1; set -- ;;
esac

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT_DIR="${1:-$ROOT/backups}"

# shellcheck source=/dev/null
source "$ROOT/scripts/lib-docker.sh"

# Load the resolved env file if present (does not override real env vars).
if [[ -f "$ROOT/$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/$ENV_FILE"
  set +a
fi

# Destination values may be signed URLs (a bearer credential). Echo and
# ledger only the redacted form; the uploader still receives the raw value.
redact_destination() { printf '%s' "${1%%\?*}"; }

# --check is the bootstrap's pre-upgrade probe: read-only, it may not create
# a directory, dump, upload or prune.
if [ "$CHECK_ONLY" -eq 1 ]; then
  command -v docker >/dev/null 2>&1 || { echo "backup check: docker is not installed" >&2; exit 2; }
  docker compose version >/dev/null 2>&1 || { echo "backup check: docker compose is not available" >&2; exit 2; }
  if [ -z "${CAREER_DB_OWNER_PASSWORD:-${POSTGRES_PASSWORD:-}}" ]; then
    echo "backup check: CAREER_DB_OWNER_PASSWORD is not set (env or .env)" >&2
    exit 2
  fi
  if [ -n "${BACKUP_REMOTE:-}" ] && [ -z "${BACKUP_AGE_RECIPIENT:-}" ]; then
    echo "backup check: BACKUP_REMOTE is set without BACKUP_AGE_RECIPIENT — refusing an unencrypted off-host upload" >&2
    exit 2
  fi
  echo "backup check: ok (docker, DB credentials and encryption posture)"
  exit 0
fi

take_install_lock "$ROOT"

if [ -z "${1:-}" ]; then
  if [ -n "${BACKUP_DIR:-}" ]; then
    OUT_DIR="$BACKUP_DIR"
  elif [ ! -d "$ROOT/backups" ]; then
    OUT_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/neuronection/career/backups"
  fi
fi
mkdir -p "$OUT_DIR"

POSTGRES_DB="${POSTGRES_DB:-neuronection_career}"
POSTGRES_USER="${POSTGRES_USER:-neuronection_career_owner}"
POSTGRES_PASSWORD="${CAREER_DB_OWNER_PASSWORD:-${POSTGRES_PASSWORD:?Set CAREER_DB_OWNER_PASSWORD (env or .env)}}"
COMPOSE_FILE="${CAREER_COMPOSE_FILE:-docker/docker-compose.prod.yml}"
[[ "$COMPOSE_FILE" = /* ]] || COMPOSE_FILE="$ROOT/$COMPOSE_FILE"
COMPOSE=(docker compose -f "$COMPOSE_FILE")
if [[ "$COMPOSE_FILE" == *standalone* && -f "$ROOT/docker/docker-compose.override.yml" ]]; then
  COMPOSE+=(-f "$ROOT/docker/docker-compose.override.yml")
fi

STAMP="$(date -u +%Y%m%d-%H%M%S)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "==> Dumping database"
"${COMPOSE[@]}" exec -T db \
  env PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB" \
  > "$WORK/database.dump"

echo "==> Archiving uploads volume"
docker run --rm -v career-assistant_uploads_data:/data:ro -v "$WORK":/out alpine \
  tar czf /out/uploads.tar.gz -C /data .

# The contract config identifies the install the archive came from.
if [[ -f "$ROOT/installer.json" ]]; then
  echo "==> Archiving installer.json"
  cp "$ROOT/installer.json" "$WORK/installer.json"
  chmod 644 "$WORK/installer.json"
fi

echo "==> Archiving .env (mode 600)"
cp "$ROOT/$ENV_FILE" "$WORK/env"
chmod 600 "$WORK/env"

CONTENTS='"database.dump (pg_dump custom format)", "uploads.tar.gz"'
if [[ -f "$WORK/installer.json" ]]; then
  CONTENTS+=', "installer.json"'
fi
CONTENTS+=', "env (.env, mode 600)"'
cat > "$WORK/manifest.json" <<EOF
{
  "created_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "contents": [$CONTENTS],
  "postgres_db": "$POSTGRES_DB",
  "app_version": "see /health"
}
EOF

ARCHIVE="$OUT_DIR/career-assistant-$STAMP.tar.gz"
tar czf "$ARCHIVE" -C "$WORK" .
chmod 600 "$ARCHIVE"
BYTES="$(stat -c%s "$ARCHIVE" 2>/dev/null || stat -f%z "$ARCHIVE")"
CHECKSUM="$(sha256sum "$ARCHIVE" | cut -d' ' -f1)"


# Optional local retention: BACKUP_KEEP=N prunes older archives in OUT_DIR
# after a successful run (never remote copies, never the newest N).
if [[ "${BACKUP_KEEP:-}" =~ ^[0-9]+$ ]] && [ "$BACKUP_KEEP" -gt 0 ]; then
  echo "==> Pruning local archives (keep $BACKUP_KEEP)"
  ls -1t "$OUT_DIR"/career-assistant-*.tar.gz* 2>/dev/null | tail -n +$((BACKUP_KEEP + 1)) | while IFS= read -r old; do
    rm -f "$old" && echo "    removed $(basename "$old")"
  done
fi

# Ledger row (ADR-0063 §2): one row per run, best-effort — a pre-0016
# schema must never break the backup itself. The writer is this script,
# never the web app.
ledger() {
  "${COMPOSE[@]}" exec -T db \
    env PGPASSWORD="$POSTGRES_PASSWORD" psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -v ON_ERROR_STOP=1 -qAt -c "$1" 2>/dev/null || true
}
RUN_ID="$(ledger "INSERT INTO backup_runs (id, started_at, status) VALUES (gen_random_uuid(), now(), 'running') RETURNING id")"

status_finish() { # status error-class
  if [[ -n "$RUN_ID" ]]; then
    ledger "UPDATE backup_runs SET status='$1', finished_at=now(), bytes=$BYTES, \
checksum='$CHECKSUM', destination='$2', error_class='${3:-}' WHERE id='$RUN_ID'"
  fi
}

# Optional encryption BEFORE the upload (ADR-0063 §3: encrypt when the
# destination is shared; the key must not travel with the archive).
UPLOADED="$ARCHIVE"
if [[ -n "${BACKUP_AGE_RECIPIENT:-}" ]]; then
  echo "==> Encrypting (age)"
  command -v age >/dev/null 2>&1 || { echo "age is not installed" >&2; status_finish "failed" "archive" "age-missing"; exit 1; }
  UPLOADED="$ARCHIVE.age"
  age -r "$BACKUP_AGE_RECIPIENT" -o "$UPLOADED" "$ARCHIVE"
  BYTES="$(stat -c%s "$UPLOADED" 2>/dev/null || stat -f%z "$UPLOADED")"
fi

# Off-host upload (ADR-0063 §2): the uploader rides this script, on the
# same run as the dump. A failed upload is a failed execution.
REMOTE="${BACKUP_REMOTE:-}"
if [[ -n "$REMOTE" && "$UPLOADED" == "$ARCHIVE" ]]; then
  echo "refusing to upload an unencrypted archive that contains .env — set BACKUP_AGE_RECIPIENT (keep the private key off-host)." >&2
  status_finish "failed" "upload" "unencrypted-secret"
  exit 1
fi
if [[ -z "$REMOTE" ]]; then
  echo "==> No BACKUP_REMOTE set: archive is local-only (label this install non-DR)"
else
  NAME="$(basename "$UPLOADED")"
  echo "==> Uploading to $(redact_destination "$REMOTE")"
  case "$REMOTE" in
    s3://*)
      if command -v aws >/dev/null 2>&1; then
        aws s3 cp "$UPLOADED" "$REMOTE/$NAME"
      else
        rclone copy "$UPLOADED" "$REMOTE/$NAME"
      fi
      ;;
    https://*blob.core.windows.net/*|https://*.blob.core.windows.net/*|az://*|azure://*)
      command -v azcopy >/dev/null 2>&1 || { echo "azcopy is not installed" >&2; status_finish "failed" "upload" "azcopy-missing"; exit 1; }
      azcopy copy "$UPLOADED" "$REMOTE/$NAME"
      ;;
    rclone:*)
      rclone copy "$UPLOADED" "${REMOTE#rclone:}"
      ;;
    *:*)
      # Bare rclone target (remote:path — rclone remotes always carry `:`).
      rclone copy "$UPLOADED" "$REMOTE"
      ;;
    *)
      echo "Unsupported BACKUP_REMOTE scheme: $(redact_destination "$REMOTE") (use s3://, azblob URL, az://, azure:// or rclone remote:path)" >&2
      status_finish "failed" "upload" "bad-remote"
      exit 1
      ;;
  esac
fi

status_finish "ok" "$(redact_destination "$UPLOADED")"
echo "==> Done: $UPLOADED"
if [[ -n "$REMOTE" ]]; then
  echo "    Off-host: $(redact_destination "$REMOTE")/$NAME"
else
  echo "    Retention is manual: keep at least the last N archives off-machine."
fi
