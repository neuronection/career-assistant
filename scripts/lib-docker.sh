#!/bin/bash

# Career Assistant — shared helpers for the Docker ops scripts.
#
# Sourced by scripts/run-docker.sh and scripts/update-docker.sh; not meant
# to be run directly. Family-adapted from Health Assistant's lib-docker.sh.

# Colors for output
# shellcheck disable=SC2034  # YELLOW is used by the sourcing scripts
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

COMPOSE_FILE="docker/docker-compose.standalone.yml"
COMPOSE_ENV_ARGS=(--env-file .env -f "${COMPOSE_FILE}")
# TLS/customisation seam: a local override is merged when present; the bundle
# never ships it, so upgrades cannot overwrite it.
OVERRIDE_FILE="docker/docker-compose.override.yml"
[ -f "$OVERRIDE_FILE" ] || OVERRIDE_FILE="docker/docker-compose.override.yaml"
if [ -f "$OVERRIDE_FILE" ]; then COMPOSE_ENV_ARGS+=(-f "$OVERRIDE_FILE"); fi
# Operator feeder (ADR-0071): the installer writes this override; every
# compose caller that sources this lib must pass it or the mount disappears.
if [ -f docker/docker-compose.integrations.yml ]; then
    COMPOSE_ENV_ARGS+=(-f docker/docker-compose.integrations.yml)
fi
HEALTH_URL="http://127.0.0.1:${HTTP_PORT:-80}/health"

check_cwd() {
    if [ ! -d "backend" ] || [ ! -d "frontend" ]; then
        die "Please run this script from the Career Assistant root directory"
    fi
}

require_env() {
    # Root .env is canonical; docker/.env is the legacy migration location
    # kept for developer scripts on a pre-migration tree.
    if [ -f ".env" ] || [ -f "docker/.env" ]; then
        return 0
    fi
    die "no .env found. Run: cp docker/.env.production.example .env && edit secrets"
}

# ── env-file helpers (shared installer/updater helpers) ──────────────────────
# Root .env is the family convention (contract v2); docker/.env is the legacy
# migration-only location. Used by the bundle installer/updater
# (scripts/install.sh, update.sh); the developer scripts keep using require_env
# above. Written to survive `set -euo pipefail` in the sourcing script.

ENV_FILE=".env"
LEGACY_ENV_FILE="docker/.env"
PROJECT_FALLBACK="career-assistant"

# Shared installer primitives (plan 231). Callers source lib-docker.sh — which
# sources this file — before take_install_lock/env_value; lib-family defines
# those and the rest of the documented runtime helpers.
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/lib-family.sh"
resolve_env_file "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Wait until the app reports healthy via the nginx entrypoint. The poll
# interval and attempt count are overridable (HEALTH_WAIT_INTERVAL /
# HEALTH_WAIT_ATTEMPTS — the installer selftest drives both). On failure,
# name the compose services and the last log lines instead of pointing at
# a bare curl.
wait_for_backend_healthy() {
    local interval="${HEALTH_WAIT_INTERVAL:-2}"
    local attempts="${HEALTH_WAIT_ATTEMPTS:-60}"
    local i
    echo -e "${GREEN}Waiting for the app to become healthy at ${HEALTH_URL}...${NC}"
    for i in $(seq 1 "$attempts"); do
        if curl -fsS "$HEALTH_URL" 2>/dev/null | grep -q '"status"'; then
            echo -e "${GREEN}App is healthy: ${HEALTH_URL}${NC}"
            return 0
        fi
        sleep "$interval"
    done
    echo -e "${RED}App did not become healthy within $((attempts * interval))s.${NC}" >&2
    report_compose_failure
    return 1
}

