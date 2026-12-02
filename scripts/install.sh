#!/bin/bash

# Career Assistant — bundle installer (the family installer contract)
#
# Runs INSIDE the extracted source-free release bundle (the directory holding
# docker/ and scripts/) and takes a fresh host to a running standalone stack:
#   pre-flight (Docker/Compose v2, no root) → .env (generate missing
#   secrets, keep an existing file) → pin the image from the release
#   manifest / flags → port pre-flight → pull → up -d → wait for /health →
#   summary with URL, first-admin note, backup/update/rollback hints.
#
# Usage (from the extracted bundle root):
#   bash scripts/install.sh                            # install + start (port 8092 — the family default; 8090=health, 8091=study)
#   bash scripts/install.sh --http-port 8092           # publish nginx on 8092
#   bash scripts/install.sh --public-url https://career.example.com   # public URL (CAREER_PUBLIC_URL) — pins Secure cookies, CORS/OAuth
#   bash scripts/install.sh --bind 127.0.0.1           # publish on loopback only (behind your own reverse proxy)
#   bash scripts/install.sh --image app=ghcr.io/…@sha256:…   # pin-passing form (what the bootstrap forwards)
#   bash scripts/install.sh --image-tag 0.17.1         # pin a published release tag
#   bash scripts/install.sh --env-only                 # write .env only
#   bash scripts/install.sh --integrations-dir /srv/career/integrations
#                                                       # mount a read-only folder for extension bundles (operator feeder)
#   bash scripts/install.sh --no-integrations          # keep the feeder off (skip the prompt)
#   bash scripts/install.sh --ask                      # force the integrations prompt (test/provisioning seam)
#   bash scripts/install.sh --no-pull                  # reuse local images (offline)
#   bash scripts/install.sh --no-wait                  # skip the /health wait
#   bash scripts/install.sh --auto-ports               # move busy ports to free ones
#   bash scripts/install.sh --no-ports                 # skip the port pre-flight
#   bash scripts/install.sh --reset --yes              # wipe stack volumes, reinstall
#   bash scripts/install.sh -h|--help                  # this help
#
# Image pin priority (the contract's hand-off order): --image [KEY=]REF >
# --image-tag TAG > $CAREER_IMAGE (environment) > manifest.json next to this
# bundle > the pin already in .env. KEY=REF names one image slot from
# installer.json's imageKeys (career: app); a bare REF overrides the primary
# image. This is a source-free bundle: without a pin there is nothing to
# build, so the installer refuses. In a full source checkout
# scripts/run-docker.sh is the build path.
#
# Idempotent: a re-run keeps .env (secrets are never overwritten and never
# printed), refreshes images and re-runs `up -d`. Data volumes are never
# touched except by the explicit --reset.
#
# Exit codes (the installer contract): 0 ok · 1 usage/prerequisite ·
# 2 image pull (download) · 3 compose config/start or health-wait ·
# 4 port conflict.

set -euo pipefail

