"""Adapter gates. A configured key is not a completed capability check.

Live requests stay off until ``VENTURELAB_RESEARCH_LIVE`` is true and every
required variable is present. X search is not dispatched here. LinkedIn remote
read stays blocked. ``probe_status`` remains ``not_run`` until an opt-in live
check is actually executed.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlencode

from venturelab.research.config import ResearchConfig
from venturelab.research.errors import DestinationRejected, ResearchDisabled, ResearchError
from venturelab.research.http import USER_AGENT, FetchExchange, FetchRequest, Transport
from venturelab.research.safety import LINKEDIN_BLOCKED_REASON, Resolver, validate_destination

X_NOT_DISPATCHED = (
    "X search is an xAI tool. This research package does not dispatch it or record a paid call."
)
_TERMS = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,40}")


@dataclass(frozen=True)
class AdapterSpec:
    adapter_id: str
    title: str
    required_env: tuple[str, ...]
    public: bool = False
    paid: bool = False
    remote_read: bool = True
    notes: str = ""


@dataclass(frozen=True)
class Capability:
    adapter_id: str
    title: str
    enabled: bool
    availability: Literal["disabled", "blocked", "configured"]
    auth_present: bool
    optional_auth_present: bool
    probe_status: Literal["not_run"]
    failure_reason: str
    required_env: tuple[str, ...]
    missing_env: tuple[str, ...]
    notes: str


ADAPTERS: tuple[AdapterSpec, ...] = (
    AdapterSpec(
        "web",
        "Public web pages",
        (),
        public=True,
        notes="Opens permitted seed URLs. No web-search provider is configured.",
    ),
    AdapterSpec(
        "x",
        "X via xAI X Search",
        ("XAI_API_KEY",),
        paid=True,
        remote_read=False,
        notes=X_NOT_DISPATCHED,
    ),
    AdapterSpec(
        "reddit",
        "Reddit",
        ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USER_AGENT"),
        notes="Approved API access only. HTML collection is not a fallback.",
    ),
    AdapterSpec(
        "linkedin",
        "LinkedIn",
        ("LINKEDIN_ACCESS_TOKEN",),
        remote_read=False,
        notes=LINKEDIN_BLOCKED_REASON,
    ),
    AdapterSpec(
        "youtube",
        "YouTube",
        ("YOUTUBE_API_KEY",),
        notes="YouTube Data API search. HTML pages are not fetched.",
    ),
    AdapterSpec(
        "hackernews",
        "Hacker News",
        (),
        public=True,
        notes="Public Algolia search. It still requires the live flag.",
    ),
    AdapterSpec(
        "github",
        "GitHub",
        (),
        public=True,
        notes="Public issue search. GITHUB_TOKEN is optional and is not required for the gate.",
    ),
    AdapterSpec(
        "ukri",
        "UKRI Gateway to Research",
        (),
        public=True,
        notes=(
            "Uses GET https://gtr.ukri.org/api/search/project with term, page and fetchSize. "
            "On 29 November 2026 that route returned the faceted project document. "
            "/api/content/search/project returned HTTP 404. probe_status stays not_run "
            "until this installation runs its own probe."
        ),
    ),
    AdapterSpec(
        "cordis",
        "CORDIS",
        (),
        public=True,
        notes="Public project search JSON. Grant contribution and total cost stay separate.",
    ),
    AdapterSpec(
        "crossref",
        "Crossref",
        (),
        public=True,
        notes="Bibliographic metadata. CROSSREF_MAILTO is optional. A record is not full text.",
    ),
    AdapterSpec(
        "openalex",
        "OpenAlex",
        (),
        public=True,
        notes="Basic first-page queries support anonymous access. An optional bearer key raises the usage allowance. Cursor paging requires a key.",
    ),
)


def _value(config: ResearchConfig, name: str) -> str:
    return {
        "XAI_API_KEY": config.xai_api_key,
        "GITHUB_TOKEN": config.github_token,
        "OPENALEX_API_KEY": config.openalex_api_key,
        "CROSSREF_MAILTO": config.crossref_mailto,
        "REDDIT_CLIENT_ID": config.reddit_client_id,
        "REDDIT_CLIENT_SECRET": config.reddit_client_secret,
        "REDDIT_USER_AGENT": config.reddit_user_agent,
        "LINKEDIN_ACCESS_TOKEN": config.linkedin_access_token,
        "YOUTUBE_API_KEY": config.youtube_api_key,
    }.get(name, "")


def _optional_auth(spec: AdapterSpec, config: ResearchConfig) -> bool:
    if spec.adapter_id == "github":
        return bool(config.github_token)
    if spec.adapter_id == "openalex":
        return bool(config.openalex_api_key)
    return False


def spec_for(adapter_id: str) -> AdapterSpec:
    for spec in ADAPTERS:
        if spec.adapter_id == adapter_id:
            return spec
    raise KeyError(adapter_id)


def capability(adapter_id: str, config: ResearchConfig) -> Capability:
    spec = spec_for(adapter_id)
    missing = tuple(name for name in spec.required_env if not _value(config, name))
    optional = _optional_auth(spec, config)
    auth_present = (bool(spec.required_env) and not missing) or optional
    if spec.adapter_id == "linkedin":
        reason = LINKEDIN_BLOCKED_REASON
        if config.linkedin_access_token:
            reason += " A token is present but was not sent."
        return _capability(spec, False, "blocked", auth_present, optional, missing, reason)
    reasons: list[str] = []
    if not config.live:
        reasons.append("VENTURELAB_RESEARCH_LIVE is false")
    if missing:
        reasons.append("missing " + ", ".join(missing))
    if spec.paid and not config.paid_api_enabled:
        reasons.append("VENTURELAB_PAID_API_ENABLED is false")
    if spec.adapter_id == "x":
        reasons.append(X_NOT_DISPATCHED)
    enabled = not reasons and spec.remote_read
    return _capability(
        spec,
        enabled,
        "configured" if enabled else "disabled",
        auth_present,
        optional,
        missing,
        "; ".join(reasons),
    )


def capabilities(config: ResearchConfig) -> tuple[Capability, ...]:
    return tuple(capability(spec.adapter_id, config) for spec in ADAPTERS)


def _capability(
    spec: AdapterSpec,
    enabled: bool,
    availability: Literal["disabled", "blocked", "configured"],
    auth_present: bool,
    optional: bool,
    missing: tuple[str, ...],
    reason: str,
) -> Capability:
    return Capability(
        spec.adapter_id,
        spec.title,
        enabled,
        availability,
        auth_present,
        optional,
        "not_run",
        reason,
        spec.required_env,
        missing,
        spec.notes,
    )


def search_terms(query: str) -> tuple[str, ...]:
    words = tuple(_TERMS.findall(query))[:8]
    if not words:
        raise ValueError("query needs a searchable term")
    return words


def build_request(adapter_id: str, query: str, config: ResearchConfig) -> FetchRequest:
    """Build one API request. The caller must already have passed the live gate."""
    terms = " ".join(search_terms(query))
    if adapter_id == "hackernews":
        url = "https://hn.algolia.com/api/v1/search?" + urlencode({"query": terms, "hitsPerPage": 5})
        return FetchRequest("GET", url, _json_headers())
    if adapter_id == "github":
        url = "https://api.github.com/search/issues?" + urlencode({"q": f"{terms} is:issue", "per_page": 5})
        headers = [
            ("User-Agent", USER_AGENT),
            ("Accept", "application/vnd.github+json"),
            ("X-GitHub-Api-Version", "2022-11-28"),
        ]
        if config.github_token:
            headers.append(("Authorization", f"Bearer {config.github_token}"))
        return FetchRequest("GET", url, tuple(headers))
    if adapter_id == "youtube":
        url = "https://www.googleapis.com/youtube/v3/search?" + urlencode(
            {"part": "snippet", "type": "video", "maxResults": 5, "q": terms}
        )
        return FetchRequest(
            "GET",
            url,
            (*_json_headers(), ("X-Goog-Api-Key", config.youtube_api_key)),
        )
    if adapter_id == "crossref":
        url = "https://api.crossref.org/works?" + urlencode({"query": terms, "rows": 5})
        agent = USER_AGENT
        if config.crossref_mailto:
            agent = f"VentureLabResearch/0.1 (mailto:{config.crossref_mailto})"
        return FetchRequest("GET", url, (("User-Agent", agent), ("Accept", "application/json")))
    if adapter_id == "openalex":
        url = "https://api.openalex.org/works?" + urlencode({"search": terms, "per-page": 5})
        headers = list(_json_headers())
        if config.openalex_api_key:
            headers.append(("Authorization", f"Bearer {config.openalex_api_key}"))
        return FetchRequest("GET", url, tuple(headers))
    if adapter_id == "ukri":
        url = "https://gtr.ukri.org/api/search/project?" + urlencode(
            {"term": terms, "page": 1, "fetchSize": 5}
        )
        return FetchRequest("GET", url, _json_headers())
    if adapter_id == "cordis":
        expression = " AND ".join(search_terms(query))
        url = "https://cordis.europa.eu/search/en?" + urlencode(
            {"q": f"contenttype='project' AND ({expression})", "p": 1, "num": 5, "format": "json"}
        )
        return FetchRequest("GET", url, _json_headers())
    raise ResearchDisabled(
        adapter_id, capability(adapter_id, config).failure_reason or "no request is built for this adapter"
    )


def execute(
    adapter_id: str,
    query: str,
    config: ResearchConfig,
    transport: Transport,
    resolver: Resolver,
) -> FetchExchange:
    """Perform one gated request. Disabled adapters do not touch the transport."""
    if adapter_id == "web":
        raise ResearchDisabled(
            "web", "Open permitted seed URLs with the fetch session. No search provider is configured."
        )
    if adapter_id in {"linkedin", "x"}:
        raise ResearchDisabled(adapter_id, capability(adapter_id, config).failure_reason)
    current = capability(adapter_id, config)
    if not current.enabled:
        raise ResearchDisabled(adapter_id, current.failure_reason)
    if adapter_id == "reddit":
        return _reddit(query, config, transport, resolver)
    request = build_request(adapter_id, query, config)
    _check(request.url, resolver, adapter_id)
    return transport.exchange(request)


def read_json(adapter_id: str, exchange: FetchExchange) -> dict:
    if exchange.status != 200:
        raise ResearchError(f"{adapter_id} returned HTTP {exchange.status}")
    try:
        payload = json.loads(exchange.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ResearchError(f"{adapter_id} did not return a JSON document") from exc
    if not isinstance(payload, dict):
        raise ResearchError(f"{adapter_id} did not return a JSON object")
    return payload


def _json_headers() -> tuple[tuple[str, str], ...]:
    return (("User-Agent", USER_AGENT), ("Accept", "application/json"))


_API_HOSTS: dict[str, frozenset[str]] = {
    "reddit": frozenset({"www.reddit.com", "oauth.reddit.com"}),
    "github": frozenset({"api.github.com"}),
    "youtube": frozenset({"www.googleapis.com"}),
    "ukri": frozenset({"gtr.ukri.org"}),
    "cordis": frozenset({"cordis.europa.eu"}),
    "crossref": frozenset({"api.crossref.org"}),
    "openalex": frozenset({"api.openalex.org"}),
    "hackernews": frozenset({"hn.algolia.com"}),
}


def _check(url: str, resolver: Resolver, adapter_id: str) -> None:
    try:
        validate_destination(url, resolver=resolver, api_hosts=_API_HOSTS.get(adapter_id, frozenset()))
    except DestinationRejected as exc:
        raise ResearchDisabled(adapter_id, exc.reason) from exc


def _reddit(query: str, config: ResearchConfig, transport: Transport, resolver: Resolver) -> FetchExchange:
    token_url = "https://www.reddit.com/api/v1/access_token"
    _check(token_url, resolver, "reddit")
    basic = base64.b64encode(f"{config.reddit_client_id}:{config.reddit_client_secret}".encode()).decode(
        "ascii"
    )
    token = transport.exchange(
        FetchRequest(
            "POST",
            token_url,
            (
                ("User-Agent", config.reddit_user_agent),
                ("Authorization", f"Basic {basic}"),
                ("Accept", "application/json"),
                ("Content-Type", "application/x-www-form-urlencoded"),
            ),
            b"grant_type=client_credentials",
        )
    )
    payload = read_json("reddit", token)
    access = payload.get("access_token")
    if not isinstance(access, str) or not access:
        raise ResearchError("reddit did not return an access token")
    terms = " ".join(search_terms(query))
    search = "https://oauth.reddit.com/search?" + urlencode(
        {"q": terms, "limit": 5, "type": "link", "restrict_sr": 0}
    )
    _check(search, resolver, "reddit")
    return transport.exchange(
        FetchRequest(
            "GET",
            search,
            (
                ("User-Agent", config.reddit_user_agent),
                ("Authorization", f"Bearer {access}"),
                ("Accept", "application/json"),
            ),
        )
    )


def env_names() -> Mapping[str, str]:
    """Names only. Values are read from the environment by ResearchConfig."""
    return {name: "" for spec in ADAPTERS for name in spec.required_env}
