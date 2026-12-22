# Desktop packaging

The desktop app is the same backend + SPA frozen into a native package with
**PyInstaller**, launched through `python -m careerassistant`. Linux ships
`.deb` + AppImage; Windows ships a portable one-file `.exe`; releases are
tag-driven.

## Modes

`backend/careerassistant/__main__.py` is the dispatcher:

```bash
python -m careerassistant [app|web|seed|backup|restore ZIP]
python -m careerassistant app --tray     # background auto-start
python -m careerassistant enginecheck    # PDF engine health probe
```

| Mode | Behaviour |
|---|---|
| `app` (default) | pywebview window over a local loopback server, with tray + background mode; the `js_api` bridge delivers a one-time bootstrap code for the desktop session |
| `app --tray` | Tray-only boot (for auto-start on login) |
| `web` | Fixed loopback port + system browser (no window shell, no `js_api` bridge → fresh profile defaults `authenticated`: login/register; existing `open` profile refused with guidance; no URL secret) |
| `seed` | Apply migrations + idempotent reference banks (no catalog pack), then exit |
| `backup` / `restore ZIP` | Local profile backup/restore |
| `enginecheck` | Print one PDF through the engine and report page-count health |

All modes except `enginecheck` bootstrap the local profile first: platform
data dir, migrations, and (unless `CAREER_SKIP_SEED=1`) seeding.

## Desktop shell auth bootstrap

The pywebview window (`app` mode) exposes `DesktopApi.shell_code()` over the
in-process `js_api` bridge: it asks the server's auth-kit
`ShellBootstrapStore` for a fresh one-time high-entropy code (single-use,
~30 s TTL, boot-bound). The SPA POSTs it as JSON `{code}` to the loopback
same-origin `POST /api/v1/auth/desktop/exchange`; open desktop receives
`local-boot` session cookies plus HttpOnly `SameSite=Strict` `career_shell`
and `career_desktop_csp` cookies, while authenticated desktop and server/web
answer 404 before any cookie check. Login/register/demo/refresh responses
re-arm the shell/marker cookies; logout/logout-all and a server restart
invalidate them, and stale markers keep the strict web CSP. The code is
never placed in a URL, storage, log or Referer; the retired query/header
shell secret is gone. System-browser `web` mode and the Vite dev server
(`./scripts/run-dev.sh`) have no pywebview bridge to deliver a code, so
they are shell-less and default fresh profiles to
`CAREER_AUTH_MODE=authenticated` (login/register; first user becomes
admin). An existing `open` desktop profile cannot authenticate through a
system browser; the backend refuses that shell-less boot with guidance to
use the desktop window (set login credentials) or reset the local profile
(`./scripts/run-dev.sh --reset`). The SPA also has no CSP query marker:
`'unsafe-eval'` follows the HttpOnly marker cookie only.

### Dev proxy and refresh origin

`frontend/vite.config.ts` preserves the browser `Host` (no Host rewrite),
so the desktop/local refresh rule sees a loopback listener origin matching
the browser `Origin` (`http://localhost:3100` by default). `scripts/run-dev.sh`
also exports `CAREER_PUBLIC_URL` to the browser-facing origin
(`http://localhost:3100`, overridable) so server/web refresh uses the
configured public origin; set it to the browser origin for LAN/tunnel
access. Behind any other proxy that rewrites `Host`, set `CAREER_PUBLIC_URL`
(server/web) or preserve `Host` (desktop/local).

## Building Linux packages

```bash
(cd frontend && npm ci && npm run build)          # the spec requires frontend/dist
uv run pyinstaller --clean --noconfirm packaging/career-assistant.spec

packaging/build-linux.sh [bundle|deb|appimage|all] [version]
```

- `bundle` — the PyInstaller onedir tree at `backend/dist/careerassistant`.
- `deb` — bundle + `.deb` (needs `dpkg-deb`; runtime needs
  `libwebkit2gtk-4.1`).
- `appimage` — bundle + AppImage (needs `appimagetool`; self-contained).
- `all` — the default.

The spec reads the app version from `backend/app/__init__.py`, so a release
tag must match it. Env overrides: `CA_ONEFILE=1|0` (default one-file on
Windows/macOS, onedir on Linux), `CA_CONSOLE=1` to keep a console.

