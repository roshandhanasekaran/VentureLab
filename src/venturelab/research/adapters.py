"""Portal capability views and bounded official research adapters."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from venturelab.errors import AdapterDisabled, BudgetRejected
from venturelab.finance.presentation import DEMO_LABEL
from venturelab.research.catalog import execute, read_json
from venturelab.research.config import ResearchConfig
from venturelab.research.errors import ResearchError
from venturelab.research.http import UrllibTransport
from venturelab.research.public_data import PARSERS as PUBLIC_PARSERS
from venturelab.research.public_data import ingest_public_payload
from venturelab.research.safety import socket_resolver
from venturelab.research.social import PARSERS as SOCIAL_PARSERS
from venturelab.research.social import record_posts
from venturelab.research.store import ResearchStore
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

    def live_search(self, settings: Settings, query: str, *, project_id: str, fictional: bool) -> list[dict]:
        """Fetch only through the registered adapter and store its canonical source records."""
        capability = self.capability(settings)
        if not capability["enabled"]:
            raise AdapterDisabled(self.id, capability["failure_reason"] or "disabled")
        if self.paid:
            raise BudgetRejected("Paid search requires a verified per-request cost bound.")
        if self.id not in SOCIAL_PARSERS and self.id not in PUBLIC_PARSERS:
            raise AdapterDisabled(self.id, "Use the permitted curated import for this platform.")
        config = ResearchConfig(
            live=settings.research_live,
            timeout_seconds=settings.request_timeout_seconds,
            github_token=settings.github_token,
            openalex_api_key=settings.openalex_api_key,
            crossref_mailto=settings.crossref_mailto,
            youtube_api_key=settings.youtube_api_key,
            reddit_client_id=settings.reddit_client_id,
            reddit_client_secret=settings.reddit_client_secret,
            reddit_user_agent=settings.reddit_user_agent,
        )
        transport = UrllibTransport(
            timeout=config.timeout_seconds, max_bytes=config.max_bytes, resolver=socket_resolver
        )
        try:
            result = execute(self.id, query, config, transport, socket_resolver)
            if result.truncated:
                raise ResearchError("The response exceeded its byte limit.")
            payload = read_json(self.id, result)
        except (ResearchError, OSError, ValueError) as exc:
            raise AdapterDisabled(self.id, "The permitted API did not return a usable response.") from exc
        with ResearchStore(settings.app_db) as store, store.atomic():
            now = datetime.now(UTC)
            if self.id in PUBLIC_PARSERS:
                ingest_public_payload(
                    store,
                    Path(settings.data_root),
                    project_id=project_id,
                    adapter_id=self.id,
                    payload=payload,
                    retrieved_at=now,
                    data_label="fixture" if fictional else "real",
                )
                return []
            saved = record_posts(
                store,
                Path(settings.data_root),
                project_id=project_id,
                posts=SOCIAL_PARSERS[self.id](payload),
                hypothesis=query,
                retrieved_at=now,
                route="live",
                fictional=fictional,
            )
        return [
            {
                "platform": s.platform,
                "permalink": str(s.original_url),
                "author": s.author_or_organisation,
                "classification": s.classification,
                "independent_origin_id": s.independent_origin_id,
                "excerpt": s.excerpt_or_paraphrase,
                "fictional": fictional,
                "data_class": "fixture" if fictional else "external",
            }
            for s in saved
        ]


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
        notes="Public Algolia API. No key. Still requires VENTURELAB_RESEARCH_LIVE=true.",
    ),
    Adapter(
        "github",
        "GitHub",
        (),
        public_opt_in=True,
        notes="Public issue search. GITHUB_TOKEN is optional and not required to describe the adapter.",
    ),
    Adapter("ukri", "UKRI Gateway to Research", (), public_opt_in=True),
    Adapter("cordis", "CORDIS", (), public_opt_in=True),
    Adapter(
        "crossref",
        "Crossref",
        (),
        public_opt_in=True,
        notes="CROSSREF_MAILTO is optional and identifies the client. It does not prove full text.",
    ),
    Adapter(
        "openalex",
        "OpenAlex",
        (),
        public_opt_in=True,
        notes="OPENALEX_API_KEY is optional.",
    ),
)


def adapter_by_id(adapter_id: str) -> Adapter:
    for adapter in ADAPTERS:
        if adapter.id == adapter_id:
            return adapter
    raise AdapterDisabled(adapter_id, "Unknown adapter.")


def all_capabilities(settings: Settings) -> list[dict]:
    return [adapter.capability(settings) for adapter in ADAPTERS]
