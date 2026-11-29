"""Research adapters. Live calls stay off until credentials and the opt-in flag.

PROVISIONAL access rules. Codex Astra owns source-permission design. See VL-005.
YouTube and Hacker News are included because Roshan asked for those platforms
in addition to the plan's source list.

The Hacker News, GitHub, Crossref and OpenAlex live clients are temporary.
They duplicate PR #4. POST /api/projects/{id}/signals/search keeps the
VENTURELAB_RESEARCH_LIVE flag and should call PR #4's adapters after that
branch lands. Do not add another fetch here.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from venturelab.errors import AdapterDisabled, BudgetRejected
from venturelab.finance.presentation import DEMO_LABEL
from venturelab.settings import Settings


@dataclass(frozen=True)
class Adapter:
    id: str
    title: str
    required_env: tuple[str, ...]
    public_opt_in: bool = False
    paid: bool = False
    notes: str = ""

    def missing_env(self, settings: Settings) -> list[str]:
        missing = []
        for name in self.required_env:
            if not _env_value(settings, name):
                missing.append(name)
        return missing

    def capability(self, settings: Settings) -> dict:
        missing = self.missing_env(settings)
        reasons: list[str] = []
        if missing:
            reasons.append("missing " + ", ".join(missing))
        if not settings.research_live:
            reasons.append("VENTURELAB_RESEARCH_LIVE is false")
        if self.paid and not settings.paid_api_enabled:
            reasons.append("VENTURELAB_PAID_API_ENABLED is false")
        if self.paid and settings.api_run_budget_usd <= 0:
            reasons.append("API run budget is 0")
        enabled = not reasons
        return {
            "id": self.id,
            "title": self.title,
            "enabled": enabled,
            "live": False,
            "fixture_available": True,
            "auth_present": not missing,
            "missing_env": missing,
            "required_env": list(self.required_env),
            "public_opt_in": self.public_opt_in,
            "failure_reason": "; ".join(reasons) if reasons else "",
            "notes": self.notes,
            "data_class": "fixture",
            "demo_label": DEMO_LABEL,
            "release": 2,
            "release_label": "Release 2. Left off unless research live mode is explicitly enabled.",
        }

    def fixture_signals(self, query: str) -> list[dict]:
        return [
            {
                "platform": self.id,
                "permalink": f"fixture://{self.id}/{query.replace(' ', '-') or 'example'}",
                "author": "Fictional example",
                "classification": "opinion",
                "independent_origin_id": f"fixture-{self.id}-origin-1",
                "excerpt": (
                    f"FICTIONAL {self.title} example for '{query}'. This was not retrieved from the platform."
                ),
                "fictional": True,
                "data_class": "fixture",
                "demo_label": DEMO_LABEL,
                "presented_as_research": False,
            }
        ]

    def live_search(self, settings: Settings, query: str) -> list[dict]:
        capability = self.capability(settings)
        if not capability["enabled"]:
            raise AdapterDisabled(self.id, capability["failure_reason"] or "disabled")
        if self.paid:
            raise BudgetRejected(
                "X search stays undispatched until a reviewed per-request cost bound exists."
            )
        url = _LIVE_URLS.get(self.id)
        if url is None:
            raise AdapterDisabled(
                self.id,
                "The live client is scaffolded. Fixture results are available; "
                "this build does not send the request.",
            )
        from venturelab.research.http_guard import assert_public_url

        assert_public_url(url)
        headers: dict[str, str] = {}
        if self.id == "github" and settings.github_token:
            headers["Authorization"] = f"Bearer {settings.github_token}"
            headers["Accept"] = "application/vnd.github+json"
        with httpx.Client(timeout=settings.request_timeout_seconds) as client:
            response = client.get(url, params=_live_params(self.id, query, settings), headers=headers)
            response.raise_for_status()
            payload = response.json()
        return _live_records(self.id, payload)


_LIVE_URLS = {
    "hackernews": "https://hn.algolia.com/api/v1/search",
    "github": "https://api.github.com/search/issues",
    "crossref": "https://api.crossref.org/works",
    "openalex": "https://api.openalex.org/works",
}


def _live_params(adapter_id: str, query: str, settings: Settings) -> dict:
    if adapter_id == "hackernews":
        return {"query": query, "hitsPerPage": 5}
    if adapter_id == "github":
        return {"q": query, "per_page": 5}
    if adapter_id == "crossref":
        params = {"query": query, "rows": 5}
        if settings.crossref_mailto:
            params["mailto"] = settings.crossref_mailto
        return params
    return {"search": query, "per-page": 5}


def _live_records(adapter_id: str, payload: dict) -> list[dict]:
    if adapter_id == "hackernews":
        hits = payload.get("hits") or []
    elif adapter_id == "github":
        hits = payload.get("items") or []
    elif adapter_id == "crossref":
        hits = (payload.get("message") or {}).get("items") or []
    else:
        hits = payload.get("results") or []
    records = []
    for hit in hits[:5]:
        if not isinstance(hit, dict):
            continue
        identifier = str(hit.get("objectID") or hit.get("id") or hit.get("DOI") or hit.get("number") or "")
        title = str(hit.get("title") or hit.get("name") or "")
        if isinstance(hit.get("title"), list):
            title = " ".join(str(part) for part in hit["title"])
        link = hit.get("url") or hit.get("html_url") or hit.get("URL")
        if adapter_id == "hackernews" and hit.get("objectID"):
            link = link or f"https://news.ycombinator.com/item?id={hit['objectID']}"
        if not link or not identifier:
            continue
        records.append(
            {
                "platform": adapter_id,
                "permalink": str(link),
                "author": str(hit.get("author") or ""),
                "classification": "opinion",
                "independent_origin_id": f"{adapter_id}-{identifier}",
                "excerpt": title[:500],
                "fictional": False,
                "data_class": "external",
                "demo_label": None,
                "presented_as_research": False,
            }
        )
    return records


def _env_value(settings: Settings, name: str) -> str:
    mapping = {
        "XAI_API_KEY": settings.xai_api_key,
        "GITHUB_TOKEN": settings.github_token,
        "OPENALEX_API_KEY": settings.openalex_api_key,
        "CROSSREF_MAILTO": settings.crossref_mailto,
        "REDDIT_CLIENT_ID": settings.reddit_client_id,
        "REDDIT_CLIENT_SECRET": settings.reddit_client_secret,
        "REDDIT_USER_AGENT": settings.reddit_user_agent,
        "LINKEDIN_ACCESS_TOKEN": settings.linkedin_access_token,
        "YOUTUBE_API_KEY": settings.youtube_api_key,
    }
    return mapping.get(name, "")


ADAPTERS: tuple[Adapter, ...] = (
    Adapter("web", "Public web pages", (), public_opt_in=True, notes="Ordinary HTTP extraction."),
    Adapter(
        "x",
        "X via xAI X Search",
        ("XAI_API_KEY",),
        paid=True,
        notes="Uses the xAI x_search tool and the xAI key. There is no separate X token.",
    ),
    Adapter(
        "reddit",
        "Reddit",
        ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USER_AGENT"),
        notes="Approved API access only. Not a universal collector.",
    ),
    Adapter(
        "linkedin",
        "LinkedIn",
        ("LINKEDIN_ACCESS_TOKEN",),
        notes="Approved connector or curated import. No feed scraping.",
    ),
    Adapter(
        "youtube",
        "YouTube Data API",
        ("YOUTUBE_API_KEY",),
        notes="Added at Roshan's request. Not a substitute for watching the video.",
    ),
    Adapter(
        "hackernews",
        "Hacker News",
        (),
        public_opt_in=True,
        notes="Temporary duplicate of PR #4. Public Algolia API. No key. Still requires VENTURELAB_RESEARCH_LIVE=true.",
    ),
    Adapter(
        "github",
        "GitHub",
        (),
        public_opt_in=True,
        notes="Temporary duplicate of PR #4. Public issue search. GITHUB_TOKEN is optional and not required to describe the adapter.",
    ),
    Adapter("ukri", "UKRI Gateway to Research", (), public_opt_in=True),
    Adapter("cordis", "CORDIS", (), public_opt_in=True),
    Adapter(
        "crossref",
        "Crossref",
        (),
        public_opt_in=True,
        notes="Temporary duplicate of PR #4. CROSSREF_MAILTO is optional and identifies the client. It does not prove full text.",
    ),
    Adapter(
        "openalex",
        "OpenAlex",
        (),
        public_opt_in=True,
        notes="Temporary duplicate of PR #4. OPENALEX_API_KEY is optional.",
    ),
)


def adapter_by_id(adapter_id: str) -> Adapter:
    for adapter in ADAPTERS:
        if adapter.id == adapter_id:
            return adapter
    raise AdapterDisabled(adapter_id, "Unknown adapter.")


def all_capabilities(settings: Settings) -> list[dict]:
    return [adapter.capability(settings) for adapter in ADAPTERS]


def assert_no_live_client_constructed_for_fixtures() -> None:
    """Importing adapters must not open a network client."""
    if getattr(httpx, "_venturelab_opened", False):
        raise RuntimeError("An HTTP client was opened while importing adapters.")
