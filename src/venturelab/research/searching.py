"""Fan-out web search. Several providers are asked, then results are merged.

Free providers run when live research is on. Keyed providers also need their
environment variable, the paid-API gate, and a positive run budget. This
module is a library until a service route calls it.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlencode

from venturelab.research.config import ResearchConfig
from venturelab.research.http import USER_AGENT, FetchRequest
from venturelab.research.identity import canonical_url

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
        api_hosts=frozenset({"s.jina.ai"}),
        notes="Optional JINA_API_KEY raises the free limit.",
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
        rows = [item for item in payload.get("hits") or [] if isinstance(item, dict)]
        return _hits(provider_id, rows, "url", "title", "title")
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
        return _hits(
            "openalex",
            [item for item in payload.get("results") or [] if isinstance(item, dict)],
            "doi",
            "display_name",
            "display_name",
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
        return FetchRequest(
            "GET", "https://hn.algolia.com/api/v1/search?" + urlencode({"query": terms, "hitsPerPage": 5})
        )
    if provider_id == "openalex":
        return FetchRequest(
            "GET", "https://api.openalex.org/works?" + urlencode({"search": terms, "per-page": 5})
        )
    if provider_id == "crossref":
        return FetchRequest("GET", "https://api.crossref.org/works?" + urlencode({"query": terms, "rows": 5}))
    if provider_id == "ukri":
        return FetchRequest(
            "GET", "https://gtr.ukri.org/gtr/api/projects?" + urlencode({"q": terms, "p": 1, "s": 5})
        )
    if provider_id == "cordis":
        return FetchRequest(
            "GET",
            "https://cordis.europa.eu/search/en?"
            + urlencode({"q": f"contenttype='project' AND ({terms})", "p": 1, "num": 5, "format": "json"}),
        )
    if provider_id == "github":
        return FetchRequest(
            "GET",
            "https://api.github.com/search/issues?" + urlencode({"q": f"{terms} is:issue", "per_page": 5}),
        )
    if provider_id == "reddit_json":
        return FetchRequest(
            "GET",
            "https://www.reddit.com/search.json?" + urlencode({"q": terms, "limit": 5}),
            (("User-Agent", config.reddit_user_agent or USER_AGENT), ("Accept", "application/json")),
        )
    if provider_id == "jina_search":
        headers = [("User-Agent", USER_AGENT), ("Accept", "application/json")]
        if config.jina_api_key:
            headers.append(("Authorization", f"Bearer {config.jina_api_key}"))
        return FetchRequest("GET", "https://s.jina.ai/?" + urlencode({"q": terms}), tuple(headers))
    if provider_id == "searxng":
        base = config.searxng_url.rstrip("/")
        return FetchRequest("GET", base + "/search?" + urlencode({"q": terms, "format": "json"}))
    if provider_id == "brave":
        return FetchRequest(
            "GET",
            "https://api.search.brave.com/res/v1/web/search?" + urlencode({"q": terms, "count": 5}),
            (("X-Subscription-Token", config.brave_api_key), ("Accept", "application/json")),
        )
    return None


def estimated_paid_cost(enabled_paid: int) -> Decimal:
    return _PAID_CALL_USD * enabled_paid