print_help() {
    sed -n '3,/^[^#]/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
    exit 0
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# lib-docker.sh is linted as its own shellcheck input; the runtime-computed
# path cannot be followed, so point the directive at /dev/null (SC1091).
# shellcheck source=/dev/null
source "$SCRIPT_DIR/lib-docker.sh"

# ── shared install core (plan 231) ───────────────────────────────────────────
# lib-docker.sh sources lib-family.sh and owns ENV_FILE/COMPOSE_ENV_ARGS; the
# generated scripts/lib-install.sh owns the phase order (flags → preflight →
# config → host hints → pin → network → env → persist → env-only → reset →
# port → verify → pull → start → wait → state → summary). Source it after
# lib-docker and before any lock is taken, then supply the product config and
# hooks below. Never edit the vendored core.
ENV_FILE="${ENV_FILE:-.env}"
# shellcheck disable=SC2034  # read by the sourced install core
ENV_TEMPLATE="docker/.env.production.example"
COMPOSE_FILE="${COMPOSE_FILE:-docker/docker-compose.standalone.yml}"
PROJECT_FALLBACK="${PROJECT_FALLBACK:-career-assistant}"
PRODUCT_KEY="$(json_field installer.json product)"
[ -n "$PRODUCT_KEY" ] || PRODUCT_KEY="career"
PRODUCT_TITLE="$(json_field installer.json title)"
[ -n "$PRODUCT_TITLE" ] || PRODUCT_TITLE="Career Assistant"
# Globals below are read by the sourced core, not by this file.
# shellcheck disable=SC2034
INSTALLER_JSON="installer.json"
# shellcheck disable=SC2034
MANIFEST_JSON="manifest.json"
IMAGE_ENV="$(json_field installer.json imageEnv)"
[ -n "$IMAGE_ENV" ] || IMAGE_ENV="CAREER_IMAGE"
# shellcheck disable=SC2034
IMAGE_KEYS=""
HEALTH_PATH="$(json_field installer.json healthPath)"
[ -n "$HEALTH_PATH" ] || HEALTH_PATH="/health"
READY_PATH="$(json_field installer.json readyPath)"
DOCS_URL="$(json_field installer.json docsUrl)"
[ -n "$DOCS_URL" ] || DOCS_URL="https://neuronection.com/docs/career"
# shellcheck disable=SC2034
SETUP_MODE="$(json_field installer.json setupMode)"
# Product flags parsed by install_flag_product (read by post_env).
NO_INTEGRATIONS=0
ASK=0
INTEGRATIONS_DIR_ARG=""
# shellcheck source=/dev/null
source "$SCRIPT_DIR/lib-install.sh"

# ── product helpers ──────────────────────────────────────────────────────────

# [BYTES] → urlsafe random token (32 bytes default).
gen_secret() {
    local BYTES="${1:-32}"
    if command -v python3 &>/dev/null; then
        python3 -c 'import secrets, sys; print(secrets.token_urlsafe(int(sys.argv[1])))' "$BYTES"
    elif command -v base64 &>/dev/null; then
        # 32 bytes → 44-char urlsafe base64. The session/refresh keys take
        # any strong string; the data key uses gen_fernet_key below.
        head -c "$BYTES" /dev/urandom | base64 | tr '+/' '-_'
    else
        die "Cannot generate secrets: python3 (or coreutils base64) is required."
    fi
}

# A Fernet key (the CAREER_DATA_KEY shape): 32 random bytes, urlsafe base64
# with padding — exactly what cryptography.fernet.Fernet.generate_key()
# produces, from the stdlib alone.
gen_fernet_key() {
    python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())'
}

# ── operator feeder (ADR-0071): mounted extension bundles ───────────────────
INTEGRATIONS_MOUNT="/integrations"
INTEGRATIONS_OVERRIDE="docker/docker-compose.integrations.yml"
INTEGRATIONS_MARKER="# managed by scripts/install.sh --integrations-dir (do not edit)"

integrations_selinux_opt() {
    if command -v selinuxenabled >/dev/null 2>&1 && selinuxenabled 2>/dev/null; then
        printf ':z'
    elif [ -r /sys/fs/selinux/enforce ] && [ "$(cat /sys/fs/selinux/enforce 2>/dev/null)" = "1" ]; then
        printf ':z'
    fi
}

