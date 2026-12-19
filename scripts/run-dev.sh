#!/bin/bash
# Career Assistant — development entrypoint (uniform family interface).
#
# Desktop-first (ADR-0023): the default mode mirrors the shipped desktop
# app — the local SQLite profile (platform data dir, as bootstrapped by
# `python -m careerassistant`) + desktop identity — then backend :8100
# (uvicorn --reload) + frontend :3100 (vite) as one honcho group
# (Procfile.dev). Because this browser/Vite stack has no pywebview bridge
# for the one-time desktop code, dev boots `CAREER_AUTH_MODE=authenticated`
# (login/register UI; the first registered user becomes admin). Only the
# native pywebview window (`python -m careerassistant`) uses open-desktop
# DIM; an existing open profile is refused here with reset guidance. In a
# linked git worktree the ports come from .env.wt.local
# (scripts/lib/worktree-env.sh), so concurrent sessions never collide. A
# single Ctrl+C stops everything; if any process dies honcho exits loud.
# No Docker needed.
# Desktop dev binds loopback only (127.0.0.1) — the shell-less API must
# never face the network; `--web` keeps the 0.0.0.0 LAN binding.
#
# Both dev modes export CAREER_PUBLIC_URL to the browser-facing Vite origin
# (`http://localhost:3100` by default) for the auth-kit refresh same-origin
# check; the Vite proxy preserves Host so desktop-identity refresh accepts
# the loopback Origin. Override CAREER_PUBLIC_URL for a LAN/other host.
#
# ./scripts/run-dev.sh --web switches to server/web dev (the pre-0023
# behavior, unchanged): Postgres dev DB (docker compose, :5433) + server
# identity (login/register UI), alembic migrations + scripts/seed.sh.
#
# Usage:
#   ./scripts/run-dev.sh                  # desktop dev (SQLite, login/register)
#   ./scripts/run-dev.sh --web            # server dev (Postgres + auth)
#   ./scripts/run-dev.sh --force          # free backend/frontend ports first
#   ./scripts/run-dev.sh --force-stop     # stop all career dev processes, exit
#   ./scripts/run-dev.sh --reset [--yes]  # desktop: wipe the local SQLite
#                                         # profile (db + uploads; backups
#                                         # kept); --web: wipe the dev DB
#                                         # volume — destructive; confirmation
#                                         # prompt, --yes to skip it
#   ./scripts/run-dev.sh --no-bootstrap   # skip venv/deps bootstrap, just start
#   ./scripts/run-dev.sh --no-migrate     # skip schema setup: desktop skips
#                                         # the `careerassistant seed`
#                                         # bootstrap, web skips alembic
#                                         # (web seed still runs)
#   ./scripts/run-dev.sh --mock-ai        # opt in to the built-in mock AI
#                                         # provider (CAREER_MOCK_AI=1) so AI features
#                                         # work offline; default is off (AI
#                                         # endpoints 503 until a real provider
#                                         # is configured in Settings)
#   ./scripts/run-dev.sh backend          # extra args pass through to honcho
#   ./scripts/run-dev.sh -h | --help      # print this help and exit
#
# Everything runs through uv (root workspace .venv) — never the system
# Python (PEP 668).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPT_PATH="$SCRIPT_DIR/$(basename "${BASH_SOURCE[0]}")"
cd "$SCRIPT_DIR/.."
# shellcheck source=scripts/lib/dev-common.sh
source scripts/lib/dev-common.sh
# shellcheck source=scripts/lib/worktree-env.sh
source scripts/lib/worktree-env.sh
dc_wt_load

BACKEND_PORT="${BACKEND_PORT:-8100}"
FRONTEND_PORT="${FRONTEND_PORT:-3100}"
DB_PORT="${POSTGRES_PORT:-5433}"
export BACKEND_PORT FRONTEND_PORT
export CA_API_PROXY="${CA_API_PROXY:-http://127.0.0.1:$BACKEND_PORT}"
export VITE_PORT="$FRONTEND_PORT"

DEV_DB_COMPOSE="docker/docker-compose.dev-db.yml"

