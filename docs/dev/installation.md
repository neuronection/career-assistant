# Install Career Assistant on a server

For a personal account on your own computer, [install the desktop app](../user/getting-started.md#install-the-desktop-app). For a shared web app, choose **one** method below. If you already have a server, follow the [update guide](deployment.md#updating-a-bundle-install) for a release or [source upgrades](deployment.md#upgrades) for a checkout.

## Choose a method

| I want to… | Start here | What runs |
| --- | --- | --- |
| Install the latest stable release | [GitHub release script](deployment.md#download-the-github-release-script) | A prebuilt image pinned to the release |
| Download the installer from Neuronection | [Website download](#website-download) | The same release |
| Review the installer in Git | [Clone and run the bootstrap](deployment.md#use-a-git-checkout) | The same release, installed outside the clone |
| Download the release files myself | [Manual release bundle](deployment.md#manual-release-bundle) | A prebuilt image specified by the manifest |
| Build my own checkout | [Prepare the source and credentials](deployment.md#prepare-a-source-checkout) | A local build with the helper or plain Docker Compose |

## Before you start

Use a non-root Linux account with Bash 4+, curl, tar, Python 3, a SHA-256 utility and Docker with Compose v2. Plan for 4 GB of RAM and about 5 GB of free space for a release. Source builds require Git and additional space for the build cache. Downloads and image pulls require network access.

Run these checks as the account that will install the app. Both should succeed without sudo.

```bash
docker info
docker compose version
```

Keep port `8092` free or choose a different `HTTP_PORT`. Use a fresh directory for a new installation. Do not start a second stack against an existing database.

## Website download

On the server, create a folder for the installer.

```bash
mkdir -p ~/.local/share/neuronection/installers
cd ~/.local/share/neuronection/installers
```

Save the installer so you can inspect it before running it.

```bash
curl -fL https://neuronection.com/install/career.sh -o career-bootstrap.sh
```

Continue at **step 3** of the [release instructions](deployment.md#download-the-github-release-script). The app goes in `~/career-assistant`. Keep the script for updates.

## Configure the app

- **Release** — Let the installer generate the credentials. To edit settings before startup, use the optional `--env-only` instructions in the [release guide](deployment.md#download-the-github-release-script).
- **Source** — Start with [the production environment template](deployment.md#prepare-a-source-checkout). Replace all five secrets before choosing the source helper or manual Compose. The root `.env.example` is for development.

Back up the active `.env` privately with your [database backups](deployment.md#backups). Keep credentials out of Git, screenshots and support requests.

## Check the first start

Run this on the server, substituting your port if you changed it.

```bash
curl -fsS -i http://127.0.0.1:8092/ready
```

A successful check returns HTTP 200 after migrations finish. If the check keeps failing, see [troubleshooting](deployment.md#troubleshooting).

[Connect locally or over SSH](deployment.md#connect-to-the-server), then [register the administrator and load the catalog](deployment.md#first-boot-walkthrough). Keep the app private until the first account is registered. For a public domain, [configure HTTPS](deployment.md#reverse-proxy-bring-your-own) before inviting users.
