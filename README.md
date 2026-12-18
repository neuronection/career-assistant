<!-- NEURONECTION:HEADER:START -->
<div align="center">

<img src="assets/icon-512.png" alt="Career Assistant logo" width="96">

# Career Assistant

Explore careers, compare your skills with job requirements and tailor a CV for a role.

[![Release](https://img.shields.io/github/v/release/neuronection/career-assistant)](https://github.com/neuronection/career-assistant/releases) [![License](https://img.shields.io/badge/license-Apache--2.0-green.svg)](LICENSE) [![Status: beta](https://img.shields.io/badge/status-beta-yellow.svg)](#scope--limitations) [![Platforms: Windows, Linux, Docker](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20Docker-lightgrey.svg)](#quick-start)

**[Download](#desktop) · [Self-host](#self-host) · [Documentation](#documentation)**

Part of the <a href="https://neuronection.com/"><picture><source media="(prefers-color-scheme: dark)" srcset="https://neuronection.com/logos/neuronection-dark.png?v=4"><img src="https://neuronection.com/logos/neuronection.png?v=4" height="22" align="middle" alt=""></picture>&nbsp;<picture><source media="(prefers-color-scheme: dark)" srcset="https://neuronection.com/logos/neuronection-wordmark-dark.png?v=4"><img src="https://neuronection.com/logos/neuronection-wordmark.png?v=4" height="14" align="middle" alt="Neuronection"></picture></a> family

<a href="docs/SCREENSHOTS.md"><img src="docs/images/visual-tour.gif" width="720" alt="Career Assistant visual tour"></a>

</div>
<!-- NEURONECTION:HEADER:END -->

## What is Career Assistant?

Career Assistant helps students, career changers and people returning to work decide what to pursue next. Start with a role that interests you, see which skills you already have, and turn the gaps into a plan. When you find an opening, you can tailor your CV and track the application in the same workspace.

Use the desktop app for a personal workspace on Windows or Linux, or host the web app on your own server for multiple users.

<!-- NEURONECTION:INSTALLATION:START -->
## Quick start

> **Upgrading from before 0.17?** Back up first. Older databases cannot be upgraded in place. Desktop moves the old database aside and starts empty. See [desktop recovery](docs/user/troubleshooting.md#after-an-update-the-app-says-my-previous-data-was-kept) or [server upgrades](docs/dev/deployment.md#upgrades).

### Desktop

| Platform | Stable download |
| --- | --- |
| Windows x64 | <a href="https://github.com/neuronection/career-assistant/releases/latest/download/CareerAssistant-windows-x64.exe" title="Download Windows x64"><img src="https://api.iconify.design/lucide/download.svg?color=%230969da" width="16" height="16" align="middle" alt=""> Download EXE</a> |
| Linux x86_64 | <a href="https://github.com/neuronection/career-assistant/releases/latest/download/CareerAssistant-x86_64.AppImage" title="Download Linux x86_64 AppImage"><img src="https://api.iconify.design/lucide/download.svg?color=%230969da" width="16" height="16" align="middle" alt=""> Download AppImage</a> |
| Linux amd64 | <a href="https://github.com/neuronection/career-assistant/releases/latest/download/careerassistant_amd64.deb" title="Download Linux amd64 .deb"><img src="https://api.iconify.design/lucide/download.svg?color=%230969da" width="16" height="16" align="middle" alt=""> Download .deb</a> |

[All releases](https://github.com/neuronection/career-assistant/releases)

<details>
<summary>How to install on your platform</summary>

Use the folder containing your download. If the filename includes a version, use the actual filename in each command.

- **Windows** — Open `CareerAssistant-windows-x64.exe`.
- **Linux AppImage** — Run `chmod +x CareerAssistant-x86_64.AppImage`, then `./CareerAssistant-x86_64.AppImage`.
- **Debian or Ubuntu** — Run `sudo apt install ./careerassistant_amd64.deb`, then open the app from the application menu.

</details>

1. [Open the downloaded app](docs/user/getting-started.md#install-the-desktop-app). Your profile stays on this computer. No login or Docker required.
2. Choose **Skip for now** if you want to explore without AI.
3. In the empty catalog, select **Load the official catalog** to install the [data packs](https://github.com/neuronection/career-assistant-seeds). Open a role to see its skills and related careers.

### Self-host

Run Career Assistant on your own Linux server with Docker and Compose v2.

<details>
<summary><strong>Requirements</strong></summary>

- Bash 4+, curl, tar, Python 3 and `sha256sum` or `shasum`
- A non-root account that can run Docker without sudo
- 4 GB RAM, about 5 GB of free disk space and a free port (default `8092`)

</details>

#### 1. Prepare the installer folder

Run the steps in the same terminal on the server. Stop if a command fails.

```bash
mkdir -p ~/.local/share/neuronection/installers
cd ~/.local/share/neuronection/installers
```

#### 2. Download the installer

```bash
curl -fLO https://github.com/neuronection/career-assistant/releases/latest/download/career-bootstrap.sh
```

#### 3. Install and start

Review `career-bootstrap.sh` before running it. The installer verifies the release bundle, generates `~/career-assistant/.env` and starts the app on the server's loopback interface.

```bash
bash career-bootstrap.sh -- --bind 127.0.0.1
```

If asked to mount a folder for extension bundles, press **Enter** for No unless you need local imports.

<details>
<summary>Optional · Customize <code>.env</code> before the first start</summary>

Instead of the command above, generate the configuration without starting the app.

```bash
bash career-bootstrap.sh -- --bind 127.0.0.1 --env-only
```

Open `~/career-assistant/.env` in your editor. Change `HTTP_PORT` if port 8092 is in use. Keep the generated credentials private and unchanged. Save the file, then start the app.

```bash
cd ~/career-assistant
bash scripts/install.sh
```

[Configuration reference](docs/dev/deployment.md#configuration-reference-env)

</details>

#### 4. Access the application

Wait for the installer to report success, then [check readiness](docs/dev/installation.md#check-the-first-start). If you changed the port, use it in the URL and SSH tunnel.

| Where you connect from | How to connect |
| --- | --- |
| On the server | [Open Career Assistant](http://127.0.0.1:8092) |
| Another computer | [Open an SSH tunnel](docs/dev/deployment.md#connect-to-the-server) |
| A public domain | [Configure HTTPS and a reverse proxy](docs/dev/deployment.md#reverse-proxy-bring-your-own) |

> [!IMPORTANT]
> The first registered account becomes the administrator. Create it before sharing access.

#### 5. First steps

1. Register the first account and sign in.
2. As administrator, choose **Load the official catalog** or [import data packs](docs/user/data-providers.md) for your users.
3. Configure [secure access](docs/dev/deployment.md#reverse-proxy-bring-your-own) and [backups](docs/dev/deployment.md#backups) before inviting users.

**Installation & maintenance**

[Alternative installation methods](docs/dev/installation.md) · [Updates](docs/dev/deployment.md#updating-a-bundle-install) · [Backups](docs/dev/deployment.md#backups) · [Troubleshooting](docs/dev/deployment.md#troubleshooting)
<!-- NEURONECTION:INSTALLATION:END -->

## Features

- [Explore the career graph](docs/user/explore-the-catalog.md) to find related roles, transferable skills and possible next steps.
- [Compare matches](docs/user/matching-and-rankings.md), inspect the reasons for a score and add your own assessment.
- [Import university admissions data](docs/user/universities.md) from a PDF and check the draft before applying it.
- [Find openings](docs/user/postings-and-search.md) and let [Career Autopilot](docs/user/career-autopilot.md) build a shortlist on a schedule.
- [Design a CV](docs/user/cv-studio.md), customize templates, check ATS compatibility and export to PDF, DOCX, Markdown, JSON or plain text.
- Draft a [cover letter](docs/user/cover-letters.md) for a specific posting.
- [Track applications](docs/user/applications.md) and prepare for [interviews](docs/user/interviews.md).

[All features](docs/user/features.md) · [Assistant tools and approvals](docs/user/chat-tools-and-approval.md) · [Screenshots](docs/SCREENSHOTS.md)

<details>
<summary>Feature availability by screen</summary>

### Feature status

The app marks features under evaluation as `beta`. Features marked `on` are available by default.

| Surface | Route | State | Documented in |
|---|---|---|---|
| Workspace (dashboard) | `/` | on | [user/workspace.md](docs/user/workspace.md) |
| Assistant chat | `/chat` | on | [user/assistant-chat.md](docs/user/assistant-chat.md) |
| Onboarding wizard | `/onboarding` | on | [user/onboarding-and-profile.md](docs/user/onboarding-and-profile.md) |
| First-run AI setup | `/onboarding/setup` | on | [user/ai-setup.md](docs/user/ai-setup.md) |
| Express start | `/onboarding/express` | on | [user/onboarding-and-profile.md](docs/user/onboarding-and-profile.md) |
| Job catalog | `/catalog` | on | [user/explore-the-catalog.md](docs/user/explore-the-catalog.md) |
| Catalog job pages | `/jobs` | on | [user/explore-the-catalog.md](docs/user/explore-the-catalog.md) |
| Universities and pathways | `/catalog/universities` | on | [user/universities.md](docs/user/universities.md) |
| Rankings | `/rankings` | on | [user/matching-and-rankings.md](docs/user/matching-and-rankings.md) |
| Compare tray | `/compare` | on | [user/matching-and-rankings.md](docs/user/matching-and-rankings.md) |
| Live postings | `/postings` | on | [user/postings-and-search.md](docs/user/postings-and-search.md) |
| Market intelligence | `/postings/stats` | beta | [user/market-stats.md](docs/user/market-stats.md) |
| Capture a posting | `/postings/capture-help` | on | [user/capture.md](docs/user/capture.md) |
| Companies | `/companies` | on | [user/companies.md](docs/user/companies.md) |
| Application tracker | `/applications` | on | [user/applications.md](docs/user/applications.md) |
| Offer comparison | `/applications/offers` | on | [user/applications.md](docs/user/applications.md) |
| Contacts and outreach | `/contacts` | beta | [user/outreach.md](docs/user/outreach.md) |
| Job radar | `/radar` | on | [user/job-radar.md](docs/user/job-radar.md) |
| Career Autopilot | `/autopilot` | beta | [user/career-autopilot.md](docs/user/career-autopilot.md) |
| Interview prep | `/interviews` | beta | [user/interviews.md](docs/user/interviews.md) |
| Growth toolkit | `/growth` | beta | [user/growth.md](docs/user/growth.md) |
| Career paths | `/paths` | beta | [user/career-paths.md](docs/user/career-paths.md) |
| CV Studio | `/cv` | on | [user/cv-studio.md](docs/user/cv-studio.md) |
| Market guide | `/guides/market` | on | [user/market-guide.md](docs/user/market-guide.md) |
| Profile | `/profile` | on | [user/onboarding-and-profile.md](docs/user/onboarding-and-profile.md) |
| Notifications | `/notifications` | on | [user/notifications-and-scheduler.md](docs/user/notifications-and-scheduler.md) |
| Skill pages | `/skills` | on | [user/skills.md](docs/user/skills.md) |
| Source management | `/sources` | on | [user/add-a-job-source.md](docs/user/add-a-job-source.md) |
| Extension surfaces | `/extensions` | on | [user/add-a-job-source.md](docs/user/add-a-job-source.md) |
| About | `/about` | on | [user/README.md](docs/user/README.md) |
| Settings | `/settings` | on | [user/settings.md](docs/user/settings.md) |
| Skill relations admin | `/settings/taxonomy` | on | [user/skills-taxonomy.md](docs/user/skills-taxonomy.md) |
| Company matching rules | `/settings/companies` | on | [user/companies.md](docs/user/companies.md) |
| Audit & monitoring | `/settings/audit` | on | [user/settings.md](docs/user/settings.md) |
| Retrieval operations | `/settings/tools` | on | [user/settings.md](docs/user/settings.md) |

</details>

## Supported providers

[Connect an AI provider](docs/user/ai-setup.md) for matching, CV writing and chat. You can browse the catalog without one.

<!-- NEURONECTION:PROVIDERS:START -->
<table>
  <tr>
    <td align="center" width="25%"><img src="docs/images/providers/openai.png" height="24" alt=""><br><strong>OpenAI</strong></td>
    <td align="center" width="25%"><img src="docs/images/providers/gemini.png" height="24" alt=""><br><strong>Gemini</strong></td>
    <td align="center" width="25%"><img src="docs/images/providers/openrouter.png" height="24" alt=""><br><strong>OpenRouter</strong></td>
    <td align="center" width="25%"><img src="docs/images/providers/groq.png" height="19" alt=""><br><strong>Groq</strong></td>
  </tr>
  <tr>
    <td align="center" width="25%"><img src="docs/images/providers/mistral.png" height="24" alt=""><br><strong>Mistral</strong></td>
    <td align="center" width="25%"><img src="docs/images/providers/deepseek.png" height="24" alt=""><br><strong>DeepSeek</strong></td>
    <td align="center" width="25%"><img src="docs/images/providers/ollama.png" height="24" alt=""><br><strong>Ollama</strong></td>
    <td align="center" width="25%"><img src="docs/images/providers/typesafeai.png" height="24" alt=""><br><strong>TypeSafe</strong></td>
  </tr>
</table>
<!-- NEURONECTION:PROVIDERS:END -->

- **Local models** — Choose Ollama or enter an OpenAI-compatible endpoint such as LM Studio.
- **Decision models** — TypeSafe handles decision tasks. Choose a separate text model for chat and writing.
- **Job data** — [Connect a job board](docs/user/add-a-job-source.md) or [import catalogs and templates](docs/user/data-providers.md).

<!-- NEURONECTION:LANGUAGES:START -->
## Languages

English · Ελληνικά · español · Deutsch · français · 简体中文
<!-- NEURONECTION:LANGUAGES:END -->

<!-- NEURONECTION:DOCUMENTATION:START -->
## Documentation

| Task | Guides |
| --- | --- |
| Start using the app | [Getting started](docs/user/getting-started.md) · [Feature catalog](docs/user/features.md) · [All guides](docs/README.md) |
| Run a server | [Installation](docs/dev/installation.md) · [Deployment](docs/dev/deployment.md) · [Backups](docs/dev/deployment.md#backups) · [Upgrades](docs/dev/deployment.md#upgrades) |
| Build and contribute | [Development](docs/dev/development.md) · [Desktop builds](docs/dev/desktop-packaging.md) · [Architecture](docs/dev/architecture.md) |

[![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=flat&logo=fastapi)](https://fastapi.tiangolo.com/) [![React](https://img.shields.io/badge/React-20232A?style=flat&logo=react&logoColor=61DAFB)](https://react.dev/) [![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat&logo=docker&logoColor=white)](https://www.docker.com/)
<!-- NEURONECTION:DOCUMENTATION:END -->

## Privacy & data

Your profile and files stay on your computer or server. Hosted models receive the content used for each task. Check [what gets shared](docs/user/privacy-and-security.md) before uploading a CV. Review an extension’s [permissions and origin](docs/user/extension-consent.md) before approving it.

<!-- NEURONECTION:SECURITY:START -->
## Security

Report vulnerabilities privately using the [security policy](SECURITY.md).
<!-- NEURONECTION:SECURITY:END -->

## Scope & limitations

A server supports multiple users in one organization. Use separate instances if organizations need isolated data. APIs and database schemas can change during beta. Back up your data before [upgrading](docs/dev/deployment.md#upgrades).

### Disclaimer

Career Assistant provides information, not professional career counseling. Verify admission requirements with the university and consult a qualified adviser before making education or career decisions.

<!-- NEURONECTION:COMMUNITY:START -->
## Community & support

[![Join our Discord](https://img.shields.io/badge/Join_our_Discord-5865F2?logo=discord&logoColor=white)](https://discord.gg/Wfx5J9RZRh)
[![Follow Neuronection on LinkedIn][linkedin-follow-badge]](https://www.linkedin.com/company/144838950/)

- [Troubleshoot common problems](docs/user/troubleshooting.md).
- [Report a bug or suggest a feature](https://github.com/neuronection/career-assistant/issues). Leave personal data and credentials out of public posts.
- [Contribute to the project](CONTRIBUTING.md) and read the [code of conduct](CODE_OF_CONDUCT.md).

[linkedin-follow-badge]: https://img.shields.io/badge/Follow_on_LinkedIn-0A66C2?logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0id2hpdGUiPjxwYXRoIGQ9Ik0yMC40NSAyMC40NWgtMy41NXYtNS41N2MwLTEuMzMtLjAzLTMuMDQtMS44NS0zLjA0LTEuODUgMC0yLjE0IDEuNDUtMi4xNCAyLjk0djUuNjdIOS4zNlY5aDMuNDF2MS41NmguMDVjLjQ4LS45IDEuNjQtMS44NSAzLjM3LTEuODUgMy42IDAgNC4yNyAyLjM3IDQuMjcgNS40NnY2LjI4ek01LjM0IDcuNDNhMi4wNiAyLjA2IDAgMSAxIDAtNC4xMiAyLjA2IDIuMDYgMCAwIDEgMCA0LjEyek03LjEyIDIwLjQ1SDMuNTZWOWgzLjU2djExLjQ1ek0yMi4yMiAwSDEuNzdDLjc5IDAgMCAuNzcgMCAxLjcydjIwLjU1QzAgMjMuMjMuNzkgMjQgMS43NyAyNGgyMC40NWMuOTggMCAxLjc4LS43NyAxLjc4LTEuNzNWMS43MkMyNCAuNzcgMjMuMiAwIDIyLjIyIDB6Ii8%2BPC9zdmc%2B
<!-- NEURONECTION:COMMUNITY:END -->

<!-- NEURONECTION:ECOSYSTEM:START -->
---

<div align="center">

<a href="https://neuronection.com/" title="Neuronection family"><picture><source media="(prefers-color-scheme: dark)" srcset="https://neuronection.com/logos/neuronection-dark.png?v=4"><img src="https://neuronection.com/logos/neuronection.png?v=4" height="32" align="middle" alt=""></picture>&nbsp;<picture><source media="(prefers-color-scheme: dark)" srcset="https://neuronection.com/logos/neuronection-wordmark-dark.png?v=4"><img src="https://neuronection.com/logos/neuronection-wordmark.png?v=4" height="21" align="middle" alt="Neuronection"></picture></a>

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="https://neuronection.com/logos/health.png?v=4" height="28" alt="Health Assistant">
      <br>
      <a href="https://neuronection.com/en/health/"><strong>Health Assistant</strong></a>
      <br><sub>Keep health records on your own server and track changes in lab results over time.</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="https://neuronection.com/logos/career.png?v=4" height="28" alt="Career Assistant">
      <br>
      <a href="https://neuronection.com/en/career/"><strong>Career Assistant</strong></a> &nbsp;<img src="https://img.shields.io/badge/Current_project-0969da?style=flat" height="17" align="middle" alt="Current project">
      <br><sub>Compare career paths, find openings and tailor your CV to a role.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="bottom">
      <a href="https://github.com/health-assistant-io/health-assistant" title="Health Assistant on GitHub"><img src="https://api.iconify.design/mdi/github.svg?color=%230969da" width="18" height="18" align="middle" alt="Health Assistant on GitHub"></a>
      &nbsp;&nbsp;
      <a href="https://health-assistant.io/docs" title="Health Assistant Docs"><img src="https://api.iconify.design/lucide/book-open.svg?color=%230969da" width="17" height="17" align="middle" alt=""> Docs</a>
      &nbsp;&nbsp;
      <a href="https://health-assistant.io" title="Health Assistant Website"><img src="https://api.iconify.design/lucide/globe.svg?color=%230969da" width="17" height="17" align="middle" alt=""> Website</a>
    </td>
    <td width="50%" align="center" valign="bottom">
      <a href="https://github.com/neuronection/career-assistant" title="Career Assistant on GitHub"><img src="https://api.iconify.design/mdi/github.svg?color=%230969da" width="18" height="18" align="middle" alt="Career Assistant on GitHub"></a>
      &nbsp;&nbsp;
      <a href="https://github.com/neuronection/career-assistant/tree/main/docs" title="Career Assistant Docs"><img src="https://api.iconify.design/lucide/book-open.svg?color=%230969da" width="17" height="17" align="middle" alt=""> Docs</a>
      &nbsp;&nbsp;
      <a href="https://neuronection.com/en/career/" title="Career Assistant Website"><img src="https://api.iconify.design/lucide/globe.svg?color=%230969da" width="17" height="17" align="middle" alt=""> Website</a>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="https://neuronection.com/logos/study.png?v=4" height="28" alt="Study Assistant">
      <br>
      <a href="https://neuronection.com/en/study/"><strong>Study Assistant</strong></a>
      <br><sub>Turn course materials into study notes and practice questions.</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="https://neuronection.com/logos/desktop.png?v=4" height="28" alt="Desktop Assistant">
      <br>
      <a href="https://neuronection.com/en/desktop/"><strong>Desktop Assistant</strong></a>
      <br><sub>Use a global shortcut to ask questions by text or voice on Windows, Linux and macOS.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="bottom">
      <a href="https://github.com/neuronection/study-assistant" title="Study Assistant on GitHub"><img src="https://api.iconify.design/mdi/github.svg?color=%230969da" width="18" height="18" align="middle" alt="Study Assistant on GitHub"></a>
      &nbsp;&nbsp;
      <a href="https://github.com/neuronection/study-assistant/tree/main/docs" title="Study Assistant Docs"><img src="https://api.iconify.design/lucide/book-open.svg?color=%230969da" width="17" height="17" align="middle" alt=""> Docs</a>
      &nbsp;&nbsp;
      <a href="https://neuronection.com/en/study/" title="Study Assistant Website"><img src="https://api.iconify.design/lucide/globe.svg?color=%230969da" width="17" height="17" align="middle" alt=""> Website</a>
    </td>
    <td width="50%" align="center" valign="bottom">
      <a href="https://github.com/neuronection/desktop-assistant" title="Desktop Assistant on GitHub"><img src="https://api.iconify.design/mdi/github.svg?color=%230969da" width="18" height="18" align="middle" alt="Desktop Assistant on GitHub"></a>
      &nbsp;&nbsp;
      <a href="https://github.com/neuronection/desktop-assistant/tree/main/docs" title="Desktop Assistant Docs"><img src="https://api.iconify.design/lucide/book-open.svg?color=%230969da" width="17" height="17" align="middle" alt=""> Docs</a>
      &nbsp;&nbsp;
      <a href="https://neuronection.com/en/desktop/" title="Desktop Assistant Website"><img src="https://api.iconify.design/lucide/globe.svg?color=%230969da" width="17" height="17" align="middle" alt=""> Website</a>
    </td>
  </tr>
</table>

<img src="https://api.iconify.design/lucide/mail.svg?color=%230969da" width="17" height="17" align="middle" alt=""> [info@neuronection.com](mailto:info@neuronection.com)

---

**Created and maintained by**<br>
<a href="https://github.com/constLiakos" title="Ilias Chatzopoulos on GitHub"><img src="https://api.iconify.design/mdi/github.svg?color=%230969da" width="18" height="18" align="middle" alt=""> Ilias Chatzopoulos</a>

<a href="https://buymeacoffee.com/neuronection" title="Support Neuronection on Buy Me a Coffee"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" height="36" alt="Buy me a coffee"></a>

</div>
<!-- NEURONECTION:ECOSYSTEM:END -->

<!-- NEURONECTION:LICENSE:START -->
## License

[Apache License 2.0](LICENSE)
<!-- NEURONECTION:LICENSE:END -->

© 2026 constLiakos.