# Print what the stack actually looks like plus the last log lines of the
# one-shot migrate job and the app, so a failed boot names its culprit
# instead of pointing at a bare health URL.
report_compose_failure() {
    echo -e "${YELLOW}Compose services:${NC}" >&2
    run_compose ps -a 2>/dev/null | sed 's/^/  /' >&2 || true
    echo -e "${YELLOW}Last log lines — migrate:${NC}" >&2
    run_compose logs --tail 15 migrate 2>/dev/null | sed 's/^/  /' >&2 || true
    echo -e "${YELLOW}Last log lines — app:${NC}" >&2
    run_compose logs --tail 15 app 2>/dev/null | sed 's/^/  /' >&2 || true
    echo >&2
    echo -e "Fix the failure above, then re-run this script — it reuses ${ENV_FILE}." >&2
    echo -e "Dig deeper: ${DOCKER_COMPOSE_CMD[*]} ${COMPOSE_ENV_ARGS[*]} logs migrate" >&2
}

# ── Published-port pre-flight ────────────────────────────────────────────────
# A bind conflict otherwise surfaces mid-startup as a raw daemon error,
# after the pull, with no hint which knob to turn. The port set is read
# from the RENDERED compose model — the only source that knows about bind
# addresses and services added later — so this runs after .env
# exists (compose interpolates it).

# Fail fast, before anything is pulled or started, when a published host
# port is already taken by something that is not this stack. --auto moves
# a busy port to the next free one and writes it to .env instead.
# Exit code 4 = port conflict (the installer contract).
# Usage: check_published_ports [--auto]
check_published_ports() {
    local AUTO=0
    if [ "${1:-}" = "--auto" ]; then AUTO=1; fi
    local PROJECT LIST SVC PORT VAR FREE CONFLICTS=""
    PROJECT="$(resolve_compose_project)"
    LIST="$(rendered_ports)"
    if [ -z "$LIST" ]; then
        echo -e "${YELLOW}Port pre-flight: could not render the compose model — skipping.${NC}"
        return 0
    fi
    while IFS=$'\t' read -r SVC PORT; do
        [ -n "$PORT" ] || continue
        port_in_use "$PORT" || continue
        port_owner_is_project "$PORT" "$PROJECT" && continue
        VAR="$(port_env_var "$PORT" || true)"
        if [ "$AUTO" = "1" ] && [ -n "$VAR" ]; then
            FREE="$(next_free_port "$PORT")" || FREE=""
            if [ -n "$FREE" ]; then
                set_env_value "$VAR" "$FREE"
                echo -e "${GREEN}Port ${PORT} was busy — ${VAR}=${FREE} written to .env (${ENV_FILE}).${NC}"
                continue
            fi
        fi
        if [ -n "$VAR" ]; then
            CONFLICTS="${CONFLICTS}  ${SVC}: host port ${PORT} is in use → set ${VAR}=<free port> in ${ENV_FILE}"$'\n'
        else
            CONFLICTS="${CONFLICTS}  ${SVC}: host port ${PORT} is in use and is a literal in ${COMPOSE_FILE} → edit it there"$'\n'
        fi
    done <<< "$LIST"
    if [ -n "$CONFLICTS" ]; then
        echo -e "${RED}"
        echo "Port conflict — the stack cannot start:"
        printf '%s' "$CONFLICTS"
        echo -e "${NC}"
        echo "  Find the holder:  ss -ltnp | grep ':<port>'   (or: lsof -i :<port>)"
        echo "  Then re-run this script — it reuses ${ENV_FILE}."
        echo "  Or let the installer pick free ports: --auto-ports"
        echo -e "${RED}Aborted before pulling or starting anything.${NC}"
        exit 4
    fi
    echo -e "${GREEN}Port pre-flight: no conflicts.${NC}"
}

