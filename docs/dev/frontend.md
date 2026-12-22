# Frontend

The frontend is a React 18 + Vite + TypeScript (strict) SPA with Tailwind and
Zustand, using `@neuronection/assistant-ui` as its shared UI library. It talks
to the backend through a thin axios client and renders a long-lived workspace
app rather than a set of pages.

## Layout

```text
frontend/src/
├── App.tsx          # BrowserRouter route table (the whole app's map)
├── main.tsx         # entry: i18n init, CSS import order, RenderBeacon
├── features/        # domain packages: <domain>/pages + <domain>/components
│                    #   catalog, postings, contacts, cv, profile, chat, skills,
│                    #   integrations, onboarding, growth, interviews
├── pages/           # app-level pages outside the feature split (settings, about)
├── components/      # shared components (audit, settings, stats, profile, ui, …)
├── components/ui/   # assistant-ui re-export shims — never local implementations
├── stores/          # Zustand stores
├── api/             # one module per backend area + client.ts (axios) + chatStream.ts
├── lib/             # helpers (i18n, time, money, slug, entityLinks, fitDimensions, …)
├── config/          # nav.ts, settingsNav.ts, onboardingPaths.ts, profileScopes.ts
├── styles/motion.css
├── theme.css        # app identity overrides (--as-* tokens)
└── locales/         # i18n resources
```

## Routing

`App.tsx` is the route table. Everything is wrapped in `ProtectedRoute` →
`Layout`. Top-level areas:

| Route | Surface |
|---|---|
| `/` | Dashboard |
| `/chat` | The assistant |
| `/onboarding`, `/onboarding/express` | Wizard + express start |
| `/catalog`, `/catalog/graph`, `/catalog/generate`, `/jobs/:code` | Catalog, graph, AI generation, job detail |
| `/rankings`, `/compare` | Rankings + compare tray |
| `/postings` (the search default; `/postings/search` and `/postings/feed` redirect here) | Live postings + Explore, the capture dialog and the URL-capture entry point |
| `/postings/stats` | Market intelligence (stats, benchmarks, pay cells) |
| `/postings/capture-help` | Bookmarklet + capture help |
| `/postings/:ref`, `/postings/:ref/kit` | Posting detail and the posting-grounded application kit |
| `/applications`, `/applications/offers` | Tracker board and the offer comparison page |
| `/applications/:id` | The application kit for one tracked application |
| `/contacts` | Contacts, interactions and outreach drafts (beta) |
| `/autopilot`, `/autopilot/runs/:runId`, `/interviews`, `/growth`, `/paths` | Autopilot (live run page), interview prep, growth toolkit, career paths |
| `/profile`, `/profile/experience`, `/profile/education`, `/profile/import`, `/profile/assessment` | Profile + workspaces |
| `/companies`, `/companies/:key`, `/skills/:key` | Companies, company detail, skill pages |
| `/sources/:sourceId`, `/extensions/:extensionId` | Source detail, extension surface |
| `/catalog/universities`, `/catalog/universities/:id` | University intake |
| `/guides/market` | UK/DACH market guide |
| `/cv`, `/cv/synth`, `/cv/:id`, `/cv/templates/:id` | CV Studio, variant library, builder, template editor |
| `/settings/account`, `/settings/ai`, `/settings/ai-admin`, `/settings/tools`, `/settings/tools/connected-clients`, `/settings/taxonomy`, `/settings/companies`, `/settings/users`, `/settings/automations`, `/settings/notifications`, `/settings/audit` | Settings surfaces (`/settings` lands on account). `/settings/ai` is My AI Configuration (user scope); `/settings/ai-admin` is Instance AI Configuration (system scope, admins). `/settings/tools` hosts the admin tools sections; `/settings/tools/connected-clients` is the single `tools.mcp-server` page (user Connected clients plus admin policy/legacy panel; `tools.connectors` external MCP bridge stays on `/settings/tools?section=mcp`) |

`config/nav.ts` and `config/settingsNav.ts` define the sidebar and settings
navigation — update them with the routes.

## State

Zustand stores in `stores/`:

| Store | Responsibility |
|---|---|
| `authStore` | Session/user |
| `bootstrapStore` | App bootstrap data |
| `catalogStore` | Catalog tree + graph state |
| `chatStore` | Chat sessions, streaming, turns |
| `compareStore` | The compare tray |
| `cvBuilderLinkStore` | Cross-surface CV live-sync |
| `profileStore`, `profileProposalsStore` | Profile + pending proposal cards |
| `templatePreviewsStore` | Template gallery previews |
| `toastStore` | Notices |

Page visibility lives outside the stores: `config/features.json` is the
feature-state table (`on`/`beta`/`hidden`) that the sidebar, the beta
banner, the demo tour and the docs-claims test all read. There is no dev
mode and no hidden unlock — see
[UI conventions → feature state](ui-conventions.md#2d-feature-state-beta-affordance).

## API client

- `api/client.ts` is the axios instance (`baseURL: "/api/v1"`) plus
  `apiDetail(error)` for extracting a human message.
- One module per area (`api/cv.ts`, `api/postings.ts`, …). Streaming has its
  own transport: `api/chatStream.ts` (SSE) and `api/notificationStream.ts`.
- **Previews are fetched authenticated and rendered in a sandboxed iframe**
  (`srcDoc` + `sandbox=""`) — iframes cannot carry the Bearer token, so the
  app fetches the HTML itself. Never weaken the CSP. The CV canvas is the
  reference: preview-only, sandboxed, and labelled "Preview is print-exact;
  edit in the list" — the section list and item drawer are the editors.
- **A stale CSRF cookie recovers once.** Non-safe requests echo
  `career_csrf` in `X-CSRF-Token`. On a `403` whose detail is exactly
  `"CSRF token missing or invalid"`, the response interceptor deduplicates
  concurrent failures, rotates the refresh cookie (`POST /auth/refresh`,
  which re-arms desktop shell/marker cookies when attached), and replays
  the request once. If recovery fails, `clearAppAuthStorage()` clears only
  this app's auth artifacts (`career_*`/`nx_*` readable cookies,
  `career_auth`/`nx_auth` local keys) — never `localStorage.clear()`,
  preferences or the `ca-profile-id`. Open-desktop `local-boot` sessions have
  no refresh family, so a lost CSRF cookie takes this failed-recovery branch:
  the client dispatches `UNAUTHENTICATED_EVENT` and the gate lands
  unauthenticated; a pywebview reload fetches a fresh bridge code and boots
  via the desktop exchange again. See [security.md](security.md).
