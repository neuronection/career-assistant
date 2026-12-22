# schema.org JobPosting page

Job postings extracted from a page's `schema.org/JobPosting` JSON-LD
structured data. Point the connector at a page that publishes
`application/ld+json` blocks and it turns those nodes into ordinary
postings.

- **A URL, not an upload.** The source config is one required `url` field
  (up to 1000 characters); there is no credential slot.
- **Reads the JSON-LD the page serves.** Every
  `<script type="application/ld+json">` block is parsed; `@type: JobPosting`
  nodes are found inside arrays, objects and `@graph` containers.
- **Identity comes from the node.** `identifier`, then `url`, then
  `title` becomes the posting's external id; a node missing all three is
  skipped. `name` is only a title fallback and never supplies identity.
- **No HTML-title fallback.** A page with no `JobPosting` node finishes
  with zero postings; it does not invent one from the page title.
- **Incremental conditional GETs.** Unchanged pages cost one cheap 304:
  the polite transport sends the stored ETag/Last-Modified back as
  validators.

## What it extracts

| Source node field | Posting field |
|---|---|
| `title` or `name` | Title (falls back to `Untitled posting`) |
| `hiringOrganization.name` | Organization |
| `url` | Posting URL |
| `datePosted`, `validThrough` | Posted and expiry timestamps |
| `employmentType` | Employment type |
| `educationRequirements` | Education level |
| `skills` or `qualifications` | Raw skills (list or comma/semicolon string, capped at 60) |
| `description` | Raw description (first 8000 characters) |
| `jobLocation` address locality/country and `jobLocationType` | Location and remote flag |
| `baseSalary.value` currency/min/max | Salary specification (currency defaults to `USD`) |

## When to use it

The page you can link already publishes clean schema.org `JobPosting`
JSON-LD — common on modern employer career pages and some job boards.

## When NOT to use it

Pages with no `JobPosting` JSON-LD, pages whose structured data is injected
only by JavaScript after load (the connector reads the fetched HTML), or
a public ATS board where the ATS public API connector gives a fuller feed.
For a single page with only an HTML title, use the paste-a-URL connector.
For tables of postings, use the CSV file or RSS / Atom feed connector.

## See also

- [Connector SDK overview](https://github.com/neuronection/career-assistant/blob/main/docs/dev/sdk/overview.md)
- [Career extensions on neuronection.com](https://neuronection.com/en/extensions/career/)
