# Capture a posting

Career Assistant can take one job posting from anywhere on the web without
a connector. The capture path is the same **paste-a-URL** path it has always
had: one page, fetched once through the guarded transport, then an ordinary
posting you can rank, tailor and apply to.

## From the Postings page

Add `?capture=<the posting URL>` to the Postings route:

```text
/postings?capture=<the posting URL>
```

The **Capture a posting** dialog opens with the URL prefilled. Nothing is
fetched until you confirm. You can also edit the URL in the dialog before
confirming; URLs are capped at 1000 characters.

## The bookmarklet

Open `/postings/capture-help` and drag the **Capture to Career Assistant**
button to your bookmarks bar. On any job board, click it: it opens this app
in a new tab with `?capture=<that page>`, and you confirm in the dialog. The
bookmarklet is an ordinary link that opens the current page URL in this app;
it carries no secret, reads nothing from the page and never captures on its
own.

## What happens when you confirm

1. **The URL is canonicalized.** Scheme and host are lowercased, a leading
   `www.` is removed, the fragment and a trailing slash (except the root)
   are dropped, and tracking parameters (`utm_*`, `mc_*`, `gclid`,
   `fbclid`, `ref`, `source`, `campaign`) are stripped while meaningful
   query parameters stay. Path case and `http` versus `https` are not
   rewritten.
2. **Existing postings are reused.** The app looks up the canonical URL
   first, then probes the same host for a pre-capture row with tracking
   noise. If a match exists, capture returns that posting with no fetch and
   no duplicate.
3. **The page is fetched once** through the SSRF-guarded transport — public
   HTTP(S) addresses only, private/reserved ranges and URLs with embedded
   credentials refused, redirects followed one hop at a time with the guard
   re-checked (up to five hops). The final redirected URL is canonicalized
   and checked for duplicates again.
4. **Structured data wins, then the title.** The page's JSON-LD is parsed
   for `schema.org/JobPosting` nodes; the first node becomes the posting's
   fields. If there is no usable JSON-LD block, the page `<title>` becomes
   the title; if that is empty, the canonical URL is used as the honest
   title.
5. **An ordinary posting lands.** The row is attached to the **Captured
   postings** source (a disabled home for captured rows, not a scheduled
   fetch) and then behaves like any other posting: visible in Postings and
   Explore, matchable, savable and applicable.

## What can go wrong

- A page that is private, reserved or not HTTP(S) is refused before any
  fetch (the same SSRF guard as every other outbound fetch); URLs with
  credentials are refused too.
- A non-200 page fails the capture and the dialog shows the error; nothing
  is saved.
- A page with no structured `JobPosting` data still lands, with the page
  `<title>` (or the canonical URL) as the honest title.
- Malformed JSON-LD falls through to the title fallback instead of failing
  the capture.
- A second capture is idempotent: the same canonical URL returns the
  existing row instead of fetching or overwriting it.

## Capture or connector?

Capture is for one-off pages and bookmarklets. For a recurring feed choose
a job source connector ([Add a job source](add-a-job-source.md)) — RSS,
CSV from a URL, schema.org JobPosting pages or an ATS board. See
[Postings and search](postings-and-search.md) for what happens after a
posting lands.
