# Frequently asked questions

Short answers to common questions about installing, running and using
Career Assistant. Each answer links to the guide that covers the detail.

## Setup and data

**Where does my data live?**
On your own server (Postgres and uploads volumes) or on your own machine
in the desktop app. Career Assistant does not send data to a managed
cloud. Outbound traffic is limited to the AI providers you configure, the
public sources you add, and the public update check at
`https://neuronection.com/api/v1/versions` — a plain GET static lookup that
sends no account or telemetry payload and fails closed if unavailable. See
[Privacy and security](privacy-and-security.md).

**Do I need an AI provider?**
Yes for AI features. A fresh install is unconfigured and AI surfaces
answer `503` until you add a provider in **Settings → My AI Configuration**
(or **Instance AI Configuration** for instance scope). Local presets
need no key. See [First-run AI setup](ai-setup.md).

**Where do the catalog jobs, skills and companies come from?**
No catalog content is bundled. An administrator applies versioned seed
packs from the official repository, a public Git source, an index or an
uploaded pack, then approves the digest. See
[Data providers](data-providers.md) and
[Explore the job catalog](explore-the-catalog.md).

**Can several people use one instance?**
Yes. A self-hosted instance supports users, roles and admin surfaces;
the first registered user becomes the admin. Profiles also separate
different career data within one account. See
[Settings reference](settings.md) and
[Onboarding and your profile](onboarding-and-profile.md).

## Live jobs and applications

**How do live job postings get into the app?**
Through job source connectors: zero-config public job boards, bundled
engines (ATS API, JSON-LD, RSS, CSV from a URL, paste-a-URL) and
opt-in imported extensions. Each source has its own config, runs and
posting history. See [Add a job source](add-a-job-source.md) and
[Postings and search](postings-and-search.md).

**Can I add a posting from a site with no feed?**
Yes. Use **Capture a posting** (the bookmarklet or a `?capture=` link)
or the paste-a-URL connector. Capture fetches the page once, uses
`schema.org/JobPosting` data when present and falls back to the page
title, and returns an existing row when the canonical URL is already
known. See [Capture a posting](capture.md).

**Does the app submit applications or send messages for me?**
No. The application kit drafts and checks materials, and outreach
drafts are copy-only; you review and send them yourself. See
[The application kit](application-kit.md) and
[Contacts and outreach](outreach.md).

**How do I track an application?**
Open the posting and choose **Track application**; the application then
moves through stages on the tracker with a dated event timeline,
documents and follow-up reminders. See
[Track your applications](applications.md).

## CVs, matching and the assistant

**How do I build or tailor a CV?**
Open CV Studio (`/cv`) to start from a template, an existing CV or
on-demand generation; tailor to a posting from the application kit or
the CV workspace. See [CV Studio overview](cv-studio.md).

**What is the difference between fit and match?**
The fit score is deterministic and explainable from your profile
dimensions. The match score is an AI assessment of a specific role with
rationale, kept alongside your own score and status. See
[Matching and rankings](matching-and-rankings.md).

**What does Career Autopilot do — and does it spend money?**
Autopilot searches your connected boards on a schedule, ranks results
and delivers shortlists within the budgets you set. AI calls it makes
are recorded like any other edit in the AI ledger. See
[Career Autopilot](career-autopilot.md) and
[Usage and cost](usage-and-cost.md).

**How do I see what AI features cost?**
Administrators read **Settings → Audit & monitoring → Usage &
throughput** for call-time usage, per-model tokens and cost, priced vs
unpriced calls and system price overrides. Your provider's bill is
authoritative. An unpriced call is stored with a null cost, not zero: its
row shows `—` and an unpriced count, though the card header can render
`$0.00` when every row is unpriced — check the priced/unpriced counts
rather than the headline total. See
[Usage and cost](usage-and-cost.md).

## Operations and help

**How do I back up, restore or migrate?**
A self-hosted instance has backup and restore commands and a cross-VM
runbook; the desktop app can export/import its local profile and has a
local backup command. See
[Backup, restore and migration](backup-and-migration.md) and
[Install, update and restore](operations.md).

**Can I install third-party connectors or mini-apps?**
Yes, from git sources, a bundle zip or a mounted folder, always through
a consent dialog that shows provenance, capabilities, trust tier and
content digest. Updates require re-consent, and a changed digest is
refused loudly. See
[Import extensions from git](import-extensions-from-git.md) and
[Consent, explained](extension-consent.md).

**Something is broken — where do I start?**
Start with [Troubleshooting](troubleshooting.md) for app-wide fixes and
[Extension troubleshooting](extension-troubleshooting.md) for source
and extension errors. For bugs and feature requests, open an issue on
[GitHub Issues](https://github.com/neuronection/career-assistant/issues);
never include credentials or personal data. Report security issues
privately through
[SECURITY.md](https://github.com/neuronection/career-assistant/blob/main/SECURITY.md).

## Related

- [Glossary](glossary.md) — terms explained in plain language
- [Troubleshooting](troubleshooting.md) — common problems and fixes
- [User guide overview](README.md) — the full list of guides
