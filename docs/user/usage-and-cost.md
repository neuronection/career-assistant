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
4. Pick the shared time window (24 hours, 7 days, 30 days or a custom
   range). The tab uses the same range as the other audit views.

The [Settings reference](settings.md#audit--monitoring-settingsaudit)
documents the other audit tabs; this page covers usage and cost only.

## What the tab shows

- **Throughput tiles** — postings ingested (with processing activity by
  actor), skill lifecycle events, company profiles created and catalog
  jobs created, split by status and origin (seed, AI or user). These are
  activity counts from the instance's ledgers, not billing records.
- **Model usage** — per-model calls, tokens in and out, average latency
  and error counts for the selected window.
- **Token usage over time** — input and output token totals across the
  same window.
- **Data & cost** — call-time spend, the priced versus unpriced call
  count, a per-model cost table, and the system price-override list.

## Data & cost

The **Data & cost** card records spend at call time in integer
micro-dollars from the price in effect when the call ran.

- A call whose price cannot be resolved is stored with a null cost and
  shown as **Unpriced**. It is never shown as `$0.00` and never silently
  treated as free.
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
  dollars per million tokens (`$ / 1M in`, `$ / 1M out`). Without a preset
  key, the override applies by model id to providers that use a built-in
  price list.
- A custom provider has no preset key; bind an override to that provider
  through its provider row reference (`provider_ref`) on the prices API.
  Overrides also support exact or prefix model matching and token
  metering modes through the API.
- Built-in prices apply where known when no override matches; a provider
  marked local records cost as `Local` rather than looking up a published
  price.
- Removing an override restores built-in-pricing behaviour for future
  calls; historical rows keep their recorded price and source.

## If costs look wrong

- Extend the time window — the default window may hide older calls.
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
