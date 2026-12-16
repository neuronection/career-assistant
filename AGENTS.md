# AGENTS.md — Career Assistant

**Career Assistant** — part of an assistant family: Health Assistant,
Course Assistant, Career Assistant.

Career-discovery platform for students: AI-generated/curated job catalog in a
family tree + relation graph, deep structured student profiles, university
PDF intake with admission baselines, AI + human job scoring, filtered
rankings, chatbot + contextual "Ask AI" buttons.

**Dual-mode product** (both first-class, both CI-covered): web/self-host
(Postgres + JSONB, Docker, `run-dev.sh`) and desktop (pywebview shell, SQLite
local profile, tray/background scheduler, `python -m careerassistant`, PyInstaller
packaging). Keep the schema dialect-aware (Postgres + SQLite verified) and
never break one mode while working on the other.

**Identity class D** (family identity-auth class): desktop initializes `auth_mode=open`
— implicit local owner + auto-provisioned Default profile, zero auth UI (an
`authenticated` desktop instance is an explicit initialization choice: login
at boot, registration off). Web is always authenticated and ships the family
user-management surface. Profiles are 1:N per user; `X-Profile-Id` is
ownership-checked (403 on mismatch, 400 when absent in web mode). Secrets
are separated per purpose (`SESSION`/`REFRESH`/`DATA` keys — never derived
from one another). Datastore: SQLite desktop / PostgreSQL web.

Stack mirrors the other Neuronection assistants: FastAPI (async SQLAlchemy +
Postgres JSONB + Alembic), React 18 + Vite + TS + Tailwind + Zustand,
pytest/vitest, ruff. Follow [CONTRIBUTING.md](CONTRIBUTING.md) and
[docs/dev/architecture.md](docs/dev/architecture.md) before a task; the repo-local
`dev/` holds only scratch notes and is gitignored.

## Repo map
```
├── backend/    # FastAPI app (app/), alembic/, tests/, venv/
├── frontend/   # React SPA (src/)
├── docker/     # dev-db compose (:5433/:6380), prod + standalone (nginx) compose, Dockerfile, nginx confs
├── scripts/    # run-dev.sh, run-docker.sh, update-docker.sh, check-changelog.sh,
│               # run-tests.sh, seed.sh, sync-brand.sh, lib-docker.sh
│               # (vendored bootstrap lib: scripts/lib/dev-common.sh — canonical in dev repo)
├── assets/     # canonical brand-kit matte 3D PNG renders (icon-512/192/32/16.png,
│               # favicon.ico, apple-touch-icon.png; no SVG logos; derived copies via sync-brand.sh)
└── dev/        # local-only scratch notes (gitignored)
```

## Shared UI library (assistant-ui)

`@neuronection/assistant-ui` is the **first-party shared UI library** of the
Neuronection assistants (published on npm), shared with study- and
health-assistant. Core rules:

- **Check the library first for NEW UI** — no new local copies of things
  the library already ships — the app is fully adopted: `components/ui/*`
  are library re-export shims and the drift audit is clean. Never
  reintroduce a local implementation; extend the library instead.
