# Contributing

Want to improve Career Assistant? This page summarises the contribution
workflow. The canonical public guide is
[CONTRIBUTING.md](https://github.com/neuronection/career-assistant/blob/main/CONTRIBUTING.md);
follow it if this page and the root guide ever differ.

## Development setup

Prerequisites are Docker (for web development and pytest), Python 3.12+
and Node 26+. On a fresh clone, copy `.env.example` to `.env` and use
`./scripts/run-dev.sh` for the desktop development profile (SQLite) or
`./scripts/run-dev.sh --web` for the server profile with Postgres.
`./scripts/seed.sh` applies an idempotent starter catalog in web mode.
The first run installs backend dependencies into `backend/venv`; install
frontend dependencies with `npm ci` inside `frontend/`.

For the full local setup, commands and worktree workflow, read
[Development workflow](development.md).

## Before you open a pull request

Run the same checks CI runs:

```bash
cd backend && ./venv/bin/pytest tests/
cd backend && ./venv/bin/ruff check app tests && ./venv/bin/ruff format --check app tests
cd frontend && npm run build && npm run test -- --run
cd frontend && npm run lint
```

The backend pytest env file is not tracked: `./scripts/run-tests.sh`
bootstraps `backend/.env.test` from the tracked example, or copy it once
before running pytest directly. See [Testing](testing.md) for the
parallel database and fixture rules.

## Project conventions

These conventions are enforced in review and keep the codebase
coherent:

- **Structured over plain text.** AI outputs are validated into typed
  shapes; every AI call goes through the gateway and lands in the audit
  ledger. See [AI layer](ai-layer.md).
- **Reference the taxonomy by stable `key` slugs**, never display
  labels. See [Data model](data-model.md).
- **AI configuration lives in the database**, never in `AI_*`
  environment variables. See [Settings reference](../user/settings.md).
- **Secrets** never go into env files, code or logs; provider keys
  belong in the encrypted database column. See [Security model](security.md).
- **JSONB mutations** call `flag_modified` before commit.
- **Migrations**: schema changes need a hand-reviewed Alembic revision.
  See [Migrations](migrations.md).
- **Changelog**: user-visible changes add an entry under
  `## [Unreleased]` in
  [CHANGELOG.md](https://github.com/neuronection/career-assistant/blob/main/CHANGELOG.md);
  `scripts/check-changelog.sh` enforces it.
- **No code comments** unless they explain a non-obvious decision;
  public APIs get Google-style docstrings.

## Documentation

The manual lives under `docs/`, split into the [user guide](../user/README.md)
and this [developer guide](README.md), with navigation described by
[`docs/docs-tree.json`](https://github.com/neuronection/career-assistant/blob/main/docs/docs-tree.json).
Update the matching page in the same commit as a behaviour, schema, API
or UI change, and update `docs-tree.json` when you add, move or rename a
page. Every page has one `H1`, an opening paragraph and relative links
between docs; anything outside `docs/` is linked with an absolute GitHub
URL.

## Submitting

1. Fork or branch from `main`.
2. Keep each pull request focused — one feature or fix.
3. Include tests for behaviour changes (backend pytest, frontend
   vitest).
4. Update `CHANGELOG.md` when the change is user-visible.
5. Open the pull request against `main` and make sure CI is green.

Follow the commit and release-cut hygiene guidance in the root
[CONTRIBUTING.md](https://github.com/neuronection/career-assistant/blob/main/CONTRIBUTING.md).

## Security issues

Do not report vulnerabilities through public issues — follow the
private disclosure process in
[SECURITY.md](https://github.com/neuronection/career-assistant/blob/main/SECURITY.md).

## Related

- [Developer guide overview](README.md) — the map of the codebase
- [Development workflow](development.md) — local setup and commands
- [Testing](testing.md) — pytest, vitest, fixtures and parallel databases
- [Adding features](adding-features.md) — end-to-end recipes
- [Architecture overview](architecture.md) — how the pieces fit together