### Runtime data files

PyInstaller only collects Python modules, so every file the app *reads*
must be added to the spec's `datas`. The builtin extension bundles are the
critical set: the registry validates each `manifest.json` at registration
and fails closed, and the admin docs surface serves the per-bundle
markdown. `packaging/bundle_data.py` projects those files (and only
`.json`/`.md`, no `__pycache__`) and the spec imports it;
`backend/tests/test_packaging_data.py` fails when a builtin manifest or doc
is not covered. The same set is copied into the Docker image, where
`contracts/` must also ship (the schemas the registry validates against).

## The PDF engine

CV export and page counting need a print engine. The build installs
`requirements-pdf.txt` and `playwright install chromium --only-shell`, and the
headless shell is bundled into Linux packages. On Windows the frozen app uses
the **system Edge/Chrome channels** instead of bundling Chromium.

Without an engine, export answers `503` (print-view fallback) and page counts
are flagged `unverified` — capability detection, never a hard dependency.
Probe a frozen install with `careerassistant enginecheck`.

## The T2 sandbox child assets

The extension sandbox spawns its child as
`<interpreter> -I -B child.py`. The spec ships the
bootstrap as **data** so it exists as a real file in the frozen layout:

```text
<bundle>/_internal/app/extensions/runtime/sandbox/child.py
```

Frozen builds bundle **no interpreter** (`sys.executable` is the app
bundle itself) — the capability check in
`app/extensions/runtime/sandbox/runtime.py` probes both halves at spawn
and T2 imports honestly self-disable with the remedy on frozen installs
(a future package may drop a runtime at
`<bundle>/_internal/runtime/python` without code changes). Detection
logic is pinned by `tests/test_extension_sandbox_runtime.py` (mocked
lookups — no frozen build required).

## Releases

`.github/workflows/release.yml` triggers on `v*` tags:

1. **Verify the tag matches the app version** (fails otherwise).
2. **Linux job** (`ubuntu-22.04`): build frontend, install PDF deps, build
   `.deb` + AppImage, smoke-test the frozen bundle (headless web mode + a
   desktop launch under xvfb), upload artifacts and publish the GitHub
   Release. Stable-name download aliases are created
   (`CareerAssistant-x86_64.AppImage`, `careerassistant_amd64.deb`).
   The smoke includes one **stdio MCP source sync** (script tier): spawn a
   local FastMCP server from the frozen app and sync one source — pinning
   the frozen-build PATH lesson (stdio spawns
   ride the mcp SDK's sanitized env with PATH preserved; a broken spawn
   path must fail the release, not surface as a silent sync error).
3. **Windows job** (`windows-latest`): build the one-file exe, smoke-test
   headless web mode, rename and upload.

Use `scripts/version_manager.py` for the version bump; the release tag is
created by CI on the merged `main` (see [Releases](development.md#releases)).

## CI workflows

| Workflow | Purpose |
|---|---|
| `ci.yml` | pytest: both backend lanes shard their parallel pass across two count-balanced matrix jobs and run the whole-tree serial lane once (SQLite only); a sibling job overlaps the tree-only checks (partition, spawner, contract) and the static checks (tracing, contract, OpenAPI, mypy, ratchet, audit), and the aggregate gates carry the protected contexts (`Backend (ruff + pytest)`, `Backend on SQLite (desktop profile)`) and enforce one combined coverage floor; frontend build + vitest, ruff, mypy + the ratchet, blocking pip-audit/npm audit, the required assistant-ui drift audit (`quality-gates` job), docs-sync, packaging + docker + e2e |
| `release.yml` | Tag-driven packaging and GitHub Release |
| `ai-alignment.yml` | The AI architecture gate (`scripts/check-ai-alignment.sh`) |
| `drift-audit.yml` | Weekly assistant-ui drift sweep + vendored-audit-script freshness (the PR gate lives in `ci.yml`) |
| `gitleaks.yml` | Secret scanning |

## Related

- [Deployment](deployment.md) — the server-side stack
- [Development workflow](development.md) — the verification gates
- [User: Desktop app](../user/desktop-app.md)
