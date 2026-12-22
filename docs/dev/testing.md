# Testing

Career Assistant is covered by backend **pytest** (async, httpx) and frontend
**vitest** (testing-library). The suite is the gate: run it before every
commit.

## Backend

```bash
./scripts/run-tests.sh                               # default: both lanes (parallel-safe, then serial)
cd backend && uv run pytest tests -q -m "not serial" -n auto   # direct: parallel-safe lane only
```

On the SQLite desktop profile a bare `uv run pytest tests -q -n auto` over the
whole suite trips the `serial` guard — those tests are wall-clock-bound there
and must not run concurrently. On Postgres the marker is inert, so the whole
suite may run in the pool.

### Fast iteration (never a gate)

CI and the merge gate always run the full suite; these shortcuts are for the
loop between commits and are not wired into CI:

```bash
./scripts/run-tests.sh --changed                # tests importing the changed app modules + always-run set
./scripts/run-tests.sh --changed origin/main    # diff against an explicit base
./scripts/run-tests.sh tests/test_jobs.py       # one module
cd backend && uv run pytest tests -q -m "not serial" -n auto --lf -k "posting or cv"
```

`--changed` takes `git diff <base>...HEAD` plus uncommitted/untracked files
and selects:

- test modules whose static imports name a changed `app.*` module **or any
  parent package below `app`** (`backend/app/a/b.py` matches imports of
  `app.a.b` and `app.a`; a bare `app` import is not treated as proof that the
  submodule loads);
- a changed `backend/tests/test_*.py` itself;
- the always-run set: `test_quality_gates`, `test_docs_claims`,
  `test_config_contract`, `test_test_harness`, `test_ci_shards`,
  `test_ci_selection`, `test_no_private_integration_mentions`.

A changed `backend/alembic/**`, `backend/pyproject.toml`, the repo-root
`pyproject.toml`, `uv.lock`, `contracts/**`, `docs/user/**`, `docs/dev/**`,
`docs/capabilities.json`, `docs/docs-tree.json`, `README.md`, `backend/tests/conftest.py`,
`backend/tests/seed_pack_fixture.py`, `.github/workflows/ci.yml`,
`frontend/src/App.tsx`, `frontend/src/config/features.json`, any `scripts/**`,
`docker/**` or `packaging/**` file, any test-support file, or any unmapped
backend path prints its reason and selects the full suite. Repo-root `assets/`
is deliberately not a trigger: no backend test reads the canonical brand SVGs
(`test_spa` builds its own `dist/assets`). A changed app module that no test
imports, and any path no rule claims, prints a warning and keeps the always-run
set — selection never silently drops a change. Dynamic imports (`importlib`,
monkeypatched module strings) are not visible to the static scan.

`scripts/changed-paths.py` classifies a diff into backend/frontend/docs/infra
classes and fails closed on unknown paths. Its backend-read set is derived
from what `backend/tests` actually reads — `README.md`, the other repo-root
docs the whole-tree mention scan reads (`CHANGELOG.md`, `CONTRIBUTING.md`,
`SECURITY.md`, `CODE_OF_CONDUCT.md`, `AGENTS.md`, `LICENSE`),
`frontend/src/App.tsx`, `frontend/src/config/features.json`,
`docs/capabilities.json`, `contracts/`, `docker/`, `packaging/` and the CI
workflows — and a regression test scans the test sources for those literals.
It **never certifies a backend skip**: `tests/test_no_private_integration_mentions.py`
reads every tracked file, so no non-empty diff is provably backend-disjoint,
and the tool reports that reason instead of a false green. It is **not wired
into any workflow**: a skipped required check would be a false green, so
path-aware CI skipping stays a deferred ruleset decision.

`.env.test` (loaded by the test config) pins the test environment:

```bash
CAREER_APP_ENV=test
CAREER_DATABASE_URL=...neuronection_career_test
CAREER_RATELIMIT_ENABLED=false
CAREER_SCHEDULER_ENABLED=false
BCRYPT_ROUNDS=4
CAREER_RATELIMIT_AI=0
CAREER_MOCK_AI=1
```

Key points:

- **The scheduler loop never runs in tests.** `CAREER_SCHEDULER_ENABLED=false`; drive
  it directly with `SchedulerService(db).tick()`.
- **Mock AI is on** (`CAREER_MOCK_AI=1`), so AI-dependent tests are deterministic and
  offline. The gateway self-registers mock fixtures when a mock provider
  resolves.
