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
- Fans out search across free and keyed providers, merges by canonical URL, and records which provider found each page. The package is a library until a service route calls it. X search is not written into task JSON.
- Scores a passage with an explicit truth table. Jev, when enabled, answers typed Noul, Choice and Score questions. Code decides relevance, source type, credibility level, and whether one passage is a repost of another. The result stays `unreviewed`.
- Purges social handles and excerpts after `VENTURELAB_SOCIAL_RETENTION_DAYS` (default 5). The public URL and a de-identified count remain.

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
| `JINA_API_KEY` | Required for Jina Search. Jina Reader ran without it on 29 November 2026. |
| `SEARXNG_URL` | Self-hosted search. Defaults to `http://127.0.0.1:8088`. Only this host may be loopback. |
| `BRAVE_API_KEY`, `TAVILY_API_KEY`, `EXA_API_KEY`, `SERPAPI_API_KEY`, `BING_SEARCH_API_KEY` | Keyed search. Also need the paid gate and `VENTURELAB_SEARCH_RUN_BUDGET_USD` above 0. |
| `TYPESAFE_API_KEY`, `TYPESAFE_MODEL`, `VENTURELAB_DECISION_SCORER` | Jev. Empty key and an empty scorer leave the offline truth table in use. |
| `VENTURELAB_SOCIAL_RETENTION_DAYS` | Days before social handles and excerpts are purged. Default 5. |
| `VENTURELAB_RESEARCH_SMOKE`, `VENTURELAB_JEV_SMOKE` | Opt-in scripts. Pytest does not run them. |

UKRI, CORDIS, Hacker News, OpenAlex, Crossref, GitHub public search, Reddit public JSON, Jina, and ordinary permitted page fetches have no required credential. They still require the live flag.

`venturelab research doctor` lists which providers the current environment would enable. It does not call them and does not print keys. `venturelab research purge-social --db PATH` removes expired social text. `scripts/research_smoke.py` runs one live query per enabled free provider when `VENTURELAB_RESEARCH_SMOKE=true`. `scripts/smoke_jev.py` asks Jev two questions about fictional text when `VENTURELAB_JEV_SMOKE=true` and `TYPESAFE_API_KEY` is set in the environment. `deploy/searxng/docker-compose.yml` binds SearXNG to `127.0.0.1:8088`.

## Checks that were run

`uv run ruff check src tests` passed. `uv run pytest -q` reported **345 passed, 1 skipped**. The skip is `tests/research/test_live_opt_in.py`. It was not run. Docling, pypdf, a real xAI X-search call, and Jev are **unverified** by the default suite. `scripts/smoke_jev.py` is opt-in and was not run here, because the key stays in the environment and is not stored in this checkout.

On 29 November 2026, `VENTURELAB_RESEARCH_SMOKE=true VENTURELAB_RESEARCH_LIVE=true python scripts/research_smoke.py` queried "heating controls". Hacker News, OpenAlex, Crossref, UKRI GtR, CORDIS, and GitHub each returned HTTP 200 and 5 hits. Jina Reader returned HTTP 200 for one of those public URLs. UKRI `/gtr/api/projects` requires a page size of at least 10 and returns a `project` list, which the parser now reads. `grantOffer` is the grant and `projectCost` is the project cost. Jina Search returned HTTP 401 without `JINA_API_KEY`, so search stays disabled until that key is present. Reddit public JSON returned HTTP 403. SearXNG was not contacted successfully: Docker is not available in this environment, and the compose file was not started. Keyed providers were not called. The default tests still use fixtures and do not repeat this smoke.

## Questions for Astra

1. `accept_response` returns `unsupported_output` for provider tool items. X-search citations therefore cannot enter a task result through that function. Should a later revision accept a typed source list, or should those results stay outside the task JSON?
2. The core has no table for `Source` or `SourceChunk`. This package stores `rs_` tables beside `wf_` and builds the Pydantic records at adjudication time. Should the canonical writer copy them into future application tables?
3. `source_type` values used here are `web_page`, `curated_import`, `fixture_signal`, `x_post`, `reddit_post`, `linkedin_post`, `youtube_video`, `hackernews_story`, `github_issue`, `ukri_project`, `cordis_project`, `crossref_work`, and `openalex_work`. Are those the identifiers the core expects?
4. Search now fans out through `src/venturelab/research/searching.py`. It is not wired to `search_public_web` or the FastAPI service. Should that tool call this library, or stay on supplied seeds?
5. Anonymous HTML fetches for LinkedIn, X, Reddit, and YouTube are blocked. Named API calls set `allow_platform_api` so their own hosts can be reached. Is that split what you want?
6. Captures default to `permitted_processing=["local"]`.
7. A simple PDF page whose content stream yields literal text can be marked `extraction_quality=complete`. Docling was not run. `adjudicate` requires `complete` before a passage can support a claim. Is that quality flag acceptable?
8. The research store does not write `support_status=supported`, even when `adjudicate` returns supported. The stored claim stays `unreviewed`. Should the authenticated review service be the only writer of that status?
9. UKRI collection now calls `https://gtr.ukri.org/gtr/api/projects`. The older content-search path returned HTTP 404, and this projects route rejects a page size below 10.
10. Person names from UKRI and CORDIS search payloads are not stored. Street addresses and VAT numbers are not stored either.
