# Usage and cost

Career Assistant records AI usage and production activity for
administrators in **Settings → Audit & monitoring → Usage & throughput**
(also reachable at `/settings/audit?tab=usage`). The tab shows what the
instance did in the selected time range and how the configured prices
value those AI calls. Your AI provider's bill remains the authoritative
record of what you are actually charged.

## Open the tab

1. Sign in as an administrator.
2. Open **Settings → Audit & monitoring**.
3. Choose **Usage & throughput**.

Usage & throughput has no range picker of its own. It uses the shared
audit range carried from a tab that shows the picker (**Overview**,
**Security & access**, **Failures** or **Retrieval**; Retrieval adds a
90d preset), or a `?window=` URL value (for example
`?tab=usage&window=7d`). Switching tabs keeps the current range.
**Data & cost** reads only `24h`, `7d` or `30d` and has no custom range —
any other value falls back to 30 days.

The [Settings reference](settings.md#audit--monitoring-settingsaudit)
documents the other audit tabs; this page covers usage and cost only.

## What the tab shows

- **Throughput** — four tiles: postings ingested (with the items-synced
  count), skills created (with promoted including auto-promoted), companies
  created and catalog jobs published (with created count). Below them,
  posting processing activity by actor and skill lifecycle event rows show
  where content work came from. These are activity counts from the
  instance's ledgers, not billing records.
- **Model usage** — per-model calls, tokens in and out, average latency
  and error counts for the selected window.
- **Token usage over time** — input and output token totals across the
  same window.
- **Data & cost** — call-time spend, the priced versus unpriced call
  count, a per-model cost table, and the system price-override list.

## Data & cost

The **Data & cost** card records spend at call time in integer
micro-dollars from the price in effect when the call ran.

- A call whose price cannot be resolved is stored with a null cost: its
  model row shows `—` for cost and an unpriced count instead of a
  fabricated per-call `$0`. Caveat: the card header sums null row costs as
  zero and can render `$0.00` when every row in the window is unpriced —
  check the `priced · unpriced` counts and per-row markers rather than the
  headline total, and treat unpriced calls as unknown cost, not free.
- A row with both priced and unpriced calls shows the cost for the priced
  calls and calls out the unpriced count beside the model name.
- Editing or resetting a price never rewrites earlier calls: the ledger
  keeps what was recorded at call time. A new price applies to future
  calls only.
- The ledger is an in-app estimate for budgeting and diagnosis. It does
  not include provider taxes, minimums, discounts or billing rounding;
  check the provider's bill for the authoritative charge.

## System price overrides

Admins manage one system-wide price list on this card; overrides are not
per-user. Under **Price overrides**, use **Add** to set an input and
output price per million tokens for a model, and the delete control to
remove an override.

- The form takes a **Model id**, optional **Preset key** and prices in
  dollars per million tokens (`$ / 1M in`, `$ / 1M out`). An override with
  no provider binding matches by model id for any **non-local** provider
  (including a custom provider); local providers are excluded from
  provider-less rows.
- A provider-bound override matches only that provider: bind a preset
  provider by its preset key, or bind a custom provider with no preset key
  through its provider row reference (`provider_ref`) on the prices API.
  Overrides also support exact or prefix model matching and token metering
  modes through the API.
- Built-in prices apply where known when no override matches; a provider
  marked local records cost as `Local` rather than looking up a published
  price.
- Removing an override restores built-in-pricing behaviour for future
  calls; historical rows keep their recorded price and source.

## If costs look wrong

- Use a wider shared window (`7d` or `30d`) from a tab with the range
  picker or the URL; the default window is shorter and Data & cost has no
  custom range.
- Check the **Price overrides** list for a stale or prefix override that
  matches more models than intended.
- Look for **Unpriced** calls: an unknown model id, a custom provider
  without an override, or missing token counts leaves the cost null.
- Compare against the provider's own usage page before acting; the
  provider bill is authoritative.

## Related

- [Settings reference](settings.md#audit--monitoring-settingsaudit) — every
  Audit & monitoring tab
- [Privacy and security](privacy-and-security.md) — where data and keys live
- [Career Autopilot](career-autopilot.md) — goal runs with their own budgets
- [Glossary](glossary.md) — usage and cost terms in plain language
