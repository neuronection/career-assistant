# Desktop app

The desktop app runs Career Assistant as a local application: a pywebview
window with a system tray, a SQLite database, and everything under your OS
data directory. No Docker, no Postgres, no browser required.

## Running it

Download a prebuilt package from the
[Releases](https://github.com/neuronection/career-assistant/releases) page
(Windows `.exe`, Linux `.deb` or AppImage), or run it from source:

```bash
cd backend
uv sync --extra desktop
uv run python -m careerassistant              # window + tray (default)
uv run python -m careerassistant app --tray   # tray-only boot (auto-start)
uv run python -m careerassistant web          # loopback server + browser (normal login)
uv run python -m careerassistant seed         # migrations + system data (banks arrive as packs)
```

Linux needs `libgtk-3`, `libwebkit2gtk-4.1` and an AppIndicator host (the
tray degrades gracefully without one).

## First launch

First launch creates a strong per-instance key file (`auth_keys.json`,
0600) and applies migrations, seeding system data (notification kinds,
official provider tiles, the econ-region gazetteer; opt out with
`CAREER_SKIP_SEED=1`). **No catalog or reference-bank content ships with the
app**: the catalog page starts empty and an admin loads the official catalog
with one click — installing the reference-banks tile first — or uploads pack
zips under Settings → Data providers. AI
providers are configured in-app through the [first-run AI setup](ai-setup.md)
step (or **Settings → My AI Configuration**) — for a fully local setup, point a
provider at Ollama (`http://localhost:11434/v1`) or LM Studio.

## Sign-in and sessions

The native window signs you in automatically in the default `open` mode:
the app shell hands the page a fresh one-time boot code in memory, the page
exchanges it with the local server, and the server sets short-lived,
boot-bound cookies (the session plus the desktop shell/CSP marker). No
secret appears in the URL, browser storage, logs or Referer, and the code
is single-use and expires quickly. If you switch the app to require login,
the normal sign-in screen applies. The `web` mode (system browser, no
native window bridge) cannot receive the one-time code: a fresh profile
boots `authenticated` and shows the login/register screen (first user
becomes admin), never falling back to a URL secret. An existing `open`
desktop profile is refused in `web` mode with guidance — use the native
window to set login credentials or reset the local profile. Signing out
clears the session and shell cookies, and restarting the app invalidates
the previous boot's shell/marker cookies.

## The tray

Closing the window keeps the app running in the tray (after a first-run opt-in
prompt):

- **Scheduled searches, syncs and alerts continue** in the background.
- **Native toasts** arrive through the desktop notification channel, honoring
  quiet hours and opening the relevant item on click.
- **Sync-now and saved-search controls** live in the tray menu, and
  **Configure AI provider** opens Settings → AI without hunting for it.
- **Misfired runs catch up on boot** (for example after the machine slept).

Quit from the tray menu. A **second launch focuses the running window**
instead of starting a duplicate (single-instance lock), and **auto-start on
login** is opt-in from the tray menu and boots tray-only.

## The PDF engine

CV export and page counting use a real print engine. Linux packages bundle
the headless Chromium shell; the Windows exe uses the system Edge/Chrome
channels. Without an engine, export answers `503` (with a print-view fallback)
and page counts are flagged `unverified` — a capability, never a hard
dependency.

To check a frozen install:

```bash
careerassistant enginecheck
```

## Related

- [Getting started](getting-started.md) — install paths for both modes
- [Notifications and scheduler](notifications-and-scheduler.md) — what keeps running
- [Desktop packaging](../dev/desktop-packaging.md) — the developer view
