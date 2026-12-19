# Deployment Guide

New server? [Choose an installation method](installation.md) or go straight to one of the two deployment paths.

- **Server operators (recommended):** the **source-free release bundle** —
  `career-compose-vX.Y.Z.tar.gz` from the GitHub release, images pinned by
  digest, installed by `scripts/install.sh` inside the bundle. No source, no
  build toolchain on the host.
- **Developers / source checkouts:** the compose stack built from a clone —
  `scripts/run-docker.sh` (first deploy) and `scripts/update-docker.sh`
  (refresh), as documented below.

The stack implements the family deployment contract: one-shot `migrate` + `serve` entrypoint modes,
split owner/app DB credentials, `/health` + `/ready` probes, scheme-derived
cookies, and off-host-capable backups with a run ledger.

---

## Server install from a release bundle

Check the [server requirements](installation.md#before-you-start) first. The installer uses your existing Docker setup and preserves generated credentials when updating `.env`.

Keep the host private until the first administrator has registered. Choose one release method. Each installs the same bundle with a pinned application image in `~/career-assistant` by default.

### Download the GitHub release script

Use the same terminal for each step. Stop if a command fails. The script stays in a shared installers folder, separate from the running app in `~/career-assistant`.

**1. Create a folder for the installers**

```bash
mkdir -p ~/.local/share/neuronection/installers
cd ~/.local/share/neuronection/installers
```

**2. Download the [release script](https://github.com/neuronection/career-assistant/releases/latest/download/career-bootstrap.sh)**

```bash
curl -fLO https://github.com/neuronection/career-assistant/releases/latest/download/career-bootstrap.sh
```

**3. Review and verify**

Open `career-bootstrap.sh` in your preferred editor. To verify the release and see the proposed installation directory without starting the app, run this optional check.

```bash
bash career-bootstrap.sh --dry-run -- --bind 127.0.0.1
```

**4. Choose one setup**

**Use the defaults** to generate `.env` and start the app.

```bash
bash career-bootstrap.sh -- --bind 127.0.0.1
```

<details>
<summary>Optional · Edit <code>.env</code> before the first start</summary>

Instead of the default command, generate the configuration without starting the app.

```bash
bash career-bootstrap.sh -- --bind 127.0.0.1 --env-only
```

Open `~/career-assistant/.env` in your editor. Change `HTTP_PORT` if port 8092 is in use. If you set `CAREER_PUBLIC_URL`, match it to the address you will use in your browser. Keep the generated credentials private and unchanged. Save the file, then start the app.

```bash
cd ~/career-assistant
bash scripts/install.sh
```

</details>

If asked to mount a folder for extension bundles, press **Enter** for No unless you need local imports. Continue to [connect to the server](#connect-to-the-server).

### Use a Git checkout

Choose this option to inspect the repository alongside the script. The shallow clone downloads the latest source tree with one commit of history. Run the following in a directory where you want to keep the checkout.

```bash
git clone --depth 1 https://github.com/neuronection/career-assistant.git career-setup
cd career-setup
```

Review `scripts/bootstrap.sh`, then make it executable and run it from the checkout.

```bash
chmod +x scripts/bootstrap.sh
./scripts/bootstrap.sh -- --bind 127.0.0.1
```

The script stays in `career-setup/scripts/bootstrap.sh` under the directory where you ran the clone. It installs the latest stable release separately. Running `scripts/install.sh` directly from a fresh clone skips the release manifest and image selection. To build the checked-out source, follow [Quick start (Docker Compose)](#quick-start-docker-compose).

### Connect to the server

First [check readiness](installation.md#check-the-first-start) on the server. With the loopback binding, only that machine can reach the app directly.

- **On the server**, open <http://127.0.0.1:8092>.
- **From another computer**, run the following command on that computer. Replace `user@server` with your SSH login. Keep the session open and visit <http://127.0.0.1:8092> in your local browser.

```bash
ssh -N -L 8092:127.0.0.1:8092 user@server
```

The first port is local and the second is on the server. If you changed `HTTP_PORT`, use the new port in both places and in the URL. [Register the first administrator](#first-boot-walkthrough) before [setting up public access](#reverse-proxy-bring-your-own).

### Bootstrap options

`--dir DIR`, `--ref vX.Y.Z` (pin an exact release),
`--dry-run` (resolve + verify + print, write nothing), `--offline
career-compose-vX.Y.Z.tar.gz` (already-downloaded bundle, no network
download), and `--` to forward installer flags — e.g.
`-- --http-port 8092` or `-- --integrations-dir /srv/career/integrations`. Use the [GitHub releases page](https://github.com/neuronection/career-assistant/releases) for versioned assets.

### Manual release bundle

Download `career-compose-vX.Y.Z.tar.gz`, `manifest.json` and `SHA256SUMS` from the [same GitHub release](https://github.com/neuronection/career-assistant/releases) into an empty directory. Run the following there with GNU sha256sum. Substitute the actual version in the archive name.

```bash
sha256sum --ignore-missing -c SHA256SUMS
```

Continue only if **both** the archive and `manifest.json` report `OK`. The checksums also cover installer scripts you may have skipped. Use a fresh destination and stop on any error.

```bash
mkdir ~/career-assistant
tar -xzf career-compose-vX.Y.Z.tar.gz -C ~/career-assistant
cp manifest.json ~/career-assistant/
cd ~/career-assistant
bash scripts/install.sh --bind 127.0.0.1
```

What `scripts/install.sh` does (see [docker/README.md](../../docker/README.md)
for the full flag table): generates `.env` from the example with
fresh secrets (`umask 077`, never printed, never overwritten on a re-run) →
pins `CAREER_IMAGE` from the release manifest (the bootstrap forwards
`--image app=<digest>`; priority: `--image [KEY=]REF` > `--image-tag` >
`$CAREER_IMAGE` > manifest > existing `.env`) → sets `HTTP_PORT` →
optionally configures the **operator feeder** (a first install asks once,
default No; `--integrations-dir PATH` / `--no-integrations` decide it
non-interactively — it writes `docker/docker-compose.integrations.yml` plus
the two `CAREER_EXTENSION_*` values) →
pre-flights published ports → pulls → `up -d` → waits for `/health` →
prints the URL and the first-admin note. Exit codes: `0` ok · `1`
usage/prereq · `2` image pull · `3` compose config/start or health · `4`
port conflict.

Port plan: the bundle publishes one host port (`HTTP_PORT`, default 8092).
Multiple Neuronection stacks on one host get distinct ports
(`--http-port 8090/8091/8092` for health/study/career).

### Updating a bundle install

Rerun the saved release script to check for updates. If you used the Git checkout instead, run `bash scripts/bootstrap.sh` from the checkout and pass the same flags.

Each upgrade extracts into `<install>.new`, preserves `.env`, the compose
override, certificates and backups, swaps only after verification, and keeps
the previous tree at `<install>.old`; `--rollback` swaps it back. The install
dir/port/version are recorded under
`${XDG_STATE_HOME:-~/.local/state}/neuronection/career/`.

```bash
bash ~/.local/share/neuronection/installers/career-bootstrap.sh
```

The bootstrap reads the installed `manifest.json`, prints `vX → vY`, and asks
before upgrading (default **No**). Answer `y`, or pass `--upgrade` to consent
up front (scripts, cron, Ansible):

```bash
bash ~/.local/share/neuronection/installers/career-bootstrap.sh --upgrade
```

Either path takes a backup first (`scripts/backup.sh`; skip with
`--no-backup`), stops if the backup fails, downloads and verifies the new
bundle, extracts it over the install directory (`.env` is not in the
bundle, so secrets and settings survive), places the new `manifest.json`, and
runs the new release's `scripts/update.sh`: pin move, migrations, `/health`
wait. The previous pin is kept as a comment in `.env` for rollback, and
no data volume is removed. With no terminal the bootstrap never prompts — it
prints the `--upgrade` command and re-runs the current installer instead.

Declining (or re-running while already current) is still the repair path: the
existing installer re-runs with nothing downloaded and `.env` untouched.

Manual equivalent, if you prefer to stage the release yourself:

1. Read the release notes; take a backup (`scripts/backup.sh` — off-host
   destination via `BACKUP_REMOTE`).
2. Download the new release's bundle + `manifest.json` + `SHA256SUMS`.
3. Extract over the install directory — `.env` is not in the
   bundle, so secrets and settings survive; copy the new `manifest.json` in.
4. `bash scripts/update.sh` — bumps `CAREER_IMAGE` to the new manifest
   digest, pulls, `up -d`, waits for `/health`. The previous pin is kept
   (a comment in `.env` + the printed rollback command) and no
   destructive data operation ever runs.

Rollback: `bash scripts/update.sh --image <previous pin>` (recorded in
`.env`), and restore the pre-upgrade dump with
`scripts/restore.sh <archive>` (add `--with-env` to place the archived env
beside `.env`) if the release migrated the schema — pre-1.0 there is
no downgrade path, so keep the previous bundle and a backup before every
update.

## Quick start (Docker Compose)

Use this path to build from source instead of installing a released image. The standalone stack includes PostgreSQL, the app and nginx. Start with a fresh directory, a free port 8092, Git, Docker with Compose v2 and Python 3 for secret generation.

### Prepare a source checkout

```bash
git clone https://github.com/neuronection/career-assistant.git
cd career-assistant
umask 077
cp docker/.env.production.example .env
```

For reproducible builds, check out your chosen [release tag](https://github.com/neuronection/career-assistant/releases) before copying the example. Never overwrite an existing `.env`. Use the production example above for this stack. The root `.env.example` is for development.

Edit the root `.env`. Replace **all five placeholders**. Run the first command separately for each of `CAREER_SESSION_KEY`, `CAREER_REFRESH_KEY`, `CAREER_DB_OWNER_PASSWORD` and `CAREER_DB_PASSWORD`. Run the second once for `CAREER_DATA_KEY` (Fernet). Store the values securely.

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
python3 -c 'import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'
```

For a local first boot, set these values in the same file. The default bind without an override exposes HTTP on all interfaces.

```dotenv
HTTP_BIND=127.0.0.1
HTTP_PORT=8092
CAREER_PUBLIC_URL=http://127.0.0.1:8092
```

Choose **one** startup method below. Both use the same credentials and persistent volumes. The one-shot `migrate` service must finish successfully before the app starts.

### Option A — source helper

```bash
chmod +x scripts/run-docker.sh
HTTP_PORT=8092 ./scripts/run-docker.sh
```

Pass the port explicitly so the helper checks the correct address. The separate `scripts/install.sh` expects a pinned image, normally supplied by the release bundle.

### Option B — manual Compose

```bash
docker compose --env-file .env -f docker/docker-compose.standalone.yml config --quiet
docker compose --env-file .env -f docker/docker-compose.standalone.yml up -d --build
```

### Verify startup

Once the app starts, run `curl -fsS http://127.0.0.1:8092/ready`. On success, open <http://127.0.0.1:8092> and follow the [first boot walkthrough](#first-boot-walkthrough). If readiness fails, inspect the service logs.

```bash
docker compose --env-file .env -f docker/docker-compose.standalone.yml logs --tail=80 migrate app nginx
```

To stop without removing data, use `docker compose --env-file .env -f docker/docker-compose.standalone.yml stop`. Update the public URL and proxy settings before opening access. The separate `docker/docker-compose.prod.yml` stack omits nginx and publishes the app on `CAREER_API_PORT` (default 8100) for an existing proxy.

### Credential split

Two DB roles, two secrets:

| Role | Used by | Env |
|---|---|---|
| **owner** (DDL) | the one-shot `migrate` service only | `CAREER_DB_OWNER_PASSWORD` → `CAREER_MIGRATIONS_DATABASE_URL` |
| **app** (DML only) | the web app | `CAREER_DB_PASSWORD` → `CAREER_DATABASE_URL` |

The app container never receives the owner DSN or password, so a leaked app
container cannot `CREATE` or `DROP` anything. `migrate` provisions the app
role (`CAREER_DB_APP_USER`, default `neuronection_career_app`), its grants
and default privileges, the `vector` extension, the LangGraph checkpoint
schema, every known vector space, and the Alembic chain — then re-grants
and verifies (the job fails loudly if the app role could DDL).
Both split passwords are required by the compose path (`:?` guards); there is
no fallback to a shared password. Legacy single-role installs omit the split
marker and boot with a loud warning at serve time.

### Readiness vs liveness

- `GET /health` — liveness: 200 unless the process is broken (degraded-open
  storage details ride the payload).
- `GET /ready` — readiness: 200 only after boot completed, the database is
  reachable **at this release's Alembic head** (the migrate job finished),
  and required object storage is available. Anything else is a `503`, so a
  proxy/monitor pulls a half-migrated or still-booting instance out of
  rotation. Soft signals (optional storage degradation, Redis) never flip
  it. Both routes are exposed through the bundled nginx.

### First boot walkthrough

1. **Register the admin** — the web deployment runs the family
   `authenticated` instance mode (identity-auth §4): the first boot shows
   the login screen, register the first user (it automatically becomes
   the admin). The desktop app (`python -m careerassistant`) runs `open`
   instead — no login at all (Desktop Identity Mode, implicit local
   owner). Modes are set once on an empty database (`CAREER_AUTH_MODE`)
   and are DB-authoritative afterwards.
2. **Load the reference data** (the app ships no catalog and no reference
   banks): open the empty catalog page as the admin and use **Load the
   official catalog** — the one-click chain installs and applies the
   `reference-banks` tile first (assessment questions/batteries, CV layouts,
   metric dimensions/anchors, skill packs as drafts) and then the job catalog
   — or add an uploaded/official pack under Settings → Data providers. Each
   bank-fed surface shows what is still missing.
   For a bare-metal dev/demo database, `./scripts/seed.sh` also installs the
   pinned fixture copies; `python -m careerassistant migrate` registers the
   official tiles but never fetches or applies them.
3. **Configure AI** — Settings → Instance AI Configuration (admin) or My AI
   Configuration (personal). A fresh production install starts unconfigured:
   AI endpoints answer `503` until the caller's personal provider or an
   instance provider is configured (OpenAI, OpenRouter, or a local
   Ollama/LM Studio via an OpenAI-compatible base URL). There are deliberately
   no `AI_*` env vars.
4. Onboard your profile and start exploring.

### Configuration reference (.env)

| Variable | Required | Default | Notes |
|---|---|---|---|
| `CAREER_SESSION_KEY` / `CAREER_REFRESH_KEY` / `CAREER_DATA_KEY` | yes | — | The per-purpose key family (identity-auth §8): session-JWT signing / refresh-JWT signing / Fernet for secrets at rest. Three **independent** secrets, all three or none (partial pins fail closed) — generate each with `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`. Never derived from each other. |
| `CAREER_TRUSTED_PROXY_COUNT` | no | `1` (compose) | Rightmost `X-Forwarded-For` hops trusted for per-IP limits (§7/§16). The compose stacks are proxy-fronted by design; keep `1` behind one proxy, `0` for direct exposure. |
| `CAREER_COOKIE_SECURE` / `CAREER_PUBLIC_URL` / `CAREER_TLS` | no | derived | Cookie `Secure` **derives from the public scheme** (deployment contract): set `CAREER_PUBLIC_URL=https://…` (Secure on) or `http://…` (off, so LAN/VPN login works); `CAREER_TLS=1` is the no-domain escape hatch. An explicit `CAREER_COOKIE_SECURE=true\|false` overrides both. Never hard-coded `true`. `CAREER_PUBLIC_URL` is also the auth-kit refresh same-origin origin in server/web mode (a browser `Origin` must match it exactly; the dev stack sets it to the Vite browser origin). |
| `CAREER_AUTH_MODE` | no | `authenticated` | Init-only instance mode (`open` is desktop-only and refused on server). Post-init flips are ignored. |
| `CAREER_REGISTRATION_ENABLED` | no | `true` | Disable to close the public registration route. |
| `CAREER_AUTH_ACCESS_TTL_MINUTES` / `CAREER_AUTH_REFRESH_TTL_DAYS` / `CAREER_AUTH_REFRESH_ABSOLUTE_DAYS` | no | `60` / `7` / `30` | Session lifetimes (identity-auth §8). |
| `CAREER_AUTH_LOCKOUT_THRESHOLD` / `CAREER_AUTH_LOCKOUT_MINUTES` | no | `5` / `15` | Login brute-force lockout (§7). |
| `CAREER_RATELIMIT_AUTH` / `_AUTH_EMAIL` / `_AI` / `_MCP` / `_DEFAULT` | no | `10` / `30` / `30` / `120` / `240` | Per-bucket rate ceilings, requests/minute (`0` disables a bucket). |
| `POSTGRES_PASSWORD` | legacy only | — | Legacy alias accepted by host backup/restore when `CAREER_DB_OWNER_PASSWORD` is unset; compose does **not** use it to bootstrap the DB. |
| `CAREER_DB_OWNER_PASSWORD` / `CAREER_DB_PASSWORD` | yes | — | Distinct owner/app secrets (credential policy): the owner bootstraps the DB and is used by `migrate` only; the app connects with the DML-only app role. Generate each separately. |
| `CAREER_DB_APP_USER` | no | `neuronection_career_app` | The DML-only app role name `migrate` provisions. |
| `CAREER_MIGRATIONS_DATABASE_URL` | migrate only | *(composed)* | The explicit owner-DSN seam; the compose `migrate` service composes it from `POSTGRES_USER` + `CAREER_DB_OWNER_PASSWORD`. Never set it on the app. |
| `CAREER_DB_SPLIT` | migrate only | `1` (compose) | Owner-side split marker (credential policy, three states): with the migrations URL = supported split; without it = **refuse to boot**; absent = legacy single-role (loud warning in production). |
| `CAREER_DB_APP_ROLE` | app only | `1` (compose) | Serving-side marker: selects split semantics without requiring the owner URL. |
| `POSTGRES_DB` / `POSTGRES_USER` | no | `neuronection_career` / `neuronection_career_owner` | Database name/user (family datastore naming). |
| `CAREER_API_PORT` | no | `8100` | Host port the app publishes on. |
| `CAREER_MAX_UPLOAD_MB` | no | `25` | Per-upload cap (university PDFs, CVs, photos) enforced by the upload service. |
| `CAREER_EXPORT_MAX_MB` | no | `1024` | Data-export ceiling (1–1024 MB), independent of the upload cap. The store's per-object cap binds to `max(upload, export)` when `CAREER_OBJECT_STORAGE_MAX_MB` is unset. |
| `CAREER_CLOUD_PROFILE` / `CAREER_OBJECT_STORAGE_BACKEND` | no | *(empty)* / `local` | `aws`/`azure`/`gcp`/`cloud` plus `s3`/`azure_blob` for provider storage. Leave both empty for the mounted uploads volume. Combine `docker-compose.cloud.yml` for a cloud deployment; see [storage.md](storage.md). |
| `CAREER_CORS_ORIGINS` | no | *(empty)* | Only needed if you serve the SPA from a different origin than the API. |
| `CAREER_IMAGE` | no | `career-assistant:local` | Deploy a pre-built registry image (e.g. `ghcr.io/neuronection/career-assistant:vX.Y.Z`) instead of building. |
| `HTTP_PORT` | standalone | `8092` | Host port the bundled nginx publishes on (standalone flavor). |

### TLS with the bundled nginx (standalone flavor)

Point a DNS A/AAAA record at the host, then use the standalone stack:

```bash
docker compose --env-file .env -f docker/docker-compose.standalone.yml up -d --build
```

By default it serves HTTP on `HTTP_PORT` (8092) — fine for VPN/loopback only, and the
derived cookies stay `Secure`-off so login works (deployment contract). For
internet-facing TLS: set `SERVER_NAME` in `docker/nginx-TLS.conf`, provide
certs at `docker/certs/{fullchain,privkey}.pem` (certbot webroot renewals
answer on port 80), copy `docker/docker-compose.override.example.yml` to
`docker/docker-compose.override.yml`, and uncomment the TLS ports/volumes there
(the scripts merge the override automatically). Do not edit the bundled
`docker-compose.standalone.yml` — an upgrade replaces it. Then make
the cookies derive the public scheme: set `CAREER_PUBLIC_URL=https://…` (or
`CAREER_TLS=1`) in `.env` — session cookies flip to `Secure` without
a hard-coded value. nginx streams SSE without buffering and enforces a 64 MB
body cap (keep it ≥ `CAREER_MAX_UPLOAD_MB`).

## Upgrades

Take a [backup](#backups) before changing versions. For a release bundle, follow [Updating a bundle install](#updating-a-bundle-install).

For a source checkout tracking a branch, run `HTTP_PORT=8092 ./scripts/update-docker.sh` from the project root, adjusting the port to match the deployment. For a manual build, select the desired revision and repeat the Compose commands with the same environment file and stack. Keep the original credentials.

> **Recreate nginx after an app image change.** `proxy_pass http://app:…` is
> resolved when nginx starts, so a rebuilt app can leave nginx on the old
> container IP (502). With the standalone stack, run
> `docker compose --env-file .env -f docker/docker-compose.standalone.yml up -d --force-recreate nginx`
> after the app is up — or use `scripts/update.sh` / `scripts/install.sh`,
> which do it automatically. (The prod flavor ships no bundled nginx.)

Schema migrations apply through the one-shot `migrate` service on every
`up`: it provisions as the owner role (app role, `vector` extension,
checkpoint schema, vector spaces), runs `alembic upgrade head`, re-grants
and verifies — while the `app` service never touches the schema. Pre-1.0
there is **no downgrade path** — pin a version tag if you need
reproducibility.

Before migrating, the entrypoint runs `python -m careerassistant
preflight` and reads the volume's `alembic_version`. A PostgreSQL volume
from before the v0.17 baseline is **not** upgradeable: the migrate service
exits non-zero with that guidance instead of a bare Alembic traceback, and
it never drops the volume for you. Recreate it with `docker compose down
-v` (this destroys the data) or keep running the previous release. The same
check runs outside the container (`python -m careerassistant preflight`)
and in `./scripts/run-dev.sh --web`.

Upgrading a pre-split install: pull the new compose files (they add the
`migrate` service), add `CAREER_DB_OWNER_PASSWORD` / `CAREER_DB_PASSWORD`
to `.env` (rotate the owner password as part of this — the
one-release migration path in the credential policy), and `up -d`. The first migrate
run provisions the app role; nothing else changes for users. The serving
container is refused to boot when the split marker is set without the
migrations URL (broken tri-state, the credential policy).

`./scripts/update-docker.sh` also runs the one-time datastore
rename (`career_*` / `neuro_career_*` → `neuronection_*`) before the stack
boots — no manual step for an existing install; see
[docker/README.md](../../docker/README.md) → "Renaming …" for the guards
and the manual recipes.

Set the three `CAREER_*_KEY` secrets in `.env` **before** the first
start (see the configuration reference). The v0.17 baseline never derives
key material from `JWT_SECRET`; a pre-baseline install is not upgradeable —
the entrypoint preflight refuses the old volume (see Upgrades above), so
recreate it and re-enter AI provider keys, the GitHub token, VAPID push keys
and MCP bridge tokens under `CAREER_DATA_KEY`.

## Backups

Two things hold state: the Postgres volume (`db_data`) and the uploads volume
(`uploads_data`). The product backup script handles all of it — dump,
uploads, one run row in the `backup_runs` ledger (backup policy), optional
`age` encryption, and the off-host upload:

```bash
# Local archive + ledger row (label the install non-DR if you stop here)
./scripts/backup.sh

# T1/off-host: destination + encryption in .env (or the environment)
#   BACKUP_REMOTE=s3://my-bucket/career/backups     # aws s3 cp, or rclone
#   BACKUP_REMOTE=rclone:myremote:career/backups    # any rclone target
#   BACKUP_REMOTE=https://acct.blob.core.windows.net/container/path  # azcopy
#   BACKUP_AGE_RECIPIENT=age1...                    # encrypt when shared
BACKUP_REMOTE=s3://my-bucket/career/backups ./scripts/backup.sh
```

The pre-upgrade snapshot taken by the one-liner includes `.env` (mode 600),
so a restore keeps the data keys and the DB password. It is local and unencrypted
by default; set `BACKUP_AGE_RECIPIENT` (keep the age private key off-host) to
encrypt it. A configured `BACKUP_REMOTE` requires encryption.
Set `BACKUP_KEEP=N` to prune older local archives after a successful run
(remote copies are never pruned).
New installs write snapshots to `${XDG_DATA_HOME:-~/.local/share}/neuronection/career/backups`;
an existing `<install>/backups` is kept. `BACKUP_DIR` overrides either.

The compose `backup` sidecar (`--profile backup`) stays a same-host dump
loop and writes the same ledger rows; T1 off-host scheduling is
[backup-timer.md](backup-timer.md). — a local-only install must be
labelled **non-DR**; T1 requires the off-host leg. Check the chain:
`SELECT started_at, status, bytes, destination FROM backup_runs ORDER BY
started_at DESC LIMIT 5;` — a row older than 2× the interval means the
backup chain is broken.

Restore is a **drill, not a script**: restore into a throwaway target,
re-grant the app role, verify named counts and a known record —
[docs/dev/restore-drill.md](restore-drill.md) is the procedure and its pass
criteria. Desktop backups (`python -m careerassistant backup`) are
local-only and refuse an object backend.

Under a cloud profile the app container has **no uploads volume**: document
bytes live in the bucket/container, so the tar step does not apply and
provider durability/versioning covers them (enable versioning and a
lifecycle rule). The database dump stays the backup you schedule. Details:
[storage.md](storage.md).

## Reverse proxy (bring your own)

For a release or standalone Compose install, proxy to the local nginx port (`HTTP_PORT`, normally 8092). The API-only production stack uses `CAREER_API_PORT` (normally 8100) instead. Set `CAREER_PUBLIC_URL` to your public HTTPS address in `.env` and recreate the app with your installation method. Keep the upstream bound to loopback when the proxy runs on the same host.

The example below shows the upstream settings for standalone installs. Configure a TLS certificate and HTTPS listener for your domain before making the site public. Match the body limit to `CAREER_MAX_UPLOAD_MB`.

**nginx**

```nginx
server {
    server_name career.example.com;
    client_max_body_size 64m;

    location / {
        proxy_pass http://127.0.0.1:8092;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;      # SSE-friendly
    }
}
```

Terminate TLS at the proxy and verify the HTTPS address before inviting users.

## Bare metal (no Docker)

Python 3.12+, Node 26+, and a reachable Postgres 16:

```bash
# Build the SPA
cd frontend && npm ci && npm run build && cd ..

# Backend
cd backend
uv sync
export CAREER_APP_ENV=production
export CAREER_DATABASE_URL=postgresql+asyncpg://user:pass@127.0.0.1:5432/neuronection_career
export CAREER_SESSION_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export CAREER_REFRESH_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export CAREER_DATA_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
uv run alembic upgrade head
uv run uvicorn app.main:app --host 0.0.0.0 --port 8100
```

The app auto-detects `../frontend/dist` and serves it — no separate web
server needed. Run under systemd (`Restart=on-failure`,
`StateDirectory=career-assistant`) and front it with nginx for TLS (set
`CAREER_TRUSTED_PROXY_COUNT=1` and derive the cookies:
`CAREER_PUBLIC_URL=https://career.example.com` or `CAREER_TLS=1`).

Bare metal is the **legacy** credential shape (credential policy, three states): one
role serves and may DDL, allowed with a loud production warning. To run the
split shape, provision first (`CAREER_MIGRATIONS_DATABASE_URL` +
`CAREER_DB_SPLIT=1` + `CAREER_DB_PASSWORD` + `python -m careerassistant
migrate`), then serve with the app-role DSN. The compose stacks do this
for you.

Boot guards: production refuses to start with a weak, partial or missing
key family (`CAREER_SESSION_KEY` / `CAREER_REFRESH_KEY` /
`CAREER_DATA_KEY`) or `DEBUG=true` — this is intentional. `CAREER_DB_SPLIT`
without a migrations URL refuses in every environment (broken tri-state).

## Troubleshooting

- **Compose warns that `POSTGRES_PASSWORD` is unset** — the standalone stack references this legacy fallback. Check that `CAREER_DB_OWNER_PASSWORD` and `CAREER_DB_PASSWORD` are set to distinct, nonempty values in `.env`. If both are configured, leave the legacy variable unset.
- **The server works locally but the browser cannot connect** — verify [readiness](installation.md#check-the-first-start) on the host and keep your [SSH tunnel](#connect-to-the-server) open. Check both port numbers.
- **`503` on AI features** — no provider configured; see First boot
  walkthrough step 3.
- **`413` on PDF upload** — raise `CAREER_MAX_UPLOAD_MB` and your proxy body cap.
- **Container restart loop** — check logs for the boot guard message
  (`docker compose --env-file .env -f docker/docker-compose.prod.yml logs migrate`, then
  `… logs app`); usually a weak or missing `CAREER_*_KEY` secret, or the
  migrate job failed (the app waits for it and never serves an
  unmigrated schema).
- **`CAREER_DB_SPLIT=1` refused to boot** — the migrations URL is missing;
  set `CAREER_MIGRATIONS_DATABASE_URL` (owner DSN, migrate service only) or
  remove the marker to stay legacy (the credential policy).
- **Health checks** — `GET /health` is liveness (wire container monitors to
  it); `GET /ready` is readiness (503 while booting, before migrate
  finished, or while the DB/required storage is down). A `503` from `/ready`
  with `"checks": {"database": "behind: …"}` means the migrate job has not
  completed for this release yet.
