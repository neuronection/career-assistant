# Development workflow

Local setup, the day-to-day loop, conventions and the verification gates.
The tracked [`AGENTS.md`](https://github.com/neuronection/career-assistant/blob/main/AGENTS.md) is the authoritative rule list —
this page is the working guide.

## Bootstrap

Use a fresh development checkout with Python 3.12+, uv, Node.js 26+ and npm. Docker with Compose v2 is needed for web development and database tests. Keep production credentials and data out of this checkout.

```bash
git clone https://github.com/neuronection/career-assistant.git career-dev
cd career-dev
cp .env.example .env
./scripts/run-dev.sh
```

The default starts the local SQLite profile without a login. It uses the desktop data directory, so use a separate OS account if you have a personal installation. The script prepares the workspace `.venv` with uv and installs frontend dependencies. Open <http://localhost:3100> or the API docs at <http://localhost:8100/docs>. Stop both processes with Ctrl+C.

For authenticated web development, run `./scripts/run-dev.sh --web` instead. It starts the development database if needed, applies migrations and runs the seed step. Use a trusted network because web development binds beyond loopback. The database services alone do not start the application.

For native packages, see [Desktop packaging](desktop-packaging.md). For a real server, use the [release installer](deployment.md#server-install-from-a-release-bundle).

Useful flags:

```bash
./scripts/run-dev.sh --mock-ai   # built-in mock AI provider (offline dev)
./scripts/run-dev.sh -h          # all flags
```

## The loop

| Task | Command |
|---|---|
| Backend tests | `./scripts/run-tests.sh` (or `cd backend && uv run pytest tests -q -n auto`) |
| Backend lint | `cd backend && uv run ruff check . && uv run ruff format --check .` |
| Types + ratchet | `cd backend && uv run mypy && uv run python ../scripts/check-mypy-ratchet.py` |
| Frontend build | `cd frontend && npm run build` |
| Frontend tests | `cd frontend && npm run test -- --run --coverage` |
| Frontend lint | `cd frontend && npm run lint` |
| E2E smoke | `./scripts/run-e2e.sh` |
| assistant-ui drift | `node scripts/audit-assistant-ui-usage.mjs ./frontend/src` |
| Dependency audit | `python scripts/check-dependency-audit.py` |
| Seed catalog | `./scripts/seed.sh` |
| Changelog gate | `./scripts/check-changelog.sh` |

Everything above must pass locally before a PR — CI runs the same steps and
all of them block (no advisory/`continue-on-error` steps). Floors, type pegs
and dependency exceptions are up-only; the process is documented in
[testing.md](testing.md#quality-gates-ci).

## Conventions that matter

- **Structured over plain text.** AI outputs must be pydantic-validated into
  typed JSONB shapes (`app/ai/schemas.py`), never free-form strings.
- **Reference the taxonomy by stable `key` slugs**, never display labels.
- **AI configuration lives in the database** (Settings → My AI Configuration
  for user scope; Settings → Instance AI Configuration for system scope).
  Never add `AI_*` environment variables.
- **JSONB mutations** need `flag_modified(obj, "field")` before commit.
- **Secrets** never go into env files, code or logs. AI keys belong in the
  encrypted DB column via `app/core/encryption.py`.
- **No code comments** unless they explain a non-obvious decision; public APIs
  get Google-style docstrings.
- **Migrations**: schema changes require an Alembic revision, reviewed by hand
  (see [migrations.md](migrations.md)).
- **No compatibility shims.** A read fallback for an old shape, a dual-write,
  a deprecated alias or a "legacy key tolerated" branch is rejected in
  review. When a shape changes, the old shape dies in the same commit (a
  migration folds the data if it matters at all).
- **An API client function ships with its first consumer.** `frontend/src/
  api/*` exports are surface, not inventory — `src/tests/apiSurface.test.ts`
  fails an export nothing imports; shared code between a client's own calls
  stays module-private.
- **Changelog**: user-visible changes add an entry under `## [Unreleased]` in
  `CHANGELOG.md` (CI-enforced).

## Concurrent sessions with git worktrees

The repo ships a worktree manager so several agent sessions can run at once
without fighting over ports, databases or `node_modules`:

```bash
./scripts/worktree.sh create <name> [--from <branch>]
./scripts/worktree.sh list
./scripts/worktree.sh remove <name> [--keep-branch]
./scripts/worktree.sh merge-back <name>   # ff-only into the primary checkout
```

One worktree = one branch = one dev-db compose project = one port block. The
ordinary scripts (`run-dev.sh`, `run-tests.sh`, `reset-test-db.sh`,
`run-e2e.sh`) are worktree-aware and use the worktree's own ports and
database. Merges are fast-forward only, so rebase/merge `main` before
`merge-back`.

## Releases

`main` is protected, so a release never pushes to it. A release is a PR plus a
tag created by CI **after** the merge:

1. On a `release/vX.Y.Z[-rc.N]` branch, `python3 scripts/version_manager.py
   set X.Y.Z-rc.N` (or `bump rc`) rewrites the version files (the README
   release badge is dynamic and updates from the GitHub release). Do **not**
   pass `--git`/`--push`: the tag belongs on the merged commit, not on the
   branch, and `--push` pushes `main` to every remote.
2. Commit the bump (with the `## [vX.Y.Z-rc.N]` changelog section), push the
   **branch** only, open the PR and wait for the required checks; squash-merge.
3. `git reset --hard origin/main` — a squash merge is not a fast-forward.
4. `.github/workflows/tag-release.yml` finishes the release: on the merged
   `main` it reads the version, requires the matching `## [vX.Y.Z-rc.N]`
   changelog section, creates the annotated tag on the merge commit, and
   dispatches `release.yml`. It runs on every `main` push, tags only when that
   push moved the version file named in `version_manager.toml`, and skips a
   tag that already exists. The workflow is a byte-identical family copy:
   change the family canonical and re-copy, never this repo's file alone.

Nothing else should create a release tag. Tags are immutable once pushed:
never move or re-create a published tag — the release artifacts are built from
it. If a tag was mistakenly created before the merge, leave it; fix forward.

Manual recovery for a tag whose dispatch was lost:

```bash
gh workflow run release.yml --ref vX.Y.Z-rc.N
```

## AI and scheduler in dev

- **Mock AI** is opt-in (`CAREER_MOCK_AI=1`, or `./scripts/run-dev.sh --mock-ai`).
  With it off, dev AI stays unconfigured and AI endpoints answer `503`.
- **`.env.test` sets `CAREER_SCHEDULER_ENABLED=false`** — the live loop never runs in
  tests. Drive it directly with `SchedulerService(db).tick()`.
- The gateway self-registers deterministic mock fixtures whenever a mock
  provider resolves (`ensure_mock_registry` in `app/ai/gateway.py`).

## Repo layout

```text
backend/    FastAPI app (app/), alembic/, tests/ (pytest), venv/
frontend/   React 18 + Vite + TypeScript SPA (src/)
docker/     compose taxonomy: dev-db, prod, standalone (nginx); Dockerfile; nginx confs
packaging/  PyInstaller spec + deb/AppImage build scripts (Windows exe via CI)
scripts/    run-dev.sh, run-tests.sh, run-docker.sh, update-docker.sh, seed.sh,
            worktree.sh, check-changelog.sh, check-ai-alignment.sh, lib/
assets/     canonical brand-kit matte 3D PNG renders (icon-512/192/32/16.png,
            favicon.ico, apple-touch-icon.png; no SVG logos; derived copies via scripts/sync-brand.sh)
docs/       this manual (user/ + dev/)
```

## Related

- [Testing](testing.md)
- [Architecture](architecture.md)
- [Adding features](adding-features.md)