# One writer for the flag, the prompt and the docs: creates the folder, writes
# the managed compose override (a distinct filename, never an operator's own
# docker-compose.override.yml) and persists the two policy values.
configure_integrations() { # PATH | off
    local choice="$1" path owner mode selinux
    if [ "$choice" = "off" ]; then
        if [ -f "$INTEGRATIONS_OVERRIDE" ]; then
            if head -n1 "$INTEGRATIONS_OVERRIDE" | grep -qxF "$INTEGRATIONS_MARKER"; then
                rm -f "$INTEGRATIONS_OVERRIDE"
                echo -e "${GREEN}Removed the managed integrations mount,${NC} (the host folder is untouched)."
            else
                echo -e "${YELLOW}${INTEGRATIONS_OVERRIDE} is not installer-managed — leaving it untouched.${NC}"
            fi
        fi
        set_env_value CAREER_EXTENSION_ALLOW_FEEDER_IMPORTS 0
        set_env_value CAREER_EXTENSION_MOUNTED_ROOTS "'[]'"
        # The compose args were built when the lib was sourced; drop the
        # override we just removed so this run does not pass a missing -f.
        # shellcheck disable=SC2034  # consumed by lib-docker.sh run_compose
        COMPOSE_ENV_ARGS=(--env-file "$ENV_FILE" -f "${COMPOSE_FILE}")
        if [ -f docker/docker-compose.override.yml ]; then COMPOSE_ENV_ARGS+=(-f docker/docker-compose.override.yml); fi
        return 0
    fi
    case "$choice" in
        /*) ;;
        *) die "--integrations-dir needs an ABSOLUTE host path (got: $choice)" ;;
    esac
    case "$choice" in
        *$'\n'*|*$'\r'*|*:*) die "--integrations-dir path must not contain newlines or ':' (got: $choice)" ;;
    esac
    [ "$choice" = "/" ] && die "--integrations-dir must not be / — pick a dedicated folder"
    path="$choice"
    if [ -f "$INTEGRATIONS_OVERRIDE" ] \
       && ! head -n1 "$INTEGRATIONS_OVERRIDE" | grep -qxF "$INTEGRATIONS_MARKER"; then
        die "${INTEGRATIONS_OVERRIDE} exists and is not installer-managed — refusing to overwrite it"
    fi
    mkdir -p "$path" || die "could not create the integrations folder: ${path}"
    chmod 755 "$path" 2>/dev/null || true
    owner="$(stat -c '%u' "$path" 2>/dev/null || echo '')"
    if [ -n "$owner" ] && [ "$owner" != "1000" ]; then
        echo -e "${YELLOW}Note: ${path} is owned by uid ${owner}; the app runs as uid 1000 and must read it.${NC}"
    fi
    mode="$(stat -c '%a' "$path" 2>/dev/null || echo '')"
    case "$mode" in
        *[2367]) echo -e "${YELLOW}Note: ${path} is world-writable; restrict it to the operator and the app.${NC}" ;;
    esac
    selinux="$(integrations_selinux_opt)"
    cat > "$INTEGRATIONS_OVERRIDE" <<YAML
${INTEGRATIONS_MARKER}
services:
  app:
    volumes:
      - "${path}:${INTEGRATIONS_MOUNT}:ro${selinux}"
YAML
    set_env_value CAREER_EXTENSION_ALLOW_FEEDER_IMPORTS 1
    set_env_value CAREER_EXTENSION_MOUNTED_ROOTS "'[\"${INTEGRATIONS_MOUNT}\"]'"
    # Add the just-written override to this run's compose args (the lib built
    # the array before the file existed).
    # shellcheck disable=SC2034  # consumed by lib-docker.sh run_compose
    COMPOSE_ENV_ARGS=(--env-file "$ENV_FILE" -f "${COMPOSE_FILE}" -f "${INTEGRATIONS_OVERRIDE}")
    if [ -f docker/docker-compose.override.yml ]; then COMPOSE_ENV_ARGS+=(-f docker/docker-compose.override.yml); fi
    echo -e "${GREEN}Extension bundles will be importable from ${path} (read-only at ${INTEGRATIONS_MOUNT}).${NC}"
    echo "  Next: Settings → Tools → Connectors → Extension sources → Install from folder."
}

# ── product hooks (the shared core fails closed when one is missing) ─────────

# Product-only flags: the operator feeder (ADR-0071). Set INSTALL_FLAG_SHIFT to
# the number of arguments consumed (the core advances by it).
# shellcheck disable=SC2034  # INSTALL_FLAG_SHIFT is read by the sourced core
install_flag_product() {
    case "$1" in
        --no-integrations) NO_INTEGRATIONS=1; INSTALL_FLAG_SHIFT=1 ;;
        --ask)             ASK=1; INSTALL_FLAG_SHIFT=1 ;;
        --integrations-dir)
            [ -n "${2:-}" ] || die "--integrations-dir needs a folder path"
            INTEGRATIONS_DIR_ARG="$2"; INSTALL_FLAG_SHIFT=2 ;;
        *) return 1 ;;
    esac
}

# Name the optional network overrides and re-apply career's config fallbacks
# before the core validates HEALTH_PATH/IMAGE_ENV.
config_extra() {
    # shellcheck disable=SC2034  # read by the sourced install core
    HTTP_PORT_ENV="CAREER_HTTP_PORT"
    # shellcheck disable=SC2034
    HTTP_BIND_ENV="CAREER_HTTP_BIND"
    # shellcheck disable=SC2034
    PUBLIC_URL_ENV="CAREER_PUBLIC_URL"
    [ -n "${HEALTH_PATH:-}" ] || HEALTH_PATH="/health"
    [ -n "${IMAGE_ENV:-}" ] || IMAGE_ENV="CAREER_IMAGE"
    [ -n "${DOCS_URL:-}" ] || DOCS_URL="https://neuronection.com/docs/career"
    return 0
}

preflight_extra() { :; }

# The career key family: three independent per-instance secrets plus the
# distinct owner/app DB passwords (ADR-0064 credential split).
generate_secrets() {
    local OWNER_PW APP_PW
    set_env_value CAREER_SESSION_KEY "$(gen_secret 32)"
    set_env_value CAREER_REFRESH_KEY "$(gen_secret 32)"
    set_env_value CAREER_DATA_KEY "$(gen_fernet_key)"
    OWNER_PW="$(gen_secret 24)"
    APP_PW="$(gen_secret 24)"
    # Distinct owner/app passwords (ADR-0064 credential split).
    while [ "$OWNER_PW" = "$APP_PW" ]; do APP_PW="$(gen_secret 24)"; done
    set_env_value CAREER_DB_OWNER_PASSWORD "$OWNER_PW"
    set_env_value CAREER_DB_PASSWORD "$APP_PW"
    echo -e "${GREEN}Generated fresh per-instance secrets (values not printed).${NC}"
}

# Operator feeder: a flag always wins; a first install may ask once (default
# No); a re-run keeps its recorded choice. --yes suppresses the prompt, --ask
# forces it (the selftest seam).
post_env() {
    if [ "$NO_INTEGRATIONS" -eq 0 ] && [ -z "$INTEGRATIONS_DIR_ARG" ] \
       && [ ! -f "$INTEGRATIONS_OVERRIDE" ] && [ "$ENV_WAS_FRESH" = "1" ]; then
        if [ "$ASK" -eq 1 ] || { [ -t 0 ] && [ "$RESET_YES" -eq 0 ] && [ "$ENV_ONLY" -eq 0 ]; }; then
            INTEGRATIONS_DEFAULT="${INSTALL_DIR}/integrations"
            echo
            echo -e "${GREEN}Extension bundles can be imported from a folder mounted into the container.${NC}"
            echo "  It is mounted read-only; you vouch for the bundles you put there."
            if read -r -p "Mount a folder for extension bundles? [y/N] " REPLY; then
                case "$REPLY" in
                    [yY]|[yY][eE][sS])
                        read -r -p "Host folder [${INTEGRATIONS_DEFAULT}]: " INTEGRATIONS_REPLY || INTEGRATIONS_REPLY=""
                        configure_integrations "${INTEGRATIONS_REPLY:-$INTEGRATIONS_DEFAULT}"
                        ;;
                    *) configure_integrations off ;;
                esac
            else
                configure_integrations off  # EOF counts as No
            fi
        fi
    fi
    if [ -n "$INTEGRATIONS_DIR_ARG" ]; then
        configure_integrations "$INTEGRATIONS_DIR_ARG"
    elif [ "$NO_INTEGRATIONS" -eq 1 ]; then
        configure_integrations off
    fi
}

pin_env_var() { printf '%s' "$IMAGE_ENV"; }
pin_export() { export "$IMAGE_ENV=$IMAGE_PIN"; }
persist_pins() { set_env_value "$IMAGE_ENV" "$IMAGE_PIN"; }

# The rendered compose model must agree with the pin for both app services.
assert_services() { printf 'app migrate'; }
pull_images() { run_compose pull; }

# One-time ADR-0022 DB/role rename (career_* → neuronection_*), before the
# stack boots against the new names. No-op on fresh installs and re-runs.
pre_start() { migrate_legacy_db_names; }

start_stack() { run_compose up -d; }

# nginx resolves `app` once at startup. A recreated app gets a new container
# IP and the old nginx keeps the stale one (502 on /health). Recreate nginx
# after the stack is up when the compose model ships one; a model without
# nginx skips this and never fails the install.
post_start() {
    if run_compose config --services 2>/dev/null | grep -qx nginx; then
        if ! run_compose up -d --force-recreate nginx >/dev/null; then
            echo -e "${RED}could not recreate nginx after the app restart.${NC}" >&2
            report_failure start
            exit 3
        fi
    fi
}
wait_backend() { wait_for_backend_healthy; }

# readyPath is null at this release (no /ready), so the core skips this; keep a
# real probe for the release that ships one.
wait_ready() {
    local interval="${READY_WAIT_INTERVAL:-2}" attempts="${READY_WAIT_ATTEMPTS:-60}"
    local url="http://127.0.0.1:${HTTP_PORT}${READY_PATH}"
    local _
    for _ in $(seq 1 "$attempts"); do
        curl -fsS "$url" >/dev/null 2>&1 && return 0
        sleep "$interval"
    done
    echo -e "${RED}The ready endpoint did not answer within $((attempts * interval))s: ${url}${NC}" >&2
    return 1
}

report_failure() { report_compose_failure; }

# --reset: deliberate, destructive, confirmed. Owns the career volume names.
reset_stack() {
    local PROJECT DB_VOL UPLOADS_VOL VOL REPLY
    PROJECT="$(resolve_compose_project)"
    DB_VOL="${PROJECT}_db_data"
    UPLOADS_VOL="${PROJECT}_uploads_data"
    echo -e "${RED}Reset: this permanently deletes the stack's data volumes:${NC}"
    echo "  ${DB_VOL}        (database)"
    echo "  ${UPLOADS_VOL}   (uploads)"
    echo "  ${ENV_FILE} is kept."
    if [ "$RESET_YES" -ne 1 ]; then
        if ! read -r -p "Type 'yes' to confirm and reset: " REPLY; then
            die "--reset needs --yes when not run interactively."
        fi
        [ "$REPLY" = "yes" ] || die "Aborted — nothing was changed."
    fi
    echo -e "${YELLOW}Stopping the stack...${NC}"
    run_compose down >/dev/null 2>&1 || true
    for VOL in "$DB_VOL" "$UPLOADS_VOL"; do
        if docker volume inspect "$VOL" >/dev/null 2>&1; then
            docker volume rm "$VOL" >/dev/null 2>&1 \
                && echo -e "${GREEN}Removed ${VOL}${NC}" \
                || echo -e "${YELLOW}Could not remove ${VOL} (left in place)${NC}"
        else
            echo -e "${GREEN}${VOL} did not exist — nothing to remove.${NC}"
        fi
    done
    echo -e "${GREEN}Data reset complete — the stack will start from empty storage.${NC}"
}

# The bundle/next-step text (the core prints the header, image, URL and docs).
summary_lines() {
    if [ -f "$INTEGRATIONS_OVERRIDE" ]; then
        echo "  Bundles:  mounted folder at ${INTEGRATIONS_MOUNT} (Settings → Tools → Install from folder)"
    else
        echo "  Bundles:  off (enable later: bash scripts/install.sh --integrations-dir /path)"
    fi
    echo
    echo -e "${YELLOW}Next steps:${NC}"
    echo "  * Backups: bash scripts/backup.sh (set BACKUP_REMOTE in ${ENV_FILE} for off-host copies — T1)"
    echo "  * Updates: curl -fsSL https://neuronection.com/install/career.sh | bash -s -- --dir ${INSTALL_DIR}"
    echo "             (asks before upgrading; --upgrade for automation; low-level: scripts/update.sh)"
    echo "  * Rollback: the previous pin is kept by update.sh; data restores via scripts/restore.sh"
}

# ── install (the shared core owns the phase order) ───────────────────────────
install_parse_flags "$@"
install_preflight
install_load_config
install_host_hints
install_resolve_pin
install_resolve_network
install_ensure_env
install_persist_runtime
install_env_only_exit
install_reset
install_port_preflight
install_verify_images
install_pull
install_start
install_wait_ready
install_write_state
install_summary
