"""Research settings read from the process environment.

Secrets stay in the environment. The repr of a config never includes them.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


def _text(env: Mapping[str, str], name: str) -> str:
    return env.get(name, "").strip()


def _flag(env: Mapping[str, str], name: str, default: bool = False) -> bool:
    raw = _text(env, name).lower()
    if raw == "":
        return default
    if raw in _TRUE:
        return True
    if raw in _FALSE:
        return False
    raise ValueError(f"{name} must be true or false")


def _limit(env: Mapping[str, str], name: str, default: int) -> int:
    raw = _text(env, name)
    if raw == "":
        return default
    if not re.fullmatch(r"[0-9]+", raw):
        raise ValueError(f"{name} must be a non-negative integer")
    return int(raw)


@dataclass(frozen=True)
class ResearchConfig:
    """Gates and limits for permitted research collection.

    ``live`` is VENTURELAB_RESEARCH_LIVE. Public adapters still stay off until
    it is true. Adapters that need a credential also stay off while that
    variable is empty. Paid X search additionally requires
    VENTURELAB_PAID_API_ENABLED. None of these flags is a successful probe.
    """

    live: bool = False
    paid_api_enabled: bool = False
    max_pages: int = 15
    max_run_pages: int = 40
    timeout_seconds: float = 60
    max_bytes: int = 2_000_000
    max_redirects: int = 5
    max_depth: int = 2
    data_root: str = ""
    database: str = ""
    github_token: str = ""
    openalex_api_key: str = ""
    crossref_mailto: str = ""
    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    reddit_user_agent: str = ""
    linkedin_access_token: str = ""
    youtube_api_key: str = ""
    xai_api_key: str = ""
    xai_model: str = ""

    def __repr__(self) -> str:
        return (
            "ResearchConfig("
            f"live={self.live}, paid_api_enabled={self.paid_api_enabled}, "
            f"max_pages={self.max_pages}, max_redirects={self.max_redirects})"
        )

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> ResearchConfig:
        source = os.environ if env is None else env
        timeout = _limit(source, "VENTURELAB_REQUEST_TIMEOUT_SECONDS", 60)
        pages = _limit(source, "VENTURELAB_MAX_SOURCE_PAGES_PER_TASK", 15)
        run_pages = _limit(source, "VENTURELAB_MAX_SOURCE_PAGES_PER_RUN", 40)
        redirects = _limit(source, "VENTURELAB_MAX_REDIRECTS", 5)
        depth = _limit(source, "VENTURELAB_MAX_LINK_DEPTH", 2)
        max_bytes = _limit(source, "VENTURELAB_MAX_RESPONSE_BYTES", 2_000_000)
        if timeout <= 0 or pages < 0 or redirects < 0 or max_bytes <= 0:
            raise ValueError("research time, size and redirect limits must be positive")
        return cls(
            live=_flag(source, "VENTURELAB_RESEARCH_LIVE"),
            paid_api_enabled=_flag(source, "VENTURELAB_PAID_API_ENABLED"),
            max_pages=pages,
            max_run_pages=max(run_pages, pages),
            timeout_seconds=float(timeout),
            max_bytes=max_bytes,
            max_redirects=redirects,
            max_depth=depth,
            data_root=_text(source, "VENTURELAB_DATA_ROOT"),
            database=_text(source, "VENTURELAB_RESEARCH_DB"),
            github_token=_text(source, "GITHUB_TOKEN"),
            openalex_api_key=_text(source, "OPENALEX_API_KEY"),
            crossref_mailto=_text(source, "CROSSREF_MAILTO"),
            reddit_client_id=_text(source, "REDDIT_CLIENT_ID"),
            reddit_client_secret=_text(source, "REDDIT_CLIENT_SECRET"),
            reddit_user_agent=_text(source, "REDDIT_USER_AGENT"),
            linkedin_access_token=_text(source, "LINKEDIN_ACCESS_TOKEN"),
            youtube_api_key=_text(source, "YOUTUBE_API_KEY"),
            xai_api_key=_text(source, "XAI_API_KEY"),
            xai_model=_text(source, "XAI_MODEL"),
        )