- **Rate limiting is off** (`CAREER_RATELIMIT_ENABLED=false`; the auth-kit's own
  auth limits are reset per test). Passwords hash at the family bcrypt
  floor (12 rounds — the kit enforces it).
- **Auth sessions are real kit sessions**: `tests/conftest.py` mints
  cookie + CSRF + bearer headers (`auth_headers`, `register_user`,
  `session_headers`) through the installed kit; identity rows live in the
  kit's committed store and are wiped per test (`clean_identity`), while
  domain data rides the per-test transaction rollback (`clean_db`).

### Parallel databases (pytest-xdist)

Parallel runs are the default. Each worker gets its **own** database —
`neuronection_career_test_gw0`, `neuronection_career_test_gw1`, … — and its
own data/upload trees under `backend/tests/_xdist/<worker>/{data,uploads}`,
created and migrated automatically by `tests/xdist_routing.py` **before** the
app's engines exist. This removes cross-worker contention and makes the
real-Alembic migration tests safe to distribute.

- Never hand-run migrations for an `-n` run; the routing bootstrap does it.
- **SQLite workers** (the desktop profile) write isolated files and state
  trees under `backend/tests/_xdist/<worker>/` (gitignored).
- **Two lanes, sharded in CI.** `./scripts/run-tests.sh` runs
  `pytest -m "not serial" -n <workers> --dist loadfile` and then
  `pytest -m serial` in one process. CI splits the parallel pass into two
  count-balanced (by file) matrix jobs; each shard runs at
  `-n 4 --dist loadfile`, which balances the tail inside the shard. The
  `backend-sqlite-gate` job then runs the serial pass once over the whole
  tree, after downloading the shard coverage and merging the shard skip
  observations, and closes with `coverage combine` + one
  `coverage report --fail-under=79 --skip-covered` (the floor lives only in
  that step, never inside a selectable pass). A separate
  `backend-sqlite-checks` job with no `needs` overlaps the shards with the
  tree-only gates — partition integrity (`--collect-only` ×3 with
  `-o addopts=""`; the parallel and serial node-id sets must cover the full
  collection exactly once, and an empty serial selection exits 5), the
  spawner teardown gate and `-m contract` — so they are not serialised
  behind the matrix. The Postgres lane follows the same shape: two shards plus
  a `backend-checks` job (tracing, contract, OpenAPI diff, mypy, type ratchet,
  pip-audit) that `backend-gate` needs, so the protected `Backend (ruff +
  pytest)` context still subsumes every static gate while the gate itself only
  downloads, combines and reports coverage. A test is marked `serial` only when it
  is not parallel-safe on the SQLite desktop profile (a child-process
  wall-clock barrier, or an asserted elapsed bound), and every marked test
  needs an entry in `tests/serial_allowlist.json` naming its criterion
  (`H2`/`H3`), the live `path:line` resource that justifies it, and why — a
  marker without an entry, and an entry matching nothing on a full run, both
  fail. The marker is SQLite-profile-scoped; the Postgres lane keeps these
  tests in its parallel pool.
- **The guard is SQLite-only.** Collecting a `serial`-marked test with
  `-n > 1` on the SQLite profile fails: a single-process/collection session
  raises at collection, and an xdist run fails each item in
  `pytest_runtest_setup`, both with a message naming `-m "not serial"` and the
  separate serial pass (or `./scripts/run-tests.sh`). A selection that
  excludes the marker (`-m "not serial"`, including composed forms such as
  `not (serial or benchmark)`) is exempt from the collection-time check —
  pytest deselects those items after collection, so a serial-excluding
  `--collect-only` is legitimate. `-n 1`/`-n 0` and the Postgres lane never
  trip the guard.
- **The `serial` pass is the final lane.** It fails closed when the
  `not serial` pass left no observations (`tests/_xdist/skip_observations.json`),
  so a partial run must go through `./scripts/run-tests.sh` or pass
  `--no-skip-wall` (which skips the skip-wall completeness half only).
- **The Postgres lane restores the same completeness check.** Its shards run
  without `-m`, record their skips under the empty lane, and
  `backend-gate` merges them (`check-test-shards.py --merge-observations
  --lane ""`) before `scripts/check-skip-wall.py --dialect postgres --lane ""`
  asserts every `when: always` Postgres entry fired. A collection session
  never writes the journal, so the gate's `--collect-only` steps cannot
  clobber the shard union.