- **Desktop bootstrap is in-memory only.** The SPA asks the pywebview
  `js_api` bridge (`shell_code()`) for a fresh one-time code during auth
  boot and POSTs `{code}` as same-origin JSON to
  `/api/v1/auth/desktop/exchange`; no shell secret is read from the URL,
  `sessionStorage` or `localStorage`. Browser/web builds have no bridge
  and use the normal login/registration flow (fresh `careerassistant web`
  and `run-dev.sh` profiles default to `authenticated`). The render beacon is
  public and relies on the server-set HttpOnly desktop CSP marker cookie,
  never a query marker. In dev, Vite preserves `Host` (no `changeOrigin`) and
  `run-dev.sh` exports `CAREER_PUBLIC_URL` so refresh/CSRF recovery passes the
  auth-kit origin checks behind the proxy.

## The shared UI library

`components/ui/*` are **re-export shims** of `@neuronection/assistant-ui` — the
app is fully adopted. Never reintroduce a local implementation; extend the
library instead (see the assistant-ui docs and this repo's UI conventions). Styling
goes through `--as-*` tokens and `data-as-*` attributes; app identity
overrides live in `theme.css`.

**CSS import order is sacred** (`main.tsx`):

```text
assistant-ui/styles.css → index.css → styles/motion.css → theme.css
```

Never reorder. Motion lives only in `styles/motion.css`.

## Internationalization

`lib/i18n.ts` initializes i18next with the six shipped locales (`en`
source, `de`, `el`, `es`, `fr`, `zh-Hans`); resources live in `locales/`.
The active locale comes from the caller's `users.locale` (via
`/me/bootstrap`), falls back to the instance default (`app_settings`
`i18n.default_locale`), then `en`, and sets `<html lang>`; changes apply
without a reload. `normalizeLocale()` matches the longest shipped tag, so
`zh-Hans` is never truncated to `zh` (dates and numbers keep the script)
while `de-AT` still falls back to `de`. Number and currency formatting goes
through `lib/format.ts`; relative/absolute dates go through `lib/time.ts`
(`formatAbsolute`, `formatDay`) so `Intl` follows the same locale. Use those
helpers rather than a bare `toLocaleDateString()` for new date labels.
CV surfaces follow the same rule: the builder's CV dates, template editor,
studio card and status use `lib/time.ts` (`formatAbsolute`/`formatDay`) so the
six locales agree, and new counts use CLDR plural categories (`_many` for
`es`/`fr`, `_other` only for `zh-Hans`). The CV editing keys live under
`cvBuilder.*` (`drawer`, `skills`, `sections`, `conflict`) and are audited by
`i18n-audit.test.ts` like every other catalog key.

Three gates keep coverage measurable:

- **reverse lint** (`reverse-lint.test.ts`) — raw user-facing English in
  `src/pages` and `src/components` fails the suite. The allowlist is
  brands and technical tokens only; CV block `props` defaults are document
  content and therefore exempt.
- **catalog audit** (`i18n-audit.test.ts`) — every static `t()` key must
  exist in `en.json`, and every catalog key must be referenced from app
  source (dynamic `t(\`ns.${value}\`)` prefixes count). Completeness is
  CLDR-aware: `es`/`fr` require their `_many` category and `zh-Hans`
  requires `_other` only, never `_one`.
- **zh-Hans mechanical gate** (`scripts/check-zh-hans.mjs`) — no
  Traditional-only characters, no mixed 您/你 register, placeholder/markup
  parity with `en`, and no untranslated strings. It runs with
  `--self-test` in CI next to the translation gate.

`scripts/translations/check_translations.py` (no flags) is the CI
completeness gate for all target locales; it fails on missing or extra
keys. Catalog entity labels are **not** translated in JSX: they use
review-first `label_overrides` rows resolved server-side (approved → base →
key).

**Email copy follows `users.locale`.** `app/services/notification_email.py`
owns a per-locale `email.*` `COPY` map (`en`, `es`, `fr`, `zh-Hans`) and
resolves the recipient's tag through `locale_service.normalize_locale`;
unknown or untranslated tags fall back to English, and a missing key falls
back to its English entry. `render_notification`, `render_test` and
`render_verification` take `locale`, and `deliver` / `request_verification`
pass `user.locale`. The settings test email uses the same localized
`channel_test` copy, not the English notification title/body. `de`/`el`
still fall back to English email copy.

## Conventions

Read [ui-conventions.md](ui-conventions.md) **before building or restyling any
page** — the workspace pattern, shared `formPrimitives` controls, card
pickers, motion, drag feedback and the testability contract. The reference
implementation is CV Studio.

## Related

- [UI conventions](ui-conventions.md)
- [API](api.md) — the endpoints the client calls
- [Testing](testing.md) — frontend test setup and mocking rules
