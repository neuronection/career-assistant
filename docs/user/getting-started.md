# Getting started

Choose the setup that fits your workspace. After setup, [explore your first role](#your-first-session) with or without an AI provider.

- [Desktop app](#install-the-desktop-app) for a personal profile on Windows or Linux.
- [Self-hosted web app](#install-the-self-hosted-stack) for browser access and separate user accounts.

## Install the desktop app

Your profile, uploads and SQLite database stay in your computer's application data directory. No login, Docker or separate database server is required.

Choose one file from the [desktop downloads](https://github.com/neuronection/career-assistant/blob/main/README.md#desktop) or browse [all releases](https://github.com/neuronection/career-assistant/releases).

| Platform | How to start |
| --- | --- |
| Windows x64 | Open the portable `CareerAssistant-windows-x64.exe`. |
| Linux AppImage | From the download directory, run `chmod +x CareerAssistant-x86_64.AppImage`, then `./CareerAssistant-x86_64.AppImage`. |
| Debian or Ubuntu amd64 | From the download directory, run `sudo apt install ./careerassistant_amd64.deb`, then open Career Assistant from the application menu. |

If you downloaded a versioned file, use its actual name in the command. Linux needs GTK 3 and WebKitGTK 4.1. An AppIndicator host enables the tray icon. See [Desktop app](desktop-app.md) for tray behavior and startup options.

### First launch

1. Open Career Assistant. The app creates its local database and encryption keys automatically.
2. Connect an [AI provider](#connect-an-ai-provider) or select **Skip for now**.
3. Open the empty catalog and choose **Load the official catalog**. The app installs the reference banks first and then the job catalog. For offline installation, [import pack ZIP files](data-providers.md).
4. [Explore a role](#your-first-session). If you enable the tray option, closing the window leaves the app running.

For developer builds, see [Desktop packaging](../dev/desktop-packaging.md).

### Running locally in a browser

When running from source, `uv run python -m careerassistant web` in the backend directory opens a browser and requires login. On a fresh profile, register the first account to become the local administrator. If your desktop profile opens without a password, launch the native app and enable **Settings → Users → Require login** before switching to browser mode.

## Install the self-hosted stack

Use a Linux host with Docker and Compose v2, at least 4 GB of RAM and about 5 GB of free disk space. Keep the host private during setup.

1. Follow the [release installer guide](../dev/deployment.md#server-install-from-a-release-bundle). The installer generates secrets, starts PostgreSQL and the app, and prints the address. For a source build, use [manual Compose](../dev/deployment.md#quick-start-docker-compose) instead.
2. Open the printed address on the server (default port 8092). For a remote machine, follow the [connection instructions](../dev/deployment.md#connect-to-the-server).
3. Register the first account. It becomes the administrator. Open the empty catalog and choose **Load the official catalog** or [import data packs](data-providers.md).
4. Configure [TLS and backups](../dev/deployment.md) before sharing access. If self-service registration is disabled, create accounts in [Settings → Users](settings.md#users-settingsusers).

If someone else runs your server, sign in with the account they provide and go to [your first session](#your-first-session).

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
2. **Explore the catalog.** Browse job families as a tree, open a role and follow its connections in the graph. See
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
  AI requests, source synchronization and integrations can contact external services.
- **Self-hosted:** the Postgres volume (`db_data`) and the uploads volume
  (`uploads_data`). Back them up — see
  [Deployment](../dev/deployment.md#backups).

Read [Privacy and security](privacy-and-security.md) for the full picture.

## Next

- [Onboarding and your profile](onboarding-and-profile.md)
- [Feature catalog](features.md)
- [Troubleshooting](troubleshooting.md)