RESET=0
RESET_ARGS=()
NO_BOOTSTRAP=false
NO_MIGRATE=false
WEB=false
while [[ "$#" -gt 0 ]]; do
  case "$1" in
    --force-stop)
      dc_pkill "honcho start -f Procfile.dev"
      dc_pkill "uvicorn app.main:app"
      dc_pkill "vite.*--port $FRONTEND_PORT"
      dc_kill_port "$BACKEND_PORT"
      dc_kill_port "$FRONTEND_PORT"
      dc_ok "All Career Assistant dev processes stopped."
      exit 0
      ;;
    --force)
      dc_kill_port "$BACKEND_PORT"
      dc_kill_port "$FRONTEND_PORT"
      ;;
    --reset) RESET=1 ;;
    --yes) RESET_ARGS+=(--yes) ;;
    --no-bootstrap) NO_BOOTSTRAP=true ;;
    --no-migrate) NO_MIGRATE=true ;;
    --web) WEB=true ;;
    --mock-ai)
      export CAREER_MOCK_AI=1
      dc_warn "mock AI provider enabled (CAREER_MOCK_AI=1) — scores/rationales are synthetic"
      ;;
    -h|--help) dc_help "$SCRIPT_PATH" ;;
    *) break ;;
  esac
  shift
done