# One-time database/role rename for the ADR-0022 amendment (2026-09-30):
# the family datastore prefix was spelled out — legacy `career*` and
# `neuro_career*` names become `neuronection_career*` (database
# `neuronection_career` + `_test`/`_demo` companions, bootstrap role
# `neuronection_career_owner`).
#
# Existing volumes ignore POSTGRES_DB after first boot, so postgres is
# started FIRST and the rename runs inside it, before the stack boots on
# the new names. Guarded: a legacy name is renamed only when the new name
# is absent — when BOTH exist a pre-flight check aborts with instructions
# before the first rename, and the same guard applies per role. PostgreSQL
# refuses to rename the session's own user, so the owner role is renamed
# through a throwaway `ca_db_migrator` superuser (created, renamed from
# that session, dropped as the renamed owner; `DROP ROLE IF EXISTS` cleans
# up at both ends).
#
# Complete no-op on fresh installs (the legacy names simply don't exist)
# and on re-runs (the new names already do). A connected bootstrap role is
# required, else we fail loud with the manual recipe
# (docker/README.md → "Renaming career_* / neuro_career_* → neuronection_*").
#
# Usage: migrate_legacy_db_names [SERVICE [COMPOSE_ARGS...]]
#   SERVICE       postgres service of the stack (default `db`, standalone)
#   COMPOSE_ARGS  compose invocation (default: the standalone stack args)
migrate_legacy_db_names() {
    local SERVICE="db" NEW_ROLE="neuronection_career_owner"
    local MIGRATOR="ca_db_migrator"
    local ROLE PAIR OLD NEW OLD_EXISTS NEW_EXISTS CONNECTED=""
    local -a CA=("${COMPOSE_ENV_ARGS[@]}")
    local -a DB_PAIRS=(
        "career:neuronection_career"
        "career_test:neuronection_career_test"
        "neuro_career_demo:neuronection_career_demo"
    )
    local -a ROLE_PAIRS=("career:$NEW_ROLE" "neuro_career:$NEW_ROLE")
    if [ $# -gt 0 ]; then SERVICE="$1"; shift; fi
    if [ $# -gt 0 ]; then CA=("$@"); fi

    # DOCKER_COMPOSE_CMD intentionally word-splits: "docker compose"/"docker-compose".
    # shellcheck disable=SC2086
    if ! $DOCKER_COMPOSE_CMD "${CA[@]}" up -d "$SERVICE" >/dev/null; then
        die "Could not start postgres to check legacy database names."
    fi

    # Probe the bootstrap roles: the new owner first (already-renamed and
    # fresh installs), then the legacy ones (old owner → old alternative →
    # admin).
    for _ in $(seq 1 30); do
        for ROLE in "$NEW_ROLE" career neuro_career admin; do
            # shellcheck disable=SC2086
            if $DOCKER_COMPOSE_CMD "${CA[@]}" exec -T "$SERVICE" \
                    psql -U "$ROLE" -d postgres -tAc "select 1" >/dev/null 2>&1; then
                CONNECTED="$ROLE"
                break 2
            fi
        done
        sleep 2
    done
    [ -n "$CONNECTED" ] || die "Cannot connect to postgres to check legacy database names — see docker/README.md → \"Renaming career_* / neuro_career_* → neuronection_*\"."

    _career_pg() {
        # shellcheck disable=SC2086
        $DOCKER_COMPOSE_CMD "${CA[@]}" exec -T "$SERVICE" \
            psql -U "$1" -d postgres -v ON_ERROR_STOP=1 "${@:2}"
    }

    # Pre-flight guard: refuse to start when a legacy name already coexists
    # with its replacement, or when two legacy roles claim the same
    # replacement — abort BEFORE the first rename instead of halfway through
    # it. Each name is renamed only when the new one is absent.
    local LEGACY_ROLE=""
    for PAIR in "${DB_PAIRS[@]}"; do
        OLD="${PAIR%%:*}"
        NEW="${PAIR#*:}"
        OLD_EXISTS="$(_career_pg "$CONNECTED" -tAc "select 1 from pg_database where datname='$OLD'")" || \
            die "Could not read pg_database while checking '$OLD'."
        [ "$OLD_EXISTS" = "1" ] || continue
        NEW_EXISTS="$(_career_pg "$CONNECTED" -tAc "select 1 from pg_database where datname='$NEW'")" || \
            die "Could not read pg_database while checking '$NEW'."
        if [ "$NEW_EXISTS" = "1" ]; then
            die "Both $OLD and $NEW exist — dump $OLD (scripts/backup.sh), restore it into $NEW, drop $OLD, then re-run."
        fi
    done
    for PAIR in "${ROLE_PAIRS[@]}"; do
        OLD="${PAIR%%:*}"
        NEW="${PAIR#*:}"
        OLD_EXISTS="$(_career_pg "$CONNECTED" -tAc "select 1 from pg_roles where rolname='$OLD'")" || \
            die "Could not read pg_roles while checking '$OLD'."
        [ "$OLD_EXISTS" = "1" ] || continue
        if [ -n "$LEGACY_ROLE" ]; then
            die "Both legacy roles $LEGACY_ROLE and $OLD exist and rename to the same $NEW — drop or rename one, then re-run."
        fi
        LEGACY_ROLE="$OLD"
        NEW_EXISTS="$(_career_pg "$CONNECTED" -tAc "select 1 from pg_roles where rolname='$NEW'")" || \
            die "Could not read pg_roles while checking '$NEW'."
        if [ "$NEW_EXISTS" = "1" ]; then
            die "Both roles $OLD and $NEW exist — resolve manually (drop or rename one) before re-running."
        fi
    done

    _career_pg "$CONNECTED" -c "DROP ROLE IF EXISTS $MIGRATOR;" >/dev/null 2>&1 || true

    for PAIR in "${DB_PAIRS[@]}"; do
        OLD="${PAIR%%:*}"
        NEW="${PAIR#*:}"
        OLD_EXISTS="$(_career_pg "$CONNECTED" -tAc "select 1 from pg_database where datname='$OLD'")" || \
            die "Could not read pg_database while checking '$OLD'."
        [ "$OLD_EXISTS" = "1" ] || continue
        _career_pg "$CONNECTED" -c "ALTER DATABASE \"$OLD\" RENAME TO \"$NEW\";" || \
            die "Renaming database $OLD → $NEW failed."
        echo -e "${GREEN}Renamed database $OLD → $NEW${NC}"
    done

    for PAIR in "${ROLE_PAIRS[@]}"; do
        OLD="${PAIR%%:*}"
        NEW="${PAIR#*:}"
        OLD_EXISTS="$(_career_pg "$CONNECTED" -tAc "select 1 from pg_roles where rolname='$OLD'")" || \
            die "Could not read pg_roles while checking '$OLD'."
        [ "$OLD_EXISTS" = "1" ] || continue
        # PostgreSQL refuses to rename the session's own user: go through a
        # throwaway superuser and drop it again as the renamed owner.
        # The A && B || die chain is deliberate fail-closed: the die must
        # fire when ANY step fails, including the final cleanup (SC2015).
        # shellcheck disable=SC2015
        _career_pg "$CONNECTED" -c "DROP ROLE IF EXISTS $MIGRATOR;" \
            && _career_pg "$CONNECTED" -c "CREATE ROLE $MIGRATOR LOGIN SUPERUSER;" \
            && _career_pg "$MIGRATOR" -c "ALTER ROLE $OLD RENAME TO $NEW;" \
            && _career_pg "$NEW" -c "DROP ROLE $MIGRATOR;" \
            || die "Renaming role $OLD → $NEW failed."
        echo -e "${GREEN}Renamed role $OLD → $NEW${NC}"
        # We may just have renamed the role we are connected as.
        if [ "$CONNECTED" = "$OLD" ]; then CONNECTED="$NEW"; fi
    done

    _career_pg "$CONNECTED" -c "DROP ROLE IF EXISTS $MIGRATOR;" >/dev/null 2>&1 || true
    unset -f _career_pg
}
