# REST API

The backend exposes a versioned domain REST API plus a few non-versioned
endpoints. The OpenAPI schema is committed as a contract and gated in CI.

- **Base path:** `/api/v1` (the `api_router` in `app/api/v1/__init__.py`).
- **Interactive docs:** `/docs` (Swagger) and `/redoc` on a running backend.
- **Committed contract:** [`contracts/openapi.json`](https://github.com/neuronection/career-assistant/blob/main/contracts/openapi.json).
- **Non-versioned:** `GET /health`, `POST /api/v1/shell/rendered` (desktop
  render beacon), and the MCP server mounted at `/api/v1/mcp-server`
  (local-only `/mcp` alias; `machine` route class, scoped bearer binding).

## Authentication

Family auth-kit sessions (identity-auth §12): cookie + CSRF for the SPA,
`Authorization: Bearer <session token>` for CLI/MCP-style user clients.
Server deployments run `authenticated` (login/register; the first
registered user is the admin); desktop entrypoints run `open` (DIM — the
pywebview `js_api` bridge supplies a one-time process-memory code that the
SPA POSTs as `{"code": "..."}` JSON to `POST /api/v1/auth/desktop/exchange`
with a loopback same-origin `Origin`; session + boot-bound `career_shell` /
`career_desktop_csp` cookies are set by the response). `POST
/api/v1/shell/exchange` re-arms only the shell/marker cookies (code proof,
plus session + `X-CSRF-Token` echo when a session cookie is present) and
never mints a session. `POST /api/v1/auth/refresh` uses only the scoped
refresh cookie/Bearer refresh token and validates a present `Origin`
against the configured `CAREER_PUBLIC_URL` origin (desktop: loopback
listener); it accepts an empty/non-JSON body. No secret travels in a URL or
browser storage. Every unauthenticated API request answers `401`. The
native pywebview desktop entrypoint defaults to `open`; the shell-less
system-browser `careerassistant web` entrypoint and `./scripts/run-dev.sh`
default fresh profiles to `authenticated` (login/register; first user admin)
and refuse an existing `open` profile with guidance.

**Dev proxy note:** Vite proxies `/api` while preserving the browser `Host`
(`changeOrigin: false`), so local desktop-identity refresh accepts the
loopback browser `Origin`. `./scripts/run-dev.sh` exports `CAREER_PUBLIC_URL`
to the browser-facing Vite origin (`http://localhost:3100` by default) for
server/web refresh and Secure-cookie derivation; override it when browsers
reach the stack through another host/port (LAN/tunnel) or configure any
other proxy to preserve `Host`. See [security.md](security.md).

## Routers by area

| Tag / prefix | Module | Area |
|---|---|---|
| `auth` / `me` / `admin` (users, instance) | `nx_auth` (auth-kit) | Register, login, refresh, sessions, user management |
| `me` | `me.py`, `me_cv_data.py`, `me_photo.py` | Current user, CV data, photo |
| `profile` | `profile.py` | Structured profile sections |
| `profile-proposals` | `profile_proposals.py` | HITL proposal cards (approve/reject/revert/preview) |
| `experience` | `experience.py` | Experience workspace |
| `onboarding` | `onboarding.py` | Wizard + start paths |
| `skills`, `taxonomy`, `metrics` | `skills.py`, `taxonomy.py`, `metrics.py` | Taxonomy, skills, metric profile |
| `assessments` | `assessments.py` | JobTypeMatch runs |
| `jobs`, `paths` | `jobs.py`, `paths.py` | Catalog jobs, relations, career paths |
| `universities` | `universities.py` | Universities, departments, admissions |
| `documents` | `documents.py` | Uploads + parsing |
| `cv` | `cvs.py`, `cv_intake.py`, `cv_synth.py` | CV documents, versions, context, intake, variants |
| `cv-templates` | `cv_templates.py` | Template bank + design |
| `matching` | `matching.py` | Match insights, fit |
| `postings` | `postings.py` | Sources, postings, Explore, extraction |
| `autopilot` | `autopilot.py` | Goals, runs, findings |
| `engagement` | `engagement.py` | Feed, history, bookmarks, alerts |
| `growth` | `growth.py` | Roadmaps, near-miss, resources |
| `notifications` | `notifications.py` | Notification funnel + stream |
| `scheduler` | `scheduler.py` | Schedule CRUD |
| `chat` | `chat.py` | Sessions, messages, SSE streaming |
| `interview` | `interview.py` | Interview sessions |
| `background-jobs` | `background_jobs.py` | Job queue status |
| `ai` | `ai.py` | Contextual "Ask AI" assists |
| `personas` / `admin/personas` | `personas.py`, `personas_admin.py` | User/system personas, draft/publish, locale review, AI metadata localization (`POST /personas/localize`), version diff/restore, defaults, avatar/tag media upload + authenticated asset serving |
| `ai-settings` | `ai_admin.py` | Providers, models, task assignments (admin) |
| `admin` | `admin.py` | Admin operations |
| `providers` | `providers.py` | Signed-in read view of published seed providers + endpoints |
| `admin/providers` | `providers_admin.py` | Provider CRUD, sync/upload, versions, plan/apply, items, sync runs, probe |

The authoritative endpoint list is `contracts/openapi.json` (or `/docs`).

## Provider API (seed packs)

The product vocabulary is **provider** (a seed-data publisher); the storage
tables stay `seed_*`. AI providers keep `/api/v1/ai/providers`.

Admin (`require_admin`, `/api/v1/admin/providers`):

- CRUD: `GET/POST /`, `PATCH/DELETE /{id}` (delete retires: disabled, pointer
  cleared, catalog replanned), `POST /discover` (read a `seed-repo.json` over
  a public git ref or the guarded registry transport; no writes) and
  `POST /import` (the same read, then one provider per pack — idempotent by
  kind/URI/subpath; nothing is fetched or applied afterwards).
- Content: `POST /{id}/sync`, `POST /{id}/upload` (file providers, pack-only
  zip), `GET /{id}/sync-runs`.
- Versions: `GET /{id}/versions`, `GET /{id}/versions/{vid}/plan`, and
  `POST …/approve|reject|revoke|apply`; `POST /{id}/adopt` takes
  `{version_id, seed_keys?}`.
- Items: `POST /{id}/items/{seed_key}/enable|disable|retire` (preset overlay,
  content stays pack-owned) and `POST /{id}/endpoints/{seed_key}/probe`
  (guarded fetch, status/elapsed/content-type only).

User (`/api/v1/providers`, signed in): `GET /`, `GET /{id}`,
`GET /{id}/endpoints` — enabled providers with a current approved version
only; messages exclude the URI, sync error, policy and version ledger, and
presets are filtered to `state=active AND enabled`. Follow/hide overlays are
a later increment; nothing here creates a `job_sources` row.

Account profile (`/api/v1/me/profile`): `GET` returns the read-only family
user-profile envelope (schema 1) built from the account identity and the user's
**Default** profile. It is user-scoped, needs no `X-Profile-Id` (an active or
foreign header is ignored), and never writes; the rich `GET/PUT
/api/v1/profile` editor remains the write surface. `updatedAt` is the Default
profile's `updated_at`; if the Default row is missing (data bug), the entry
falls back to the immutable account `created_at` rather than `users.updated_at`,
so login-failure bookkeeping cannot move it. When the Default profile
references an owned photo document (`kind=photo`), `avatarUrl` is the
same-origin `/api/v1/me/profile/avatar?v=<first 8 hex of photo_document_id>`;
otherwise it is `null`, and active/other profile photos, foreign documents or
wrong-kind references never leak into it.

Avatar (`GET /api/v1/me/profile/avatar`): thin read-only, session-scoped route
over the Default profile's `photo_document_id` — no user/document/hash
parameter; `?v=` is a decorative cache-buster and never a lookup key.
`/api/v1/me/photo` remains the metadata/upload/delete surface. The route
resolves only the session user's owned photo document and returns `304` on an
`If-None-Match` ETag match before reading or decoding. On a miss it reads the
bytes with a bounded cap (`min(2 MB, max_upload_mb)`) and re-sniffs +
decode-checks + re-encodes with Pillow in a worker thread (off the event loop,
bounded before dispatch by a per-event-loop 4-token anyio capacity limiter so
at most 4 worker threads are occupied by avatar decodes): only single-frame
PNG/JPEG/WebP within the pixel bounds is served, as a fresh canonical encode
of the sniffed type (EXIF orientation normalized, EXIF/GPS stripped, palette/
RGB transparency preserved, trailing bytes dropped) with the sniffed
`Content-Type` (never the stored/client MIME). The canonical payload is cached
in a bounded process-wide cache keyed by document id/`updated_at` (8 entries /
16 MB max), so repeated requests do not re-decode; entries are invalidated on
photo unset/delete, gallery/document delete, profile delete and account
erasure. Missing, foreign, unsupported, SVG/GIF, corrupt, animated,
decompression-bomb or oversized cases are the same hidden `404` with no
exception detail. A successful response is `Content-Disposition: inline`,
`X-Content-Type-Options: nosniff`, `Cache-Control: private, max-age=300`,
`Vary: Cookie`, and an `ETag` derived from the document id and `updated_at`;
`If-None-Match` returns `304` with no body, and there is no presigned URL or
redirect. A vanished object is `404` when a stream read is attempted (matching
conditional requests short-circuit to `304`); provider failures keep the
existing clean error mapping.

User preferences (`/api/v1/me`): `GET/PUT/DELETE
/provider-subscriptions/{provider_id}` (enabled, mode all/selected,
collections, filters) and `GET/PUT/DELETE /source-prefs/{source_id}` (hidden,
priority, filters). `hidden` is a hard deny applied before every other
filter; a selected-provider set narrows the visible sources (manual sources
stay visible). A missing user is the instance default. The predicate runs on
Explore, the live list, radar, digests, saved-search runs, RSS and the chat
search tool.

Sync never approves or applies; apply requires an approved version and holds
the global `provider_apply` lock. The old `/admin/postings/sources/catalogs` CRUD is removed; legacy catalog imports
fold into approved providers at priority 90 (`0019`).

## Errors

Domain errors map to consistent JSON shapes (`{"detail": "…"}`) via
exception handlers in `app/main.py`:

| Exception | Status |
|---|---|
| `AINotConfiguredError` | `503` (no AI provider configured) |
| `PermissionDeniedError` | `403` |
| `NotFoundError` | `404` |
| `ConflictError` | `409` |
| `AccountLockedError` | `423` |
| other `DomainError` | `400` |

Validation failures use FastAPI's standard `422`.

## Streaming

- **Chat** streams over SSE (`app/api/v1/chat.py`, `frontend/src/api/chatStream.ts`).
  Events carry the family's `tool_call` vocabulary (snake_case `duration_ms`
  on the wire) plus phase/node events. Reverse proxies must not buffer.