- First-party means mutable: if the API doesn't fit, change the library
  (two-app rule: a library change must build green in at least two family
  apps — the library's `scripts/verify-in-app.mjs` checks it in-app),
  never fork or wrap it.
- Styling via `--as-*` tokens / `data-as-*` only; this app's identity
  overrides live in its `theme.css` once wired.
- **App UI conventions: read `docs/dev/ui-conventions.md` before building or
  restyling any page** — full-bleed workspace pattern, shared
  `formPrimitives` controls, card pickers, motion system, drag feedback
  and the preview/testability contracts that keep every surface looking
  like one product (CV Studio is the reference implementation).

## Build & test
```bash
./scripts/run-dev.sh                                       # desktop dev: SQLite profile, backend :8100 + frontend :3100 (no Docker)
./scripts/run-dev.sh --web                                 # server dev: Postgres dev-db + login UI
docker compose -f docker/docker-compose.dev-db.yml up -d   # once — needed for --web and pytest
./scripts/run-tests.sh                                     # pytest: two passes — parallel-safe (xdist), then `serial` (tests/serial_allowlist.json)
./scripts/run-tests.sh --changed [base]                    # iteration only: tests importing the changed app modules + awareness set
cd backend && uv run pytest tests -q -n auto           # Postgres profile only; SQLite: ./scripts/run-tests.sh
cd backend && uv run ruff check . && uv run ruff format --check .
cd frontend && npm run build && npm run test -- --run
```

**Test env bootstrap**: `backend/.env.test` is untracked — only
`backend/.env.test.example` ships. The first `./scripts/run-tests.sh`
run copies the example into place automatically; existing checkouts keep their
local file.

**Worktree testing gotcha**: the direct `uv run pytest` above is equivalent
only in the primary checkout. In a linked worktree it binds the
pytest/settings defaults — i.e. the shared primary Postgres on :5433 (and
its plain, not-auto-migrated test database) — instead of the worktree's
own dev-db, silently testing the wrong database. The worktree-correct
invocations are `./scripts/run-tests.sh` (it swaps
`CAREER_DATABASE_URL=$DATABASE_URL_TEST` from `.env.wt.local`) or
`set -a && source .env.wt.local && set +a && export
CAREER_DATABASE_URL="$DATABASE_URL_TEST"` before pytest. Sourcing
`.env.wt.local` alone is wrong: it exports the *dev* URL.

Parallel tests (pytest-xdist): `PYTEST_XDIST_WORKERS=N` overrides the
worker count, `PYTEST_XDIST=0` opts out. Each xdist worker gets its OWN
database — `neuronection_career_test_gw0`… (created + migrated automatically by
`tests/xdist_routing.py` before the app engines exist), so never hand-run
migrations for a `-n` run. SQLite workers write isolated files and
data/upload trees under `backend/tests/_xdist/<worker>/` (gitignored); the
SQLite (desktop profile) lane runs two passes — `-m "not serial"` in
parallel (two shards in CI), then `-m serial` sequentially — because a few
tests are not parallel-safe there (they carry the `serial` marker and a
`tests/serial_allowlist.json` entry). Serial runs keep plain
`neuronection_career_test` and need their one-shot `alembic upgrade head` as before.
Test isolation is dialect-split: Postgres wraps each test in one outer
transaction and rolls it back, while SQLite truncates between tests and
runs test/request sessions in short (autocommit) transactions. The
identity stores (`app/auth/stores.py`) commit through their own
sync-engine connection, so a suite-long transaction on SQLite would hold
the single write lock (bridge writes die with "database is locked") and
pin a WAL read snapshot (bridge commits invisible → stale assertions).

Migrations: alembic revision ids are plain sequential (`0001`…; file
names add a slug). `env.py` reads `settings.CAREER_DATABASE_URL`, so applying
to the test DB needs an explicit override:
`CAREER_DATABASE_URL="postgresql+asyncpg://neuronection_career_owner:career_dev_pw@127.0.0.1:5433/neuronection_career_test" uv run alembic upgrade head`
(an `upgrade head` on an already-migrated DB is a silent no-op — after
regenerating a baseline, drop+recreate instead).

## Conventions
- **No backwards compatibility (no-BC).** There are no users to migrate:
  a read fallback for an old shape, a dual-write, a deprecated alias or a
  "legacy key tolerated" branch is rejected in review. When a shape
  changes, the old shape dies in the same commit — a migration folds the
  data if it matters at all. (The last shims were swept;
  `0052` is the clean schema break.)
- **Feature registry is law for user-facing surfaces**: every surface
  gets a `frontend/src/config/features.json` entry (omit = `on`) and a
  README **Feature status** row — gate truth: the row is required for
  EVERY registry key, not only special states; a `beta` state
  additionally requires a `scripts/ui-capture/scenes.mjs` tour scene
  (`hidden` forbids one) — the agreement is gated by
  `tests/test_docs_claims.py` (which also pins
  documented routes in `docs/user/*` to real routes). Documented routes
  must be backticked or markdown-linked to be checked; a redirect target
  is never documented as a page.
- **Structured over plain text**: AI outputs are pydantic-validated into
  typed JSONB shapes; reference taxonomy by stable `key` slugs, never labels.
- **An API client function ships with its first consumer**: exports in
  `frontend/src/api/*` are surface, not inventory —
  `frontend/src/tests/apiSurface.test.ts` fails an export that nothing
  under `src/` imports, and code a client shares between its own calls
  stays module-private.
- **No comments unless requested**; Google-style docstrings on public APIs.
- E2E posting-grounded specs reuse `e2e/seed_posting.py` (idempotent
  deterministic `E2E00001`) — never hand-seed postings per spec.
- JSONB mutations need `flag_modified(obj, "field")` before commit.
- AI calls always go through `app.ai.gateway.ainvoke_structured` (audited in
  `ai_generations`). AI config is DB-only via Settings → AI Configuration —
  never add AI_* env vars. The mock provider is dev/test-only and opt-in via
  `CAREER_MOCK_AI=1` (an infra knob, not AI config; `./scripts/run-dev.sh --mock-ai`,
  `.env.test` sets it for pytest, `./scripts/run-e2e.sh` sets it for the
  smoke suite, which also needs `CAREER_RATELIMIT_AI=0` — the gateway's per-user
  AI limiter is keyed on that value, not `CAREER_RATELIMIT_ENABLED`) — off by
  default, mock rows are invisible to resolution without it; production
  starts unconfigured (503 until an admin configures a provider) and
  blocks the mock regardless. Whenever a mock provider resolves, the
  gateway self-registers the deterministic fixtures (`ensure_mock_registry`
  in `app/ai/gateway.py`; builders live in `app/ai/mock_chat.py`).
- **Extension points are registries**: posting sources only via the
  connector SDK (`app/extensions/`, entry-point group
  `career_assistant.connectors`, admin allowlist for plugins); periodic
  work only via the scheduler (`app/services/scheduler/`, triggers via
  `career_assistant.scheduler_triggers`) — the scheduler decides WHEN and
  only enqueues jobs; notifications always emit through
  `NotificationService.emit` (single funnel; replaces storage,
  keeps the funnel).
- **A shipped feature updates `docs/capabilities.json` (family contract:
  `contracts/product-capabilities.schema.json`) in the same change.**
- `CAREER_SCHEDULER_ENABLED=false` in `.env.test` — the live loop never runs in
  tests; drive `SchedulerService(db).tick()` directly.
- PDF engine: `requirements-pdf.txt` + `playwright install
  chromium --only-shell`. The printed PDF is the page-count truth
  (`cv_pdf_service.measure_pages` — count via pypdfium2, never clamped,
  page images rasterized from the PDF for vision critique). Linux desktop
  packages bundle the headless shell; the Windows exe uses the system
  Edge/Chrome channels; `run-dev.sh` bootstraps it. Without an engine,
  export answers 503 (print-view fallback) and page counts are flagged
  `unverified` — capability detection, never a hard dependency. Probe a
  frozen app with `careerassistant enginecheck`.
- Update `CHANGELOG.md` under `## [Unreleased]` for user-visible changes
  (CI-enforced on PRs via `scripts/check-changelog.sh`).
- **No private-integration mentions in tracked files**: ids, dependency
  names or repository names of unpublished integrations never appear in
  code, docs, changelog, tests or fixtures —
  `backend/tests/test_no_private_integration_mentions.py` fails the
  suite on them (legal separation; the full law lives in the private
  family dev repo).
- **Gates block and only tighten**: coverage floors, the mypy
  per-package peg (`[tool.career-mypy-ratchet]`), the dependency-audit
  allowlist and the skip allowlist (`tests/skip_allowlist.json`) move in one
  direction only — no `continue-on-error`, no cron-only gates. Policy +
  exception process: `docs/dev/testing.md` → "Quality gates (CI)".
- Always test before commit: backend pytest + ruff, frontend build + vitest.
- Never push to a remote unless explicitly asked.
