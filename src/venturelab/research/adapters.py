"""Portal capability views and bounded official research adapters."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from venturelab.errors import AdapterDisabled
from venturelab.finance.presentation import DEMO_LABEL
from venturelab.research.catalog import ADAPTERS as RESEARCH_ADAPTERS
from venturelab.research.catalog import capability as catalog_capability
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

    def capability(self, settings: Settings) -> dict:
        """Report the particular operation exposed by the workbench's signal-search endpoint."""
        status = catalog_capability(self.id, _research_config(settings))
        searchable = self.id in SOCIAL_PARSERS or self.id in PUBLIC_PARSERS
        enabled = status.enabled and searchable
        reason = status.failure_reason
        if self.id == "web":
            reason = "The portal accepts supplied source material. Signal search cannot discover general web pages."
        elif not searchable and not reason:
            reason = "No portal search adapter is registered for this source."
        return {
            "id": self.id,
            "title": self.title,
            "enabled": enabled,
            "availability": status.availability if searchable else "blocked",
            "probe_status": status.probe_status,
            "live": False,
            "fixture_available": True,
            "auth_present": status.auth_present,
            "optional_auth_present": status.optional_auth_present,
            "auth_required": bool(status.required_env),
            "missing_env": list(status.missing_env),
            "required_env": list(status.required_env),
            "public_opt_in": self.public_opt_in,
            "failure_reason": reason,
            "notes": status.notes,
            "data_class": "fixture",
            "demo_label": DEMO_LABEL,
            "release": 2,
            "release_label": "Live queries require an enabled and configured portal adapter.",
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
        config = _research_config(settings)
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


def _research_config(settings: Settings) -> ResearchConfig:
    return ResearchConfig(
        live=settings.research_live,
        paid_api_enabled=settings.paid_api_enabled,
        timeout_seconds=settings.request_timeout_seconds,
        github_token=settings.github_token,
        openalex_api_key=settings.openalex_api_key,
        crossref_mailto=settings.crossref_mailto,
        youtube_api_key=settings.youtube_api_key,
        reddit_client_id=settings.reddit_client_id,
        reddit_client_secret=settings.reddit_client_secret,
        reddit_user_agent=settings.reddit_user_agent,
        linkedin_access_token=settings.linkedin_access_token,
        xai_api_key=settings.xai_api_key,
        xai_model=settings.xai_model,
    )


ADAPTERS = tuple(
    Adapter(spec.adapter_id, spec.title, spec.required_env, spec.public, spec.paid, spec.notes)
    for spec in RESEARCH_ADAPTERS
)


def adapter_by_id(adapter_id: str) -> Adapter:
    for adapter in ADAPTERS:
        if adapter.id == adapter_id:
            return adapter
    raise AdapterDisabled(adapter_id, "Unknown adapter.")


def all_capabilities(settings: Settings) -> list[dict]:
    return [adapter.capability(settings) for adapter in ADAPTERS]