- **Notifications** have their own stream (`notificationStream.ts`).

## Pagination and filtering

Posting/Explore endpoints paginate by **cursor** and support rich facet
filters. Filters and the `total` count run in SQL; `fresh`/`salary` sorts
are pure keyset pages, while `fit`/`relevance` rank the newest
`limit × 5` matching postings (floor 100, cap 500) against the
`posting_fits` cache — `total` remains the exact filtered count. Other
list endpoints use standard offset/limit or return full sets.

## Middleware

`app/main.py` adds CORS (from `CAREER_CORS_ORIGINS`), rate limiting
(`RateLimitMiddleware`, buckets `auth`/`ai`/`mcp`/`default`) and security
headers (`SecurityHeadersMiddleware`).

## The contract gate

`scripts/check-openapi.py` dumps the live schema, normalizes it (sorted keys,
version stripped) and either:

- rewrites `contracts/openapi.json` (`--update` — run in the **same commit**
  as the endpoint change), or
- exits non-zero with a diff when the schema drifted (`--check`, the CI
  default).

Add or change an endpoint ⇒ update the contract in the same commit.

## Admin surface contract

`contracts/admin-surface.json` is the family admin-surface law, vendored
byte-identically from the family dev canonical. It declares the
career admin resources (`app.users`, `ai.tasks`, `app.audit`,
`tools.connectors`, `app.taxonomy`, `app.companies`, `app.storage`), their
scopes, actions, the `is_admin` permission source, audit vocabulary, safety
rules and per-resource adoption state. Never edit the vendored copy; change the
dev canonical first.