if [[ "$RESET" -eq 0 && ${#RESET_ARGS[@]} -gt 0 ]]; then
  dc_die "--yes only makes sense together with --reset"
fi

if [[ ! -f .env ]]; then
  cp .env.example .env
  dc_warn "created .env from .env.example — review it before first run"
fi

if [[ "$NO_BOOTSTRAP" = false ]]; then
  dc_step "preparing backend environment"
  uv sync --extra pdf
  dc_ensure_node_deps frontend npm
fi

if [[ "$WEB" = true ]]; then
  # Server/web dev — the pre-ADR-0023 behavior, unchanged. Explicit env
  # beats .env (pydantic: OS environment wins over env_file), so the mode
  # is deterministic regardless of what .env pins. Keeps the historical
  # LAN binding (device testing); the identity is server + authenticated.
  export CAREER_IDENTITY_MODE=server
  export CAREER_AUTH_MODE="${CAREER_AUTH_MODE:-authenticated}"
  : "${CAREER_DATABASE_URL:=postgresql+asyncpg://neuronection_career_owner:career_dev_pw@127.0.0.1:$DB_PORT/neuronection_career}"
  export CAREER_DATABASE_URL
  export CA_DEV_HOST="${CA_DEV_HOST:-0.0.0.0}" CA_VITE_HOST="${CA_VITE_HOST:-0.0.0.0}"
  DEV_PUBLIC_HOST="$CA_VITE_HOST"
  if [[ "$DEV_PUBLIC_HOST" == "0.0.0.0" || "$DEV_PUBLIC_HOST" == "::" ]]; then
    DEV_PUBLIC_HOST="localhost"
  fi
  export CAREER_PUBLIC_URL="${CAREER_PUBLIC_URL:-http://${DEV_PUBLIC_HOST}:${FRONTEND_PORT}}"
  dc_info "web mode     → identity: server, database: postgres @127.0.0.1:$DB_PORT, bind: $CA_DEV_HOST, public: $CAREER_PUBLIC_URL"
else
  # Desktop dev (ADR-0023): export exactly what the desktop entrypoint
  # (`python -m careerassistant` → app.local.bootstrap_environment) would
  # setdefault — local SQLite profile + desktop identity. Resolving the
  # data dir through app.local keeps dev on the same platform-default
  # profile the installed desktop app uses.
  #
  # The shell-less desktop API is UNGATED (no cookie shell gate without a
  # native shell to deliver the bootstrap code) and has no pywebview
  # bridge for DIM: boot authenticated so the login/register UI is usable
  # (first user becomes admin). An existing open desktop profile is
  # refused by the backend with reset/compatibility guidance. It must
  # bind loopback only, like the shipped desktop app's server.
  CAREER_DATA_DIR="$(cd backend && uv run python -c 'from app.local import default_data_dir; print(default_data_dir())')"
  export CAREER_DATA_DIR
  export CAREER_IDENTITY_MODE=desktop
  export CAREER_AUTH_MODE="${CAREER_AUTH_MODE:-authenticated}"
  export CAREER_DATABASE_URL="sqlite+aiosqlite:///$CAREER_DATA_DIR/career-assistant.db"
  export CAREER_UPLOAD_DIR="$CAREER_DATA_DIR/uploads"
  export CA_DEV_HOST="${CA_DEV_HOST:-127.0.0.1}" CA_VITE_HOST="${CA_VITE_HOST:-localhost}"
  DEV_PUBLIC_HOST="$CA_VITE_HOST"
  if [[ "$DEV_PUBLIC_HOST" == "0.0.0.0" || "$DEV_PUBLIC_HOST" == "::" ]]; then
    DEV_PUBLIC_HOST="localhost"
  fi
  export CAREER_PUBLIC_URL="${CAREER_PUBLIC_URL:-http://${DEV_PUBLIC_HOST}:${FRONTEND_PORT}}"
  dc_info "desktop mode → identity: desktop, auth: $CAREER_AUTH_MODE, database: $CAREER_DATABASE_URL, bind: $CA_DEV_HOST, public: $CAREER_PUBLIC_URL"
  #
  # honcho re-applies the repo .env OVER our exports in the child env
  # (`e.update(p.env)`) — its CAREER_DATABASE_URL/POSTGRES_*/CAREER_REDIS_URL are the
  # WEB dev values and would silently point the desktop server at
  # Postgres. Its relative CAREER_UPLOAD_DIR=uploads would likewise split
  # the object store (`backend/uploads`) from the desktop profile's
  # `$CAREER_DATA_DIR/uploads` that the seed bootstrap writes, so the
  # server would lose every stored pack archive. Filter them out into a
  # dedicated env file for honcho (-e).
  DEV_ENV_FILE=".env.dev-desktop.local"
  grep -vE '^(CAREER_DATABASE_URL|CAREER_UPLOAD_DIR|CAREER_AUTH_MODE|CAREER_PUBLIC_URL|POSTGRES_[A-Z_]+|CAREER_REDIS_URL)=' .env \
    > "$DEV_ENV_FILE" || true
  dc_info "env file    → $DEV_ENV_FILE (web-only keys filtered out)"
fi

dc_start_dev_db() {
  if dc_port_in_use "$DB_PORT"; then
    return 0
  fi
  dc_step "starting dev DB (postgres :$DB_PORT, redis :6380)"
  # --env-file: compose interpolates ${POSTGRES_*} from the *project*
  # directory's .env — root .env is the live env (legacy docker/.env is the
  # migration fallback) — and would initialize a fresh dev volume with the
  # prod password while run-dev.sh connects with the root .env's. Pin the
  # interpolation to the dev env file; shell exports (worktree.sh) still
  # win over it.
  docker compose --env-file .env -f "$DEV_DB_COMPOSE" up -d
  for _ in $(seq 1 30); do
    if docker ps --filter "name=career-postgres" --filter "health=healthy" --format '{{.Names}}' | grep -q career-postgres; then
      dc_ok "Dev DB is healthy."
      return 0
    fi
    sleep 1
  done
  dc_die "dev DB did not become healthy within 30s — check: docker compose -f $DEV_DB_COMPOSE logs postgres"
}

dc_migrate() {
  if [[ "$NO_MIGRATE" = true ]]; then
    dc_warn "skipping alembic upgrade (--no-migrate)"
    return 0
  fi
  dc_step "checking the dev datastore schema"
  (cd backend && uv run python -m careerassistant preflight) \
    || dc_die "the dev database predates this release's schema — recreate it with: ./scripts/run-dev.sh --reset --web --yes"
  dc_step "applying backend migrations"
  (cd backend && PYTHONPATH="$(pwd)" uv run alembic upgrade head) || dc_die "alembic upgrade failed — see output above"
}

dc_bootstrap_desktop() {
  # The desktop boot path exactly: datastore break guard + migrations + the
  # idempotent reference banks, against the local SQLite profile.
  if [[ "$NO_MIGRATE" = true ]]; then
    dc_warn "skipping desktop migrations + seed (--no-migrate)"
    return 0
  fi
  dc_step "applying desktop migrations + reference banks (SQLite profile)"
  (cd backend && uv run python -m careerassistant seed) \
    || dc_die "desktop bootstrap failed — see output above"
}

dc_ensure_pdf_engine() {
  # Plan 76: dev parity with the desktop bundles — the printed-PDF page
  # count (polish gate, lint, export) needs playwright + the Chromium
  # headless shell. Offline-tolerant: degrade with a warning, never block.
  dc_step "ensuring the PDF engine (playwright + chromium headless shell)"
  if ! (cd backend && uv run python -c "import playwright") >/dev/null 2>&1; then
    uv sync --extra pdf \
      || { dc_warn "playwright install failed — PDF export/page counts degrade to estimates"; return 0; }
  fi
  if ls "$HOME/.cache/ms-playwright"/chromium_headless_shell-* >/dev/null 2>&1; then
    return 0
  fi
  (cd backend && uv run playwright install chromium --only-shell) \
    || dc_warn "chromium download failed — PDF export/page counts degrade to estimates (offline?)"
}

dc_reset_web() {
  dc_kill_port "$BACKEND_PORT"
  dc_kill_port "$FRONTEND_PORT"
  if [[ ${RESET_ARGS[*]} != *--yes* ]]; then
    dc_warn "This will DELETE the dev database volume (career-assistant-dev_career_postgres_data) and all local dev data."
    read -r -p "Type 'reset' to continue: " reply
    [[ "$reply" == "reset" ]] || dc_die "aborted"
  fi
  dc_step "stopping dev DB containers and removing volumes"
  docker compose --env-file .env -f "$DEV_DB_COMPOSE" down -v
}

dc_reset_desktop() {
  dc_kill_port "$BACKEND_PORT"
  dc_kill_port "$FRONTEND_PORT"
  if [[ ${RESET_ARGS[*]} != *--yes* ]]; then
    dc_warn "This will DELETE the local desktop SQLite profile and all its data:"
    dc_warn "  $CAREER_DATA_DIR (career-assistant.db + uploads; backups are kept)"
    read -r -p "Type 'reset' to continue: " reply
    [[ "$reply" == "reset" ]] || dc_die "aborted"
  fi
  dc_step "removing the local desktop SQLite profile"
  rm -f "$CAREER_DATA_DIR/career-assistant.db" \
        "$CAREER_DATA_DIR/career-assistant.db-wal" \
        "$CAREER_DATA_DIR/career-assistant.db-shm"
  rm -rf "$CAREER_DATA_DIR/uploads"
}

if [[ "$RESET" -eq 1 ]]; then
  if [[ "$WEB" = true ]]; then dc_reset_web; else dc_reset_desktop; fi
fi

if [[ "$WEB" = true ]]; then
  dc_start_dev_db
  dc_migrate
fi
dc_ensure_pdf_engine

if [[ "$WEB" = true ]]; then
  dc_step "seeding taxonomy + starter job catalog (idempotent)"
  bash scripts/seed.sh || dc_die "seeding failed — see output above"
else
  dc_bootstrap_desktop
fi

dc_check_port_free "$BACKEND_PORT" "backend"
dc_check_port_free "$FRONTEND_PORT" "frontend"

dc_info "Starting Career Assistant dev group (backend :$BACKEND_PORT, frontend :$FRONTEND_PORT)"
dc_info "Press Ctrl+C to stop all services."
if [[ "$WEB" = true ]]; then
  dc_exec_honcho Procfile.dev "$@"
else
  # -e: honcho must load the FILTERED env file, not the repo .env whose
  # web-only CAREER_DATABASE_URL/POSTGRES_*/CAREER_REDIS_URL would override the desktop
  # exports above (honcho applies env-file values over the inherited env).
  dc_exec_honcho Procfile.dev -e "$DEV_ENV_FILE" "$@"
fi
