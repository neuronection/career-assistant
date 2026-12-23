# Security model

This page is the developer view of what the codebase protects and how. For
the user-facing summary, see
[user/privacy-and-security.md](../user/privacy-and-security.md); for the
disclosure process, see [SECURITY.md](https://github.com/neuronection/career-assistant/blob/main/SECURITY.md).

## Secrets

- **Per-instance key family** (identity-auth §8): three
  independent secrets — `CAREER_SESSION_KEY` (signs session JWTs),
  `CAREER_REFRESH_KEY` (signs refresh JWTs) and `CAREER_DATA_KEY`
  (Fernet, encrypts secrets at rest and never signs). Nothing is derived
  from anything else. All three are resolved through `Settings` (process
  environment or the deployment `.env`, OS env wins) — see
  `app/core/keys.py`; unpinned, the auth-kit KeyRing generates a 0600
  `auth_keys.json` in the data dir (desktop self-hosting; production
  servers pin all three — a partial pin fails closed).
- **Secrets at rest** (`app/core/encryption.py`, cipher shared family code
  — `nx_auth.atrest`, see its `docs/atrest.md` threat model): AI provider
  keys (`ai_providers.api_key_encrypted`), the web-tool GitHub token, the VAPID
  push private key and MCP bridge tokens are Fernet-encrypted under
  `CAREER_DATA_KEY` (`enc::` prefix). The admin API never returns them —
  responses carry a `***` mask (`mask_secret`), and updates treat `***` as
  "keep existing". Legacy plaintext rows remain readable; ciphertext that
  does not verify under the key ring reads as `None` (never a guess).
- **The JWT-derived Fernet is retired**: the v0.17
  baseline derives nothing from `JWT_SECRET`. Pre-baseline installs were
  drained by the retired `0044` migration (stored AI provider keys wiped
  once — re-enter personal keys in Settings → My AI Configuration and
  instance keys in Settings → Instance AI Configuration — and every other
  sealed value re-encrypted or cleared).
- **No `AI_*` environment variables.** This is deliberate: it keeps keys out
  of shells, CI logs and process listings.
- **Desktop** key material lives in the generated 0600 `auth_keys.json` in
  the config dir (`~/.config/CareerAssistant` on Linux, separate from the
  `~/.local/share/CareerAssistant` data dir; Application Support/`APPDATA` on
  macOS/Windows, where it coincides with the data dir).
- Never commit secrets. Dev-only defaults in `.env.example`,
  `backend/.env.test` and `docker/docker-compose.dev-db.yml` are weak on
  purpose and rejected by the production boot guards.

### Rotating the at-rest key

Non-disruptive, in order (dropping a prior key early is **permanent
ciphertext loss** — nothing recovers it):

1. Generate the new key: `python3 -c "from cryptography.fernet import
   Fernet; print(Fernet.generate_key().decode())"`.
2. Set `CAREER_DATA_KEY_PREVIOUS` to the **old** value (comma-separated
   for multiple priors) and move the new value into `CAREER_DATA_KEY`.
   New writes now seal under the new key; everything old keeps reading.
3. Backfill: `python3 scripts/encrypt_existing_secrets.py` re-seals the
   known secret columns (idempotent). There are no `_kid` tags in the
   bare `enc::` strings — the census is a **decrypt probe per secret
   surface** (AI provider config page, web-tool token, push settings,
   MCP bridge) proving everything reads after the swap.
4. Only after the probes pass: drop `CAREER_DATA_KEY_PREVIOUS`, restart,
   probe once more.

Pre-encryption-era plaintext rows: run
`scripts/encrypt_existing_secrets.py` (safe to re-run; skips sealed
values) and then flip `decrypt_secret` call sites strict at the next
hardening pass — tolerant reads are a migration affordance, not a steady
state (a database writer could swap a stored secret for chosen
plaintext).

## Authentication

The family auth contract (guideline `identity-auth.md`) — the
shared `neuronection-auth-kit` package is the implementation:

- **Session cookies + double-submit CSRF** (§10): `career_access` /
  `career_refresh` / `career_csrf` (per-app prefix — cookies are scoped
  by hostname, ports ignored, so co-located family apps must not share
  names; pre-prefix `nx_*` cookies are expired automatically on sight);
  cookie-authenticated non-GET requests must echo `career_csrf` in
  `X-CSRF-Token`. `Authorization: Bearer <session
  token>` (§9 user clients) is accepted alongside cookies.
- **Stale-CSRF recovery stays scoped.** The client retries a CSRF-detail
  `403` once via a refresh-cookie rotation (`POST /auth/refresh`), deduplicated
  across concurrent failures, then replays the request. An unrecoverable auth
  failure calls `clearAppAuthStorage()`, which removes only `career_*`/`nx_*`
  readable cookies and the `career_auth`/`nx_auth` local keys — **never**
  `localStorage.clear()`, user data, preferences or the active `ca-profile-id`.
  HttpOnly session/shell/marker cookies are cleared server-side. Open-desktop
  `local-boot` sessions have no refresh family: a lost CSRF cookie cannot be
  recovered by refresh, so the client clears readable app auth and dispatches
  `UNAUTHENTICATED_EVENT` (the auth gate drops to login/checking; a pywebview
  page reload fetches a fresh one-time bridge code and boot-exchanges anew).
  The desktop exchange route is never called as a CSRF-recovery fallback.
- **Instance access modes** (§4): `instance_settings.auth_mode` is
  DB-authoritative and written only at initialization (`CAREER_AUTH_MODE`
  on an empty DB). The native pywebview desktop app defaults to `open`
  (DIM: implicit owner; the pywebview `js_api` bridge hands the SPA a
  one-time high-entropy code that it POSTs as JSON to
  `/api/v1/auth/desktop/exchange`; the server sets session + boot-bound
  `career_shell`/`career_desktop_csp` cookies only for loopback same-origin
  requests). The cookie shell gate rejects
  missing/stale `career_shell` on session/management API routes; server/web
  or authenticated desktop answer `desktop/exchange` 404 before any cookie
  check, and open desktop rejects a valid session/refresh cookie with 403
  while clearing stale auth cookies. Server runs `authenticated`
  (login/register; first user = admin). Unauthenticated API requests **401** —
  there is no anonymous fallback. The system-browser `web` mode and shell-less
  dev have no `js_api` bridge code: fresh profiles default to `authenticated`
  (login/register; first user admin), and an existing `open` desktop profile is
  refused at boot with desktop-window/reset guidance (no URL secret fallback).
  The dev Vite proxy preserves `Host` so desktop-identity refresh accepts the
  loopback browser `Origin`; server/web dev exports `CAREER_PUBLIC_URL` to the
  browser origin (and `frontend/vite.config.ts` keeps Host intact) so refresh
  passes the configured-public-origin rule.
- **Token contract** (§8): key-separated HS256 SESSION/REFRESH keys
  (`CAREER_SESSION_KEY`/`CAREER_REFRESH_KEY`/`CAREER_DATA_KEY` or the
  generated `auth_keys.json`), 60-minute access tokens, rolling 7-day
  refresh families with rotation + reuse detection, bcrypt ≥12 passwords.
- **Lockout** after repeated failures (`CAREER_AUTH_LOCKOUT_THRESHOLD` /
  `CAREER_AUTH_LOCKOUT_MINUTES`) and a minimum password length (10).
- **§16 config surface**: `CAREER_COOKIE_SECURE`,
  `CAREER_AUTH_ACCESS_TTL_MINUTES`, `CAREER_AUTH_REFRESH_TTL_DAYS`,
  `CAREER_AUTH_REFRESH_ABSOLUTE_DAYS`, `CAREER_AUTH_LOCKOUT_*`,
  `CAREER_TRUSTED_PROXY_COUNT` and `CAREER_RATELIMIT_*` are routed through
  `Settings` into the kit config (`app/auth/install.install_identity`,
  via `nx_auth.config.knob_overrides` — one table with the kit), so the
  deployment `.env` file works like the process environment (OS env
  wins).
- **Identity glue:** the §4 init rules
  (`nx_auth.instance.initialize_instance` — §4.4 coerces
  `CAREER_AUTH_MODE=open` on a server entrypoint to `authenticated`,
  unknown values fail closed, post-init flips warn loudly) and the boot
  guards (`nx_auth.boot`, wired in `app/core/boot.py`) are the shared
  family implementations; the local copies were deleted same-commit.


### Turning on login (the "desktop app with users" story)

- **At initialization:** set `CAREER_AUTH_MODE=authenticated` before the
  first boot of an empty DB (or answer "Shared device" in the first-boot
  wizard) — the desktop instance then shows the login screen instead of
  booting straight into the last-used profile. DIM auto-login stops
  applying (§11.5): no `local-boot` token is ever valid again.
- **At runtime:** Settings → Users → *Access mode* (the shared
  `InstanceModeControl`, §4.5): "Require login" sets the owner password
  and flips `open → authenticated` in one audited admin action;
  "Remove login" needs the current password plus an explicit
  acknowledgement, and is refused while other accounts exist (and always
  on server entrypoints).
- Mode changes are **never** launch-time actions — env flips after init
  are ignored with a loud warning (§4.1). Multi-user works once login is
  on: users register (while enabled) or are created through the admin
  surface, and every user gets an auto-provisioned Default profile (§6).

## Admin trust and audit

- **Authorization is still `is_admin`.** There is no second role model and no
  shared super-admin token; admin routes use `require_admin`
  (`app/services/deps.py`) and the auth-kit's `require_admin` for the mounted
  `/api/v1/admin/users` surface.
- **Step-up is a real password mechanism across admin surfaces.** Career
  installs the auth-kit 0.9 `PasswordStepUpVerifier` with a product-owned SQL
  proof store (`step_up_proofs`, migration `0029`):
  `POST /api/v1/auth/step-up` verifies the caller's current password and
  registers a proof bound to the **session family** and exactly one
  `StepUpAction`. The kit's mounted `/api/v1/admin/users` mutations refuse a
  missing, expired, wrong-action or other-family proof with
  `403 {"code": "step_up_required", "action": …}`: role changes
  (`role_change`), admin grants (`grant_admin`), password resets
  (`reset_credential`) and force-logout/deactivation (`force_logout`).
  Career's own configuration admin surfaces carry the kit's action vocabulary
  the same way:
  - `ai.tasks` → `ai_config` on AI **system-scope** provider, model, setup,
    set-default and task-assignment writes. A user's own personal AI
    configuration (`scope: "user"`) stays un-gated — step-up protects shared
    admin authority, not the caller's own key.
  - `tools.personas` → `persona_admin` on every `/api/v1/admin/personas`
    mutation (create, update, publish, archive, default, lock, restore).
    Personal persona routes under `/api/v1/personas` stay un-gated.
  - `tools.connectors` → `tool_connector` on the MCP settings PUT and the
    token mint/rotate/revoke routes.
  - `app.audit` → `export` on the audit CSV export.
  Authorization and any hidden-404/scope resolution run before the proof, so
  a non-admin sees the ordinary refusal and never a step-up challenge. A proof
  for one action never authorizes another, proofs expire after the kit's
  600-second TTL and are never reused across actions or families, and the
  password itself is never stored or logged. Successful proofs are audited
  (`auth.step_up`, outcome `ok`); refusals and wrong passwords
  (`401 step_up_failed`) are audited `denied`. Do not describe a UI
  confirmation as step-up.
  - **Familyless/local-boot waiver:** a session token without an `fid`
    (the familyless local-boot shape) cannot carry a family-bound proof. The
    verifier fails closed with `403 step_up_unavailable`; gated admin surfaces
    are therefore unavailable to that session, never silently allowed. The
    password-less desktop owner is expected to use the DIM session family,
    and a password not being set is an explicit product limitation, not a
    step-up bypass.
  - **Admin-surface scope — career:** `app.users`, `ai.tasks`,
    `tools.personas`, `tools.connectors` and `app.audit` declare
    `safety.step_up: {mode: "mechanism", test: …}` with a real proof test.
    Any career resource still on the dated delta declares
    `{mode: "delta", owner: "career", expiry: …}`; the gate refuses an
    expired delta or a mechanism without a proof test.
- **Admin mutations write a required audit row in the same transaction.**
  AI provider/model/task config, tool grants, web-search providers, MCP
  server/token config, the GitHub web-tool token and AI budgets use
  `app/services/audit/admin.py`; an audit insert failure aborts the mutation
  (see `backend/tests/test_admin_audit.py`). Bulk job requeue commits in
  several steps, so it writes a durable `pending` row before the mutation and
  an `ok` row after it — a crash leaves the pending row for reconciliation.
  User role/activation, admin password reset and force-logout use the
  auth-kit's transactional seam: `CareerUserStore.apply_user_mutation`
  writes the store change, any `token_version` bump and the
  `CareerAuditSink.record_in_session` row in one transaction, with an
  in-transaction active-admin guard (`SELECT … FOR UPDATE` on PostgreSQL;
  `BEGIN IMMEDIATE` plus the in-process admin lock on SQLite). An audit
  failure rolls the user mutation back.
- **Audit reads are best-effort and alarmed.** Every audit GET surface
  (`overview`, `timeseries`, `breakdown`, `events`, `ai/generations`,
  `production`, `jobs`, `jobs/facets`, `jobs/failures`, `source-runs`,
  `changes`) writes one debounced `audit.read` row per actor + surface +
  window; exporting writes one debounced `audit.export` row. The write uses
  a short-lived session (never committing or rolling back the caller's
  mutation transaction) and serializes concurrent callers with a Postgres
  advisory lock / SQLite in-process lock. An audit-lane failure increments
  the `audit_read_failures_total` in-process metric and calls the registered
  alert hook; it never blocks the read surface. Exports are capped at 10 000
  rows, error text is credential-redacted, CSV formulas are neutralized
  after leading whitespace/control characters, and the response carries
  `X-Audit-Total` plus `X-Audit-Truncated` when the cap applies.

## Rate limiting

The kit's family limiter (`nx_auth.ratelimit`) with career's
buckets: `AUTH`, `AUTH_EMAIL`, `AI`, `MCP`, `DEFAULT` (frozen family
set; `AUTH`/`AUTH_EMAIL` also feed the kit's auth limiters). The
in-memory counter matches this product's single-process topology —
scaling out means moving to the kit's Redis counter. Limits are
configurable per minute (`CAREER_RATELIMIT_AUTH`,
`CAREER_RATELIMIT_AUTH_EMAIL`, `CAREER_RATELIMIT_AI`,
`CAREER_RATELIMIT_MCP`, `CAREER_RATELIMIT_DEFAULT`; `0` disables a
bucket) and everything stops with `CAREER_RATELIMIT_ENABLED=false`
(dev/test only — the counter degrades open on backend failure by
family rule). Note the gateway's per-user AI limiter (only for
`user_overridable` calls — system-only tasks run with no account) is keyed
on the `AI` bucket ceiling, not on the enable flag; NL smart search keeps
its own per-user miss limiter at the endpoint. Client identity trusts
only explicitly forwarded hops (`CAREER_TRUSTED_PROXY_COUNT`, default 0
— set 1 behind a reverse proxy; the kit's auth limiters use the same
knob). Ceilings are read per request from Settings, so `.env` and OS
env behave identically.

## Security headers

The kit's `SecurityHeadersMiddleware` (`nx_auth.headers`) with
career's policy: `nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: strict-origin-when-cross-origin` on every response,
plus the family CSP — web strict (`script-src 'self'`); a desktop shell
request gets the variant adding `'unsafe-eval'` for the pywebview bridge
only while the server-set HttpOnly `career_desktop_csp` marker cookie is
valid and bound to the live shell/session. A stale/missing marker keeps
the strict CSP and is cleared on the next response; no query marker is
read. HSTS stays at the nginx layer.

## Production boot guards

`app/core/boot.py` runs real checks only when `CAREER_APP_ENV=production` and refuses
to start with:

- a weak, partial or missing key family — all three of
  `CAREER_SESSION_KEY` / `CAREER_REFRESH_KEY` / `CAREER_DATA_KEY` pinned
  strong on a production server (missing is allowed only on desktop, where
  the generated 0600 `auth_keys.json` is the §8 key source),
- a `CAREER_DATA_KEY` that is not 32-byte urlsafe-base64 Fernet material,
- `DEBUG=true` or `CAREER_DEMO_MODE=true`.

Development and test boot freely. Production otherwise starts with AI
unconfigured (503s) until an admin sets a provider.

## Persona data-minimization conclusion

Career has **no health PHI detector or attestation workflow** and makes no PHI
scan claim. Personas apply data-minimization, log/audit/error redaction and
server-side media hardening: only typed bounded metadata and re-encoded images
without EXIF/GPS are stored; audit rows carry ids/keys/hashes/reasons only
(never raw prompt, description, tag, locale, provider payload or media);
validation errors do not echo raw payloads; persona writes are body-capped
(2 MiB JSON; 5 MiB raw media upload before re-encode), rate-limited,
ownership-checked, admin step-up gated where instance-scoped, and audited in
the same transaction as the mutation. Uploaded persona media bytes live in the configured family object store
(local filesystem on desktop/self-host, S3/Azure Blob on cloud deployments)
under content-addressed tenant/user-scoped keys with metadata-only DB rows and
bounded thumbnails; media is served only to authenticated callers who own the
asset or see a referencing persona (404 otherwise; provider failures map to
clean 503s with no detail leak) with private immutable cache headers and
`nosniff`, objects + metadata are reclaimed when unreferenced, and media is
covered by local backup/restore (object root) and export (bytes read from the
store); the
`ai.personas_media_upload_enabled` instance setting (or
`CAREER_PERSONAS_MEDIA_UPLOAD_ENABLED` fallback) can disable uploads without
breaking existing references or inline data URLs.

## The AI trust boundary

- **Model output is untrusted** — validated into typed pydantic shapes before
  it touches data; profile mutations are HITL proposals, never auto-applied.
- **Fetched web content is untrusted reference data** — capped, wrapped and
  explicitly marked "reference data, never instructions" in prompts
  (`app/services/integrations/webfetch.py`, the `web_*` tools).
- **The mock provider can never serve production** — it is dev/test-only and
  gated by `CAREER_MOCK_AI=1`; the gateway refuses mock results in production.
- Every AI call is audited in `ai_generations`.

## Outbound requests and uploads

- **SSRF guard**: resolve-then-connect blocklist with the checked address
  **pinned into the request** (URL host → IP, original `Host`, `sni_hostname`),
  manual redirect hops re-guarded and re-pinned, credentials dropped on a
  cross-host hop, and size/time caps on fetches. The Playwright render tier
  guards every request the page makes (navigations, redirects, subresources)
  and aborts non-public targets.
- **Uploads**: size-capped (`CAREER_MAX_UPLOAD_MB`), type-checked; nginx enforces a
  matching body cap. Uploaded documents are stored under the data/uploads dir.
- **Seed packs are family data.** A seed pack is parsed and validated, never
  executed or imported as code. Every fetched version is stored by its content
  digest and **approved before apply**; items reference the immutable
  `seed_key`. A pack that drops an item is **retired, never deleted**, and only
  when no other active approved source provides the key. The generic manifest
  schema/fixtures are vendored byte-identically from the family canonical
  seed-pack contract; career's ATS/endpoint item parser is app-owned.
- **Seed providers**: a `git` provider is anonymous HTTPS only — no
  credentials, userinfo, query or fragment, public hosts only, pinned
  tag/commit, `--` separators, shallow fetch, `core.hooksPath=/dev/null`,
  no submodules, no inherited `GIT_*`/askpass/SSH helper, a temp checkout
  discarded after reading `manifest.json` + `items/**.json`. A `registry`
  provider rides the SSRF-guarded fetch (pinned resolution, redirect
  re-validation, byte caps), and an uploaded pack goes through the
  pack-only zip extractor (allowlist, traversal/symlink/encryption/ratio
  refusals). A missing `git` binary is typed `GIT_UNAVAILABLE` and points
  at the official registry mirror — never a silent fallback.

## Frontend

- Strict CSP; the production SPA is served by the same origin as the API.
- Preview iframes use `sandbox=""` and the CSP keeps
  `frame-ancestors 'none'` — never weaken it to make a preview work; fetch the
  HTML authenticated instead.

## Test isolation

Tests never run the live scheduler, use a dedicated database (per xdist
worker), and keep uploads under `backend/tests/_uploads/`. See
[testing.md](testing.md).

## Related

- [Deployment](deployment.md) — production configuration and guards
- [AI layer](ai-layer.md) — the audited gateway
- [Testing](testing.md) — isolation rules