The route inventory is two files:

- `contracts/admin-routes.source.json` — the product-owned extraction from the
  real FastAPI route table (`app.main:app`). Every admin-gated route
  (`require_admin` or an `/api/v1/admin` path) appears; routes not yet
  expressible under a declared resource carry an owned, expiring
  `manual_review` rather than being dropped.
- `contracts/admin-routes.json` — generated, never hand-edited. Run the dev
  repo's `scripts/generate-admin-routes.py --write --product career-assistant
  --repo-root .`; the generator sorts and normalizes, and `--check` fails a
  stale or hand-edited manifest. The dev gate
  `scripts/check-admin-surface.sh --strict` diffs the manifest against the
  contract, and `frontend/src/tests/adminSurface.test.ts` proves every declared
  route maps to a resource or an owned `manual_review`, every career admin UI
  route is covered, and no undeclared `/admin` route ships.

## MCP

The MCP server is mounted at the canonical `/api/v1/mcp-server` path
(`machine` route class) with the local-only `/mcp` alias (deprecation
headers + telemetry); the exact `/api/v1/mcp-server/descriptor` is a
session route. It exposes the explicit read allowlist plus proposal-only
`profile_update` (Class-B approval card, never a direct mutation) over
Streamable HTTP at those local mounts; device/browser credentials are
never interchangeable. **Connected clients** (`/settings/tools/connected-clients`,
`/api/v1/me/mcp-clients`) manage per-user tokens, pairing/exchange,
rotation and revocation; `/api/v1/admin/mcp-server` owns the proposal
switch, status, allowlist and redacted audit. Legacy tokens migrated
local-only and remain rejected on remote/OAuth paths or when
`MCP_REMOTE_ENABLED=true`; OAuth/remote routes are default-off. Boot runs a
fail-closed epoch/restore gate before serving: the persisted boot-state
file detects epoch discontinuity, desktop restores write
`mcp_restore_marker`, and an external database restore must provide
`CAREER_MCP_RESTORE_MARKER` (or `CAREER_MCP_EXPECTED_EPOCH`); a mismatch
bumps the epoch and revokes old bindings/grants/replay claims before the
mount serves. Env markers/expected epochs are combined with the on-disk
restore marker and persisted boot state fail-closed: conflicting values
(including a persistent env marker shadowing a newer local restore marker,
or an env expected epoch disagreeing with the boot-state epoch) fail boot
closed; use a unique restore marker per restore and clear/update it
afterwards. See [ai-layer.md](ai-layer.md#mcp).

## Related

- [Data model](data-model.md)
- [AI layer](ai-layer.md)
- [Frontend](frontend.md) — the API client
