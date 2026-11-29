"""Opt-in live Jev questions on fictional text.

Reads TYPESAFE_API_KEY from the environment. This script is not part of the
default test suite. Do not pass a key on the command line.

    VENTURELAB_RESEARCH_LIVE=true VENTURELAB_PAID_API_ENABLED=true \\
    VENTURELAB_DECISION_SCORER=jev uv run python scripts/smoke_jev.py
"""

from __future__ import annotations

import json
import os
import sys

from venturelab.research.config import ResearchConfig
from venturelab.research.http import UrllibTransport
from venturelab.research.safety import socket_resolver
from venturelab.research.scoring import score_with_transport


def main() -> int:
    if os.environ.get("VENTURELAB_JEV_SMOKE") != "true":
        print(
            json.dumps(
                {"ran": False, "reason": "Set VENTURELAB_JEV_SMOKE=true. The key stays in the environment."}
            )
        )
        return 0
    config = ResearchConfig.from_env()
    if not config.typesafe_api_key:
        print(json.dumps({"ran": False, "reason": "TYPESAFE_API_KEY is empty."}))
        return 0
    transport = UrllibTransport(timeout=30, max_bytes=config.max_bytes, resolver=socket_resolver)
    scored = score_with_transport(
        config,
        task="heating demand at one pilot site",
        passage="Site A reported lower heating demand during the January pilot.",
        url="https://example.com/heating-pilot",
        other_passage="Site A reported lower heating demand during the January pilot.",
        providers=("crossref",),
        permitted=("typesafe_api",),
        transport=transport,
        resolver=socket_resolver,
    )
    print(
        json.dumps(
            {
                "ran": True,
                "model_id": scored.model_id,
                "relevance": scored.relevance,
                "source_type": scored.source_type,
                "repost": scored.repost,
                "prescreen": scored.prescreen,
                "support_status": scored.support_status,
                "estimated_cost_usd": scored.estimated_cost_usd,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
