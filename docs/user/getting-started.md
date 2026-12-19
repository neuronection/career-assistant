# Getting started

Career Assistant runs in two ways, both first-class:

- **Desktop app** — a local window (pywebview) with a system tray, a SQLite
  database and everything under your OS data directory. No Docker, no
  Postgres, no browser needed.
- **Web / self-hosted** — one container (or one uvicorn process) serving the
  API and the built web app, backed by PostgreSQL. Reach it from any browser.

This page covers both. If you just want to try it, the desktop app is the
fastest path. If you are deploying for others, see
[Deployment](../dev/deployment.md) instead.

## Prerequisites

- **Desktop:** a prebuilt package needs nothing installed; running from
  source needs **Python 3.12+**.
- **Self-hosted:** **Docker** + Docker Compose, or **Python 3.12+** and
  **Node 26+** for a bare-metal install.
- **An OpenAI-compatible LLM provider** (API key + endpoint) for AI
  features. Configure it in the app after first launch — there are no AI
  environment variables. For offline development you can opt into the
  built-in mock provider.

## Install the desktop app

Download the installer for your platform from the
[Releases](https://github.com/neuronection/career-assistant/releases) page:

| Platform | File |
|---|---|
| Windows | `CareerAssistant-windows-x64.exe` (portable) |
| Linux (AppImage) | `CareerAssistant-x86_64.AppImage` |
| Linux (deb) | `careerassistant_amd64.deb` |

Linux needs `libgtk-3`, `libwebkit2gtk-4.1` and an AppIndicator host (the
tray degrades gracefully without one).

### Run the desktop app from source

```bash
cd backend
uv sync --extra desktop
uv run python -m careerassistant              # window + tray (default)
uv run python -m careerassistant app --tray   # tray-only boot (auto-start)
uv run python -m careerassistant web          # loopback server + browser (normal login)
uv run python -m careerassistant seed         # migrations + system data (banks arrive as packs)
```

First launch creates a strong per-instance key file (`auth_keys.json`,
0600) and applies migrations, seeding system data (notification kinds,
official provider tiles, the econ-region gazetteer; opt out with
`CAREER_SKIP_SEED=1`). **No catalog or reference-bank content ships with the
app**: the catalog page starts empty, and an admin loads the official catalog
with one click — which installs the reference-banks tile first — or uploads
pack zips under Settings → Data providers. Closing
the window keeps the app running in the tray after a first-run opt-in prompt
— see [Desktop app](desktop-app.md).

## Install the self-hosted stack

```bash
git clone https://github.com/neuronection/career-assistant.git
cd career-assistant

cp docker/.env.production.example .env
# Edit .env — set the three CAREER_*_KEY secrets and
# POSTGRES_PASSWORD (long random values, each key generated separately)

docker compose -f docker/docker-compose.prod.yml up -d --build
```

An older install may still keep its live env at `docker/.env`; the next
`--upgrade` migrates it to the root `.env` (the old tree keeps its own copy
for `--rollback`).

The app is on `http://<host>:8100`. Migrations run automatically on every
start. For a single-host stack with bundled nginx (TLS-ready) use
`docker/docker-compose.standalone.yml` instead. First-time deploys can also
use `./scripts/run-docker.sh`; existing installs refresh via
`./scripts/update-docker.sh`.

The web deployment runs the family `authenticated` instance mode: the
first boot shows the login screen — register the first user (it
automatically becomes the admin) and sign in from then on. Self-service
registration is a per-deployment switch (`CAREER_REGISTRATION_ENABLED`,
default on): with it off, `POST /auth/register` refuses, the login screen
hides its register action, and an admin creates accounts instead
([Settings → Users](settings.md#users-settingsusers)). The desktop
app (`python -m careerassistant app`) runs `open` (Desktop Identity Mode):
no login screen — the native window boots straight into your data using a
one-time bootstrap code exchanged with the local server (no secret in the
URL or browser storage). The system-browser `careerassistant web` mode has
no native bridge, so a fresh profile starts `authenticated`: register the
first user (it becomes the local admin) and sign in normally. An existing
`open` desktop profile is refused in `web` mode with guidance — launch the
native window to set login credentials (Settings → Users → Require login)
or reset the local profile.

See [Deployment](../dev/deployment.md) for the full configuration reference,
TLS, upgrades, backups and bare-metal installs.

## Connect an AI provider

AI features are unconfigured on a fresh install, so the app opens the
[first-run AI setup](ai-setup.md) step on boot — pick a provider, test the
connection and assign the model defaults, or **Skip for now** and configure
later. The manual route is **Settings → My AI Configuration**:

1. Pick a provider (OpenAI, OpenRouter, or any OpenAI-compatible endpoint —
   for a fully local setup point it at Ollama `http://localhost:11434/v1` or
   LM Studio).
2. Paste the API key. Keys are encrypted at rest and masked in every
   response.
3. Choose models and assign them to tasks (matching, generation, parsing,
   chat…). Assignments can differ per task.

Until a provider is configured, AI endpoints answer `503`. In development
you can instead start the backend with the built-in mock provider
(`./scripts/run-dev.sh --mock-ai` or `CAREER_MOCK_AI=1`) so everything works
offline — the mock can never serve results in production.

## Your first session

1. **Onboard.** The wizard walks you through interests, skills, work-style
   preferences, education and constraints — or pick a **start path** (explore
   careers, target a known job, start from your CV, or just browse) and
   answer only what your path needs. See
   [Onboarding and your profile](onboarding-and-profile.md).
2. **Explore the catalog.** Browse job families as a tree, then follow typed
   relations in the graph. See
   [Explore the job catalog](explore-the-catalog.md).
3. **Get matched.** Score jobs with AI and with your own score, then filter
   the rankings. See
   [Matching and rankings](matching-and-rankings.md).
4. **Search live postings.** Connect a board, then filter and save searches
   on the Explore page. See
   [Postings and search](postings-and-search.md).
5. **Build a CV.** When you are ready, open CV Studio. See
   [CV Studio overview](cv-studio.md).

## Where your data lives

- **Desktop:** under your OS data directory — the SQLite database, uploads,
  the per-instance key file `auth_keys.json` and the checkpointer database.
  Nothing is sent anywhere except the AI calls you configure.
- **Self-hosted:** the Postgres volume (`db_data`) and the uploads volume
  (`uploads_data`). Back them up — see
  [Deployment](../dev/deployment.md#backups).

Read [Privacy and security](privacy-and-security.md) for the full picture.

## Next

- [Onboarding and your profile](onboarding-and-profile.md)
- [Feature catalog](features.md)
- [Troubleshooting](troubleshooting.md)
