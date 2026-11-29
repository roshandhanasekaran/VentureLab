"""Fan-out web search. Several providers are asked, then results are merged.

Free providers run when live research is on. Keyed providers also need their
environment variable, the paid-API gate, and a positive run budget. This
module is a library until a service route calls it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlencode, urlsplit

from venturelab.research.config import ResearchConfig
from venturelab.research.errors import DestinationRejected
from venturelab.research.http import USER_AGENT, FetchRequest, Transport
from venturelab.research.identity import canonical_url
from venturelab.research.safety import Resolver, validate_destination

# Operator estimates, not provider quotes. Unknown prices stay undispatched.
_PAID_CALL_USD = Decimal("0.005")


@dataclass(frozen=True)
class SearchProvider:
    provider_id: str
    title: str
    free: bool
    required_env: tuple[str, ...] = ()
    api_hosts: frozenset[str] = frozenset()
    notes: str = ""


@dataclass(frozen=True)
class SearchHit:
    provider: str
    url: str
    title: str
    snippet: str
    provider_rank: int


@dataclass(frozen=True)
class MergedHit:
    url: str
    title: str
    snippet: str
    providers: tuple[str, ...]
    best_rank: int
    merged_rank: int


@dataclass(frozen=True)
class ProviderStatus:
    provider_id: str
    title: str
    configured: bool
    enabled: bool
    free: bool
    missing_env: tuple[str, ...]
    failure_reason: str
    notes: str


PROVIDERS: tuple[SearchProvider, ...] = (
    SearchProvider("hackernews", "Hacker News", True, api_hosts=frozenset({"hn.algolia.com"})),
    SearchProvider("openalex", "OpenAlex", True, api_hosts=frozenset({"api.openalex.org"})),
    SearchProvider("crossref", "Crossref", True, api_hosts=frozenset({"api.crossref.org"})),
    SearchProvider("ukri", "UKRI GtR", True, api_hosts=frozenset({"gtr.ukri.org"})),
    SearchProvider("cordis", "CORDIS", True, api_hosts=frozenset({"cordis.europa.eu"})),
    SearchProvider("github", "GitHub public", True, api_hosts=frozenset({"api.github.com"})),
    SearchProvider("reddit_json", "Reddit public JSON", True, api_hosts=frozenset({"www.reddit.com"})),
    SearchProvider(
        "jina_search",
        "Jina Search",
        True,
        ("JINA_API_KEY",),
        api_hosts=frozenset({"s.jina.ai"}),
        notes="s.jina.ai required a key on 29 November 2026. Reader does not.",
    ),
    SearchProvider(
        "jina_reader",
        "Jina Reader",
        True,
        api_hosts=frozenset({"r.jina.ai"}),
        notes="Fetches one public URL through r.jina.ai.",
    ),
    SearchProvider(
        "searxng", "SearXNG", True, notes="Self-hosted. SEARXNG_URL defaults to the local compose port."
    ),
    SearchProvider("brave", "Brave Search", False, ("BRAVE_API_KEY",), frozenset({"api.search.brave.com"})),
    SearchProvider("tavily", "Tavily", False, ("TAVILY_API_KEY",), frozenset({"api.tavily.com"})),
    SearchProvider("exa", "Exa", False, ("EXA_API_KEY",), frozenset({"api.exa.ai"})),
    SearchProvider("serpapi", "SerpAPI", False, ("SERPAPI_API_KEY",), frozenset({"serpapi.com"})),
    SearchProvider(
        "bing", "Bing Web Search", False, ("BING_SEARCH_API_KEY",), frozenset({"api.bing.microsoft.com"})
    ),
    SearchProvider("youtube", "YouTube", False, ("YOUTUBE_API_KEY",), frozenset({"www.googleapis.com"})),
)


def _secret(config: ResearchConfig, name: str) -> str:
    return {
        "BRAVE_API_KEY": config.brave_api_key,
        "TAVILY_API_KEY": config.tavily_api_key,
        "EXA_API_KEY": config.exa_api_key,
        "SERPAPI_API_KEY": config.serpapi_api_key,
        "BING_SEARCH_API_KEY": config.bing_api_key,
        "YOUTUBE_API_KEY": config.youtube_api_key,
        "JINA_API_KEY": config.jina_api_key,
        "GITHUB_TOKEN": config.github_token,
    }.get(name, "")


def provider_status(config: ResearchConfig) -> tuple[ProviderStatus, ...]:
    """Which providers are configured. This is not a live probe."""
    statuses = []
    budget = Decimal(config.search_run_budget_usd or "0")
    for provider in PROVIDERS:
        missing = tuple(name for name in provider.required_env if not _secret(config, name))
        reasons = []
        if not config.live:
            reasons.append("VENTURELAB_RESEARCH_LIVE is false")
        if missing:
            reasons.append("missing " + ", ".join(missing))
        if not provider.free:
            if not config.paid_api_enabled:
                reasons.append("VENTURELAB_PAID_API_ENABLED is false")
            if budget <= 0:
                reasons.append("search run budget is 0")
        statuses.append(
            ProviderStatus(
                provider.provider_id,
                provider.title,
                not missing,
                not reasons,
                provider.free,
                missing,
                "; ".join(reasons),
                provider.notes,
            )
        )
    return tuple(statuses)


def merge_hits(hits: list[SearchHit]) -> tuple[MergedHit, ...]:
    """Deduplicate by canonical URL and rank pages found by more providers first."""
    grouped: dict[str, list[SearchHit]] = {}
    for hit in hits:
        if "://" not in hit.url or not hit.title.strip():
            continue
        grouped.setdefault(canonical_url(hit.url), []).append(hit)
    merged = []
    for url, group in grouped.items():
        best = min(group, key=lambda item: (item.provider_rank, item.provider))
        providers = tuple(sorted({item.provider for item in group}))
        merged.append(MergedHit(url, best.title, best.snippet, providers, best.provider_rank, 0))
    merged.sort(key=lambda item: (-len(item.providers), item.best_rank, item.url))
    return tuple(
        MergedHit(item.url, item.title, item.snippet, item.providers, item.best_rank, rank)
        for rank, item in enumerate(merged, start=1)
    )


def parse_provider_payload(provider_id: str, payload: dict) -> tuple[SearchHit, ...]:
    """Map a fixture or a live JSON document into hits. Unknown fields are skipped."""
    rows: list[dict] = []
    if provider_id == "hackernews":
        hits = []
        for index, item in enumerate(payload.get("hits") or [], start=1):
            if not isinstance(item, dict):
                continue
            object_id = str(item.get("objectID") or item.get("story_id") or "")
            url = str(item.get("url") or item.get("story_url") or "")
            if not url and object_id:
                url = f"https://news.ycombinator.com/item?id={object_id}"
            title = str(item.get("title") or item.get("story_title") or "")
            if url and title:
                snippet = str(item.get("story_text") or item.get("comment_text") or title)
                hits.append(SearchHit("hackernews", url, title, snippet[:300], index))
        return tuple(hits)
    if provider_id in {"brave", "bing"}:
        web = payload.get("web") if isinstance(payload.get("web"), dict) else payload
        rows = [item for item in (web.get("results") or web.get("value") or []) if isinstance(item, dict)]
        return _hits(provider_id, rows, "url", "name" if provider_id == "bing" else "title", "snippet")
    if provider_id == "tavily":
        rows = [item for item in payload.get("results") or [] if isinstance(item, dict)]
        return _hits(provider_id, rows, "url", "title", "content")
    if provider_id == "exa":
        rows = [item for item in payload.get("results") or [] if isinstance(item, dict)]
        return _hits(provider_id, rows, "url", "title", "text")
    if provider_id == "serpapi":
        rows = [item for item in payload.get("organic_results") or [] if isinstance(item, dict)]
        return _hits(provider_id, rows, "link", "title", "snippet")
    if provider_id == "searxng":
        rows = [item for item in payload.get("results") or [] if isinstance(item, dict)]
        return _hits(provider_id, rows, "url", "title", "content")
    if provider_id == "jina_search":
        data = payload.get("data") or payload.get("results") or []
        rows = [item for item in data if isinstance(item, dict)]
        return _hits(provider_id, rows, "url", "title", "description")
    if provider_id == "reddit_json":
        children = (
            ((payload.get("data") or {}).get("children") or [])
            if isinstance(payload.get("data"), dict)
            else []
        )
        hits = []
        for index, child in enumerate(children, start=1):
            item = child.get("data") if isinstance(child, dict) else None
            if not isinstance(item, dict):
                continue
            permalink = str(item.get("permalink") or "")
            url = (
                "https://www.reddit.com" + permalink
                if permalink.startswith("/")
                else str(item.get("url") or "")
            )
            title = str(item.get("title") or "")
            if url and title:
                hits.append(
                    SearchHit("reddit_json", url, title, str(item.get("selftext") or title)[:300], index)
                )
        return tuple(hits)
    if provider_id in {"openalex", "crossref", "ukri", "cordis", "github", "youtube"}:
        return _scholarly_or_known(provider_id, payload)
    return ()


def search_fixtures(query: str, config: ResearchConfig, fixtures: dict[str, dict]) -> tuple[MergedHit, ...]:
    """Merge fixture payloads for every provider the config would enable."""
    enabled = {item.provider_id for item in provider_status(config) if item.enabled}
    hits: list[SearchHit] = []
    for provider_id, payload in fixtures.items():
        if provider_id in enabled or provider_id in fixtures and not config.live:
            # Offline tests pass fixtures directly and do not require the live flag.
            hits.extend(parse_provider_payload(provider_id, payload))
    if config.live:
        hits = [hit for hit in hits if hit.provider in enabled or hit.provider in fixtures]
    return merge_hits(hits)


def jina_reader_request(target_url: str, api_key: str = "") -> FetchRequest:
    """Build a Jina Reader request. The caller must already have validated target_url."""
    headers = [("User-Agent", USER_AGENT), ("Accept", "text/plain")]
    if api_key:
        headers.append(("Authorization", f"Bearer {api_key}"))
    return FetchRequest("GET", "https://r.jina.ai/" + target_url, tuple(headers))


def _hits(
    provider: str, rows: list[dict], url_key: str, title_key: str, snippet_key: str
) -> tuple[SearchHit, ...]:
    hits = []
    for index, row in enumerate(rows, start=1):
        url = str(row.get(url_key) or "")
        title = str(row.get(title_key) or "")
        if not url or not title:
            continue
        snippet = str(row.get(snippet_key) or title)[:300]
        hits.append(SearchHit(provider, url, title, snippet, index))
    return tuple(hits)


def _scholarly_or_known(provider_id: str, payload: dict) -> tuple[SearchHit, ...]:
    if provider_id == "openalex":
        rows = []
        for item in payload.get("results") or []:
            if not isinstance(item, dict):
                continue
            rows.append({**item, "url": item.get("doi") or item.get("id")})
        return _hits("openalex", rows, "url", "display_name", "display_name")
    if provider_id == "ukri":
        from venturelab.research.public_data import parse_ukri

        hits = []
        for index, draft in enumerate(parse_ukri(payload), start=1):
            url = f"https://gtr.ukri.org/projects/{draft.external_id}" if "ref=" in draft.url else draft.url
            hits.append(SearchHit("ukri", url, draft.title, (draft.summary or draft.title)[:300], index))
        return tuple(hits)
    if provider_id == "cordis":
        from venturelab.research.public_data import parse_cordis

        return tuple(
            SearchHit("cordis", draft.url, draft.title, (draft.summary or draft.title)[:300], index)
            for index, draft in enumerate(parse_cordis(payload), start=1)
        )
    if provider_id == "crossref":
        message = payload.get("message") if isinstance(payload.get("message"), dict) else {}
        rows = []
        for item in message.get("items") or []:
            if not isinstance(item, dict):
                continue
            title = item.get("title")
            rows.append(
                {
                    "URL": item.get("URL"),
                    "title": title[0] if isinstance(title, list) and title else title,
                    "abstract": item.get("abstract") or "",
                }
            )
        return _hits("crossref", rows, "URL", "title", "abstract")
    if provider_id == "github":
        return _hits(
            "github",
            [item for item in payload.get("items") or [] if isinstance(item, dict)],
            "html_url",
            "title",
            "body",
        )
    if provider_id == "youtube":
        rows = []
        for item in payload.get("items") or []:
            if not isinstance(item, dict):
                continue
            video = (item.get("id") or {}).get("videoId") if isinstance(item.get("id"), dict) else None
            snippet = item.get("snippet") if isinstance(item.get("snippet"), dict) else {}
            if video:
                rows.append(
                    {
                        "url": f"https://www.youtube.com/watch?v={video}",
                        "title": snippet.get("title"),
                        "description": snippet.get("description"),
                    }
                )
        return _hits("youtube", rows, "url", "title", "description")
    return ()


def provider_request(provider_id: str, query: str, config: ResearchConfig) -> FetchRequest | None:
    """Build one live request. Paid calls are omitted when the budget gate is closed."""
    status = next(item for item in provider_status(config) if item.provider_id == provider_id)
    if not status.enabled:
        return None
    terms = " ".join(query.split())[:200]
    if provider_id == "hackernews":
        return _get("https://hn.algolia.com/api/v1/search?" + urlencode({"query": terms, "hitsPerPage": 5}))
    if provider_id == "openalex":
        headers = (("Authorization", f"Bearer {config.openalex_api_key}"),) if config.openalex_api_key else ()
        return _get("https://api.openalex.org/works?" + urlencode({"search": terms, "per-page": 5}), headers)
    if provider_id == "crossref":
        params = {"query": terms, "rows": 5}
        if config.crossref_mailto:
            params["mailto"] = config.crossref_mailto
        return _get("https://api.crossref.org/works?" + urlencode(params))
    if provider_id == "ukri":
        return _get(
            "https://gtr.ukri.org/api/search/project?" + urlencode({"term": terms, "page": 1, "fetchSize": 5})
        )
    if provider_id == "cordis":
        return _get(
            "https://cordis.europa.eu/search/en?"
            + urlencode({"q": f"contenttype='project' AND ({terms})", "p": 1, "num": 5, "format": "json"})
        )
    if provider_id == "github":
        headers = (("Authorization", f"Bearer {config.github_token}"),) if config.github_token else ()
        return _get(
            "https://api.github.com/search/issues?" + urlencode({"q": f"{terms} is:issue", "per_page": 5}),
            headers,
        )
    if provider_id == "reddit_json":
        return _get(
            "https://www.reddit.com/search.json?" + urlencode({"q": terms, "limit": 5}),
            (("User-Agent", config.reddit_user_agent or USER_AGENT),),
        )
    if provider_id == "jina_search":
        headers = (("Authorization", f"Bearer {config.jina_api_key}"),) if config.jina_api_key else ()
        return _get("https://s.jina.ai/?" + urlencode({"q": terms}), headers)
    if provider_id == "searxng":
        base = config.searxng_url.rstrip("/")
        return _get(base + "/search?" + urlencode({"q": terms, "format": "json"}))
    if provider_id == "brave":
        return _get(
            "https://api.search.brave.com/res/v1/web/search?" + urlencode({"q": terms, "count": 5}),
            (("X-Subscription-Token", config.brave_api_key),),
        )
    if provider_id == "tavily":
        return FetchRequest(
            "POST",
            "https://api.tavily.com/search",
            _json_headers(("Authorization", f"Bearer {config.tavily_api_key}")),
            json.dumps({"query": terms, "max_results": 5}).encode(),
        )
    if provider_id == "exa":
        return FetchRequest(
            "POST",
            "https://api.exa.ai/search",
            _json_headers(("x-api-key", config.exa_api_key)),
            json.dumps({"query": terms, "numResults": 5}).encode(),
        )
    if provider_id == "serpapi":
        return _get(
            "https://serpapi.com/search.json?"
            + urlencode({"engine": "google", "q": terms, "num": 5, "api_key": config.serpapi_api_key})
        )
    if provider_id == "bing":
        return _get(
            "https://api.bing.microsoft.com/v7.0/search?" + urlencode({"q": terms, "count": 5}),
            (("Ocp-Apim-Subscription-Key", config.bing_api_key),),
        )
    if provider_id == "youtube":
        return _get(
            "https://www.googleapis.com/youtube/v3/search?"
            + urlencode({"part": "snippet", "type": "video", "q": terms, "maxResults": 5}),
            (("X-Goog-Api-Key", config.youtube_api_key),),
        )
    return None


@dataclass(frozen=True)
class ProviderCall:
    provider_id: str
    http_status: int | None
    hit_count: int
    error: str
    estimated_cost_usd: str


def search(
    query: str, config: ResearchConfig, transport: Transport, resolver: Resolver
) -> tuple[tuple[MergedHit, ...], tuple[ProviderCall, ...]]:
    """Ask every enabled provider, then merge. One failure does not stop the others."""
    hits: list[SearchHit] = []
    calls: list[ProviderCall] = []
    spent = Decimal("0")
    budget = Decimal(config.search_run_budget_usd or "0")
    for provider in PROVIDERS:
        if provider.provider_id == "jina_reader":
            continue
        request = provider_request(provider.provider_id, query, config)
        if request is None:
            continue
        cost = Decimal("0") if provider.free else _PAID_CALL_USD
        if spent + cost > budget and not provider.free:
            calls.append(
                ProviderCall(provider.provider_id, None, 0, "search run budget would be exceeded", "0")
            )
            continue
        try:
            _check_request(provider, request, config, resolver)
            exchange = transport.exchange(request)
            parsed: tuple[SearchHit, ...] = ()
            error = ""
            if exchange.status == 200 and exchange.body[:1] in (b"{", b"["):
                parsed = parse_provider_payload(provider.provider_id, json.loads(exchange.body.decode()))
            elif exchange.status != 200:
                error = f"HTTP {exchange.status}"
            else:
                error = "response was not JSON"
            hits.extend(parsed)
            calls.append(
                ProviderCall(provider.provider_id, exchange.status, len(parsed), error, format(cost, "f"))
            )
            spent += cost
        except (
            DestinationRejected,
            TimeoutError,
            OSError,
            ValueError,
            UnicodeError,
            json.JSONDecodeError,
        ) as exc:
            calls.append(ProviderCall(provider.provider_id, None, 0, type(exc).__name__, "0"))
    return merge_hits(hits), tuple(calls)


def jina_reader_for_public_url(target_url: str, config: ResearchConfig, resolver: Resolver) -> FetchRequest:
    """Validate the page first, then ask Jina Reader to fetch that same public URL."""
    validate_destination(target_url, resolver=resolver)
    return jina_reader_request(target_url, config.jina_api_key)


def _get(url: str, extra: tuple[tuple[str, str], ...] = ()) -> FetchRequest:
    headers = [("User-Agent", USER_AGENT), ("Accept", "application/json"), *extra]
    return FetchRequest("GET", url, tuple(headers))


def _json_headers(*extra: tuple[str, str]) -> tuple[tuple[str, str], ...]:
    return (
        ("User-Agent", USER_AGENT),
        ("Accept", "application/json"),
        ("Content-Type", "application/json"),
        *extra,
    )


def _check_request(
    provider: SearchProvider, request: FetchRequest, config: ResearchConfig, resolver: Resolver
) -> None:
    extra: dict = {}
    if provider.provider_id == "searxng":
        host = urlsplit(config.searxng_url).hostname or ""
        extra["allow_ports"] = frozenset({80, 443, 8080, 8088})
        extra["trusted_hosts"] = frozenset({host}) if host else frozenset()
    validate_destination(
        request.url,
        resolver=resolver,
        api_hosts=provider.api_hosts or None,
        **extra,
    )


def estimated_paid_cost(enabled_paid: int) -> Decimal:
    return _PAID_CALL_USD * enabled_paid
