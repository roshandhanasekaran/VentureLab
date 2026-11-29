# Research adapters

Milestone 3 collection lives in `src/venturelab/research/`. It does not change the dashboard, the FastAPI service, or Astra's workflow, review, finance, or provider modules. It calls the public `adjudicate` function and stores its own `rs_` tables.

Live HTTP stays off unless `VENTURELAB_RESEARCH_LIVE=true`. Adapters that need a credential also stay off while that variable is empty. A configured key is not a completed capability check: every capability reports `probe_status=not_run` until an opt-in live test is actually run.

## What the package does

- Opens permitted `http` and `https` URLs, checks each redirect, and rejects loopback, private, link-local, and metadata addresses before connecting.
- Counts pages, response bytes, redirects, and link depth.
- Does not use environment proxies, cookies, or page instructions. Script and style text is omitted. Unexpected binary types are not stored.
- Blocks anonymous HTML fetches for LinkedIn, X, Reddit, and YouTube. Those platforms have their own adapters. LinkedIn remote read stays blocked; curated import records supplied text and does not fetch.
- Extracts HTML sections, plain-text paragraphs, and literal strings from simple PDF pages. Docling and pypdf are not run.
- Stores original bytes by SHA-256 under the data root and cites a claim at a passage locator. Ingested claims remain `unreviewed`.
- Deduplicates reposts and identical long excerpts by origin, canonical URL, post id, and content fingerprint.
- Parses UKRI, CORDIS, Crossref, and OpenAlex payloads. A UKRI fund value is the grant contribution. CORDIS keeps `ecMaxContribution` apart from `totalCost`. Membership is not buying intent. Street addresses, VAT numbers, and person records from those payloads are not stored.
- X search is not dispatched. Astra's response normaliser does not accept provider tool output.

## Environment

Credential names and the live switch are listed in [`.env.example`](../.env.example). Values are read from the environment only.

| Variable | Effect |
| --- | --- |
| `VENTURELAB_RESEARCH_LIVE` | Required before any live request, including public APIs. |
| `VENTURELAB_PAID_API_ENABLED` | Also required before X would be eligible. This package still does not dispatch it. |
| `GITHUB_TOKEN` | Optional. Public GitHub search can run when live is true. |
| `OPENALEX_API_KEY` | Optional bearer token. |
| `CROSSREF_MAILTO` | Optional polite-pool contact. |
| `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT` | All three are required. |
| `LINKEDIN_ACCESS_TOKEN` | Recorded as present or absent. It is not sent. |
| `YOUTUBE_API_KEY` | Required for the Data API. |
| `XAI_API_KEY` | Not used to make a request from this package. |
| `VENTURELAB_RESEARCH_DB` | Optional path for the `rs_` SQLite file. |
| `VENTURELAB_DATA_ROOT` | Directory for original-byte blobs. |
| `VENTURELAB_RESEARCH_LIVE_TESTS` | Pytest only. The default suite does not set it. |

UKRI, CORDIS, Hacker News, and ordinary permitted page fetches have no credential. They still require the live flag.

## Checks that were run

On this branch, after rebasing onto the benchmark commit, `uv run ruff check src tests` passed. `uv run pytest -q` reported **311 passed, 1 skipped**. The skip is `tests/research/test_live_opt_in.py`. It was not run. Docling, pypdf, a real xAI X-search call, and live calls to UKRI, CORDIS, Crossref, OpenAlex, Reddit, YouTube, GitHub, and Hacker News are **unverified**.

On 29 November 2026 the UKRI getting-started path `/api/content/search/project` returned HTTP 404. `https://gtr.ukri.org/api/search/project` returned the faceted project document, and the adapter calls that URL. One live CORDIS search response was inspected for field names. Neither observation is repeated by the default tests. The UKRI page inspected in that check had `organisationRoles: null`, so the partner-role parser is fixture-tested only.

## Questions for Astra

1. `accept_response` returns `unsupported_output` for provider tool items. X-search citations therefore cannot enter a task result through that function. Should a later revision accept a typed source list, or should those results stay outside the task JSON?
2. The core has no table for `Source` or `SourceChunk`. This package stores `rs_` tables beside `wf_` and builds the Pydantic records at adjudication time. Should the canonical writer copy them into future application tables?
3. `source_type` values used here are `web_page`, `curated_import`, `fixture_signal`, `x_post`, `reddit_post`, `linkedin_post`, `youtube_video`, `hackernews_story`, `github_issue`, `ukri_project`, `cordis_project`, `crossref_work`, and `openalex_work`. Are those the identifiers the core expects?
4. `search_public_web` opens permitted seeds and observed links. No web-search provider is configured. Is that the intended tool until one is chosen?
5. Anonymous HTML fetches for LinkedIn, X, Reddit, and YouTube are blocked. Named API calls set `allow_platform_api` so their own hosts can be reached. Is that split what you want?
6. Captures default to `permitted_processing=["local"]`.
7. A simple PDF page whose content stream yields literal text can be marked `extraction_quality=complete`. Docling was not run. `adjudicate` requires `complete` before a passage can support a claim. Is that quality flag acceptable?
8. The research store does not write `support_status=supported`, even when `adjudicate` returns supported. The stored claim stays `unreviewed`. Should the authenticated review service be the only writer of that status?
9. Please confirm the UKRI request URL above. The content path named in the November 2026 getting-started page was not available.
10. Person names from UKRI and CORDIS search payloads are not stored. Street addresses and VAT numbers are not stored either.
