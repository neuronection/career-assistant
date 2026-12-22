# Troubleshooting

Symptom → cause → fix for the schema.org JobPosting page connector.

| Symptom | Cause | Fix |
|---|---|---|
| Sync succeeds with 0 postings | No `<script type="application/ld+json">` block with `@type: JobPosting` is in the served HTML, or the JSON-LD is injected only by JavaScript | View the page source; use the paste-a-URL connector for one page or a feed/ATS connector when the site does not publish JSON-LD server-side |
| Sync log shows a `provider` error with a status code | The page answered non-200 — gated, moved or temporarily down | Open the URL in a browser; use the final public URL (the source sends no credentials) |
| Sync finishes instantly with 0 postings | Usually correct: the page answered 304 Not Modified from the stored ETag/Last-Modified | Nothing to fix while the page is unchanged |
| A posting title is `Untitled posting` | The `JobPosting` node has neither `title` nor `name` | Fix the upstream structured data or accept the fallback |
| Company, location, salary or skills are blank | The JSON-LD omits those fields or uses a shape the schema.org mapping does not recognise | Check the node with a JSON-LD validator; the connector maps the documented fields only |
| A page with several jobs lands fewer postings | Nodes missing `identifier`, `url` and `title` are skipped (`name` alone does not supply identity) | Add a stable `identifier`, `url` or `title` to each node |
| Re-syncing a page creates a second posting | The node has no stable `identifier` or `url`, and its title changed | Prefer JSON-LD that declares `identifier` or a stable `url` |
| Fetch is refused for a private or reserved address | The URL points at a local, private or reserved host or uses a non-HTTP(S) scheme | Point the source at a public HTTP(S) page |

Nothing here helps? The sync log's error code is the contract's closed
vocabulary —
[Extension troubleshooting](https://github.com/neuronection/career-assistant/blob/main/docs/user/extension-troubleshooting.md)
in the user guide explains what each code means and what it rules out.

## See also

- [Connector SDK overview](https://github.com/neuronection/career-assistant/blob/main/docs/dev/sdk/overview.md)
- [Career extensions on neuronection.com](https://neuronection.com/en/extensions/career/)
