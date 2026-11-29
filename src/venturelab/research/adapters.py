"""Research adapters. Live calls stay off until credentials and the opt-in flag.

PROVISIONAL access rules. Codex Astra owns source-permission design. See VL-005.
YouTube and Hacker News are included because Roshan asked for those platforms
in addition to the plan's source list.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from venturelab.contracts import DEMO_LABEL
from venturelab.errors import AdapterDisabled, BudgetRejected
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
                    f"FICTIONAL {self.title} example for '{query}'. "
                    "This was not retrieved from the platform."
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
        raise AdapterDisabled(
            self.id,
            "The live client is scaffolded. Fixture results are available; "
            "this build does not send the request.",
        )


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


def assert_no_live_client_constructed_for_fixtures() -> None:
    """Importing adapters must not open a network client."""
    if getattr(httpx, "_venturelab_opened", False):
        raise RuntimeError("An HTTP client was opened while importing adapters.")