- **The shard JUnit union is verified, not just uploaded.** Each gate downloads
  the whole-tree node manifest produced by the global partition step (shard 1
  on Postgres, `backend-sqlite-checks` on SQLite) and runs
  `check-test-shards.py --verify-junit` over the shard reports (plus the SQLite
  serial lane's report): every collected file's case count must be executed
  exactly once, and the union total must match the collection. A shard is a set
  of whole files (`--dist loadfile` never splits one), so a file's tests can
  only be lost or doubled as a unit — per-file equality is the meaningful
  invariant, and pytest node ids are not reconstructable from JUnit's
  `classname`/`name` without ambiguity (parameters, classes, dynamic ids). JUnit
  counts skipped cases, so a lost file is a shortfall and a duplicated
  assignment an overrun. The gate itself needs no database service.
- `PYTEST_XDIST_WORKERS=N` overrides the worker count (read by
  `./scripts/run-tests.sh`); `PYTEST_XDIST=0` opts out of both lanes and uses
  the plain `neuronection_career_test` database (which needs its one-shot
  `alembic upgrade head`).

```bash
cd backend && PYTEST_XDIST=0 uv run pytest tests -q   # one serial pass (whole suite)
PYTEST_XDIST_WORKERS=4 ./scripts/run-tests.sh          # four workers, both lanes
```

`PYTEST_XDIST_WORKERS` is read by `./scripts/run-tests.sh`, not by pytest; a
direct SQLite `-n` run needs `-m "not serial"` and its own serial pass.

### Golden/calibration fixtures and changed-area xdist

- The posting-mapping golden corpus's **case meaning** is pinned by
  `tests/test_posting_mapping_fixture_integrity.py` and the committed
  case/job manifests. A metric change may re-tune **filler counts only**,
  with the `posting_mapping_fixture_delta.json` old→new table and the
  untouched-corpus numbers committed; never edit a case's labels, expected
  job/family/outcome, skills or semantic oracle to make a change pass.
- The calibration harness imports the production pure scorer
  (`app/services/postings/mapping_score.py`), and the committed report is
  byte-reproduced by a test; keep both in lockstep.
- A changed-area xdist set is not "green" from one run: repeat it (3×). A
  lazy relationship touched from an async endpoint (e.g. `Job.family`)
  throws `MissingGreenlet` under xdist — eager-load it (`selectinload`) and
  force a fresh identity map in the test (`expire_all`).

### Writing backend tests

- Use the async fixtures in `tests/conftest.py`; every test runs inside a
  transaction that is rolled back, so tests are isolated.
- After an API call writes through its own session, the test session's
  cached rows are stale (`expire_on_commit=False`) — re-read with
  `populate_existing=True` / `db.expire_all()` (see `_rows` in
  `tests/test_skill_relations_admin.py`).
- There are 100+ test modules, one per area (`test_cv_*`, `test_chat_*`,
  `test_ai_*`, `test_postings.py`, `test_migrations.py`, …) — put a new test
  in the module matching its area, or add one if the area is new.
- **Migration tests must cover both dialects.** Any migration touching JSONB
  or ids needs a Postgres and a SQLite case (see
  [migrations.md](migrations.md)).

## Frontend

```bash
cd frontend && npm run test -- --run   # vitest, single run
cd frontend && npm run lint            # eslint
cd frontend && npm run build           # tsc + vite build (typecheck)
```

- Tests live in `frontend/src/tests/` (one per surface/store) plus
  co-located `*.test.ts(x)` files.
- **Patch state through the API mocks, and make the mock honour the last
  write.** A component test that patches a CV via a static mock resurrects
  stale state and looks like an app bug — make the preview mock reflect the
  last `patchCv`/`setContext` call, like the real backend.
- **jsdom has no drag images**: guard `event.dataTransfer?.setDragImage` in
  DnD handlers.
- **Unmocked API calls fail fast** (`src/tests/setup.ts` installs an axios
  adapter that throws): a missing mock is a loud `unmocked API call` error
  instead of a hanging promise that stalls the whole test. Mock what the
  surface fetches (the CV Studio harness is the reference).
- **Accessibility is asserted, not assumed**: `src/tests/a11y.test.tsx` runs
  axe over the shared shells (Layout, the settings shell, the shared form
  primitives) via `expectNoA11yViolations` in `src/tests/a11y.ts`.
  `color-contrast` is skipped (jsdom has no layout engine); every
  name/role/label/aria rule runs for real. New shells and form surfaces add
  a case there.
- **Surface test files stay readable**: the old 3,000-line
  `cvStudio.test.tsx` is split by surface — `cvStudio`, `cvBuilder`,
  `cvBuilderDesign`, `cvBuilderSynth`, `cvBuilderBullets` and
  `cvTemplateEditor` — over one shared `cvStudioHarness.tsx` (mocks +
  fixtures + `resetCvStudioMocks`). Import the harness FIRST: its `vi.mock`
  calls must register before the component modules load.
- The `assistant-ui` library is fully adopted; UI tests exercise the library
  components through this app's surfaces. See
  [ui-conventions.md](ui-conventions.md) and the `ca-assistant-ui` skill.

## E2E smoke

`./scripts/run-e2e.sh` runs the smoke suite. It sets `CAREER_MOCK_AI=1` and
`CAREER_RATELIMIT_AI=0` (the gateway's per-user AI limiter is keyed on that value,
not `CAREER_RATELIMIT_ENABLED`).

The suite covers the product loops end-to-end over the mock provider: chat
(docked + bubble), CV Studio (create, generate, cover letters), synth
bullets/references, profile HITL, extensions, AI settings/first run, and —
since the gate expansion — Autopilot (`test_autopilot.py`), interview practice
(`test_interviews.py`), universities intake review (`test_universities.py`),
onboarding start paths (`test_onboarding_paths.py`) and CV PDF export
(`test_cv_pdf_export.py`).

- **Posting-grounded specs** use `e2e/seed_posting.py` (`E2E00001`, seeded
  by the runner) — never hand-seed a posting per spec.
- **Mock AI carrier** comes from `e2e/seed_ai.py`; a spec that needs the
  unconfigured state goes through `test_ai_first_run.py::_unconfigure`.
- **Optional engines skip, never fail**: `test_cv_pdf_export.py` probes
  `GET /cv/{id}/preview.png` and skips on `503` (no server PDF engine). The
  capability is detected, not assumed.
- **Start-path order independence**: `test_onboarding_paths.py` resets the
  stored path through `PUT /me/onboarding-path` before asserting the picker
  (a stored `target` path redirects straight to the express intake).
- The scratch workspace reset covers CVs, synth variants, chat sessions,
  experience rows, pending proposals, autopilot goals and documents — a new
  spec that creates a deletable artifact should add its collection to
  `_COLLECTIONS` in `e2e/conftest.py`.

## Quality gates (CI)

Every gate blocks, and every ratchet only tightens. A gate that
can fail silently — `continue-on-error`, cron-only, "advisory" — is not a
gate. The numbers live next to the gate: coverage floors in `ci.yml` +
`frontend/vitest.config.ts`, type pegs in `backend/pyproject.toml`
(`[tool.career-mypy-ratchet]`), dependency exceptions in
`security/dependency-audit-allowlist.json`, intentional skips in
`backend/tests/skip_allowlist.json`.

| Gate | Command | Wall |
|---|---|---|
| Backend (Postgres) | sharded parallel passes (`-n auto --dist loadfile`); the gate combines the shard coverage and runs one `coverage report --fail-under=79` step over the combined data | coverage 79% (separate step) |
| Backend (Postgres) — checks | own job, no `needs` (overlaps the shards); the protected gate needs it: tracing with the otel extra, contract, OpenAPI diff, mypy, type ratchet, pip-audit | the required context subsumes every static gate |
| Backend (SQLite profile) | sharded parallel passes (`-m "not serial" -n 4 --dist loadfile`), then one whole-tree serial pass; the gate combines the shard coverage and runs a separate `coverage report --fail-under=79` step over the combined data | coverage 79% (separate step) |
| Backend (SQLite profile) — checks | own job, no `needs` (overlaps the shards): partition-integrity check, the spawner tests with `-W error::pytest.PytestUnraisableExceptionWarning`, `-m contract` | partition is parallel + serial exactly once; no leaked asyncio subprocess transports in the spawner tests |
| Contract (both dialects) | `uv run pytest -m contract` | identity-auth §18 |
| Types | `uv run mypy` | `[tool.mypy] files` — clean packages only |
| Type ratchet | `uv run python ../scripts/check-mypy-ratchet.py` | `[tool.career-mypy-ratchet]` pegs |
| Frontend | `npm run test -- --run --coverage` | thresholds in `vitest.config.ts` |
| assistant-ui drift | `node scripts/audit-assistant-ui-usage.mjs ./frontend/src` | zero local copies of library components |
| Dependency audit | `python scripts/check-dependency-audit.py` | reviewed exceptions only |
| Skip list | enforced by `tests/conftest.py` at session end | `tests/skip_allowlist.json` |
| Serial registry | enforced at collection and in `pytest_runtest_setup` | `tests/serial_allowlist.json` |
| i18n catalogs | `python3 scripts/translations/check_translations.py` | `es`/`fr`/`zh-Hans` complete; reverse lint + CLDR-aware key audit in vitest |
| zh-Hans mechanical | `node scripts/check-zh-hans.mjs` (`--self-test` first) | Traditional characters, 您/你 register, placeholders, untranslated strings |

**Up-only.** A coverage floor rises to the measured value; a type peg falls
to the measured value. When your change improves a number, move the pin in
the same commit: the ratchet gate fails on a stale pin too (an
out-of-date pin silently tolerates new debt).

**No ignored-teardown escapes, scoped.** The SQLite lane runs the spawner
tests (`test_extension_sources`, `test_mcp_connector`,
`test_subprocess_teardown`, `test_ai_tools`) with
`-W error::pytest.PytestUnraisableExceptionWarning`, so an exception raised
from a finalizer during garbage collection fails the gate instead of printing
a traceback between passing tests. The full lane keeps the same warnings
**visible but non-fatal**: one order-dependent `BaseSubprocessTransport.__del__`
reported at `tests/test_cv_polish` has no identified owner yet (residual 1
below) — it is reported, not hidden, and the spawner gate makes the known class
fatal. Spawn through `app/core/subprocess.communicate_and_reap` (bounded,
always reaped and pipe-closed) or close the child in the same frame; per-call
stdio MCP clients must not keep their server alive
(`StdioTransport(..., keep_alive=False)`), and a bridge that builds a client
around an external transport must close that transport itself.

**Residual 1 — an unidentified teardown transport.** With coverage and the
full lane, a `BaseSubprocessTransport.__del__` warning appears once at
`tests/test_cv_polish` and never in the spawner tests, `cv_pdf_engine` alone,
or under forced GC at test teardown. The known spawners (MCP stdio, git,
sandbox, Playwright driver) are fixed and covered; this one is order-dependent
and still unnamed. The targeted gate is the honest compromise until a forensic
run with `PYTHONTRACEMALLOC` over the full lane names it.

**Drift audit.** `scripts/audit-assistant-ui-usage.mjs` is a byte-identical
vendored copy of the assistant-ui canonical (`audit-usage.mjs`). The
`quality-gates` CI job runs it on every PR; the weekly
`drift-audit.yml` workflow additionally compares the vendored copy with
upstream and opens a `tech-debt` issue when the library's script changed.
Never edit the vendored copy — re-vendor it.

### Dependency-audit exceptions

`pip-audit` (backend) and `npm audit --audit-level=high` (frontend) block the
build. Accepting a finding is an explicit, time-boxed review:

1. Confirm the current dependency range has no fixed release (`npm audit
   --json`, `pip-audit --format json`) — fix and lock instead of waiving.
2. Add an entry to `security/dependency-audit-allowlist.json`:
   - `pip` / `npm`: `id` (CVE or GHSA), `package`, `reason` (why it is not
     reachable / what blocks the fix), `reviewed` (today), `expires`
     (≤ 90 days out).
   - `pipUnresolved`: packages auditors cannot resolve (workspace roots,
     git-sourced family kits) — `package` + `reason` only.
3. The review rides the same PR as the dependency state that needs it; a
   second reviewer checks the reachability claim.
4. Re-run `python scripts/check-dependency-audit.py --self-test` (policy
   cases) and the ecosystem command.

Expired exceptions and exceptions that no longer match a reported advisory
both fail the gate, so the file cannot rot into a permanent waiver list.

### Intentional skips

The suite must not shrink silently. Every skip carries a reason string, and
`tests/conftest.py` compares the observed skips with
`tests/skip_allowlist.json` at the end of the session:

- an **unlisted** skip fails the suite, in any run;
- an allowlisted `when: always` skip that did **not** fire fails a
  full-suite run (delete the entry or fix the condition);
- entries are dialect-scoped (the Postgres and SQLite lanes prove different
  contracts).

## What to run before a PR

All of these must pass:

```bash
cd backend && uv run pytest tests -q -n auto --cov=app --cov-fail-under=79
cd backend && uv run ruff check . && uv run ruff format --check .
cd backend && uv run mypy
cd backend && uv run python ../scripts/check-mypy-ratchet.py
cd frontend && npm run build && npm run test -- --run --coverage
cd frontend && npm run lint
node scripts/audit-assistant-ui-usage.mjs ./frontend/src
python scripts/check-dependency-audit.py
./scripts/check-changelog.sh
```

## Related

- [Development workflow](development.md)
- [Migrations](migrations.md)
- [UI conventions](ui-conventions.md)
